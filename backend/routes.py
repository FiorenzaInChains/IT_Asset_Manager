# backend/routes.py

# --- IMPORT DELLE LIBRERIE ---
from flask import Blueprint, request, jsonify, send_file
from flask_jwt_extended import create_access_token, jwt_required, get_jwt_identity, get_jwt
# AuditLog per il registro delle modifiche.
from models import User, Asset, Notification, ActivationToken, AuditLog 
from security import verify_password, admin_required, hash_password
from database import db
import time
import io
import csv
import json # Per salvare i dettagli dell'audit log in formato JSON.
from io import BytesIO
from openpyxl import Workbook, load_workbook
from datetime import datetime, timedelta
import secrets
import hashlib
import uuid # <-- AGGIUNTO: Per generare asset_tag univoci
import pandas as pd
from extensions import limiter

# --- IMPORT PER LA GENERAZIONE DEL PDF ---
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
from reportlab.lib.styles import getSampleStyleSheet

# Creazione del Blueprint per raggruppare le rotte API.
api_bp = Blueprint('api', __name__)

# =====================================================================
# 1. AUTENTICAZIONE E GESTIONE UTENTI
# =====================================================================

@api_bp.route('/login', methods=['POST'])
@limiter.limit("5 per minute")
def login():
    
    # Endpoint per il login. Riceve username e password, verifica l'hash 
    # con Argon2 e genera un token JWT con il ruolo.
    
    data = request.get_json()
    
    if not data or not data.get('username') or not data.get('password'):
        return jsonify({"error": "Inserisci username e password"}), 400
    
    user = User.query.filter_by(username=data.get('username')).first()
    
    if not user or not verify_password(user.password_hash, data.get('password')):
        return jsonify({"error": "Credenziali non valide."}), 401
    
    if not user.is_active:
        return jsonify({"error": "Account non attivo. Usa il codice di attivazione."}), 403
    
    access_token = create_access_token(
        identity=str(user.id),
        additional_claims={"role": user.role}
    )
    
    # --- AUDIT LOG: Registriamo il login ---
    log = AuditLog(
        actor_user_id=user.id, 
        action="LOGIN", 
        entity_type="User", 
        entity_id=user.id
    )
    db.session.add(log)
    db.session.commit()
    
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
    
    if not data or not data.get('username') or not data.get('email') or not data.get('full_name'):
        return jsonify({"error": "Dati obbligatori mancanti."}), 400
    
    if User.query.filter_by(username=data['username']).first():
        return jsonify({"error": "Username già in uso."}), 409
    if User.query.filter_by(email=data['email']).first():
        return jsonify({"error": "Email già associata."}), 409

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
    
    token = ActivationToken(
        user_id=nuovo_utente.id,
        token_hash=codice_hash,
        expires_at=datetime.utcnow() + timedelta(days=2)
    )
    db.session.add(token)
    db.session.commit()
    
    # --- AUDIT LOG: Registriamo la creazione dell'utente ---
    log = AuditLog(
        actor_user_id=int(get_jwt_identity()), 
        action="CREATE_USER", 
        entity_type="User", 
        entity_id=nuovo_utente.id,
        after_json=json.dumps({"username": nuovo_utente.username, "role": nuovo_utente.role})
    )
    db.session.add(log)
    db.session.commit()
    
    return jsonify({
        "message": "Utente creato! Comunicagli il codice di attivazione. ATTENZIONE! Questo codice lo vedrai solo ora!", 
        "id": nuovo_utente.id,
        "activation_code": codice_in_chiaro
    }), 201

