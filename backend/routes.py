# backend/routes.py

from flask import Blueprint, request, jsonify, send_file
from flask_jwt_extended import create_access_token, jwt_required, get_jwt_identity, get_jwt
from models import User, Asset
from security import verify_password, admin_required
from database import db
import time
from io import BytesIO
from openpyxl import Workbook, load_workbook

# Creazione Blueprint
# Suddivide l'applicazione in moduli, invece di avere un file app.py corposo, pieno di rotte, le raggruppiamo qui sotto con il nome di api
api_bp = Blueprint('api', __name__)

# =====================================================================
# ROTTA DI LOGIN (Codice originale del progetto)
# Metodo: POST
# endpoint: /login
# =====================================================================
@api_bp.route('/login', methods=['POST'])
def login():
    # Estrae corpo richiesta da HTTP in JSON
    data = request.get_json()
    
    # Controllo se presenti campi username e password
    if not data or not data.get('username') or not data.get('password'):
        return jsonify({"error": "Inserisci username e password"}), 400
    
    username = data.get('username')
    password = data.get('password')
    
    # Query al database. Controlliamo primo utente con quell'username
    user = User.query.filter_by(username=username).first()
    
    # Controllo delle credenziali: Utente esiste? Password corrisponde all'hash salvato nel DB? usando Argon2
    if not user or not verify_password(user.password_hash, password):
        return jsonify({"error": "Credenziali non valide."}), 401
    
    # Se credenziali corrette, prepariamo dati da inserire nel token JWT
    additional_claim = {"role": user.role}
    access_token = create_access_token(
        identity=str(user.id),
        # dati extra da nascondere nel token
        additional_claims=additional_claim
    )
    
    # Risposta successo con token e con ruolo
    return jsonify({
        "message": "Login effettuato con successo",
        "access_token": access_token,
        "role": user.role
    }), 200


# =====================================================================
# ROTTA GET /users
# Metodo: GET
# Restituisce la lista di tutti gli utenti (solo per admin)
# endpoint: /users
# =====================================================================
@api_bp.route('/users', methods=['GET'])
# Decoratore di sicurezza, blocca chi non ha token admin
@admin_required
def get_users():
    # Query al database, prende tutti gli utenti dalla tabella "users"
    users = User.query.all()
    # lista vuota per lista utenti JSON
    result = []
    # Ciclo per ogni utente nel database
    for u in users:
        result.append({
            "id": u.id,
            "username": u.username,
            "full_name": u.full_name,
            "email": u.email,
            "role": u.role,
            "is_active": u.is_active,
            "devices_count": 0 # Placeholder per ora a 0, da fare successivamente
        })
        # Restituzione lista
    return jsonify(result), 200


# =====================================================================
# ROTTA POST /users
# Metodo: POST
# Crea un nuovo utente (solo per admin)
# endpoint: /users
# =====================================================================
@api_bp.route('/users', methods=['POST'])
# Solo admin può creare nuovi utenti
@admin_required
def create_user():
    # Estrae dati JSON inviati da frontend
    data = request.get_json()
    
    # 1. Validazione dei dati obbligatori
    if not data or not data.get('username') or not data.get('email') or not data.get('full_name'):
        return jsonify({"error": "Username, email e nome completo sono obbligatori."}), 400
    
    # 2. Controllo duplicati
    if User.query.filter_by(username=data['username']).first():
        return jsonify({"error": "Questo username è già in uso."}), 409
        
    if User.query.filter_by(email=data['email']).first():
        return jsonify({"error": "Questa email è già associata a un altro utente."}), 409

    # 3. Creazione del nuovo utente
    nuovo_utente = User(
        username=data['username'],
        email=data['email'],
        full_name=data['full_name'],
        role=data.get('role', 'dipendente'), # Default: dipendente
        password_hash="", # Stringa vuota: l'utente la imposterà all'attivazione
        is_active=False 
    )
    # Salvataggio nel database
    db.session.add(nuovo_utente)
    db.session.commit()
    
    # Risposta con ID del nuovo utente
    return jsonify({
        "message": "Utente creato con successo!", 
        "id": nuovo_utente.id
    }), 201

