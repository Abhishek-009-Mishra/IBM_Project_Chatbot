#!/usr/bin/env python3
"""Rebuild the FAISS index from the PDFs in books/<subject>/<kind>/.

    python scripts/build_index.py

Folders: books/{biology,physics,chemistry}/{ncert,pyq,reference}/
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from app.config import AppConfig  # noqa: E402
from app.rag.service import RAGService  # noqa: E402


def main() -> int:
    cfg = {k: getattr(AppConfig, k) for k in dir(AppConfig) if k.isupper()}
    rag = RAGService(cfg)
    try:
        out = rag.rebuild(progress=print)
    except Exception as exc:
        print(f'ERROR: {exc}')
        return 1
    for w in out['warnings']:
        print('WARNING:', w)
    print(f"Done: {out['chunks']} chunks from {out['documents']} document(s) -> {cfg['VECTOR_DIR']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
