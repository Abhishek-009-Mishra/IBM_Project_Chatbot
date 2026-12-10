"""Quiz, revision and progress routes (thin wrappers over the agents)."""

from flask import Blueprint, current_app, jsonify, request

from app.agents.base import AgentError
from app.routes.common import error, get_user_id, normalise_subject

study_bp = Blueprint('study', __name__)


def _agents():
    return current_app.orchestrator.agents


@study_bp.route('/api/quiz/generate', methods=['POST'])
def quiz_generate():
    d = request.get_json(silent=True) or {}
    try:
        n = int(d.get('num_questions', 5))
    except (TypeError, ValueError):
        return error('num_questions must be a number.')
    try:
        quiz = _agents()['quiz'].generate(get_user_id(), normalise_subject(d.get('subject')),
                                          d.get('topic', ''), n, (d.get('difficulty') or 'neet').lower())
    except AgentError as exc:
        return error(exc.message, exc.status, provider=exc.provider)
    return jsonify(quiz)


@study_bp.route('/api/quiz/<quiz_id>/submit', methods=['POST'])
def quiz_submit(quiz_id):
    d = request.get_json(silent=True) or {}
    answers = d.get('answers')
    if not isinstance(answers, dict):
        return error('answers must be an object mapping question id to chosen option index.')
    try:
        return jsonify(_agents()['quiz'].submit(get_user_id(), quiz_id, answers))
    except AgentError as exc:
        return error(exc.message, exc.status)


@study_bp.route('/api/revision', methods=['POST'])
def revision():
    d = request.get_json(silent=True) or {}
    try:
        out = _agents()['revision'].generate(get_user_id(), normalise_subject(d.get('subject')),
                                             d.get('topic', ''), (d.get('format') or 'notes').lower())
    except AgentError as exc:
        return error(exc.message, exc.status, provider=exc.provider)
    return jsonify(out)


@study_bp.route('/api/progress', methods=['GET'])
def progress():
    return jsonify(_agents()['progress'].summary(get_user_id()))
