# backend/routes.py

# --- IMPORT DELLE LIBRERIE ---
from flask import Blueprint, request, jsonify, send_file
from flask_jwt_extended import create_access_token, jwt_required, get_jwt_identity, get_jwt
from models import User, Asset, Notification, ActivationToken
from security import verify_password, admin_required, hash_password
from database import db
import time
import io
import csv
from io import BytesIO
from openpyxl import Workbook, load_workbook
from datetime import datetime, timedelta
import secrets
import hashlib

# Creazione del Blueprint per raggruppare le rotte API.
api_bp = Blueprint('api', __name__)

# =====================================================================
# 1. AUTENTICAZIONE E GESTIONE UTENTI
# =====================================================================

@api_bp.route('/login', methods=['POST'])
def login():
    
    # Endpoint per il login. Riceve username e password, verifica l'hash 
    # con Argon2 e genera un token JWT con il ruolo.
    
    data = request.get_json()
    
    # Validazione input.
    if not data or not data.get('username') or not data.get('password'):
        return jsonify({"error": "Inserisci username e password"}), 400
    
    # Ricerca utente.
    user = User.query.filter_by(username=data.get('username')).first()
    
    # Verifica password tramite Argon2.
    if not user or not verify_password(user.password_hash, data.get('password')):
        return jsonify({"error": "Credenziali non valide."}), 401
    
    # Controllo attivazione account.
    if not user.is_active:
        return jsonify({"error": "Account non attivo. Usa il codice di attivazione."}), 403
    
    # Generazione Token JWT con ruolo.
    access_token = create_access_token(
        identity=str(user.id),
        additional_claims={"role": user.role}
    )
    
    return jsonify({
        "message": "Login effettuato",
        "access_token": access_token,
        "role": user.role
    }), 200

@api_bp.route('/users', methods=['GET'])
@admin_required
def get_users():
    # Restituisce la lista completa degli utenti (solo per l'Admin).
    users = User.query.all()
    result = []
    for u in users:
        result.append({
            "id": u.id, 
            "username": u.username, 
            "full_name": u.full_name,
            "email": u.email, 
            "role": u.role, 
            "is_active": u.is_active,
            "devices_count": 0 # Placeholder.
        })
    return jsonify(result), 200

@api_bp.route('/users', methods=['POST'])
@admin_required
def create_user():
    
    # Crea un nuovo utente (disattivato). 
    # Genera un codice di attivazione e lo restituisce in chiaro all'Admin.
    
    data = request.get_json()
    
    # Validazione.
    if not data or not data.get('username') or not data.get('email') or not data.get('full_name'):
        return jsonify({"error": "Dati obbligatori mancanti."}), 400
    
    # Controllo duplicati.
    if User.query.filter_by(username=data['username']).first():
        return jsonify({"error": "Username già in uso."}), 409
    if User.query.filter_by(email=data['email']).first():
        return jsonify({"error": "Email già associata."}), 409

    # Creazione utente inattivo.
    nuovo_utente = User(
        username=data['username'], 
        email=data['email'],
        full_name=data['full_name'], 
        role=data.get('role', 'dipendente'),
        password_hash="", 
        is_active=False 
    )
    db.session.add(nuovo_utente)
    db.session.commit()

    # Generazione codice (es. A1B2C3-D4E5).
    codice_in_chiaro = secrets.token_hex(3).upper() + "-" + secrets.token_hex(2).upper()
    codice_hash = hashlib.sha256(codice_in_chiaro.encode()).hexdigest()
    
    # Salvataggio token.
    token = ActivationToken(
        user_id=nuovo_utente.id,
        token_hash=codice_hash,
        expires_at=datetime.utcnow() + timedelta(days=2)
    )
    db.session.add(token)
    db.session.commit()
    
    return jsonify({
        "message": "Utente creato! Comunicagli il codice di attivazione. ATTENZIONE! Questo codice lo vedrai solo ora!", 
        "id": nuovo_utente.id,
        "activation_code": codice_in_chiaro
    }), 201

@api_bp.route('/auth/activate', methods=['POST'])
def activate_account():
    
    # Attiva l'account. Usa i metodi is_valid() e mark_as_used().
    
    data = request.get_json()
    
    if not data or not data.get('username') or not data.get('code') or not data.get('password'):
        return jsonify({"error": "Dati mancanti."}), 400

    user = User.query.filter_by(username=data['username']).first()
    if not user:
        return jsonify({"error": "Utente non trovato."}), 404
    if user.is_active:
        return jsonify({"error": "Questo account è già attivo."}), 400

    # Calcolo hash del codice inserito.
    codice_hash = hashlib.sha256(data['code'].encode()).hexdigest()
    
    # Ricerca token.
    token = ActivationToken.query.filter_by(
        user_id=user.id, 
        token_hash=codice_hash
    ).first()

    if not token:
        return jsonify({"error": "Codice non valido."}), 400
        
    if not token.is_valid():
        return jsonify({"error": "Codice scaduto o già utilizzato. Chiedine uno nuovo all'Admin."}), 400

    # Attivazione.
    user.password_hash = hash_password(data['password'])
    user.is_active = True
    
    token.mark_as_used()
    
    db.session.commit()
    
    return jsonify({"message": "Account attivato con successo! Ora puoi fare il login."}), 200