# --- NUOVA ROTTA: RESET PASSWORD (Specifica PDF Sezione 3) ---
@api_bp.route('/users/<int:user_id>/reset', methods=['POST'])
@admin_required
def reset_user_password(user_id):
    # L'Admin forza il reset della password. L'utente dovrà riattivare l'account.
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "Utente non trovato"}), 404

    # 1. Disattiva l'utente e cancella la vecchia password
    user.is_active = False
    user.password_hash = ""
    
    # 2. MAGIA PER LA REVOCA DEI TOKEN:
    # Aggiornando questa data, tutti i vecchi token JWT (emessi prima di questo momento) 
    # diventeranno automaticamente invalidi e l'utente sarà buttato fuori.
    user.password_changed_at = datetime.utcnow()
    
    # 3. Elimina i vecchi codici di attivazione pendenti per evitare confusione
    ActivationToken.query.filter_by(user_id=user.id, used_at=None).delete()

    # 4. Genera un NUOVO codice di attivazione
    codice_in_chiaro = secrets.token_hex(3).upper() + "-" + secrets.token_hex(2).upper()
    codice_hash = hashlib.sha256(codice_in_chiaro.encode()).hexdigest()
    
    token = ActivationToken(
        user_id=user.id, 
        token_hash=codice_hash,
        expires_at=datetime.utcnow() + timedelta(days=2)
    )
    db.session.add(token)
    db.session.commit()

    # 5. Registra l'azione nell'Audit Log
    log = AuditLog(
        actor_user_id=int(get_jwt_identity()), 
        action="RESET_PASSWORD", 
        entity_type="User", 
        entity_id=user.id,
        after_json=json.dumps({"username": user.username, "status": "resetted"})
    )
    db.session.add(log)
    db.session.commit()

    return jsonify({
        "message": "Password azzerata. Comunica il nuovo codice di attivazione all'utente.",
        "activation_code": codice_in_chiaro
    }), 200

