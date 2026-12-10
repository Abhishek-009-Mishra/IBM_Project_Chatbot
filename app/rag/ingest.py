"""PDF text extraction, cleaning and chunking (page-aware, so citations are exact)."""

import logging
import re
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Tuple

logger = logging.getLogger(__name__)


@dataclass
class PageText:
    page: int            # 1-based PDF page index
    label: str           # printed page label when the PDF defines one, else str(page)
    text: str


def _norm_line(line: str) -> str:
    return re.sub(r'\d+', '#', line.strip().lower())


def clean_page_lines(lines: List[str]) -> str:
    """Join lines of one page into clean prose."""
    text = '\n'.join(lines).replace('\x00', ' ')
    text = re.sub(r'(?<=[A-Za-z])-\n(?=[a-z])', '', text)   # re-join hyphenated words
    out = []
    for ln in text.split('\n'):
        ln = ln.strip()
        if not ln:
            continue
        if re.fullmatch(r'(page\s*)?\d{1,4}', ln, re.I):    # bare page numbers
            continue
        out.append(ln)
    text = ' '.join(out)
    text = re.sub(r'[ \t\u00a0]+', ' ', text)
    return text.strip()


def extract_pages(pdf_path: str) -> Tuple[List[PageText], List[str]]:
    """Return (pages, warnings). Repeated running headers/footers are removed."""
    from pypdf import PdfReader

    warnings: List[str] = []
    reader = PdfReader(pdf_path)
    try:
        labels = list(reader.page_labels)
    except Exception:
        labels = []

    raw_pages: List[List[str]] = []
    for i, page in enumerate(reader.pages):
        try:
            raw = page.extract_text() or ''
        except Exception as exc:
            warnings.append(f'Page {i + 1}: could not extract text ({exc})')
            raw = ''
        raw_pages.append(raw.split('\n'))

    n = len(raw_pages)
    repeated = set()
    if n >= 6:
        counts: Counter = Counter()
        for lines in raw_pages:
            for norm in {_norm_line(l) for l in lines if l.strip() and len(l.strip()) < 80}:
                counts[norm] += 1
        threshold = max(3, int(0.4 * n))
        repeated = {k for k, c in counts.items() if c >= threshold and k not in ('', '#')}

    pages: List[PageText] = []
    for i, lines in enumerate(raw_pages):
        kept = [l for l in lines if _norm_line(l) not in repeated]
        text = clean_page_lines(kept)
        if text:
            label = labels[i] if i < len(labels) else str(i + 1)
            pages.append(PageText(page=i + 1, label=str(label), text=text))

    if not pages:
        warnings.append('No extractable text found. The PDF may be scanned images (OCR is not supported).')
    return pages, warnings


def chunk_pages(pages: List[PageText], meta: Dict, chunk_size: int, overlap: int) -> List[Dict]:
    """Split each page into chunks. Chunks never span pages, so page citations are exact."""
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size, chunk_overlap=overlap,
        separators=['\n\n', '\n', '. ', '? ', '; ', ' ', ''])
    chunks: List[Dict] = []
    for p in pages:
        for piece in splitter.split_text(p.text):
            piece = piece.strip()
            if len(piece) < 40:
                continue
            chunks.append({**meta, 'text': piece, 'page': p.page, 'page_label': p.label})
    return chunks
