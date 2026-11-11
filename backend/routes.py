# backend/routes.py

# --- IMPORT DELLE LIBRERIE ---
from flask import Blueprint, request, jsonify, send_file
from flask_jwt_extended import create_access_token, jwt_required, get_jwt_identity, get_jwt
from models import User, Asset, Notification
from security import verify_password, admin_required
from database import db
import time
from io import BytesIO # Serve per gestire i file Excel in memoria
from openpyxl import Workbook, load_workbook # Libreria per creare/leggere Excel
from datetime import datetime

# Creazione del Blueprint per raggruppare le rotte API
api_bp = Blueprint('api', __name__)

# =====================================================================
# 1. AUTENTICAZIONE E UTENTI
# =====================================================================

@api_bp.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    
    # Validazione: assicuriamoci che i campi non siano vuoti
    if not data or not data.get('username') or not data.get('password'):
        return jsonify({"error": "Inserisci username e password"}), 400
    
    # Cerchiamo l'utente nel DB
    user = User.query.filter_by(username=data.get('username')).first()
    
    # Verifica password tramite hash Argon2 (importato da security.py)
    if not user or not verify_password(user.password_hash, data.get('password')):
        return jsonify({"error": "Credenziali non valide."}), 401
    
    # Creazione del Token JWT
    # Inseriamo il ruolo ("admin" o "dipendente") nei claims del token.
    # Questo ci permetterà di proteggere le rotte in base ai permessi.
    access_token = create_access_token(
        identity=str(user.id), # L'ID deve essere una stringa per JWT
        additional_claims={"role": user.role}
    )
    
    return jsonify({
        "message": "Login effettuato",
        "access_token": access_token,
        "role": user.role
    }), 200

@api_bp.route('/users', methods=['GET'])
@admin_required # Sicurezza: solo l'admin può vedere la lista utenti
def get_users():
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
            "devices_count": 0 # Placeholder: in futuro calcoleremo i dispositivi per utente
        })
    return jsonify(result), 200

@api_bp.route('/users', methods=['POST'])
@admin_required
def create_user():
    data = request.get_json()
    
    # Controllo dei campi obbligatori
    if not data or not data.get('username') or not data.get('email') or not data.get('full_name'):
        return jsonify({"error": "Dati obbligatori mancanti."}), 400
    
    # Controllo duplicati per evitare crash del database
    if User.query.filter_by(username=data['username']).first():
        return jsonify({"error": "Username già in uso."}), 409
    if User.query.filter_by(email=data['email']).first():
        return jsonify({"error": "Email già associata."}), 409

    # Creazione utente: password vuota e is_active=False (in attesa di attivazione)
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
    
    return jsonify({"message": "Utente creato!", "id": nuovo_utente.id}), 201

# =====================================================================
# 2. GESTIONE DISPOSITIVI (ASSETS)
# =====================================================================

@api_bp.route('/assets', methods=['GET'])
@jwt_required() # Basta essere loggati (admin o dipendente)
def get_assets():
    current_user_id = get_jwt_identity()
    role = get_jwt().get("role")

    # Logica di filtraggio in base al ruolo
    if role == "admin":
        # L'admin vede l'inventario globale
        query = Asset.query
    else:
        # Il dipendente vede solo i dispositivi assegnati a lui
        user = db.session.get(User, current_user_id)
        if not user: 
            return jsonify({"msg": "Utente non valido"}), 401
        query = Asset.query.filter(Asset.assigned_to == user.username)

    # Ordinamento per ID per garantire risultati stabili
    assets = query.order_by(Asset.id).all()
    
    # Usa il metodo to_dict() definito in models.py
    return jsonify([a.to_dict() for a in assets]), 200