# =====================================================================
# 2. GESTIONE DISPOSITIVI (ASSETS)
# =====================================================================

@api_bp.route('/assets', methods=['GET'])
@jwt_required()
def get_assets():
    # Restituisce i dispositivi in base al ruolo dell'utente.
    current_user_id = get_jwt_identity()
    role = get_jwt().get("role")

    if role == "admin":
        query = Asset.query # L'admin vede tutto.
    else:
        user = db.session.get(User, current_user_id)
        if not user: 
            return jsonify({"msg": "Utente non valido"}), 401
        query = Asset.query.filter(Asset.assigned_to == user.username) # Dipendente vede i suoi.

    assets = query.order_by(Asset.id).all()
    return jsonify([a.to_dict() for a in assets]), 200

@api_bp.route('/assets', methods=['POST'])
@jwt_required()
def create_asset():
    
    #Crea un nuovo dispositivo. Se il seriale manca, genera una notifica per l'Admin.
    data = request.get_json()
    current_user_id = get_jwt_identity()
    role = get_jwt().get("role")
    
    if not data or not data.get('name') or not data.get('asset_type') or not data.get('model'):
        return jsonify({"error": "Nome, tipo e modello sono obbligatori."}), 400

    # Logica assegnazione.
    assigned_user = data.get('assigned_to') if role == 'admin' else db.session.get(User, current_user_id).username
    
    serial = data.get('serial_number')
    is_missing = data.get('serial_missing', False)
    
    # Gestione seriale mancante.
    if is_missing or not serial:
        serial = None
        stato_iniziale = "Da verificare"
    else:
        if Asset.query.filter_by(serial_number=serial).first():
            return jsonify({"error": "Seriale già esistente."}), 409
        stato_iniziale = data.get('status', 'In uso')

    nuovo_asset = Asset(
        name=data['name'], 
        asset_tag=f"ASSET-{int(time.time())}",
        serial_number=serial, 
        asset_type=data['asset_type'],
        model=data['model'], 
        status=stato_iniziale, 
        assigned_to=assigned_user
    )
    db.session.add(nuovo_asset)
    db.session.commit() 

    # Notifica per seriale mancante.
    if is_missing or not serial:
        nuova_notifica = Notification(
            type="Seriale Mancante",
            message=f"Il dispositivo {nuovo_asset.name} è stato inserito senza seriale.",
            priority="alta",
            asset_id=nuovo_asset.id,
            user_id=int(current_user_id),
            status="aperta"
        )
        db.session.add(nuova_notifica)
        db.session.commit()

    return jsonify({"message": "Dispositivo aggiunto!", "id": nuovo_asset.id}), 201

@api_bp.route('/assets/<int:asset_id>', methods=['PUT'])
@jwt_required()
def update_asset(asset_id):
    
    # Modifica un dispositivo. Se l'Admin inserisce un seriale, risolve automaticamente la notifica associata.
    
    data = request.get_json()
    asset = db.session.get(Asset, asset_id)
    if not asset: 
        return jsonify({"error": "Dispositivo non trovato"}), 404
        
    role = get_jwt().get("role")
    current_user = db.session.get(User, get_jwt_identity())
    
    # Controllo permessi.
    if role != 'admin' and asset.assigned_to != current_user.username:
        return jsonify({"error": "Non hai i permessi"}), 403

    # Aggiornamento campi.
    if 'name' in data: asset.name = data['name']
    if 'asset_type' in data: asset.asset_type = data['asset_type']
    if 'model' in data: asset.model = data['model']
    
    if data.get('serial_missing') or not data.get('serial_number'):
        asset.serial_number = None
        asset.status = "Da verificare"
    else:
        asset.serial_number = data['serial_number']
        asset.status = data.get('status', 'In uso')
        
        # Risoluzione automatica notifica.
        if role == 'admin':
            notifica = Notification.query.filter_by(asset_id=asset.id, status="aperta").first()
            if notifica:
                notifica.mark_as_resolved(current_user) 

    db.session.commit()
    return jsonify({"message": "Dispositivo aggiornato!"}), 200

