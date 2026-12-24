"""Legacy clause chunker wrapper upgraded with clause typing & preserved compatibility."""
from __future__ import annotations

import re

from app.models.legacy import Clause
from app.services.documents.ingestion import CLAUSE_PATTERNS, extract_keywords, infer_clause_type

MIN_CLAUSE_LENGTH = 20


def detect_clause_boundaries(text: str) -> list[dict]:
    lines = text.splitlines(keepends=True)
    boundaries: list[dict] = []
    pos = 0
    for line in lines:
        stripped = line.strip()
        for pattern, clause_type in CLAUSE_PATTERNS:
            match = re.match(pattern, stripped)
            if match:
                boundaries.append(
                    {
                        "title": match.group(1).strip(),
                        "start_pos": pos,
                        "clause_type": clause_type,
                    }
                )
                break
        pos += len(line)
    return boundaries


def chunk_into_clauses(text: str) -> list[Clause]:
    boundaries = detect_clause_boundaries(text)
    if not boundaries:
        paragraphs = [p.strip() for p in text.split("\n\n") if len(p.strip()) > MIN_CLAUSE_LENGTH]
        return [
            Clause(
                clause_id=i,
                title=f"Paragraph {i + 1}",
                content=para,
                clause_type="paragraph",
                keywords=extract_keywords(para),
                char_count=len(para),
                page_number=1,
                section_title=f"Paragraph {i + 1}",
            )
            for i, para in enumerate(paragraphs)
        ]

    clauses: list[Clause] = []
    for i, boundary in enumerate(boundaries):
        start = boundary["start_pos"]
        end = boundaries[i + 1]["start_pos"] if i + 1 < len(boundaries) else len(text)
        raw = text[start:end].strip()
        first_newline = raw.find("\n")
        content = raw[first_newline:].strip() if first_newline > 0 else raw
        if len(content) < MIN_CLAUSE_LENGTH:
            continue
        clauses.append(
            Clause(
                clause_id=len(clauses),
                title=boundary["title"],
                content=content,
                clause_type=infer_clause_type(boundary["title"], content),
                keywords=extract_keywords(content),
                char_count=len(content),
                page_number=1,
                section_title=boundary["title"],
            )
        )
    return clauses
