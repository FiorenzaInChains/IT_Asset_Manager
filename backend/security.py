# ATTENZIONE! QUI CI STA LAVORANDO ANTONIO

from functools import wraps             # mantiene intatte le informazioni delle funzioni originali quando creaiamo protezione
from flask import jsonify               # messaggi di errore in Python in JSON, standard per comunicare con frontend                                                 
from argon2 import PasswordHasher       # cifra e verifica password in sicurezza
from argon2.exceptions import VerifyMismatchError               # errore che argon2 lancia quando password non corrisponde all'hash
# JWT gestisce creazione e verifica token, verify_jwt_in_request controlla chi ha token valido, get_jwt legge informazioni nascoste nel token
from flask_jwt_extended import JWTManager, verify_jwt_in_request, get_jwt

# Inizializziamo gestore token JWT
jwt = JWTManager()

# Algoritmo per cifrare le password
ph = PasswordHasher(
    time_cost = 2,              # Quante volte ripete il calcolo
    memory_cost=65536,          # Quanta memoria RAM usa 
    parallelism=2               # Quanti thread del processore sfrutta
)

# Funzioni di sicurezza

# Password scritta dell'utente viene trasformata ed illegibile da inserire nel database
def hash_password(password: str) -> str:
    return ph.hash(password)

# Controlla se password inserita da utente corrisponde a quella salvata nel database
def verify_password(hashed_password: str, plain_password: str) -> bool:
    try:
        return ph.verify(hashed_password, plain_password)
    #In caso di errore e di password errata
    except VerifyMismatchError:
        return False
    
# Controllo dei ruoli e def admin, decoratori di controllo
def admin_required(fn):
    @wraps(fn)
    def wrappers(*args, **kwargs):
        try:
            # Verifica token valido o se accesso non è riservato  agli admin
            verify_jwt_in_request()
            claims = get_jwt()
            if claims.get("role") != "admin":
                return jsonify({"error": "Accesso riservato agli amministratori"}), 403
        except Exception:
            return jsonify({"error": "Token mancante o non valido"}), 401
        return fn(*args, **kwargs)
    return wrappers