from __future__ import annotations

import logging
import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.core.exceptions import ConflictError
from app.core.security import detect_prompt_injection, sanitize_filename
from app.models.entities import ClauseRecord, Contract, ContractVersion, DocumentChunk
from app.repositories.audit import record_audit_event
from app.services.documents.ingestion import parse_document_bytes
from app.services.embeddings.service import get_embedding_service
from app.services.extraction.metadata import extract_metadata_deterministic
from app.services.storage.service import get_storage_service

logger = logging.getLogger(__name__)


def _parse_iso_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def ingest_contract_document(
    db: Session,
    *,
    organization_id: str,
    user_id: str,
    filename: str,
    data: bytes,
    title_override: str | None = None,
    is_synthetic: bool = False,
) -> tuple[Contract, int, int, list[str]]:
    """
    Full Module 1 ingestion pipeline:
      1. Validate file type, magic bytes, size limit
      2. Parse PDF/DOCX preserving page numbers
      3. Compute SHA-256 and prevent duplicate upload per organization
      4. Upload binary to private object storage (Supabase in prod)
      5. Extract structured metadata (missing fields stay None)
      6. Persist Contract, ContractVersion, ClauseRecords, and embedded DocumentChunks
      7. Record audit event
    """
    settings = get_settings()
    safe_name = sanitize_filename(filename)

    parsed, content_type = parse_document_bytes(
        safe_name,
        data,
        max_bytes=settings.max_upload_bytes,
        enable_ocr=settings.enable_ocr_fallback,
    )

    existing = db.scalar(
        select(Contract).where(
            Contract.organization_id == organization_id,
            Contract.document_hash == parsed.document_hash,
        )
    )
    if existing:
        raise ConflictError(
            f"This exact document has already been uploaded as '{existing.title}'.",
            details={"existing_contract_id": existing.id},
        )

    contract_id = str(uuid.uuid4())
    document_id = str(uuid.uuid4())
    storage = get_storage_service()
    object_path = storage.upload_document(
        organization_id, contract_id, safe_name, data, content_type
    )

    meta = extract_metadata_deterministic(parsed.full_text, safe_name)
    warnings: list[str] = []
    if meta.has_ambiguous_dates:
        warnings.append("Document contains blank, TBD, or potentially inconsistent dates.")
    if meta.has_conflicting_payment_terms:
        warnings.append(f"Conflicting payment terms detected: {meta.payment_terms}.")
    injection_hits = detect_prompt_injection(parsed.full_text)
    if injection_hits:
        warnings.append(
            "Potential prompt-injection pattern detected in uploaded document text; "
            "content is isolated as untrusted data during AI analysis."
        )

    contract = Contract(
        id=contract_id,
        organization_id=organization_id,
        uploaded_by=user_id,
        title=title_override or meta.title or safe_name,
        original_filename=safe_name,
        contract_type=meta.contract_type,
        counterparty=meta.counterparty,
        effective_date=_parse_iso_date(meta.effective_date),
        expiry_date=_parse_iso_date(meta.expiry_date),
        renewal_date=_parse_iso_date(meta.renewal_date),
        status="parsed",
        document_path=object_path,
        document_hash=parsed.document_hash,
        page_count=parsed.page_count,
        is_synthetic=is_synthetic,
        metadata_json={
            **meta.model_dump(),
            "file_type": parsed.file_type,
            "ocr_used": parsed.ocr_used,
            "warnings": warnings,
            "document_id": document_id,
            "prompt_injection_flagged": bool(injection_hits),
        },
    )
    db.add(contract)
    db.flush()

    version = ContractVersion(
        organization_id=organization_id,
        contract_id=contract.id,
        document_id=document_id,
        version_number=1,
        filename=safe_name,
        document_path=object_path,
        document_hash=parsed.document_hash,
        uploaded_by=user_id,
    )
    db.add(version)

    # Embeddings (best-effort if external embedding key isn't configured)
    embedder = get_embedding_service()
    vectors: list[list[float] | None] = [None] * len(parsed.chunks)
    emb_model: str | None = None
    if parsed.chunks:
        try:
            computed = embedder.embed_texts(
                [f"{c.section_title}\n\n{c.content}" for c in parsed.chunks]
            )
            vectors = computed
            emb_model = embedder.model
        except Exception as exc:
            logger.warning("Chunk embedding skipped (keyword retrieval remains active): %s", exc)
            warnings.append(
                "Vector embeddings were skipped because the embedding provider is not configured. "
                "Keyword retrieval remains available."
            )

    for idx, ch in enumerate(parsed.chunks):
        db.add(
            DocumentChunk(
                organization_id=organization_id,
                contract_id=contract.id,
                document_id=document_id,
                chunk_index=ch.chunk_index,
                page_number=ch.page_number,
                section_title=ch.section_title,
                content=ch.content,
                embedding=vectors[idx],
                embedding_model=emb_model if vectors[idx] is not None else None,
            )
        )
        db.add(
            ClauseRecord(
                organization_id=organization_id,
                contract_id=contract.id,
                document_id=document_id,
                clause_type=ch.clause_type,
                clause_text=ch.content,
                page_number=ch.page_number,
                section_title=ch.section_title,
                confidence=0.82,
                is_ambiguous=bool("___" in ch.content or "[DATE]" in ch.content.upper()),
                metadata_json={"keywords": ch.keywords, "chunk_index": ch.chunk_index},
            )
        )

    record_audit_event(
        db,
        organization_id=organization_id,
        user_id=user_id,
        action="contract.uploaded",
        resource_type="contract",
        resource_id=contract.id,
        metadata={
            "filename": safe_name,
            "file_type": parsed.file_type,
            "pages": parsed.page_count,
            "clauses": len(parsed.chunks),
            "warnings_count": len(warnings),
        },
    )
    db.commit()
    db.refresh(contract)
    return contract, len(parsed.chunks), sum(1 for v in vectors if v is not None), warnings


