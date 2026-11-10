# backend/routes.py

from flask import Blueprint, request, jsonify, send_file
from flask_jwt_extended import create_access_token, jwt_required, get_jwt_identity, get_jwt
from models import User, Asset, Notification
from security import verify_password, admin_required
from database import db
import time
from io import BytesIO
from openpyxl import Workbook, load_workbook
from datetime import datetime

api_bp = Blueprint('api', __name__)

# =====================================================================
# 1. AUTENTICAZIONE
# =====================================================================
@api_bp.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    
    if not data or not data.get('username') or not data.get('password'):
        return jsonify({"error": "Inserisci username e password"}), 400
    
    user = User.query.filter_by(username=data.get('username')).first()
    
    # Verifica hash Argon2
    if not user or not verify_password(user.password_hash, data.get('password')):
        return jsonify({"error": "Credenziali non valide."}), 401
    
    # Inseriamo il ruolo nei "claims" del token per la gestione dei permessi
    access_token = create_access_token(
        identity=str(user.id),
        additional_claims={"role": user.role}
    )
    
    return jsonify({
        "message": "Login effettuato",
        "access_token": access_token,
        "role": user.role
    }), 200

# =====================================================================
# 2. GESTIONE UTENTI (Solo Admin)
# =====================================================================
@api_bp.route('/users', methods=['GET'])
@admin_required
def get_users():
    users = User.query.all()
    return jsonify([{
        "id": u.id, "username": u.username, "full_name": u.full_name,
        "email": u.email, "role": u.role, "is_active": u.is_active,
        "devices_count": 0 # Placeholder: da calcolare con una query dedicata
    } for u in users]), 200

@api_bp.route('/users', methods=['POST'])
@admin_required
def create_user():
    data = request.get_json()
    if not data or not data.get('username') or not data.get('email') or not data.get('full_name'):
        return jsonify({"error": "Dati obbligatori mancanti."}), 400
    
    if User.query.filter_by(username=data['username']).first():
        return jsonify({"error": "Username già in uso."}), 409
    if User.query.filter_by(email=data['email']).first():
        return jsonify({"error": "Email già associata."}), 409

    nuovo_utente = User(
        username=data['username'], email=data['email'],
        full_name=data['full_name'], role=data.get('role', 'dipendente'),
        password_hash="", is_active=False # In attesa di attivazione
    )
    db.session.add(nuovo_utente)
    db.session.commit()
    return jsonify({"message": "Utente creato!", "id": nuovo_utente.id}), 201

# =====================================================================
# 3. GESTIONE DISPOSITIVI (Assets)
# =====================================================================
@api_bp.route('/assets', methods=['GET'])
@jwt_required()
def get_assets():
    current_user_id = get_jwt_identity()
    role = get_jwt().get("role")

    # Logica di ruolo: l'admin vede tutto, il dipendente solo i suoi
    if role == "admin":
        query = Asset.query
    else:
        user = db.session.get(User, current_user_id)
        if not user: return jsonify({"msg": "Utente non valido"}), 401
        query = Asset.query.filter(Asset.assigned_to == user.username)

    assets = query.order_by(Asset.id).all()
    return jsonify([a.to_dict() for a in assets]), 200

@api_bp.route('/assets', methods=['POST'])
@jwt_required()
def create_asset():
    data = request.get_json()
    current_user_id = get_jwt_identity()
    role = get_jwt().get("role")
    
    if not data or not data.get('name') or not data.get('asset_type') or not data.get('model'):
        return jsonify({"error": "Nome, tipo e modello sono obbligatori."}), 400

    # Se è un dipendente, il dispositivo viene forzato a lui
    assigned_user = data.get('assigned_to') if role == 'admin' else db.session.get(User, current_user_id).username
    
    serial = data.get('serial_number')
    is_missing = data.get('serial_missing', False)
    
    # Logica del seriale mancante (PDF Sezione 4)
    if is_missing or not serial:
        serial = None
        stato_iniziale = "Da verificare"
    else:
        if Asset.query.filter_by(serial_number=serial).first():
            return jsonify({"error": "Seriale già esistente."}), 409
        stato_iniziale = data.get('status', 'In uso')

    nuovo_asset = Asset(
        name=data['name'], asset_tag=f"ASSET-{int(time.time())}",
        serial_number=serial, asset_type=data['asset_type'],
        model=data['model'], status=stato_iniziale, assigned_to=assigned_user
    )
    db.session.add(nuovo_asset)
    # Commit necessario per generare l'ID del nuovo asset prima di creare la notifica
    db.session.commit() 

    # Genera la notifica solo se il seriale è mancante
    if is_missing or not serial:
        nuova_notifica = Notification(
            type="Seriale Mancante", asset_id=nuovo_asset.id,
            user_id=int(current_user_id), status="aperta"
        )
        db.session.add(nuova_notifica)
        db.session.commit()

    return jsonify({"message": "Dispositivo aggiunto!", "id": nuovo_asset.id}), 201

