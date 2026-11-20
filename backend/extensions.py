# backend/extensions.py
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

# Rimuoviamo default_limits globale per non bloccare la navigazione e il polling notifiche;
# i limiti vengono applicati in modo mirato solo sulle rotte sensibili (es. /login, /auth/activate).
# Nota: in produzione con più worker Gunicorn, memory:// è locale al singolo worker;
# per un limite condiviso tra worker si può passare in futuro a Redis (es. storage_uri="redis://redis:6379").
limiter = Limiter(
    get_remote_address,
    default_limits=[],
    storage_uri="memory://"
)