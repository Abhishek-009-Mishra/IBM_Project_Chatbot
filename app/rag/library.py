"""Document library: where uploaded PDFs live and what we know about them.

Layout:  books/<subject>/<kind>/<file>.pdf   (kind = ncert | pyq | reference)
Manifest: data/library.json (titles, page counts, build status)
PDFs dropped into those folders by hand are picked up automatically.
"""

import hashlib
import json
import os
import re
import threading
from datetime import datetime, timezone
from typing import Dict, List, Optional


class LibraryError(ValueError):
    pass


def _safe_name(name: str) -> str:
    base = os.path.basename(name or '')
    base = re.sub(r'[^A-Za-z0-9._ -]+', '_', base).strip(' .') or 'document.pdf'
    return base if base.lower().endswith('.pdf') else base + '.pdf'


def doc_id(subject: str, kind: str, filename: str) -> str:
    return hashlib.sha1(f'{subject}/{kind}/{filename}'.encode()).hexdigest()[:12]


class Library:
    def __init__(self, books_folder: str, data_folder: str, subjects, kinds):
        self.books = books_folder
        self.manifest_path = os.path.join(data_folder, 'library.json')
        self.subjects = tuple(subjects)
        self.kinds = tuple(kinds)
        self._lock = threading.RLock()
        os.makedirs(data_folder, exist_ok=True)

    # ── manifest ──
    def _read(self) -> Dict[str, Dict]:
        if not os.path.exists(self.manifest_path):
            return {}
        try:
            with open(self.manifest_path, encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return {}

    def _write(self, data: Dict) -> None:
        tmp = self.manifest_path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, self.manifest_path)

    # ── operations ──
    def path_of(self, entry: Dict) -> str:
        return os.path.join(self.books, entry['subject'], entry['kind'], entry['filename'])

    def add_pdf(self, file_storage, subject: str, kind: str, title: Optional[str] = None) -> Dict:
        subject, kind = (subject or '').lower(), (kind or '').lower()
        if subject not in self.subjects:
            raise LibraryError(f"Subject must be one of: {', '.join(self.subjects)}")
        if kind not in self.kinds:
            raise LibraryError(f"Type must be one of: {', '.join(self.kinds)}")
        filename = _safe_name(file_storage.filename)
        if not filename.lower().endswith('.pdf'):
            raise LibraryError('Only PDF files are supported.')
        folder = os.path.join(self.books, subject, kind)
        os.makedirs(folder, exist_ok=True)
        dest = os.path.join(folder, filename)
        file_storage.save(dest)
        with open(dest, 'rb') as f:
            if f.read(5) != b'%PDF-':
                os.remove(dest)
                raise LibraryError(f'{filename} is not a valid PDF.')
        entry = {
            'id': doc_id(subject, kind, filename), 'filename': filename, 'subject': subject,
            'kind': kind, 'title': (title or '').strip() or os.path.splitext(filename)[0],
            'uploaded_at': datetime.now(timezone.utc).isoformat(), 'indexed': False,
        }
        with self._lock:
            data = self._read()
            data[entry['id']] = entry
            self._write(data)
        return entry

    def list_documents(self) -> List[Dict]:
        """Manifest entries plus any PDFs found on disk that were added by hand."""
        with self._lock:
            data = self._read()
            changed = False
            for subject in self.subjects:
                for kind in self.kinds:
                    folder = os.path.join(self.books, subject, kind)
                    if not os.path.isdir(folder):
                        continue
                    for fn in sorted(os.listdir(folder)):
                        if not fn.lower().endswith('.pdf'):
                            continue
                        did = doc_id(subject, kind, fn)
                        if did not in data:
                            data[did] = {'id': did, 'filename': fn, 'subject': subject, 'kind': kind,
                                         'title': os.path.splitext(fn)[0],
                                         'uploaded_at': None, 'indexed': False}
                            changed = True
            for did in list(data):
                if not os.path.exists(self.path_of(data[did])):
                    del data[did]
                    changed = True
            if changed:
                self._write(data)
            return sorted(data.values(), key=lambda e: (e['subject'], e['kind'], e['title'].lower()))

    def update(self, did: str, **fields) -> None:
        with self._lock:
            data = self._read()
            if did in data:
                data[did].update(fields)
                self._write(data)

    def remove(self, did: str) -> bool:
        with self._lock:
            data = self._read()
            entry = data.pop(did, None)
            if not entry:
                return False
            path = self.path_of(entry)
            if os.path.exists(path):
                os.remove(path)
            self._write(data)
            return True

    def has_kind(self, kind: str) -> bool:
        return any(d['kind'] == kind for d in self.list_documents())
