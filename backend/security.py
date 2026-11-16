# backend/security.py

from functools import wraps             # mantiene intatte le informazioni delle funzioni originali quando creiamo protezione.
from flask import jsonify               # messaggi di errore in Python in JSON, standard per comunicare con frontend.                                           
from argon2 import PasswordHasher       # cifra e verifica password in sicurezza.
from argon2.exceptions import VerifyMismatchError       # errore che argon2 lancia quando password non corrisponde all'hash.
# JWT gestisce creazione e verifica token, verify_jwt_in_request controlla chi ha token valido, get_jwt legge informazioni nascoste nel token.
from flask_jwt_extended import JWTManager, verify_jwt_in_request, get_jwt
from datetime import datetime

# Inizializziamo gestore token JWT.
jwt = JWTManager()

# --- CONTROLLO REVOCA DEI TOKEN ---
# Questa funzione viene chiamata in automatico da Flask-JWT-Extended ogni volta che qualcuno prova ad accedere a una rotta protetta.

@jwt.token_in_blocklist_loader
def check_if_token_revoked(jwt_header, jwt_payload):
    
    # Importiamo qui dentro per evitare problemi di importazione circolare.
    from models import User
    from database import db

    user_id = jwt_payload['sub'] # ID dell'utente nel token.
    iat = jwt_payload['iat']     # "Issued At": timestamp di quando è stato emesso il token.

    user = db.session.get(User, int(user_id))
    if not user:
        return True # Se l'utente è stato cancellato, blocchiamo il token.

    # Se l'Admin ha resettato la password DOPO che questo token è stato emesso, consideriamo il token non valido (bloccato).
    if user.password_changed_at and iat < user.password_changed_at.timestamp():
        return True

    return False # Il token è valido e può passare.

# ------------------------------------------

# Algoritmo per cifrare le password.
ph = PasswordHasher(
    time_cost = 2,              # Quante volte ripete il calcolo.
    memory_cost=65536,          # Quanta memoria RAM usa. 
    parallelism=2               # Quanti thread del processore sfrutta.
)

# Funzioni di sicurezza.

# Password scritta dell'utente viene trasformata ed illegibile da inserire nel database.
def hash_password(password: str) -> str:
    return ph.hash(password)

# Controlla se password inserita da utente corrisponde a quella salvata nel database.
def verify_password(hashed_password: str, plain_password: str) -> bool:
    try:
        return ph.verify(hashed_password, plain_password)
    #In caso di errore e di password errata.
    except VerifyMismatchError:
        return False
    
# Controllo dei ruoli e def admin, decoratori di controllo.
def admin_required(fn):
    @wraps(fn)
    def wrappers(*args, **kwargs):
        try:
            # Verifica token valido o se accesso non è riservato agli admin.
            verify_jwt_in_request()
            claims = get_jwt()
            if claims.get("role") != "admin":
                return jsonify({"error": "Accesso riservato agli amministratori"}), 403
        except Exception:
            return jsonify({"error": "Token mancante o non valido"}), 401
        return fn(*args, **kwargs)
    return wrappers