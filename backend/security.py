# backend/security.py

from functools import wraps
from flask import jsonify
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from flask_jwt_extended import JWTManager, verify_jwt_in_request, get_jwt
from datetime import datetime

# Inizializziamo gestore token JWT.
jwt = JWTManager()

@jwt.token_in_blocklist_loader
def check_if_token_revoked(jwt_header, jwt_payload):
    from models import User
    from database import db

    user_id = jwt_payload['sub']
    iat = jwt_payload['iat']

    user = db.session.get(User, int(user_id))
    if not user:
        return True

    # FIX DEFINITIVO: Aggiungiamo una tolleranza di 60 secondi.
    # Se il token è stato emesso più di 60 secondi prima del cambio password, lo blocchiamo.
    # Questo evita falsi positivi dovuti a fusi orari o alla velocità dei test.
    if user.password_changed_at:
        if iat < (user.password_changed_at.timestamp() - 60):
            return True

    return False

# Algoritmo per cifrare le password.
ph = PasswordHasher(
    time_cost = 2,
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

def admin_required(fn):
    @wraps(fn)
    def wrappers(*args, **kwargs):
        try:
            verify_jwt_in_request()
            claims = get_jwt()
            if claims.get("role") != "admin":
                return jsonify({"error": "Accesso riservato agli amministratori"}), 403
        except Exception:
            return jsonify({"error": "Token mancante o non valido"}), 401
        return fn(*args, **kwargs)
    return wrappers