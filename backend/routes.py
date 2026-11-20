# backend/routes.py

# --- IMPORT DELLE LIBRERIE ---
from datetime import timedelta
from io import BytesIO
import hashlib
import json       # Per salvare i dettagli dell'audit log in formato JSON
import secrets
import uuid       # Per generare asset_tag univoci

import pandas as pd
from flask import Blueprint, request, jsonify, send_file, current_app
from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
    jwt_required,
    get_jwt_identity,
    get_jwt,
    get_jti
)

# --- IMPORT PER LA GENERAZIONE DEL PDF ---
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph

# --- IMPORT INTERNI DEL PROGETTO ---
from database import db
from extensions import limiter
from models import (
    User,
    Asset,
    Notification,
    ActivationToken,
    AuditLog,
    RefreshToken,
    utcnow_naive
)
from security import (
    verify_password,
    admin_required,
    hash_password,
    validate_password_strength
)

# Creazione del Blueprint per raggruppare tutte le rotte API
api_bp = Blueprint('api', __name__)


def _issue_tokens_for_user(user):
    """
    Funzione helper interna: genera la coppia access_token + refresh_token
    includendo ruolo e token_version, e salva il refresh token nel DB (solo hash e jti).
    """
    claims = {"role": user.role, "tv": user.token_version}
    access_token = create_access_token(identity=str(user.id), additional_claims=claims)
    refresh_token = create_refresh_token(identity=str(user.id), additional_claims=claims)

    # Salviamo jti e hash SHA-256 del refresh token per poterlo revocare o ruotare
    rt_record = RefreshToken(
        user_id=user.id,
        jti=get_jti(refresh_token),
        token_hash=hashlib.sha256(refresh_token.encode()).hexdigest(),
        expires_at=utcnow_naive() + current_app.config['JWT_REFRESH_TOKEN_EXPIRES']
    )
    db.session.add(rt_record)
    return access_token, refresh_token


# =====================================================================
# 1. AUTENTICAZIONE E GESTIONE UTENTI
# =====================================================================

@api_bp.route('/login', methods=['POST'])
@limiter.limit("5 per minute")
def login():
    """
    Endpoint per il login.
    Riceve username e password, verifica l'hash con Argon2id e genera
    una coppia access_token (breve scadenza) + refresh_token (revocabile).
    """
    data = request.get_json()

    if not data or not data.get('username') or not data.get('password'):
        return jsonify({"error": "Inserisci username e password"}), 400

    user = User.query.filter_by(username=data.get('username')).first()

    # Stesso messaggio di errore sia per utente inesistente che per password errata (anti-enumerazione)
    if not user or not verify_password(user.password_hash, data.get('password')):
        return jsonify({"error": "Credenziali non valide."}), 401

    if not user.is_active:
        return jsonify({"error": "Account non attivo. Usa il codice di attivazione."}), 403

    access_token, refresh_token = _issue_tokens_for_user(user)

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
        "refresh_token": refresh_token,
        "role": user.role
    }), 200


@api_bp.route('/users', methods=['GET'])
@admin_required
def get_users():
    # Restituisce la lista completa degli utenti (solo per l'Admin, senza mai esporre le password)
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
            "devices_count": 0  # Placeholder (verrà calcolato nelle priorità successive)
        })
    return jsonify(result), 200


@api_bp.route('/users', methods=['POST'])
@admin_required
def create_user():
    """
    Crea un nuovo utente (inizialmente disattivato e senza password).
    Genera un codice di attivazione monouso e lo restituisce in chiaro solo ora all'Admin.
    """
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
        password_hash=None,           # Nullable finché l'utente non attiva l'account
        must_change_password=False,   # Sceglierà la password personale in attivazione
        is_active=False
    )
    db.session.add(nuovo_utente)
    db.session.commit()

    # Generazione codice di attivazione temporaneo (es. A1B2C3-D4E5) salvato come hash SHA-256
    codice_in_chiaro = secrets.token_hex(3).upper() + "-" + secrets.token_hex(2).upper()
    codice_hash = hashlib.sha256(codice_in_chiaro.encode()).hexdigest()

    token = ActivationToken(
        user_id=nuovo_utente.id,
        token_hash=codice_hash,
        expires_at=utcnow_naive() + timedelta(days=2)
    )
    db.session.add(token)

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


