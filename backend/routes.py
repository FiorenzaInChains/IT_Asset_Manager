# Gestione rotta degli endpoint, in particolare della rotta /login. 
# Tramite Argon controlla le credenziali dell'utente generando Token JWT contenente il ruolo.
# File poi da "ricollegare" nel file app.py. Il file app.py lo rendiamo semplice solo per l'avvio

from flask import Blueprint, request, jsonify
from flask_jwt_extended import create_access_token
from models import User
from security import verify_password

# Creazione Blueprint, così suddividiamo l'applicazione in moduli separati, senza riempire app.py di rotte. Semplicemente richiamiamo lì questo file.
api_bp = Blueprint('api', __name__)

# Definizione rotta di login, risposta HTTP di tipo POST all'endpoint /login
@api_bp.route('/login', methods=['POST'])
def login():
    # Estrae richiesta in file JSON
    data = request.get_json()
    
    # Controllo validazione: verifica che la richiesta contenga sia username che password
    if not data or not data.get('username') or not data.get('password'):
        return jsonify({"error": "Inserisci username and password"}), 400
    
    username = data.get('username')
    password = data.get('password')
    
    # Interrogazione Database, cerca il primo utente per username fornito
    user = User.query.filter_by(username=username).first()
    
    # Verifica sicurezza credenziali: controlla se l'utente esiste e se la password corrisponde all'hash cifrato
    if not user or not verify_password(user.password_hash, password):
        return jsonify({"error": "Credenziali non valide."}), 401
    
    # Configurazione Claims e generazione token JWT
    # Inseriamo il ruolo dell'utente nei "claims" aggiuntivi del token JWT
    additional_claim = {"role": user.role}
    
    # Generazione token sicuro associandolo all'ID univoco dell'utente
    access_token = create_access_token(identity=str(user.id), additional_claims=additional_claim)
    
    # Risposta al client: restituisce il token generato, messaggio di successo e il ruolo
    return jsonify({
        "message": "Login effettuato con successo",
        "access_token": access_token,
        "role": user.role
    }), 200