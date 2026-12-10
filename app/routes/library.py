"""NCERT / PYQ PDF library: upload, list, delete, rebuild the FAISS index."""

import logging

from flask import Blueprint, current_app, jsonify, request

from app.rag.library import LibraryError
from app.routes.common import admin_required, error

logger = logging.getLogger(__name__)
library_bp = Blueprint('library', __name__)


@library_bp.route('/api/library', methods=['GET'])
def list_library():
    rag = current_app.rag
    return jsonify({'documents': rag.library.list_documents(), 'status': rag.status(),
                    'subjects': current_app.config['SUBJECTS'], 'kinds': current_app.config['DOC_KINDS'],
                    'admin_token_required': bool(current_app.config.get('ADMIN_TOKEN'))})


@library_bp.route('/api/library/upload', methods=['POST'])
@admin_required
def upload():
    files = [f for f in request.files.getlist('file') if f and f.filename]
    if not files:
        return error('No PDF file received (form field name: file).')
    subject, kind, title = request.form.get('subject'), request.form.get('kind'), request.form.get('title')
    added, failed = [], []
    for f in files:
        try:
            added.append(current_app.rag.library.add_pdf(f, subject, kind, title if len(files) == 1 else None))
        except LibraryError as exc:
            failed.append({'file': f.filename, 'error': str(exc)})
    if not added:
        return error(failed[0]['error'], 400, failed=failed)
    return jsonify({'added': added, 'failed': failed,
                    'message': 'Uploaded. Click "Rebuild index" to make the new PDFs searchable.'}), 201


@library_bp.route('/api/library/<did>', methods=['DELETE'])
@admin_required
def delete(did):
    if not current_app.rag.library.remove(did):
        return error('Document not found.', 404)
    return jsonify({'status': 'ok', 'message': 'Deleted. Rebuild the index to remove it from search.'})


@library_bp.route('/api/library/rebuild', methods=['POST'])
@admin_required
def rebuild():
    if not current_app.rag.library.list_documents():
        return error('The library is empty. Upload at least one PDF first.')
    if not current_app.rag.rebuild_async():
        return error('A rebuild is already running.', 409)
    return jsonify({'status': 'building'}), 202


@library_bp.route('/api/library/status', methods=['GET'])
def status():
    return jsonify(current_app.rag.status())