# =====================================================================
# 3. NOTIFICHE
# =====================================================================

@api_bp.route('/notifications', methods=['GET'])
@admin_required
def get_notifications():
    # Restituisce tutte le notifiche, ordinate per data.
    notifiche = Notification.query.order_by(Notification.created_at.desc()).all()
    return jsonify([n.to_dict() for n in notifiche]), 200

@api_bp.route('/notifications/<int:notif_id>/resolve', methods=['PUT'])
@admin_required
def resolve_notification(notif_id):
    # Segna una notifica come risolta manualmente.
    notifica = db.session.get(Notification, notif_id)
    if not notifica: 
        return jsonify({"error": "Notifica non trovata"}), 404
        
    current_user = db.session.get(User, get_jwt_identity())
    notifica.mark_as_resolved(current_user)
    db.session.commit()
    
    return jsonify({"message": "Notifica risolta"}), 200

# =====================================================================
# 4. IMPORTAZIONE ED ESPORTAZIONE EXCEL / CSV
# =====================================================================

@api_bp.route('/assets/import', methods=['POST'])
@admin_required 
def import_assets():
    
    # Importa dispositivi da .xlsx o .csv. 
    # Salta duplicati e righe vuote.
    if 'file' not in request.files: 
        return jsonify({"error": "Nessun file"}), 400
    
    file = request.files['file']
    if file.filename == '': 
        return jsonify({"error": "Nessun file selezionato"}), 400

    filename = file.filename.lower()
    if not (filename.endswith('.xlsx') or filename.endswith('.csv')):
        return jsonify({"error": "Formati supportati: .xlsx, .csv"}), 400

    try:
        righe_importate = 0
        errori = []

        # Parsing in base all'estensione.
        if filename.endswith('.xlsx'):
            wb = load_workbook(file)
            ws = wb.active
            righe = ws.iter_rows(min_row=2, values_only=True)
        else:
            stream = io.StringIO(file.stream.read().decode("UTF-8"), newline=None)
            reader = csv.reader(stream)
            next(reader, None)
            righe = reader

        for row in righe:
            if not row or not row[0]: continue
            
            row = list(row) + [None]*6
            name, asset_type, model, serial, status, assigned_to = row[:6]
            
            if not name or not asset_type or not model:
                errori.append(f"Riga saltata (dati mancanti): {row}")
                continue
                
            if serial and Asset.query.filter_by(serial_number=str(serial)).first():
                errori.append(f"Seriale duplicato: {serial}")
                continue

            nuovo_asset = Asset(
                name=str(name), 
                asset_tag=f"ASSET-IMP-{int(time.time())}-{righe_importate}",
                serial_number=str(serial) if serial else None,
                asset_type=str(asset_type), 
                model=str(model),
                status="Da verificare" if not serial else (str(status) if status else "In uso"),
                assigned_to=str(assigned_to) if assigned_to else "admin"
            )
            db.session.add(nuovo_asset)
            righe_importate += 1
            
        db.session.commit()
        return jsonify({"message": f"Importati {righe_importate} dispositivi.", "errori": errori}), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Errore durante l'importazione: {str(e)}"}), 500

@api_bp.route('/assets/export', methods=['GET'])
@admin_required 
def export_assets():
    
    # Esporta l'inventario in .xlsx o .csv. 
    # Usa utf-8-sig per il CSV per evitare problemi con gli accenti.
    
    formato = request.args.get('format', 'xlsx').lower()
    assets = Asset.query.all()

    if formato == 'csv':
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Nome", "Categoria", "Modello", "Seriale", "Stato", "Assegnatario"])
        
        for a in assets:
            writer.writerow([
                a.name, a.asset_type, a.model,
                a.serial_number if a.serial_number else "Da verificare",
                a.status, a.assigned_to
            ])
            
        bytes_output = io.BytesIO(output.getvalue().encode('utf-8-sig'))
        
        return send_file(
            bytes_output, 
            mimetype='text/csv', 
            as_attachment=True, 
            download_name='inventario_nexus.csv'
        )
    else:
        wb = Workbook()
        ws = wb.active
        ws.title = "Inventario"
        ws.append(["Nome", "Categoria", "Modello", "Seriale", "Stato", "Assegnatario"])

        for a in assets:
            ws.append([
                a.name, a.asset_type, a.model,
                a.serial_number if a.serial_number else "Da verificare",
                a.status, a.assigned_to
            ])

        output = BytesIO()
        wb.save(output)
        output.seek(0) 
        
        return send_file(
            output, 
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 
            as_attachment=True, 
            download_name='inventario_nexus.xlsx'
        )