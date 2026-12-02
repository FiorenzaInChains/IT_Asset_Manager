# backend/extensions.py
import os

from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

# Usa Redis quando RATELIMIT_STORAGE_URI è configurato (Docker Compose / Kubernetes multi-replica),
# altrimenti usa memory:// come fallback per i test in locale e GitHub Actions CI.
RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://").strip() or "memory://"

# Rimuoviamo default_limits globale per non bloccare la navigazione e il polling notifiche;
# i limiti vengono applicati in modo mirato solo sulle rotte sensibili (es. /login, /auth/activate).
limiter = Limiter(
    get_remote_address,
    default_limits=[],
    storage_uri=RATELIMIT_STORAGE_URI
)