@api_bp.route('/users/<int:user_id>/reset', methods=['POST'])
@admin_required
def reset_user_password(user_id):
    # L'Admin forza il reset della password: revoca ogni sessione attiva e richiede nuova attivazione
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "Utente non trovato"}), 404

    now = utcnow_naive()
    before_state = json.dumps({"is_active": user.is_active})

    # 1. Disattiva l'utente e cancella la vecchia password (torna NULL fino a riattivazione)
    user.is_active = False
    user.password_hash = None
    user.password_changed_at = now

    # 2. Revoca istantanea: incrementando token_version, ogni access token precedente diventa non valido;
    #    inoltre marchiamo come revocati tutti i refresh token attivi dell'utente
    user.token_version += 1
    RefreshToken.query.filter_by(user_id=user.id, revoked_at=None).update({"revoked_at": now})

    # 3. Elimina eventuali vecchi codici di attivazione ancora pendenti per evitare confusione
    ActivationToken.query.filter_by(user_id=user.id, used_at=None).delete()

    # 4. Genera un NUOVO codice di attivazione valido 2 giorni
    codice_in_chiaro = secrets.token_hex(3).upper() + "-" + secrets.token_hex(2).upper()
    codice_hash = hashlib.sha256(codice_in_chiaro.encode()).hexdigest()

    token = ActivationToken(
        user_id=user.id,
        token_hash=codice_hash,
        expires_at=now + timedelta(days=2)
    )
    db.session.add(token)

    # 5. Registra l'azione nell'Audit Log (con stato prima e dopo)
    log = AuditLog(
        actor_user_id=int(get_jwt_identity()),
        action="RESET_PASSWORD",
        entity_type="User",
        entity_id=user.id,
        before_json=before_state,
        after_json=json.dumps({"username": user.username, "is_active": False, "status": "resetted"})
    )
    db.session.add(log)
    db.session.commit()

    return jsonify({
        "message": "Password azzerata. Comunica il nuovo codice di attivazione all'utente.",
        "activation_code": codice_in_chiaro
    }), 200


@api_bp.route('/auth/activate', methods=['POST'])
@limiter.limit("10 per minute")
def activate_account():
    """
    Attiva l'account usando il codice temporaneo monouso e imposta la password personale.
    Verifica la robustezza della password lato server prima di salvare l'hash Argon2id.
    """
    data = request.get_json()

    if not data or not data.get('username') or not data.get('code') or not data.get('password'):
        return jsonify({"error": "Dati mancanti."}), 400

    # Controllo robustezza password lato server (min 10 caratteri, maiuscola, minuscola, numero, simbolo)
    is_strong, pwd_error = validate_password_strength(data['password'])
    if not is_strong:
        return jsonify({"error": pwd_error}), 400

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

    now = utcnow_naive()
    user.password_hash = hash_password(data['password'])
    user.is_active = True
    user.password_changed_at = now
    user.token_version += 1  # Invalida eventuali vecchi token residui

    token.mark_as_used()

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