# =====================================================================
# ROTTA GET /assets
# Restituisce i dispositivi:
#   - admin      -> tutti
#   - dipendente -> solo quelli assegnati a lui
# =====================================================================
@api_bp.route('/assets', methods=['GET'])
@jwt_required()  # 1. Verifica firma e scadenza del token. Se manca/non valido -> 401 automatico
def get_assets():
    # 2. Estrae il "sub" del token (l'identità dell'utente).
    #    Con flask-jwt-extended >= 4 è sempre una stringa.
    current_user_id = get_jwt_identity()

    # 3. Legge i claim aggiuntivi inseriti al login con create_access_token(additional_claims=...).
    #    .get() invece di [] : se il claim non esiste torna None e si finisce
    #    nel ramo con meno privilegi (comportamento fail-safe, non fallisce con KeyError).
    role = get_jwt().get("role")

    # 4. Costruiamo la query senza eseguirla: così ordinamento ed eventuale
    #    paginazione si applicano una volta sola, fuori dall'if.
    if role == "admin":
        # 4a. L'admin vede l'intero inventario.
        query = Asset.query
    else:
        # 4b. Recupero l'utente dal DB. db.session.get() è la forma moderna
        #     (User.query.get() è legacy in SQLAlchemy 2.0).
        user = db.session.get(User, current_user_id)

        # 4c. GUARDIA FONDAMENTALE: il token può sopravvivere alla cancellazione
        #     dell'utente. Senza questo check -> AttributeError -> 500.
        if user is None:
            return jsonify({"msg": "Utente non più valido"}), 401

        # 4d. Seconda guardia: se lo username fosse vuoto/None, il filtro
        #     diventerebbe "WHERE assigned_to IS NULL" e restituirebbe
        #     tutti gli asset NON assegnati. Meglio lista vuota.
        if not user.username:
            return jsonify([]), 200

        query = Asset.query.filter(Asset.assigned_to == user.username)

    # 5. Ordinamento deterministico: senza ORDER BY il DB non garantisce
    #    alcun ordine stabile tra una chiamata e l'altra.
    assets = query.order_by(Asset.id).all()

    # 6. Serializzazione delegata al model: un solo posto dove modificare
    #    il formato della risposta, riusato da tutte le altre route.
    return jsonify([a.to_dict() for a in assets]), 200

# =====================================================================
# ROTTA POST /assets
# Metodo: POST
# Aggiunge un nuovo dispositivo. Gestisce logica seriale mancante con
# stato da verificare
# endpoint: /assets
# =====================================================================
@api_bp.route('/assets', methods=['POST'])
@jwt_required()		# Richiede che l'utente sia loggato
def create_asset():	# Estrazione dati dalla richiesta
    data = request.get_json()
    # Recuperiamo ID e ruolo tramite token JWT per questioni di sicurezza, il token non può essere falsificato
    current_user_id = get_jwt_identity()
    role = get_jwt().get("role")
    
    # Validazione campi obbligatori
    # Se dati non completi, blocchiamo con errore 400 (Bad Request)
    if not data or not data.get('name') or not data.get('asset_type') or not data.get('model'):
        return jsonify({"error": "Nome, tipo e modello sono obbligatori."}), 400

    # Logica di assegnazione del ruolo
    # Se chi crea il dispositivo è un ADMIN, accettiamo l'assegnatario scelto da lui.
    # Se è un DIPENDENTE, il dispositivo viene forzatamente assegnato al suo username.
    assigned_user = data.get('assigned_to') if role == 'admin' else User.query.get(current_user_id).username
    
    # Logica del seriale mancante
    serial = data.get('serial_number')
    is_missing = data.get('serial_missing', False) # Checkbox dal frontend (default: False)
    
    if is_missing or not serial:
    # Se il dipendente non aggiunge il seriale, lo impostiamo a NULL sul database.
        serial = None
        stato_iniziale = "Da verificare"
    else:
    # Se il seriale è stato inserito, controlliamo che non sia duplicato
        if Asset.query.filter_by(serial_number=serial).first():
            return jsonify({"error": "Questo numero seriale esiste già."}), 409 # Conflict
        stato_iniziale = data.get('status', 'In uso') # Se non è duplicato, impostiamo lo stato inviato dal frontend

    # Creazione dell'oggetto Asset per il database
    nuovo_asset = Asset(
        name=data['name'],
        asset_tag=f"ASSET-{int(time.time())}", # Generazione asset_tag provvisorio univoco usando timestamp (secondi attuali)
        serial_number=serial,
        asset_type=data['asset_type'],
        model=data['model'],
        status=stato_iniziale,
        assigned_to=assigned_user
    )
    
    # Salvataggio nel database
    db.session.add(nuovo_asset) # Prepara l'inserimento (INSERT)
    db.session.commit() # Conferma e salva nel database del MySQL
    
    # Risposta di successo
    # Diamo codice di successo 201 (Created) ed ID nuovo creato.
    return jsonify({"message": "Dispositivo aggiunto con successo!", "id": nuovo_asset.id}), 201 