def ingest_contract_version(
    db: Session,
    *,
    contract: Contract,
    user_id: str,
    filename: str,
    data: bytes,
) -> tuple[ContractVersion, int]:
    """Uploads and parses an additional version of an existing contract for comparison."""
    settings = get_settings()
    safe_name = sanitize_filename(filename)
    parsed, content_type = parse_document_bytes(
        safe_name,
        data,
        max_bytes=settings.max_upload_bytes,
        enable_ocr=settings.enable_ocr_fallback,
    )

    existing_versions = list(
        db.scalars(
            select(ContractVersion)
            .where(ContractVersion.contract_id == contract.id)
            .order_by(ContractVersion.version_number.desc())
        )
    )
    next_num = (existing_versions[0].version_number + 1) if existing_versions else 1
    document_id = str(uuid.uuid4())

    storage = get_storage_service()
    object_path = storage.upload_document(
        contract.organization_id,
        f"{contract.id}/v{next_num}",
        safe_name,
        data,
        content_type,
    )

    version = ContractVersion(
        organization_id=contract.organization_id,
        contract_id=contract.id,
        document_id=document_id,
        version_number=next_num,
        filename=safe_name,
        document_path=object_path,
        document_hash=parsed.document_hash,
        uploaded_by=user_id,
    )
    db.add(version)

    for ch in parsed.chunks:
        db.add(
            ClauseRecord(
                organization_id=contract.organization_id,
                contract_id=contract.id,
                document_id=document_id,
                clause_type=ch.clause_type,
                clause_text=ch.content,
                page_number=ch.page_number,
                section_title=ch.section_title,
                confidence=0.82,
                is_ambiguous=bool("___" in ch.content),
                metadata_json={"keywords": ch.keywords, "version_number": next_num},
            )
        )

    record_audit_event(
        db,
        organization_id=contract.organization_id,
        user_id=user_id,
        action="contract.version_uploaded",
        resource_type="contract",
        resource_id=contract.id,
        metadata={"version_number": next_num, "filename": safe_name, "clauses": len(parsed.chunks)},
    )
    db.commit()
    db.refresh(version)
    return version, len(parsed.chunks)