@api_bp.route('/auth/refresh', methods=['POST'])
@jwt_required(refresh=True)
@limiter.limit("20 per minute")
def refresh_token_route():
    """
    Rinnova l'access_token usando un refresh_token valido.
    Applica la refresh token rotation: il vecchio refresh token viene revocato subito
    e ne viene emesso uno nuovo.
    """
    current_user_id = int(get_jwt_identity())
    jwt_data = get_jwt()

    user = db.session.get(User, current_user_id)
    if not user or not user.is_active:
        return jsonify({"error": "Utente non valido o disattivato."}), 401

    old_rt = RefreshToken.query.filter_by(jti=jwt_data.get('jti')).first()
    if not old_rt or old_rt.revoked_at is not None:
        return jsonify({"error": "Refresh token non valido o revocato."}), 401

    # Revoca il vecchio refresh token (uso singolo) ed emette una nuova coppia di token
    old_rt.revoked_at = utcnow_naive()
    new_access, new_refresh = _issue_tokens_for_user(user)

    # --- AUDIT LOG: Registriamo il rinnovo sessione ---
    log = AuditLog(
        actor_user_id=user.id,
        action="REFRESH_TOKEN",
        entity_type="User",
        entity_id=user.id
    )
    db.session.add(log)
    db.session.commit()

    return jsonify({
        "access_token": new_access,
        "refresh_token": new_refresh
    }), 200


@api_bp.route('/auth/logout', methods=['POST'])
@jwt_required(verify_type=False)
def logout_route():
    """
    Effettua il logout lato server: accetta sia access token che refresh token,
    revoca tutti i refresh token attivi dell'utente e incrementa token_version
    invalidando all'istante la sessione corrente.
    """
    current_user_id = int(get_jwt_identity())
    user = db.session.get(User, current_user_id)
    if not user:
        return jsonify({"error": "Utente non valido."}), 401

    now = utcnow_naive()
    RefreshToken.query.filter_by(user_id=user.id, revoked_at=None).update({"revoked_at": now})
    user.token_version += 1

    # --- AUDIT LOG: Registriamo il logout ---
    log = AuditLog(
        actor_user_id=user.id,
        action="LOGOUT",
        entity_type="User",
        entity_id=user.id
    )
    db.session.add(log)
    db.session.commit()

    return jsonify({"message": "Logout effettuato con successo."}), 200


# =====================================================================
# 2. GESTIONE DISPOSITIVI (ASSETS)
# =====================================================================

@api_bp.route('/assets', methods=['GET'])
@jwt_required()
def get_assets():
    # Restituisce i dispositivi in base al ruolo dell'utente
    current_user_id = get_jwt_identity()
    role = get_jwt().get("role")

    if role == "admin":
        query = Asset.query  # L'admin vede tutto
    else:
        user = db.session.get(User, current_user_id)
        if not user:
            return jsonify({"msg": "Utente non valido"}), 401
        query = Asset.query.filter(Asset.assigned_to == user.username)  # Il dipendente vede solo i suoi

    assets = query.order_by(Asset.id).all()
    return jsonify([a.to_dict() for a in assets]), 200

