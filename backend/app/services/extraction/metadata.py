from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel

from app.services.extraction.dates import extract_payment_net_days, parse_date_safe


class ContractMetadata(BaseModel):
    title: Optional[str] = None
    contract_type: str = "other"
    parties: list[str] = []
    counterparty: Optional[str] = None
    effective_date: Optional[str] = None
    expiry_date: Optional[str] = None
    renewal_date: Optional[str] = None
    payment_terms: Optional[str] = None
    contract_value: Optional[str] = None
    currency: Optional[str] = None
    governing_law: Optional[str] = None
    jurisdiction: Optional[str] = None
    confidentiality: Optional[bool] = None
    termination_conditions: Optional[str] = None
    has_ambiguous_dates: bool = False
    has_conflicting_payment_terms: bool = False
    classification_confidence: float = 0.5
    classification_evidence: Optional[str] = None


CONTRACT_TYPE_RULES: list[tuple[str, list[str]]] = [
    ("nda", ["non-disclosure agreement", "confidentiality agreement", "mutual nda", "receiving party", "disclosing party"]),
    ("saas_agreement", ["saas", "software as a service", "subscription agreement", "cloud services", "uptime sla"]),
    ("employment_agreement", ["employment agreement", "offer letter", "employee shall", "base salary", "at-will employment"]),
    ("vendor_agreement", ["vendor agreement", "master vendor", "supplier agreement", "vendor shall"]),
    ("service_agreement", ["master services agreement", "service agreement", "statement of work", "professional services"]),
    ("partnership_agreement", ["partnership agreement", "joint venture", "revenue share"]),
    ("purchase_agreement", ["purchase agreement", "purchase order", "bill of sale", "buyer shall pay"]),
]


def classify_contract_deterministic(text: str, filename: str = "") -> tuple[str, float, str]:
    sample = f"{filename}\n{text[:4000]}".lower()
    best_type = "other"
    best_score = 0
    matched_term = ""

    for ctype, terms in CONTRACT_TYPE_RULES:
        hits = [t for t in terms if t in sample]
        if len(hits) > best_score:
            best_score = len(hits)
            best_type = ctype
            matched_term = ", ".join(hits[:3])

    if best_score == 0:
        return "other", 0.35, "No strong contract-type indicators matched."
    confidence = min(0.95, 0.55 + best_score * 0.12)
    return best_type, round(confidence, 2), f"Matched terms: {matched_term}"


def extract_metadata_deterministic(text: str, filename: str = "") -> ContractMetadata:
    """
    Extracts structured metadata conservatively from contract text.
    Missing values are returned as None — never fabricated.
    """
    ctype, conf, evidence = classify_contract_deterministic(text, filename)

    # Title from first non-empty meaningful line or filename
    title: str | None = None
    for line in text.splitlines()[:12]:
        clean = line.strip()
        if clean.startswith("--- Page"):
            continue
        if 8 <= len(clean) <= 120 and re.search(r"(agreement|contract|nda|policy|statement)", clean, re.I):
            title = clean
            break
    if not title and filename:
        title = re.sub(r"\.(pdf|docx)$", "", filename, flags=re.I).replace("_", " ").replace("-", " ").strip()

    # Parties
    parties: list[str] = []
    between_match = re.search(
        r"between\s+([A-Z][A-Za-z0-9 &.,'\-]{2,80}?)\s+(?:\([^\)]{1,40}\)\s+)?and\s+([A-Z][A-Za-z0-9 &.,'\-]{2,80}?)(?:\s*\(|\s*,|\s*\.|\n)",
        text[:3000],
    )
    if between_match:
        parties = [between_match.group(1).strip(" ,."), between_match.group(2).strip(" ,.")]

    # Dates (explicit labeled extraction only)
    eff_m = re.search(
        r"(?:effective\s+date|dated\s+as\s+of|commenc(?:es|ing)\s+on)[:\s]+([A-Za-z0-9, /\-_]{4,30})",
        text,
        re.IGNORECASE,
    )
    exp_m = re.search(
        r"(?:expir(?:y|ation)\s+date|ends?\s+on|terminates?\s+on)[:\s]+([A-Za-z0-9, /\-_]{4,30})",
        text,
        re.IGNORECASE,
    )
    ren_m = re.search(
        r"(?:renewal\s+date|renews?\s+on)[:\s]+([A-Za-z0-9, /\-_]{4,30})",
        text,
        re.IGNORECASE,
    )

    eff_date = parse_date_safe(eff_m.group(1)) if eff_m else None
    exp_date = parse_date_safe(exp_m.group(1)) if exp_m else None
    ren_date = parse_date_safe(ren_m.group(1)) if ren_m else None

    has_ambiguous_dates = bool(
        re.search(r"(\[\s*date\s*\]|___+|\bTBD\b|\bto be determined\b)", text[:4000], re.IGNORECASE)
        or (eff_date and exp_date and exp_date < eff_date)
    )

    # Payment terms + conflict detection
    net_days = extract_payment_net_days(text)
    payment_terms: str | None = None
    has_conflict = len(net_days) > 1
    if net_days:
        if has_conflict:
            payment_terms = f"Conflicting terms found: {', '.join(f'Net {d}' for d in net_days)}"
        else:
            payment_terms = f"Net {net_days[0]}"

    # Monetary value & currency
    val_m = re.search(r"(USD|EUR|GBP|INR|\$|€|£|₹)\s?([\d,]+(?:\.\d{2})?)", text)
    contract_value: str | None = None
    currency: str | None = None
    if val_m:
        raw_cur = val_m.group(1)
        cur_map = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR"}
        currency = cur_map.get(raw_cur, raw_cur)
        contract_value = val_m.group(2)

    # Governing law & jurisdiction
    gov_m = re.search(
        r"(?:governed\s+by\s+the\s+laws\s+of|governing\s+law[:\s]+(?:the\s+)?(?:state\s+of\s+)?)([A-Za-z ]{2,40})(?:[.,;\n]|without)",
        text,
        re.IGNORECASE,
    )
    gov_law = gov_m.group(1).strip() if gov_m and "___" not in gov_m.group(1) else None

    jur_m = re.search(
        r"(?:exclusive\s+jurisdiction\s+of\s+(?:the\s+)?courts\s+(?:in|of)|venue\s+shall\s+be)\s+([A-Za-z ,]{3,60})(?:[.;\n])",
        text,
        re.IGNORECASE,
    )
    jurisdiction = jur_m.group(1).strip() if jur_m else None

    # Termination summary snippet
    term_m = re.search(r"([^\n]{0,20}terminat[^\n\.]{10,200}\.)", text, re.IGNORECASE)
    termination_conditions = term_m.group(1).strip() if term_m else None

    has_conf = bool(re.search(r"confidential", text, re.IGNORECASE))

    return ContractMetadata(
        title=title,
        contract_type=ctype,
        parties=parties,
        counterparty=parties[1] if len(parties) > 1 else (parties[0] if parties else None),
        effective_date=eff_date.isoformat() if eff_date else None,
        expiry_date=exp_date.isoformat() if exp_date else None,
        renewal_date=ren_date.isoformat() if ren_date else None,
        payment_terms=payment_terms,
        contract_value=contract_value,
        currency=currency,
        governing_law=gov_law,
        jurisdiction=jurisdiction,
        confidentiality=has_conf if has_conf else None,
        termination_conditions=termination_conditions,
        has_ambiguous_dates=has_ambiguous_dates,
        has_conflicting_payment_terms=has_conflict,
        classification_confidence=conf,
        classification_evidence=evidence,
    )
