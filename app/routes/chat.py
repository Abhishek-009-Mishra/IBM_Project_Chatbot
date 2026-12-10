"""Chat + conversation history routes."""

import logging

from flask import Blueprint, current_app, jsonify, request

from app.routes.common import error, get_user_id, normalise_subject

logger = logging.getLogger(__name__)
chat_bp = Blueprint('chat', __name__)


def _payload() -> dict:
    return request.get_json(silent=True) or request.form.to_dict()


@chat_bp.route('/api/chat', methods=['POST'])
@chat_bp.route('/chat', methods=['POST'])   # v2-compatible path
def chat():
    user_id = get_user_id()
    data = _payload()
    text = (data.get('text') or '').strip()
    if not text:
        return error('No text provided.')
    if len(text) > 4000:
        return error('Message is too long (max 4000 characters).')

    subject = normalise_subject(data.get('subject'))
    mode = (data.get('mode') or 'auto').strip().lower()
    db, memory = current_app.db, current_app.memory

    cid = data.get('conversation_id')
    if not (cid and db.conversation_exists(user_id, cid)):
        cid = db.create_conversation(user_id, text, subject)
    if not memory.has(cid):                         # hydrate cache after restart / reopening history
        for m in (db.get_messages(user_id, cid) or [])[-16:]:
            memory.add(cid, m['role'], m['content'])
    history = memory.get_history(cid)

    try:
        result = current_app.orchestrator.run(text, user_id, subject, mode, history)
    except Exception:
        logger.exception('Agent run failed')
        return error('Something went wrong while answering. Please try again.', 500)

    db.add_message(cid, 'user', text, {'subject': subject, 'mode': mode})
    meta = {k: result.get(k) for k in ('agent', 'intent', 'provider', 'model', 'sources', 'error', 'data')}
    db.add_message(cid, 'assistant', result['text'], meta)
    memory.add(cid, 'user', text)
    memory.add(cid, 'assistant', result['text'])
    return jsonify({**result, 'conversation_id': cid})


@chat_bp.route('/api/conversations', methods=['GET'])
def list_conversations():
    return jsonify({'conversations': current_app.db.list_conversations(get_user_id())})


@chat_bp.route('/api/conversations/<cid>', methods=['GET'])
def get_conversation(cid):
    msgs = current_app.db.get_messages(get_user_id(), cid)
    if msgs is None:
        return error('Conversation not found.', 404)
    return jsonify({'id': cid, 'messages': msgs})


@chat_bp.route('/api/conversations/<cid>', methods=['DELETE'])
def delete_conversation(cid):
    if not current_app.db.delete_conversation(get_user_id(), cid):
        return error('Conversation not found.', 404)
    current_app.memory.clear(cid)
    return jsonify({'status': 'ok'})


@chat_bp.route('/chat/clear', methods=['POST'])
def clear_legacy():
    """v2-compatible: the UI now starts a new conversation instead."""
    return jsonify({'status': 'ok'})
