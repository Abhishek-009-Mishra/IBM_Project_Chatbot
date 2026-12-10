"""Page + system routes."""

import logging
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, render_template

logger = logging.getLogger(__name__)
main_bp = Blueprint('main', __name__)


@main_bp.route('/')
def index():
    return render_template('index.html', subjects=current_app.config['SUBJECTS'])


@main_bp.route('/api/model/status')
def model_status():
    return jsonify(current_app.llm.status())


@main_bp.route('/health')
@main_bp.route('/api/health')
def health():
    return jsonify({
        'status': 'healthy',
        'model': current_app.llm.status(),
        'index': current_app.rag.status(),
        'memory': current_app.memory.backend,
        'timestamp': datetime.now(timezone.utc).isoformat(),
    })
