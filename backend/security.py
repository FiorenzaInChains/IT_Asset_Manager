# backend/security.py

import re
from functools import wraps

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from flask import jsonify
from flask_jwt_extended import JWTManager, get_jwt, verify_jwt_in_request

# Eccezioni specifiche emesse da Flask-JWT-Extended e PyJWT (evita except Exception generico)
from flask_jwt_extended.exceptions import JWTExtendedException
from jwt.exceptions import PyJWTError

# Inizializziamo il gestore dei token JWT
jwt = JWTManager()

# Funzione chiamata automaticamente da Flask-JWT-Extended ad ogni richiesta protetta
@jwt.token_in_blocklist_loader
def check_if_token_revoked(jwt_header, jwt_payload):
    from database import db
    from models import RefreshToken, User, utcnow_naive

    user_id = jwt_payload.get('sub')
    if not user_id:
        return True

    user = db.session.get(User, int(user_id))
    # Se l'utente non esiste o è stato disattivato (es. dopo reset password), blocchiamo il token
    if not user or not user.is_active:
        return True

    # Controllo immediato tramite token_version:
    # evita qualsiasi problema di fuso orario o di tolleranza temporale sui test/reset
    if jwt_payload.get('tv') != user.token_version:
        return True

    # Se il token è un refresh token, verifichiamo anche che esista nel DB e non sia revocato/scaduto
    if jwt_payload.get('type') == 'refresh':
        jti = jwt_payload.get('jti')
        rt = RefreshToken.query.filter_by(jti=jti).first()
        if not rt or rt.revoked_at is not None or rt.expires_at <= utcnow_naive():
            return True

    return False


# Configurazione algoritmo Argon2id per cifrare le password in sicurezza
ph = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2
)

def hash_password(password: str) -> str:
    return ph.hash(password)

def verify_password(hashed_password: str, plain_password: str) -> bool:
    if not hashed_password:
        return False
    try:
        return ph.verify(hashed_password, plain_password)
    except VerifyMismatchError:
        return False

def validate_password_strength(password: str) -> tuple[bool, str | None]:
    # Verifica che la password rispetti i requisiti minimi di sicurezza
    if not password or len(password) < 10:
        return False, "La password deve contenere almeno 10 caratteri."
    if not re.search(r'[A-Z]', password):
        return False, "La password deve contenere almeno una lettera maiuscola."
    if not re.search(r'[a-z]', password):
        return False, "La password deve contenere almeno una lettera minuscola."
    if not re.search(r'[0-9]', password):
        return False, "La password deve contenere almeno un numero."
    if not re.search(r'[^A-Za-z0-9]', password):
        return False, "La password deve contenere almeno un simbolo speciale."
    return True, None

# Decoratore per proteggere le rotte riservate esclusivamente agli amministratori
def admin_required(fn):
    @wraps(fn)
    def wrappers(*args, **kwargs):
        try:
            verify_jwt_in_request()
            claims = get_jwt()
            if claims.get("role") != "admin":
                return jsonify({"error": "Accesso riservato agli amministratori"}), 403
        # Intercettiamo solo errori relativi al token JWT o a un payload malformato (regola BLE001)
        except (JWTExtendedException, PyJWTError, ValueError, TypeError):
            return jsonify({"error": "Token mancante o non valido"}), 401
        return fn(*args, **kwargs)
    return wrappers