@api_bp.route('/assets', methods=['POST'])
@jwt_required()
def create_asset():
    # Crea un nuovo dispositivo. Se il seriale manca, genera una notifica per l'Admin
    data = request.get_json()
    current_user_id = int(get_jwt_identity())
    role = get_jwt().get("role")

    if not data or not data.get('name') or not data.get('asset_type') or not data.get('model'):
        return jsonify({"error": "Nome, tipo e modello sono obbligatori."}), 400

    # Risoluzione dell'utente assegnatario (relazione su assigned_user_id + username in assigned_to)
    target_user = None
    if role == 'admin':
        if data.get('assigned_user_id'):
            target_user = db.session.get(User, int(data['assigned_user_id']))
            if not target_user:
                return jsonify({"error": "Utente assegnatario non trovato."}), 404
        elif data.get('assigned_to'):
            target_user = User.query.filter_by(username=data['assigned_to']).first()
            if not target_user:
                return jsonify({"error": "Utente assegnatario non trovato."}), 404
    else:
        target_user = db.session.get(User, current_user_id)
        if not target_user:
            return jsonify({"error": "Utente non valido."}), 401

    serial = data.get('serial_number')
    is_missing = bool(data.get('serial_missing', False) or not serial)

    if is_missing:
        serial = None
        stato_iniziale = "Da verificare"
    else:
        if Asset.query.filter_by(serial_number=serial).first():
            return jsonify({"error": "Seriale già esistente."}), 409
        stato_iniziale = data.get('status', 'In uso')

    nuovo_asset = Asset(
        name=data['name'],
        # Usiamo uuid per evitare duplicati di tag anche per creazioni nello stesso secondo
        asset_tag=f"ASSET-{uuid.uuid4().hex[:8].upper()}",
        serial_number=serial,
        serial_missing=is_missing,
        asset_type=data['asset_type'],
        brand=data.get('brand'),
        model=data['model'],
        status=stato_iniziale,
        assigned_user_id=target_user.id if target_user else None,
        assigned_to=target_user.username if target_user else None
    )
    db.session.add(nuovo_asset)
    db.session.commit()

    # Notifica automatica per seriale mancante
    if is_missing:
        nuova_notifica = Notification(
            type="Seriale Mancante",
            message=f"Il dispositivo {nuovo_asset.name} è stato inserito senza seriale.",
            priority="alta",
            asset_id=nuovo_asset.id,
            user_id=current_user_id,
            status="aperta"
        )
        db.session.add(nuova_notifica)
        db.session.commit()

    # --- AUDIT LOG: Registriamo la creazione del dispositivo ---
    log = AuditLog(
        actor_user_id=current_user_id,
        action="CREATE_ASSET",
        entity_type="Asset",
        entity_id=nuovo_asset.id,
        after_json=json.dumps({
            "name": nuovo_asset.name,
            "brand": nuovo_asset.brand,
            "serial": nuovo_asset.serial_number,
            "serial_missing": nuovo_asset.serial_missing,
            "assigned_to": nuovo_asset.assigned_to
        })
    )
    db.session.add(log)
    db.session.commit()

    return jsonify({"message": "Dispositivo aggiunto!", "id": nuovo_asset.id}), 201


