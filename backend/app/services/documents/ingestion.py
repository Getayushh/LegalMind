from __future__ import annotations

import hashlib
import io
import logging
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import fitz  # PyMuPDF
from docx import Document as DocxDocument

from app.core.exceptions import LegalMindError

logger = logging.getLogger(__name__)

# File magic bytes
PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"

CLAUSE_PATTERNS: list[tuple[str, str]] = [
    (r"^(ARTICLE\s+[IVXLCDM0-9]+[^\n]*)", "article"),
    (r"^(Article\s+[IVXLCDM0-9]+[^\n]*)", "article"),
    (r"^(SECTION\s+\d+(?:\.\d+)*[^\n]*)", "section"),
    (r"^(Section\s+\d+(?:\.\d+)*[^\n]*)", "section"),
    (r"^(\d+\.\d+(?:\.\d+)*[\.\)]?\s+[A-Z][^\n]{2,90})", "nested"),
    (r"^(\d+[\.\)]\s+[A-Z][^\n]{2,90})", "numbered"),
    (r"^([A-Z][A-Z\s&/\-]{3,65}[A-Z])$", "heading"),
]

LEGAL_KEYWORDS = [
    "liability", "indemnif", "terminat", "confidential", "penalty",
    "breach", "arbitration", "jurisdiction", "warranty", "obligation",
    "intellectual property", "non-compete", "force majeure", "damages",
    "governing law", "notice", "renewal", "exclusiv", "payment",
    "severab", "injunct", "attorney fees", "assignment", "data protection",
    "security", "audit", "subcontract", "insurance", "sla", "service level",
    "compliance", "tax", "late fee", "representation", "scope of services",
]

CLAUSE_TYPE_KEYWORDS: dict[str, list[str]] = {
    "parties_definitions": ["definitions", "recitals", "hereinafter", "defined terms"],
    "scope_of_services": ["scope of services", "scope of work", "deliverables", "services provided"],
    "payment_terms": ["payment", "invoice", "net ", "fees", "compensation", "billing", "salary"],
    "taxes": ["tax", "vat", "gst", "withholding"],
    "late_payment": ["late payment", "late fee", "overdue", "interest on late"],
    "contract_term": ["term of agreement", "effective date", "initial term", "duration"],
    "renewal": ["renewal", "auto-renew", "automatic renewal", "automatically renew"],
    "termination": ["termination", "terminate", "cancel agreement", "termination for cause"],
    "notice_period": ["notice period", "written notice", "days notice", "prior notice"],
    "confidentiality": ["confidential", "non-disclosure", "proprietary information"],
    "indemnification": ["indemnif", "hold harmless", "defend and indemnify"],
    "limitation_of_liability": ["limitation of liability", "liability cap", "unlimited liability", "consequential damages"],
    "intellectual_property": ["intellectual property", "work product", "ownership", "copyright", "patent", "license"],
    "data_protection": ["data protection", "personal data", "gdpr", "privacy", "dpa"],
    "security_obligations": ["security", "encryption", "breach notification", "soc 2", "iso 27001"],
    "sla": ["service level", "sla", "uptime", "availability"],
    "warranties": ["warranty", "warranties", "warrants that"],
    "representations": ["representations", "represents and warrants"],
    "audit_rights": ["audit", "inspection rights", "books and records"],
    "subcontracting": ["subcontract", "sub-processor", "third-party vendor"],
    "assignment": ["assignment", "assign this agreement", "transfer rights"],
    "force_majeure": ["force majeure", "act of god", "beyond reasonable control"],
    "dispute_resolution": ["dispute resolution", "arbitration", "mediation"],
    "governing_law": ["governing law", "laws of the state", "construed in accordance"],
    "jurisdiction": ["jurisdiction", "venue", "exclusive courts"],
    "insurance": ["insurance", "liability coverage", "certificate of insurance"],
    "compliance": ["compliance", "applicable law", "anti-bribery", "regulatory"],
}


@dataclass
class PageText:
    page_number: int
    text: str


@dataclass
class ParsedChunk:
    chunk_index: int
    page_number: int
    section_title: str
    content: str
    clause_type: str
    keywords: list[str] = field(default_factory=list)


