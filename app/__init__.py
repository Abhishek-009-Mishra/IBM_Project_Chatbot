"""NEET Chatbot 3.0 - multi-agent NEET preparation assistant (Flask + LangGraph + FAISS)."""

import logging
import os
from datetime import timedelta
from typing import Any, Optional

from dotenv import load_dotenv
from flask import Flask

# Load environment variables BEFORE importing config
load_dotenv()

from app.config import AppConfig  # noqa: E402


def create_app(config_object: Any = None, *, llm_provider=None, embedder=None) -> Flask:
    """Application factory.

    llm_provider / embedder let tests inject fakes; production leaves them None.
    The app starts without any LLM credentials and without downloading any model.
    """
    app = Flask(__name__, static_folder='static', static_url_path='/static', template_folder='templates')
    app.config.from_object(config_object or AppConfig)
    app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=365)
    app.config.setdefault('SESSION_COOKIE_SAMESITE', 'Lax')

    os.makedirs(app.config['DATA_FOLDER'], exist_ok=True)
    os.makedirs(app.config['BOOKS_FOLDER'], exist_ok=True)

    logging.basicConfig(level=getattr(logging, str(app.config.get('LOG_LEVEL', 'INFO')).upper(), logging.INFO),
                        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    if app.config['SECRET_KEY'] == 'dev-secret-key-change-in-production' and not app.config.get('TESTING'):
        app.logger.warning('FLASK_SECRET_KEY is not set; using an insecure development key.')

    initialize_services(app, llm_provider, embedder)
    register_blueprints(app)
    return app


def initialize_services(app: Flask, llm_provider=None, embedder=None) -> None:
    from app.agents.base import Services
    from app.agents.graph import AgentOrchestrator
    from app.llm.factory import create_provider
    from app.rag.service import RAGService
    from app.services.db import Database
    from app.services.memory_service import MemoryService
    from app.services.progress_service import ProgressStore

    cfg = app.config
    app.db = Database(cfg['DB_PATH'])
    app.memory = MemoryService(cfg)
    app.llm = llm_provider or create_provider(cfg)
    app.rag = RAGService(cfg, embedder=embedder)
    app.progress = ProgressStore(app.db)
    app.orchestrator = AgentOrchestrator(Services(llm=app.llm, rag=app.rag, progress=app.progress, config=cfg))

    st = app.llm.status()
    if st['configured']:
        app.logger.info('LLM provider: %s (model %s)', st['provider'], st['model'])
    else:
        app.logger.warning('LLM provider "%s" is not configured (missing: %s). The app will run; '
                           'model-backed features report this clearly.', st['provider'], ', '.join(st['missing']))
    if app.rag.is_ready:
        app.logger.info('Vector index loaded: %d chunks.', app.rag.store.num_chunks)
    else:
        app.logger.warning('No vector index yet. Upload NCERT PDFs and rebuild the index.')


def register_blueprints(app: Flask) -> None:
    from app.routes.chat import chat_bp
    from app.routes.library import library_bp
    from app.routes.main import main_bp
    from app.routes.study import study_bp

    for bp in (main_bp, chat_bp, library_bp, study_bp):
        app.register_blueprint(bp)