@api_bp.route('/auth/activate', methods=['POST'])
def activate_account():
    
    # Attiva l'account. Usa i metodi is_valid() e mark_as_used() definiti nel modello.
    
    data = request.get_json()
    
    if not data or not data.get('username') or not data.get('code') or not data.get('password'):
        return jsonify({"error": "Dati mancanti."}), 400

    user = User.query.filter_by(username=data['username']).first()
    if not user:
        return jsonify({"error": "Utente non trovato."}), 404
    if user.is_active:
        return jsonify({"error": "Questo account è già attivo."}), 400

    codice_hash = hashlib.sha256(data['code'].encode()).hexdigest()
    
    token = ActivationToken.query.filter_by(
        user_id=user.id, 
        token_hash=codice_hash
    ).first()

    if not token:
        return jsonify({"error": "Codice non valido."}), 400
        
    if not token.is_valid():
        return jsonify({"error": "Codice scaduto o già utilizzato. Chiedine uno nuovo all'Admin."}), 400

    user.password_hash = hash_password(data['password'])
    user.is_active = True
    user.password_changed_at = datetime.utcnow() # Aggiorna anche qui la data di cambio password
    
    token.mark_as_used()
    db.session.commit()
    
    # --- AUDIT LOG: Registriamo l'attivazione ---
    log = AuditLog(
        actor_user_id=user.id, 
        action="ACTIVATE_ACCOUNT", 
        entity_type="User", 
        entity_id=user.id
    )
    db.session.add(log)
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
    
    # Crea un nuovo dispositivo. Se il seriale manca, genera una notifica per l'Admin.
    data = request.get_json()
    current_user_id = get_jwt_identity()
    role = get_jwt().get("role")
    
    if not data or not data.get('name') or not data.get('asset_type') or not data.get('model'):
        return jsonify({"error": "Nome, tipo e modello sono obbligatori."}), 400

    assigned_user = data.get('assigned_to') if role == 'admin' else db.session.get(User, current_user_id).username
    
    serial = data.get('serial_number')
    is_missing = data.get('serial_missing', False)
    
    if is_missing or not serial:
        serial = None
        stato_iniziale = "Da verificare"
    else:
        if Asset.query.filter_by(serial_number=serial).first():
            return jsonify({"error": "Seriale già esistente."}), 409
        stato_iniziale = data.get('status', 'In uso')

    nuovo_asset = Asset(
        name=data['name'], 
        # FIX: Usiamo uuid per evitare duplicati se creati nello stesso secondo
        asset_tag=f"ASSET-{uuid.uuid4().hex[:8].upper()}", 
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

    # --- AUDIT LOG: Registriamo la creazione del dispositivo ---
    log = AuditLog(
        actor_user_id=int(current_user_id), 
        action="CREATE_ASSET", 
        entity_type="Asset", 
        entity_id=nuovo_asset.id,
        after_json=json.dumps({
            "name": nuovo_asset.name, 
            "serial": nuovo_asset.serial_number,
            "assigned_to": nuovo_asset.assigned_to
        })
    )
    db.session.add(log)
    db.session.commit()

    return jsonify({"message": "Dispositivo aggiunto!", "id": nuovo_asset.id}), 201

@api_bp.route('/assets/<int:asset_id>', methods=['PUT'])
@jwt_required()
def update_asset(asset_id):
    
    # Modifica un dispositivo. Se l'Admin inserisce un seriale, risolve automaticamente la notifica.
    data = request.get_json()
    asset = db.session.get(Asset, asset_id)
    if not asset: 
        return jsonify({"error": "Dispositivo non trovato"}), 404
        
    role = get_jwt().get("role")
    current_user = db.session.get(User, get_jwt_identity())
    
    if role != 'admin' and asset.assigned_to != current_user.username:
        return jsonify({"error": "Non hai i permessi"}), 403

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
    
    # --- AUDIT LOG: Registriamo la modifica ---
    log = AuditLog(
        actor_user_id=int(get_jwt_identity()), 
        action="UPDATE_ASSET", 
        entity_type="Asset", 
        entity_id=asset.id,
        after_json=json.dumps({
            "name": asset.name, 
            "serial": asset.serial_number, 
            "status": asset.status
        })
    )
    db.session.add(log)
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
    
    # --- AUDIT LOG: Registriamo la risoluzione della notifica ---
    log = AuditLog(
        actor_user_id=int(get_jwt_identity()), 
        action="RESOLVE_NOTIFICATION", 
        entity_type="Notification", 
        entity_id=notifica.id
    )
    db.session.add(log)
    db.session.commit()
    
    return jsonify({"message": "Notifica risolta"}), 200

# =====================================================================
# 4. AUDIT LOG (Visualizzazione del registro da parte dell'Admin)
# =====================================================================

@api_bp.route('/audit-logs', methods=['GET'])
@admin_required
def get_audit_logs():
    # Restituisce gli ultimi 100 log, ordinati dal più recente.
    logs = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(100).all()
    result = []
    for log in logs:
        result.append({
            "id": log.id,
            "actor": log.actor.username if log.actor else "Sistema",
            "action": log.action,
            "entity_type": log.entity_type,
            "entity_id": log.entity_id,
            "timestamp": log.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
            "details": log.after_json
        })
    return jsonify(result), 200

# =====================================================================
# 5. IMPORTAZIONE ED ESPORTAZIONE (Excel, LibreOffice, CSV, PDF)
# =====================================================================

@api_bp.route('/assets/import', methods=['POST'])
@admin_required 
def import_assets():
    
    if 'file' not in request.files: 
        return jsonify({"error": "Nessun file"}), 400
    
    file = request.files['file']
    if file.filename == '': 
        return jsonify({"error": "Nessun file selezionato"}), 400
    
    # Controlla la dimensione del file (max 5MB)
    file.seek(0, 2)  # Vai alla fine del file
    file_size = file.tell()
    file.seek(0)     # Torna all'inizio
    if file_size > 5 * 1024 * 1024:
        return jsonify({"error": "Il file supera la dimensione massima di 5MB."}), 413

    filename = file.filename.lower()
    if not (filename.endswith('.xlsx') or filename.endswith('.csv') or filename.endswith('.ods')):
        return jsonify({"error": "Formati supportati: .xlsx, .csv, .ods"}), 400

    try:
        righe_importate = 0
        errori = []

        if filename.endswith('.xlsx'):
            df = pd.read_excel(file)
        elif filename.endswith('.csv'):
            df = pd.read_csv(file)
        elif filename.endswith('.ods'):
            df = pd.read_excel(file, engine='odf')

        df = df.fillna('')

        for index, row in df.iterrows():
            try:
                name = str(row.iloc[0]).strip()
                asset_type = str(row.iloc[1]).strip()
                model = str(row.iloc[2]).strip()
                serial = str(row.iloc[3]).strip() if str(row.iloc[3]).strip() != '' else None
                status = str(row.iloc[4]).strip() if str(row.iloc[4]).strip() != '' else "In uso"
                assigned_to = str(row.iloc[5]).strip() if len(row) > 5 and str(row.iloc[5]).strip() != '' else "admin"
            except IndexError:
                errori.append(f"Riga {index+2} incompleta. Saltata.")
                continue
            
            if name.lower() in ['nome', 'name']:
                continue

            if not name or not asset_type or not model:
                errori.append(f"Riga {index+2} saltata (dati mancanti).")
                continue
                
            if serial and Asset.query.filter_by(serial_number=serial).first():
                errori.append(f"Seriale duplicato saltato: {serial}")
                continue

            nuovo_asset = Asset(
                name=name, 
                # FIX: Usiamo uuid anche per l'importazione
                asset_tag=f"ASSET-IMP-{uuid.uuid4().hex[:8].upper()}",
                serial_number=serial,
                asset_type=asset_type, 
                model=model,
                status="Da verificare" if not serial else status,
                assigned_to=assigned_to
            )
            db.session.add(nuovo_asset)
            righe_importate += 1
            
        db.session.commit()
        
        # --- AUDIT LOG: Registriamo l'importazione ---
        log = AuditLog(
            actor_user_id=int(get_jwt_identity()), 
            action="IMPORT_ASSETS", 
            entity_type="Asset", 
            after_json=json.dumps({"righe_importate": righe_importate})
        )
        db.session.add(log)
        db.session.commit()
        
        return jsonify({"message": f"Importati {righe_importate} dispositivi.", "errori": errori}), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Errore durante l'importazione: {str(e)}"}), 500

@api_bp.route('/assets/export', methods=['GET'])
@admin_required 
def export_assets():
    
    formato = request.args.get('format', 'xlsx').lower()
    
    assets = Asset.query.all()
    data = []
    for a in assets:
        data.append([
            a.name, a.asset_type, a.model,
            a.serial_number if a.serial_number else "Da verificare",
            a.status, a.assigned_to
        ])
    
    headers = ["Nome", "Categoria", "Modello", "Seriale", "Stato", "Assegnatario"]
    output = BytesIO()

    # --- PDF ---
    if formato == 'pdf':
        doc = SimpleDocTemplate(output, pagesize=A4)
        elements = []

        styles = getSampleStyleSheet()
        titolo = Paragraph("<b>Nexus - Inventario Dispositivi</b>", styles['Title'])
        elements.append(titolo)

        table_data = [headers] + data
        table = Table(table_data)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#9B72CF')), 
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0, 0), (-1, -1), 1, colors.black)
        ]))

        elements.append(table)
        doc.build(elements)
        output.seek(0)

        log = AuditLog(actor_user_id=int(get_jwt_identity()), action="EXPORT_ASSETS", entity_type="Asset", after_json=json.dumps({"format": "pdf"}))
        db.session.add(log); db.session.commit()

        return send_file(output, mimetype='application/pdf', as_attachment=True, download_name='inventario_nexus.pdf')

    # --- CSV ---
    elif formato == 'csv':
        df = pd.DataFrame(data, columns=headers)
        df.to_csv(output, index=False, encoding='utf-8-sig')
        output.seek(0)
        
        log = AuditLog(actor_user_id=int(get_jwt_identity()), action="EXPORT_ASSETS", entity_type="Asset", after_json=json.dumps({"format": "csv"}))
        db.session.add(log); db.session.commit()
        
        return send_file(output, mimetype='text/csv', as_attachment=True, download_name='inventario_nexus.csv')
        
    # --- ODS (LibreOffice) ---
    elif formato == 'ods':
        df = pd.DataFrame(data, columns=headers)
        df.to_excel(output, index=False, engine='odf')
        output.seek(0)
        
        log = AuditLog(actor_user_id=int(get_jwt_identity()), action="EXPORT_ASSETS", entity_type="Asset", after_json=json.dumps({"format": "ods"}))
        db.session.add(log); db.session.commit()
        
        return send_file(output, mimetype='application/vnd.oasis.opendocument.spreadsheet', as_attachment=True, download_name='inventario_nexus.ods')
        
    # --- EXCEL (.xlsx) ---
    else:
        df = pd.DataFrame(data, columns=headers)
        df.to_excel(output, index=False, engine='openpyxl')
        output.seek(0)
        
        log = AuditLog(actor_user_id=int(get_jwt_identity()), action="EXPORT_ASSETS", entity_type="Asset", after_json=json.dumps({"format": "xlsx"}))
        db.session.add(log); db.session.commit()
        
        return send_file(output, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', as_attachment=True, download_name='inventario_nexus.xlsx')