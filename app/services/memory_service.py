"""Short-term conversation memory (kept from v2).

Redis is optional (REDIS_ENABLED=true). Otherwise an in-process dict is used.
Durable history lives in SQLite; this cache is hydrated from it on demand.
"""

import json
import logging
import threading
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


class MemoryService:
    def __init__(self, config) -> None:
        self.config = config
        self._client = None
        self._fallback: Dict[str, List[Dict[str, str]]] = {}
        self._lock = threading.Lock()
        self._redis_available = False
        if config.get('REDIS_ENABLED'):
            self._connect()

    def _connect(self) -> None:
        try:
            import redis
            params = {'host': self.config['REDIS_HOST'], 'port': self.config['REDIS_PORT'],
                      'decode_responses': True, 'socket_connect_timeout': 2}
            if self.config.get('REDIS_USERNAME'):
                params['username'] = self.config['REDIS_USERNAME']
            if self.config.get('REDIS_PASSWORD'):
                params['password'] = self.config['REDIS_PASSWORD']
            if self.config.get('REDIS_SSL'):
                params['ssl'] = True
            self._client = redis.Redis(**params)
            self._client.ping()
            self._redis_available = True
            logger.info('Connected to Redis.')
        except Exception as exc:
            logger.warning('Redis unavailable, using in-memory conversation cache: %s', exc)
            self._client, self._redis_available = None, False

    @staticmethod
    def _key(cid: str) -> str:
        return f'neet_bot:conversation:{cid}'

    def get_history(self, cid: str, max_turns: int = 8) -> List[Dict[str, str]]:
        if self._redis_available:
            try:
                raw = self._client.lrange(self._key(cid), 0, -1)
                return [json.loads(i) for i in raw][-(max_turns * 2):]
            except Exception as exc:
                logger.error('Redis read error: %s', exc)
        with self._lock:
            return list(self._fallback.get(cid, []))[-(max_turns * 2):]

    def add(self, cid: str, role: str, content: str) -> None:
        msg = {'role': role, 'content': content}
        with self._lock:
            self._fallback.setdefault(cid, []).append(msg)
        if self._redis_available:
            try:
                self._client.rpush(self._key(cid), json.dumps(msg))
                self._client.expire(self._key(cid), self.config['REDIS_SESSION_TTL'])
            except Exception as exc:
                logger.error('Redis write error: %s', exc)
                self._redis_available = False

    def has(self, cid: str) -> bool:
        return bool(self.get_history(cid, 1))

    def clear(self, cid: str) -> None:
        with self._lock:
            self._fallback.pop(cid, None)
        if self._redis_available:
            try:
                self._client.delete(self._key(cid))
            except Exception as exc:
                logger.error('Redis delete error: %s', exc)

    @property
    def backend(self) -> str:
        return 'redis' if self._redis_available else 'in-memory'