@api_bp.route('/assets/<int:asset_id>', methods=['PUT'])
@jwt_required()
def update_asset(asset_id):
    # Modifica un dispositivo esistente; se l'Admin inserisce il seriale, chiude la notifica aperta
    data = request.get_json()
    asset = db.session.get(Asset, asset_id)
    if not asset:
        return jsonify({"error": "Dispositivo non trovato"}), 404

    role = get_jwt().get("role")
    current_user_id = int(get_jwt_identity())
    current_user = db.session.get(User, current_user_id)
    if not current_user:
        return jsonify({"error": "Utente non valido"}), 401

    # Il dipendente può modificare solo i dispositivi assegnati a sé stesso
    is_owner = (asset.assigned_user_id == current_user.id) or (asset.assigned_to == current_user.username)
    if role != 'admin' and not is_owner:
        return jsonify({"error": "Non hai i permessi"}), 403

    # Aggiornamento dei campi descrittivi (solo se presenti nel payload)
    if 'name' in data:
        asset.name = data['name']
    if 'asset_type' in data:
        asset.asset_type = data['asset_type']
    if 'brand' in data:
        asset.brand = data['brand']
    if 'model' in data:
        asset.model = data['model']

    # Gestione presenza o assenza del numero seriale
    if data.get('serial_missing') or not data.get('serial_number'):
        asset.serial_number = None
        asset.serial_missing = True
        asset.status = "Da verificare"
    else:
        asset.serial_number = data['serial_number']
        asset.serial_missing = False
        asset.status = data.get('status', 'In uso')

        # Risoluzione automatica della notifica aperta quando l'Admin inserisce il seriale
        if role == 'admin':
            notifica = Notification.query.filter_by(asset_id=asset.id, status="aperta").first()
            if notifica:
                notifica.mark_as_resolved(current_user)

    db.session.commit()

    # --- AUDIT LOG: Registriamo la modifica del dispositivo ---
    log = AuditLog(
        actor_user_id=current_user_id,
        action="UPDATE_ASSET",
        entity_type="Asset",
        entity_id=asset.id,
        after_json=json.dumps({
            "name": asset.name,
            "brand": asset.brand,
            "serial": asset.serial_number,
            "serial_missing": asset.serial_missing,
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
    # Restituisce tutte le notifiche, ordinate dalla più recente
    notifiche = Notification.query.order_by(Notification.created_at.desc()).all()
    return jsonify([n.to_dict() for n in notifiche]), 200


@api_bp.route('/notifications/<int:notif_id>/resolve', methods=['PUT'])
@admin_required
def resolve_notification(notif_id):
    # Segna una notifica come risolta manualmente dall'Admin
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
    # Restituisce gli ultimi 100 log, ordinati dal più recente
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
    # Importa dispositivi in blocco da file .xlsx, .csv o .ods
    if 'file' not in request.files:
        return jsonify({"error": "Nessun file"}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "Nessun file selezionato"}), 400

    # Controlla la dimensione del file (max 5 MB)
    file.seek(0, 2)
    file_size = file.tell()
    file.seek(0)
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
            
            target_user = User.query.filter_by(username=assigned_to).first() if assigned_to else None

            nuovo_asset = Asset(
                name=name,
                asset_tag=f"ASSET-IMP-{uuid.uuid4().hex[:8].upper()}",
                serial_number=serial,
                serial_missing=(serial is None),
                asset_type=asset_type,
                model=model,
                status="Da verificare" if not serial else status,
                assigned_user_id=target_user.id if target_user else None,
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
    # Esporta l'intero inventario nei formati pdf, csv, ods o xlsx (predefinito)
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

        log = AuditLog(
            actor_user_id=int(get_jwt_identity()),
            action="EXPORT_ASSETS",
            entity_type="Asset",
            after_json=json.dumps({"format": "pdf"})
        )
        db.session.add(log)
        db.session.commit()

        return send_file(
            output,
            mimetype='application/pdf',
            as_attachment=True,
            download_name='inventario_nexus.pdf'
        )

    # --- CSV ---
    elif formato == 'csv':
        df = pd.DataFrame(data, columns=headers)
        df.to_csv(output, index=False, encoding='utf-8-sig')
        output.seek(0)

        log = AuditLog(
            actor_user_id=int(get_jwt_identity()),
            action="EXPORT_ASSETS",
            entity_type="Asset",
            after_json=json.dumps({"format": "csv"})
        )
        db.session.add(log)
        db.session.commit()

        return send_file(
            output,
            mimetype='text/csv',
            as_attachment=True,
            download_name='inventario_nexus.csv'
        )

    # --- ODS (LibreOffice) ---
    elif formato == 'ods':
        df = pd.DataFrame(data, columns=headers)
        df.to_excel(output, index=False, engine='odf')
        output.seek(0)

        log = AuditLog(
            actor_user_id=int(get_jwt_identity()),
            action="EXPORT_ASSETS",
            entity_type="Asset",
            after_json=json.dumps({"format": "ods"})
        )
        db.session.add(log)
        db.session.commit()

        return send_file(
            output,
            mimetype='application/vnd.oasis.opendocument.spreadsheet',
            as_attachment=True,
            download_name='inventario_nexus.ods'
        )

    # --- EXCEL (.xlsx) ---
    else:
        df = pd.DataFrame(data, columns=headers)
        df.to_excel(output, index=False, engine='openpyxl')
        output.seek(0)

        log = AuditLog(
            actor_user_id=int(get_jwt_identity()),
            action="EXPORT_ASSETS",
            entity_type="Asset",
            after_json=json.dumps({"format": "xlsx"})
        )
        db.session.add(log)
        db.session.commit()

        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name='inventario_nexus.xlsx'
        )