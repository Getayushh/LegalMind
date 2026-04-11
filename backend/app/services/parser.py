import fitz
import re
from pathlib import Path


def extract_text_from_pdf(pdf_path: str) -> str:
    doc       = fitz.open(pdf_path)
    full_text = []

    for page in doc:
        text = page.get_text("text")
        full_text.append(text)

    doc.close()
    return "\n".join(full_text)


def clean_text(raw_text: str) -> str:
    text = raw_text

    # Remove copyright lines anywhere in the document
    text = re.sub(
        r'Copyright\s*©.*?All Rights Reserved\.?',
        '',
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )

    # Remove "Page X of Y" patterns
    text = re.sub(r'Page\s+\d+\s+of\s+\d+', '', text, flags=re.IGNORECASE)

    # Remove standalone page numbers (line containing only a number)
    text = re.sub(r'^\s*\d+\s*$', '', text, flags=re.MULTILINE)

    # Remove lines that are just dashes or underscores (signature lines)
    text = re.sub(r'^\s*[_\-]{4,}\s*$', '', text, flags=re.MULTILINE)

    # Collapse 3+ blank lines to 2
    text = re.sub(r'\n{3,}', '\n\n', text)

    # Strip trailing whitespace per line
    text = '\n'.join(line.rstrip() for line in text.splitlines())

    # Remove non-printable characters
    text = re.sub(r'[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f]', '', text)

    return text.strip()
