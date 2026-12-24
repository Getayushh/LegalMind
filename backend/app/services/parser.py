"""Legacy PDF parser wrapper preserved for backward compatibility."""
from __future__ import annotations

import fitz

from app.services.documents.ingestion import clean_page_text


def extract_text_from_pdf(pdf_path: str) -> str:
    doc = fitz.open(pdf_path)
    try:
        full_text = [page.get_text("text") for page in doc]
    finally:
        doc.close()
    return "\n".join(full_text)


def clean_text(raw_text: str) -> str:
    return clean_page_text(raw_text)