@api_bp.route('/assets/<int:asset_id>', methods=['PUT'])
@jwt_required()
def update_asset(asset_id):
    data = request.get_json()
    asset = db.session.get(Asset, asset_id)
    if not asset: return jsonify({"error": "Dispositivo non trovato"}), 404
        
    # Controllo permessi: l'admin può tutto, il dipendente solo i suoi asset
    role = get_jwt().get("role")
    current_username = db.session.get(User, get_jwt_identity()).username
    if role != 'admin' and asset.assigned_to != current_username:
        return jsonify({"error": "Non hai i permessi"}), 403

    if 'name' in data: asset.name = data['name']
    if 'asset_type' in data: asset.asset_type = data['asset_type']
    if 'model' in data: asset.model = data['model']
    if 'status' in data: asset.status = data['status']
    
    # Aggiornamento seriale con logica "mancante"
    if data.get('serial_missing') or not data.get('serial_number'):
        asset.serial_number = None
        asset.status = "Da verificare"
    else:
        asset.serial_number = data['serial_number']

    db.session.commit()
    return jsonify({"message": "Dispositivo aggiornato!"}), 200

# =====================================================================
# 4. NOTIFICHE
# =====================================================================
@api_bp.route('/notifications', methods=['GET'])
@admin_required
def get_notifications():
    notifiche = Notification.query.order_by(Notification.created_at.desc()).all()
    result = []
    for n in notifiche:
        # Join manuale per recuperare i dettagli dell'asset e dell'utente
        asset = db.session.get(Asset, n.asset_id)
        user = db.session.get(User, n.user_id)
        result.append({
            "id": n.id, "type": n.type, "status": n.status,
            "created_at": n.created_at.strftime("%Y-%m-%d %H:%M"),
            "asset_name": asset.name if asset else "Eliminato",
            "username": user.username if user else "Sconosciuto"
        })
    return jsonify(result), 200

@api_bp.route('/notifications/<int:notif_id>/resolve', methods=['PUT'])
@admin_required
def resolve_notification(notif_id):
    notifica = db.session.get(Notification, notif_id)
    if not notifica: return jsonify({"error": "Notifica non trovata"}), 404
        
    notifica.status = "risolta"
    notifica.resolved_at = datetime.utcnow()
    notifica.resolved_by = int(get_jwt_identity())
    db.session.commit()
    return jsonify({"message": "Notifica risolta"}), 200

# =====================================================================
# 5. IMPORTAZIONE ED ESPORTAZIONE EXCEL
# =====================================================================
@api_bp.route('/assets/import', methods=['POST'])
@admin_required 
def import_assets():
    if 'file' not in request.files: return jsonify({"error": "Nessun file"}), 400
    file = request.files['file']
    if file.filename == '' or not file.filename.endswith('.xlsx'):
        return jsonify({"error": "Richiesto file .xlsx"}), 400

    try:
        wb = load_workbook(file)
        ws = wb.active
        righe_importate = 0
        errori = []

        # Salta la prima riga (intestazione)
        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row or not row[0]: continue
            
            # Mappatura colonne
            name, asset_type, model, serial, status, assigned_to = row[:6]
            
            if not name or not asset_type or not model:
                errori.append(f"Riga saltata: {row}"); continue
            if serial and Asset.query.filter_by(serial_number=str(serial)).first():
                errori.append(f"Seriale duplicato: {serial}"); continue

            nuovo_asset = Asset(
                name=str(name), asset_tag=f"ASSET-IMP-{int(time.time())}-{righe_importate}",
                serial_number=str(serial) if serial else None,
                asset_type=str(asset_type), model=str(model),
                status="Da verificare" if not serial else (str(status) if status else "In uso"),
                assigned_to=str(assigned_to) if assigned_to else "admin"
            )
            db.session.add(nuovo_asset)
            righe_importate += 1
        db.session.commit()
        return jsonify({"message": f"Importati {righe_importate} dispositivi.", "errori": errori}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Errore: {str(e)}"}), 500

@api_bp.route('/assets/export', methods=['GET'])
@admin_required 
def export_assets():
    wb = Workbook()
    ws = wb.active
    ws.title = "Inventario"
    ws.append(["Nome", "Categoria", "Modello", "Seriale", "Stato", "Assegnatario"])

    for a in Asset.query.all():
        ws.append([
            a.name, a.asset_type, a.model,
            a.serial_number if a.serial_number else "Da verificare",
            a.status, a.assigned_to
        ])

    # Salva il file nella memoria RAM (BytesIO) invece che su disco
    output = BytesIO()
    wb.save(output)
    output.seek(0) 
    return send_file(output, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', as_attachment=True, download_name='inventario_dispositivi.xlsx')