@dataclass
class ParsedDocument:
    file_type: str
    page_count: int
    pages: list[PageText]
    full_text: str
    chunks: list[ParsedChunk]
    document_hash: str
    ocr_used: bool = False


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_file_upload(filename: str, data: bytes, max_bytes: int) -> tuple[str, str]:
    """
    Validates extension, actual magic-byte file signature, and size limit.
    Returns (file_type, content_type) where file_type is 'pdf' or 'docx'.
    """
    if not data:
        raise LegalMindError("Uploaded file is empty.", status_code=400, code="empty_file")
    if len(data) > max_bytes:
        raise LegalMindError(
            f"File exceeds maximum allowed upload size of {max_bytes // (1024 * 1024)} MB.",
            status_code=413,
            code="file_too_large",
        )

    lower = (filename or "").lower().strip()
    if lower.endswith(".pdf"):
        if not data[:10].startswith(PDF_MAGIC):
            raise LegalMindError(
                "Invalid PDF file signature. The uploaded file is not a valid PDF.",
                status_code=400,
                code="invalid_file_signature",
            )
        return "pdf", "application/pdf"

    if lower.endswith(".docx"):
        if not data[:4].startswith(ZIP_MAGIC):
            raise LegalMindError(
                "Invalid DOCX file signature. The uploaded file is not a valid DOCX archive.",
                status_code=400,
                code="invalid_file_signature",
            )
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = set(zf.namelist())
                if "word/document.xml" not in names:
                    raise LegalMindError(
                        "Invalid DOCX structure (missing word/document.xml).",
                        status_code=400,
                        code="invalid_docx",
                    )
        except zipfile.BadZipFile as exc:
            raise LegalMindError("Corrupted DOCX archive.", status_code=400, code="invalid_docx") from exc
        return (
            "docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

    raise LegalMindError(
        "Unsupported file format. Only PDF (.pdf) and Word (.docx) files are accepted.",
        status_code=400,
        code="unsupported_format",
    )


def clean_page_text(raw_text: str) -> str:
    """
    Cleans extraction noise while preserving meaningful digits, dates, amounts,
    and clause numbering (fixes the legacy bug that erased standalone numbers).
    """
    text = raw_text
    text = re.sub(r"Copyright\s*©.*?All Rights Reserved\.?", "", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"Page\s+\d+\s+of\s+\d+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f]", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = "\n".join(line.rstrip() for line in text.splitlines())
    return text.strip()


def _try_tesseract_ocr(pdf_bytes: bytes) -> list[PageText]:
    if not shutil.which("tesseract"):
        raise LegalMindError(
            "This PDF appears to be scanned (no extractable text), and OCR (Tesseract) "
            "is not configured on this server. Please upload a searchable PDF or DOCX.",
            status_code=422,
            code="scanned_pdf_no_ocr",
        )
    pages: list[PageText] = []
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            for idx, page in enumerate(doc, start=1):
                pix = page.get_pixmap(dpi=200)
                img_path = Path(tmpdir) / f"page_{idx}.png"
                pix.save(str(img_path))
                proc = subprocess.run(
                    ["tesseract", str(img_path), "stdout", "--psm", "6"],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                text = clean_page_text(proc.stdout or "")
                pages.append(PageText(page_number=idx, text=text))
    finally:
        doc.close()
    return pages


def parse_pdf_bytes(data: bytes, enable_ocr: bool = False) -> tuple[list[PageText], bool]:
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        pages: list[PageText] = []
        for idx, page in enumerate(doc, start=1):
            cleaned = clean_page_text(page.get_text("text"))
            pages.append(PageText(page_number=idx, text=cleaned))
    finally:
        doc.close()

    total_chars = sum(len(p.text.strip()) for p in pages)
    if total_chars < 20:
        if enable_ocr:
            ocr_pages = _try_tesseract_ocr(data)
            if sum(len(p.text.strip()) for p in ocr_pages) >= 20:
                return ocr_pages, True
        raise LegalMindError(
            "No extractable text found in PDF. The document appears to be scanned or empty"
            + ("" if enable_ocr else ", and OCR fallback is not enabled."),
            status_code=422,
            code="no_extractable_text",
        )
    return pages, False


def parse_docx_bytes(data: bytes) -> list[PageText]:
    doc = DocxDocument(io.BytesIO(data))
    blocks: list[str] = []
    for para in doc.paragraphs:
        txt = para.text.strip()
        if txt:
            if para.style and para.style.name and para.style.name.lower().startswith("heading"):
                blocks.append(f"\n{txt}\n")
            else:
                blocks.append(txt)
    for table in doc.tables:
        for row in table.rows:
            row_txt = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
            if row_txt:
                blocks.append(row_txt)

    full = clean_page_text("\n".join(blocks))
    if len(full) < 20:
        raise LegalMindError(
            "No extractable text found in DOCX document.",
            status_code=422,
            code="no_extractable_text",
        )

    # Approximate page breaks deterministically (~3000 chars per page) when DOCX has no fixed pagination
    pages: list[PageText] = []
    max_page_chars = 3000
    if len(full) <= max_page_chars:
        return [PageText(page_number=1, text=full)]

    paragraphs = full.split("\n")
    buf: list[str] = []
    buf_len = 0
    page_num = 1
    for p in paragraphs:
        if buf and buf_len + len(p) > max_page_chars:
            pages.append(PageText(page_number=page_num, text="\n".join(buf).strip()))
            page_num += 1
            buf = [p]
            buf_len = len(p)
        else:
            buf.append(p)
            buf_len += len(p) + 1
    if buf:
        pages.append(PageText(page_number=page_num, text="\n".join(buf).strip()))
    return pages


def infer_clause_type(title: str, content: str) -> str:
    title_low = (title or "").lower()
    body_low = (content[:600] or "").lower()
    best_type = "general"
    best_score = 0
    for ctype, keywords in CLAUSE_TYPE_KEYWORDS.items():
        score = sum(3 for kw in keywords if kw in title_low) + sum(1 for kw in keywords if kw in body_low)
        if score > best_score:
            best_score = score
            best_type = ctype
    return best_type


def extract_keywords(content: str) -> list[str]:
    low = content.lower()
    return [kw for kw in LEGAL_KEYWORDS if kw in low]


def chunk_pages_into_clauses(pages: list[PageText], min_len: int = 20) -> list[ParsedChunk]:
    """
    Page-preserving semantic clause splitter.
    Every resulting chunk keeps its original document page number and section heading.
    """
    chunks: list[ParsedChunk] = []

    for page in pages:
        if not page.text.strip():
            continue
        lines = page.text.splitlines(keepends=True)
        boundaries: list[tuple[int, str]] = []
        pos = 0
        for line in lines:
            stripped = line.strip()
            for pattern, _kind in CLAUSE_PATTERNS:
                m = re.match(pattern, stripped)
                if m:
                    boundaries.append((pos, m.group(1).strip()))
                    break
            pos += len(line)

        if not boundaries:
            paragraphs = [p.strip() for p in re.split(r"\n{2,}", page.text) if len(p.strip()) >= min_len]
            if not paragraphs and len(page.text.strip()) >= 10:
                paragraphs = [page.text.strip()]
            for p_idx, para in enumerate(paragraphs):
                title = f"Page {page.page_number} — Section {p_idx + 1}"
                chunks.append(
                    ParsedChunk(
                        chunk_index=len(chunks),
                        page_number=page.page_number,
                        section_title=title,
                        content=para,
                        clause_type=infer_clause_type(title, para),
                        keywords=extract_keywords(para),
                    )
                )
            continue

        # Capture preamble before first heading if substantial
        first_start = boundaries[0][0]
        if first_start > min_len:
            preamble = page.text[:first_start].strip()
            if len(preamble) >= min_len:
                chunks.append(
                    ParsedChunk(
                        chunk_index=len(chunks),
                        page_number=page.page_number,
                        section_title="Preamble / Recitals",
                        content=preamble,
                        clause_type="parties_definitions",
                        keywords=extract_keywords(preamble),
                    )
                )

        for i, (start, heading) in enumerate(boundaries):
            end = boundaries[i + 1][0] if i + 1 < len(boundaries) else len(page.text)
            raw = page.text[start:end].strip()
            nl = raw.find("\n")
            body = raw[nl:].strip() if nl > 0 else raw
            if len(body) < min_len:
                # Keep short headings only if there is meaningful text
                if len(raw) >= min_len:
                    body = raw
                else:
                    continue
            chunks.append(
                ParsedChunk(
                    chunk_index=len(chunks),
                    page_number=page.page_number,
                    section_title=heading[:280],
                    content=body,
                    clause_type=infer_clause_type(heading, body),
                    keywords=extract_keywords(body),
                )
            )

    return chunks


def parse_document_bytes(
    filename: str,
    data: bytes,
    *,
    max_bytes: int = 15 * 1024 * 1024,
    enable_ocr: bool = False,
) -> tuple[ParsedDocument, str]:
    file_type, content_type = validate_file_upload(filename, data, max_bytes)
    doc_hash = compute_sha256(data)
    ocr_used = False

    if file_type == "pdf":
        pages, ocr_used = parse_pdf_bytes(data, enable_ocr=enable_ocr)
    else:
        pages = parse_docx_bytes(data)

    full_text = "\n\n".join(f"--- Page {p.page_number} ---\n{p.text}" for p in pages if p.text.strip())
    chunks = chunk_pages_into_clauses(pages)

    return (
        ParsedDocument(
            file_type=file_type,
            page_count=len(pages),
            pages=pages,
            full_text=full_text,
            chunks=chunks,
            document_hash=doc_hash,
            ocr_used=ocr_used,
        ),
        content_type,
    )
