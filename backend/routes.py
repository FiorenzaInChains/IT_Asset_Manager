# Gestione rotta degli endpoint, in particolare della rotta /login. 
# Tramite Argon controlla le credenziali dell'utente generando Token JWD contenente il ruolo.
# File poi da "ricollegare" nel file app.py. Il file app.py lo rendiamo semplice solo per l'avvio
# model in giallo finchè non viene creato file apposito.

from flask import Blueprint, request, jsonify
from flask_jwt_extended import create_access_token
from models import users
from security import verify_password

# Creazione Blueprint, così suddividiamo l'applicazione in moduli separati, senza riempire app.py di rotte. Semplicemente richiamiamo lì questo file.
api_bp = Blueprint('api', __name__)

# Definizione rotta di login, risposta HTTP di tipo POST all'endpoint /login
@api_bp.route('/login', methods = ['POST'])
def login():
    # Estrae richiesta in file JSON
    data = request.get_json()
    
    # Controllo validazione
    # Verifica che richiesta contenga sia username che password
    if not data or not data.get('username') or not data or not data.get('password'):
        return jsonify({"error": "Inserisci username e password"})
    
    username = data.get('username')
    password = data.get('password')
    
    # Interrogazione Database, cerca primo nome per username fornito
    user = users.query.filter_by(username=username).first()
    
    # Verifica sicurezza credenziali. Controlla se utente non esiste e controlla se la password usata non corrisponde all'hash cifrato usando funzione Argon 2
    if not user or not verify_password(user.password_hash, password):
        return jsonify({"error": "Credenziali non valide."}), 401
    
    # Configurazione Claims e generazione token JWT
    # Inseriamo ruolo dell'utente nel "claims" aggiuntivi del token JWT
    # In questo modo i decoratori di protezione potranno leggere ruolo senza interrogare di nuovo il database
    additional_claim = {"role": user.role}
    
    # Generazione token sicuro associandolo all'ID univoco dell'utente
    access_token = create_access_token(identity=str(user.id), additional_claims=additional_claim)
    
    # Risposta al client. Restituisce token generato, messaggio di successo e ruolo dell'utente
    return jsonify({
        "message": "Login effettuato con successo",
        "access_token": access_token,
        "role" : user.role
    }), 200