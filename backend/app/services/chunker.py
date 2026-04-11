import re
from app.models import Clause


# ── PATTERN LIBRARY ───────────────────────────────────────────────────────
CLAUSE_PATTERNS = [
    (r'^(ARTICLE\s+[IVXLCDM]+[^\n]*)',       'article'),
    (r'^(Article\s+[IVXLCDM]+[^\n]*)',       'article'),
    (r'^(Article\s+\w+\s*:[^\n]*)',           'article'),
    (r'^(\d+[\.\)]\s+[A-Z][^\n]{2,60})',     'numbered'),
    (r'^(\d+\.\d+[\.\d]*\s+[^\n]{2,80})',    'nested'),
    (r'^(SECTION\s+\d+[^\n]*)',              'section'),
    (r'^(Section\s+\d+[^\n]*)',              'section'),
    (r'^([A-Z][A-Z\s]{3,58}[A-Z])$',        'heading'),
]

MIN_CLAUSE_LENGTH = 40

LEGAL_KEYWORDS = [
    'liability', 'indemnif', 'terminat', 'confidential', 'penalty',
    'breach', 'arbitration', 'jurisdiction', 'warranty', 'obligation',
    'intellectual property', 'non-compete', 'force majeure', 'damages',
    'governing law', 'notice', 'renewal', 'exclusiv',
    'severab', 'injunct', 'attorney fees', 'assignment',
]


def detect_clause_boundaries(text: str) -> list[dict]:
    lines      = text.splitlines(keepends=True)
    boundaries = []
    pos        = 0

    for line in lines:
        stripped = line.strip()
        for pattern, clause_type in CLAUSE_PATTERNS:
            match = re.match(pattern, stripped)
            if match:
                boundaries.append({
                    'title':       match.group(1).strip(),
                    'start_pos':   pos,
                    'clause_type': clause_type,
                })
                break
        pos += len(line)

    return boundaries


def extract_keywords(content: str) -> list[str]:
    content_lower = content.lower()
    return [kw for kw in LEGAL_KEYWORDS if kw in content_lower]


def chunk_into_clauses(text: str) -> list[Clause]:
    boundaries = detect_clause_boundaries(text)

    # ── Fallback: no headings detected ────────────────────────────────────
    if not boundaries:
        paragraphs = [p.strip() for p in text.split('\n\n')
                      if len(p.strip()) > MIN_CLAUSE_LENGTH]
        return [
            Clause(
                clause_id   = i,
                title       = f"Paragraph {i + 1}",
                content     = para,
                clause_type = 'paragraph',
                keywords    = extract_keywords(para),
                char_count  = len(para),
            )
            for i, para in enumerate(paragraphs)
        ]

    # ── Main path: boundary-based splitting ───────────────────────────────
    clauses = []

    for i, boundary in enumerate(boundaries):
        start = boundary['start_pos']
        end   = boundaries[i + 1]['start_pos'] if i + 1 < len(boundaries) else len(text)

        # Raw content from boundary start to next boundary
        raw = text[start:end].strip()

        # Remove the title line itself from the body
        first_newline = raw.find('\n')
        content = raw[first_newline:].strip() if first_newline > 0 else raw

        # Skip fragments too short to be meaningful
        if len(content) < MIN_CLAUSE_LENGTH:
            continue

        # NO OVERLAP — legal clauses are self-contained obligations
        # Each article/section must stand alone in ChromaDB

        clauses.append(Clause(
            clause_id   = len(clauses),
            title       = boundary['title'],
            content     = content,
            clause_type = boundary['clause_type'],
            keywords    = extract_keywords(content),
            char_count  = len(content),
        ))

    return clauses