@api_bp.route('/assets', methods=['POST'])
@jwt_required()
def create_asset():
    data = request.get_json()
    current_user_id = get_jwt_identity()
    role = get_jwt().get("role")
    
    # Validazione base
    if not data or not data.get('name') or not data.get('asset_type') or not data.get('model'):
        return jsonify({"error": "Nome, tipo e modello sono obbligatori."}), 400

    # Se è un admin può assegnarlo a chi vuole, se è un dipendente va forzato a lui
    assigned_user = data.get('assigned_to') if role == 'admin' else db.session.get(User, current_user_id).username
    
    serial = data.get('serial_number')
    is_missing = data.get('serial_missing', False)
    
    # Logica del seriale mancante (Specifica PDF)
    if is_missing or not serial:
        serial = None
        stato_iniziale = "Da verificare"
    else:
        # Se il seriale c'è, deve essere unico
        if Asset.query.filter_by(serial_number=serial).first():
            return jsonify({"error": "Seriale già esistente."}), 409
        stato_iniziale = data.get('status', 'In uso')

    # Creazione dell'oggetto Asset
    nuovo_asset = Asset(
        name=data['name'], 
        asset_tag=f"ASSET-{int(time.time())}", # Tag univoco basato sul timestamp
        serial_number=serial, 
        asset_type=data['asset_type'],
        model=data['model'], 
        status=stato_iniziale, 
        assigned_to=assigned_user
    )
    db.session.add(nuovo_asset)
    
    # Commit necessario per far generare l'ID al DB (ci servirà per la notifica)
    db.session.commit() 

    # Se il seriale manca, generiamo la notifica (usando i campi del modello del collega)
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
    data = request.get_json()
    asset = db.session.get(Asset, asset_id)
    if not asset: 
        return jsonify({"error": "Dispositivo non trovato"}), 404
        
    role = get_jwt().get("role")
    current_user = db.session.get(User, get_jwt_identity())
    
    # Controllo permessi: admin può tutto, dipendente solo i suoi
    if role != 'admin' and asset.assigned_to != current_user.username:
        return jsonify({"error": "Non hai i permessi"}), 403

    # Aggiornamento dei campi
    if 'name' in data: asset.name = data['name']
    if 'asset_type' in data: asset.asset_type = data['asset_type']
    if 'model' in data: asset.model = data['model']
    
    # Logica seriale
    if data.get('serial_missing') or not data.get('serial_number'):
        asset.serial_number = None
        asset.status = "Da verificare"
    else:
        asset.serial_number = data['serial_number']
        asset.status = data.get('status', 'In uso')
        
        # Se l'admin inserisce il seriale, risolviamo la notifica in automatico
        if role == 'admin':
            notifica = Notification.query.filter_by(asset_id=asset.id, status="aperta").first()
            if notifica:
                # Usa il metodo del collega, passando l'oggetto utente completo
                notifica.mark_as_resolved(current_user) 

    db.session.commit()
    return jsonify({"message": "Dispositivo aggiornato!"}), 200

# =====================================================================
# 3. NOTIFICHE
# =====================================================================

@api_bp.route('/notifications', methods=['GET'])
@admin_required
def get_notifications():
    notifiche = Notification.query.order_by(Notification.created_at.desc()).all()
    # Sfruttiamo il metodo to_dict() del modello Notification
    return jsonify([n.to_dict() for n in notifiche]), 200

@api_bp.route('/notifications/<int:notif_id>/resolve', methods=['PUT'])
@admin_required
def resolve_notification(notif_id):
    notifica = db.session.get(Notification, notif_id)
    if not notifica: 
        return jsonify({"error": "Notifica non trovata"}), 404
        
    current_user = db.session.get(User, get_jwt_identity())
    
    # Chiamata al metodo mark_as_resolved definito nel models.py
    notifica.mark_as_resolved(current_user)
    db.session.commit()
    
    return jsonify({"message": "Notifica risolta"}), 200

# =====================================================================
# 4. IMPORTAZIONE ED ESPORTAZIONE EXCEL
# =====================================================================

@api_bp.route('/assets/import', methods=['POST'])
@admin_required 
def import_assets():
    # Controllo che il file sia presente nella richiesta
    if 'file' not in request.files: 
        return jsonify({"error": "Nessun file"}), 400
    
    file = request.files['file']
    if file.filename == '' or not file.filename.endswith('.xlsx'):
        return jsonify({"error": "Richiesto file .xlsx"}), 400

    try:
        # Carica il file Excel in memoria
        wb = load_workbook(file)
        ws = wb.active
        righe_importate = 0
        errori = []

        # Itera sulle righe partendo dalla seconda (salta l'intestazione)
        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row or not row[0]: continue
            
            # Estrae i valori delle colonne A-F
            name, asset_type, model, serial, status, assigned_to = row[:6]
            
            # Salta la riga se mancano i campi obbligatori
            if not name or not asset_type or not model:
                errori.append(f"Riga saltata: {row}")
                continue
                
            # Salta se il seriale è già presente nel DB
            if serial and Asset.query.filter_by(serial_number=str(serial)).first():
                errori.append(f"Seriale duplicato: {serial}")
                continue

            # Crea il nuovo asset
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
        db.session.rollback() # Annulla tutto in caso di errore critico
        return jsonify({"error": f"Errore: {str(e)}"}), 500

@api_bp.route('/assets/export', methods=['GET'])
@admin_required 
def export_assets():
    # Crea un nuovo file Excel
    wb = Workbook()
    ws = wb.active
    ws.title = "Inventario"
    
    # Aggiunge l'intestazione
    ws.append(["Nome", "Categoria", "Modello", "Seriale", "Stato", "Assegnatario"])

    # Aggiunge una riga per ogni asset presente nel DB
    for a in Asset.query.all():
        ws.append([
            a.name, a.asset_type, a.model,
            a.serial_number if a.serial_number else "Da verificare",
            a.status, a.assigned_to
        ])

    # Salva il file in memoria (non su disco) e lo prepara per il download
    output = BytesIO()
    wb.save(output)
    output.seek(0) 
    
    return send_file(
        output, 
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 
        as_attachment=True, 
        download_name='inventario_nexus.xlsx'
    )