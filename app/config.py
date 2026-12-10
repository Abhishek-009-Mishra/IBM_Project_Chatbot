"""Application configuration, read from environment variables.

Nothing here requires IBM (or any other) credentials just to start the app.
"""

import os


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ('1', 'true', 'yes', 'on')


class AppConfig:
    # ── Flask ──
    SECRET_KEY = os.getenv('FLASK_SECRET_KEY', 'dev-secret-key-change-in-production')
    DEBUG = _bool('FLASK_DEBUG', False)
    LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')
    MAX_CONTENT_LENGTH = int(os.getenv('MAX_UPLOAD_MB', '200')) * 1024 * 1024

    # ── Paths ──
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    BOOKS_FOLDER = os.getenv('BOOKS_FOLDER', os.path.join(BASE_DIR, 'books'))
    DATA_FOLDER = os.getenv('DATA_FOLDER', os.path.join(BASE_DIR, 'data'))
    DB_PATH = os.getenv('DB_PATH', os.path.join(DATA_FOLDER, 'neet.db'))
    VECTOR_DIR = os.getenv('VECTOR_DIR', os.path.join(DATA_FOLDER, 'vector_store'))

    # ── LLM provider: watsonx | groq | none (explicit, never auto-switched) ──
    LLM_PROVIDER = os.getenv('LLM_PROVIDER', 'none').strip().lower()
    LLM_TEMPERATURE = float(os.getenv('LLM_TEMPERATURE', '0.2'))
    LLM_MAX_TOKENS = int(os.getenv('LLM_MAX_TOKENS', '2048'))

    # IBM watsonx.ai (Granite) - production target
    WATSONX_API_KEY = os.getenv('WATSONX_API_KEY')
    WATSONX_URL = os.getenv('WATSONX_URL', 'https://us-south.ml.cloud.ibm.com')
    WATSONX_PROJECT_ID = os.getenv('WATSONX_PROJECT_ID')
    WATSONX_MODEL_ID = os.getenv('WATSONX_MODEL_ID', 'ibm/granite-3-8b-instruct')

    # Groq - development fallback (kept from v2; LLM_MODEL still honoured)
    GROQ_API_KEY = os.getenv('GROQ_API_KEY')
    GROQ_MODEL = os.getenv('GROQ_MODEL', os.getenv('LLM_MODEL', 'openai/gpt-oss-120b'))

    # ── RAG ──
    EMBEDDING_MODEL = os.getenv('EMBEDDING_MODEL', 'sentence-transformers/all-MiniLM-L6-v2')
    EMBEDDING_BATCH_SIZE = int(os.getenv('EMBEDDING_BATCH_SIZE', '64'))
    CHUNK_SIZE_CHARS = int(os.getenv('CHUNK_SIZE_CHARS', '900'))
    CHUNK_OVERLAP_CHARS = int(os.getenv('CHUNK_OVERLAP_CHARS', '150'))
    RETRIEVAL_TOP_K = int(os.getenv('RETRIEVAL_TOP_K', '6'))
    RETRIEVAL_MIN_SCORE = float(os.getenv('RETRIEVAL_MIN_SCORE', '0.25'))

    # ── Admin (protects upload / delete / rebuild when set) ──
    ADMIN_TOKEN = os.getenv('ADMIN_TOKEN')

    # ── Optional Redis short-term chat memory ──
    REDIS_ENABLED = _bool('REDIS_ENABLED', False)
    REDIS_HOST = os.getenv('REDIS_HOST', 'localhost')
    REDIS_PORT = int(os.getenv('REDIS_PORT', '6379'))
    REDIS_USERNAME = os.getenv('REDIS_USERNAME')
    REDIS_PASSWORD = os.getenv('REDIS_PASSWORD')
    REDIS_SSL = _bool('REDIS_SSL', False)
    REDIS_SESSION_TTL = int(os.getenv('REDIS_SESSION_TTL', '3600'))

    # ── Domain ──
    SUBJECTS = ('biology', 'physics', 'chemistry')
    DOC_KINDS = ('ncert', 'pyq', 'reference')
