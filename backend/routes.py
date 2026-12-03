# backend/routes.py

# --- IMPORT DELLE LIBRERIE ---
import hashlib
import json  # Per salvare i dettagli dell'audit log in formato JSON
import secrets
import uuid  # Per generare asset_tag univoci
from datetime import datetime, timedelta
from io import BytesIO

import pandas as pd
from flask import Blueprint, current_app, jsonify, request, send_file
from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
    get_jti,
    get_jwt,
    get_jwt_identity,
    jwt_required,
    set_access_cookies,
    set_refresh_cookies,
    unset_jwt_cookies,
    verify_jwt_in_request,
)

# Eccezioni specifiche emesse da Flask-JWT-Extended e PyJWT (evita except Exception generico)
from flask_jwt_extended.exceptions import JWTExtendedException
from jwt.exceptions import PyJWTError

# --- IMPORT PER LA GENERAZIONE DEL PDF ---
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
from sqlalchemy import func, or_, text

# --- IMPORT INTERNI DEL PROGETTO ---
from database import db
from extensions import limiter
from models import (
    ActivationToken,
    Asset,
    AuditLog,
    Notification,
    RefreshToken,
    User,
    utcnow_naive,
)
from security import (
    admin_required,
    hash_password,
    validate_password_strength,
    verify_password,
)

# Creazione del Blueprint per raggruppare tutte le rotte API
api_bp = Blueprint('api', __name__)

# Stati ammessi per i dispositivi (coerenti con interfaccia e regole di inventario)
ALLOWED_ASSET_STATUSES = {'In uso', 'In magazzino', 'In riparazione', 'Dismesso', 'Da verificare'}

# Tipologie consentite per le richieste inviate direttamente dai dipendenti su POST /notifications
ALLOWED_USER_NOTIFICATION_TYPES = {'Cambio Credenziali', 'Richiesta Dispositivo', 'Richiesta Riparazione'}


@api_bp.before_request
def enforce_password_change():
    # Middleware eseguito prima di ogni rotta del Blueprint API:
    # se l'utente autenticato ha must_change_password=True, blocca l'uso dell'app
    # finché non completa il cambio password su /auth/change-password.
    exempt_endpoints = {
        'api.login',
        'api.activate_account',
        'api.forgot_password',
        'api.change_password_route',
        'api.logout_route',
        'api.health_check',
    }
    if not request.endpoint or request.endpoint in exempt_endpoints:
        return None

    try:
        # Verifica opzionale: se il token manca o è invalido ci pensano i decoratori della rotta (401)
        jwt_data = verify_jwt_in_request(optional=True)
    # Ignoriamo solo errori JWT (a rispondere 401 penserà il decoratore della rotta protetta)
    except (JWTExtendedException, PyJWTError, ValueError, TypeError):
        return None

    if jwt_data:
        user_id = get_jwt_identity()
        user = db.session.get(User, int(user_id))
        if user and user.must_change_password:
            return jsonify({
                "error": "Cambio password obbligatorio al primo accesso prima di usare l'applicazione.",
                "must_change_password": True
            }), 403

    return None


def _issue_tokens_for_user(user):
    # Funzione helper interna: genera la coppia access_token + refresh_token includendo ruolo e token_version,
    # e salva il refresh token nel DB (solo hash e jti).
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


def _is_cookie_auth_request(data=None, explicit_only=False):
    # Determina se la risposta deve impostare cookie HttpOnly anziché restituire i token nel JSON.
    # Su /login controlla solo l'opt-in esplicito (use_cookies / X-Auth-Transport), così n8n e Bearer restano intatti.
    if data and data.get('use_cookies') is True:
        return True
    if request.headers.get('X-Auth-Transport', '').lower() == 'cookie':
        return True
    if explicit_only:
        return False
    auth_header = request.headers.get('Authorization', '')
    if auth_header.startswith('Bearer '):
        return False
    return bool(
        request.cookies.get('access_token_cookie')
        or request.cookies.get('refresh_token_cookie')
    )


def _audit_json(payload):
    # Serializza i dettagli dell'AuditLog applicando prima la redazione PII (Art. 5(1)(c) GDPR)
    if payload is None:
        return None
    return json.dumps(AuditLog.redact_pii(payload))


def _parse_warranty_until(raw_value):
    if raw_value is None or (isinstance(raw_value, str) and not raw_value.strip()):
        return None
    if isinstance(raw_value, str):
        cleaned = raw_value.strip()
        if 'T' in cleaned:
            cleaned = cleaned.split('T', 1)[0]
        return datetime.strptime(cleaned, "%Y-%m-%d")
    raise ValueError("Formato data garanzia non valido (atteso YYYY-MM-DD).")


def _build_gdpr_export_data(user):
    # Raccoglie tutti i dati personali e operativi associati all'utente (Art. 15 e 20 GDPR)
    assets = Asset.query.filter(
        (Asset.assigned_user_id == user.id) | (Asset.assigned_to == user.username)
    ).order_by(Asset.id).all()

    notifications = Notification.query.filter_by(user_id=user.id).order_by(Notification.id).all()

    logs = AuditLog.query.filter_by(actor_user_id=user.id).order_by(
        AuditLog.timestamp.desc(), AuditLog.id.desc()
    ).all()

    return {
        "exported_at": utcnow_naive().isoformat(),
        "profile": {
            "id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "email": user.email,
            "role": user.role,
            "is_active": user.is_active,
            "created_at": user.created_at.isoformat() if user.created_at else None,
            "must_change_password": user.must_change_password,
            "gdpr_erased_at": user.gdpr_erased_at.isoformat() if user.gdpr_erased_at else None,
        },
        "assigned_assets": [a.to_dict() for a in assets],
        "notifications_created": [n.to_dict() for n in notifications],
        "audit_logs": [
            {
                "id": log.id,
                "action": log.action,
                "entity_type": log.entity_type,
                "entity_id": log.entity_id,
                "timestamp": log.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
            }
            for log in logs
        ],
    }


def _export_gdpr_pdf(export_data):
    # Genera un file PDF leggibile con i dati personali esportati (portabilità GDPR)
    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4)
    styles = getSampleStyleSheet()
    elements = []

    profile = export_data["profile"]
    elements.append(Paragraph("<b>Nexus - Esportazione Dati Personali (GDPR Art. 15/20)</b>", styles['Title']))
    elements.append(Paragraph(f"Data export: {export_data['exported_at']}", styles['Normal']))

    profile_rows = [
        ["Campo", "Valore"],
        ["ID Utente", str(profile["id"])],
        ["Username", str(profile["username"])],
        ["Nome Completo", str(profile["full_name"])],
        ["Email", str(profile["email"])],
        ["Ruolo", str(profile["role"])],
        ["Account Attivo", "Si" if profile["is_active"] else "No"],
        ["Dispositivi Assegnati", str(len(export_data["assigned_assets"]))],
        ["Notifiche Inviate", str(len(export_data["notifications_created"]))],
        ["Eventi Audit", str(len(export_data["audit_logs"]))],
    ]
    table = Table(profile_rows, colWidths=[160, 320])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#9B72CF')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
    ]))
    elements.append(table)
    doc.build(elements)
    output.seek(0)

    return send_file(
        output,
        mimetype='application/pdf',
        as_attachment=True,
        download_name=f"gdpr_export_{profile['username']}.pdf"
    )


# Endpoint leggero di healthcheck per Kubernetes/Docker (verifica risposta Flask e connessione MySQL)
@api_bp.route('/health', methods=['GET'])
def health_check():
    try:
        # Esegue una query minimale su MySQL per confermare che il database sia raggiungibile
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "ok", "database": "connected"}), 200
    # Catch intenzionale su healthcheck: qualsiasi errore DB deve restituire 503 Service Unavailable
    except Exception as e:  # noqa: BLE001
        return jsonify({"status": "error", "database": f"{e!s}"}), 503


# =====================================================================
# 1. AUTENTICAZIONE E GESTIONE UTENTI
# =====================================================================

@api_bp.route('/login', methods=['POST'])
@limiter.limit("5 per minute")
def login():
    # Endpoint per il login.
    # Se riceve use_cookies=true (browser), imposta i cookie HttpOnly senza esporre i token nel JSON;
    # altrimenti restituisce access_token e refresh_token nel body per client API / n8n.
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

    if _is_cookie_auth_request(data, explicit_only=True):
        resp = jsonify({
            "message": "Login effettuato",
            "auth_mode": "cookies",
            "username": user.username,
            "full_name": user.full_name,
            "role": user.role,
            "must_change_password": user.must_change_password
        })
        set_access_cookies(resp, access_token)
        set_refresh_cookies(resp, refresh_token)
        return resp, 200

    return jsonify({
        "message": "Login effettuato",
        "access_token": access_token,
        "refresh_token": refresh_token,
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role,
        "must_change_password": user.must_change_password
    }), 200


@api_bp.route('/auth/me', methods=['GET'])
@jwt_required()
def auth_me():
    # Restituisce i dati anagrafici dell'utente autenticato (utile per verifiche di sessione con cookie HttpOnly)
    user = db.session.get(User, int(get_jwt_identity()))
    if not user or not user.is_active:
        return jsonify({"error": "Utente non valido o disattivato."}), 401

    return jsonify({
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role,
        "must_change_password": user.must_change_password
    }), 200


@api_bp.route('/auth/forgot-password', methods=['POST'])
@limiter.limit("5 per minute")
def forgot_password():
    # Endpoint pubblico per segnalare all'amministratore uno smarrimento password.
    # Mantiene la protezione anti-enumerazione rispondendo sempre 200 con messaggio generico.
    data = request.get_json(silent=True) or {}
    identifier = (data.get('username') or '').strip()
    reason = (data.get('reason') or '').strip()[:180]

    if not identifier:
        return jsonify({"error": "Inserisci username o email."}), 400

    user = User.query.filter(
        or_(User.username == identifier, User.email == identifier)
    ).first()

    if user and user.gdpr_erased_at is None:
        # Evita di creare notifiche duplicate se ne esiste già una aperta per questo utente
        existing = Notification.query.filter_by(
            user_id=user.id,
            type="Recupero Password",
            status="aperta"
        ).first()

        if not existing:
            msg = f"Richiesta recupero password per {user.username}"
            if reason:
                msg = f"{msg}: {reason}"

            db.session.add(Notification(
                type="Recupero Password",
                message=msg[:255],
                priority="alta",
                asset_id=None,
                user_id=user.id,
                status="aperta"
            ))
            db.session.add(AuditLog(
                actor_user_id=user.id,
                action="FORGOT_PASSWORD_REQUEST",
                entity_type="User",
                entity_id=user.id,
                after_json=_audit_json({"user_id": user.id})
            ))
            db.session.commit()

    return jsonify({
        "message": "Richiesta inviata. Se l'utenza esiste, l'amministratore gestirà il reset."
    }), 200


@api_bp.route('/users', methods=['GET'])
@admin_required
def get_users():
    # Restituisce la lista utenti (solo Admin, senza password) con filtri e paginazione opzionali
    query = User.query

    # Filtro testuale su username, nome completo o email
    q = request.args.get('q', '').strip()
    if q:
        like_q = f"%{q}%"
        query = query.filter(
            or_(
                User.username.ilike(like_q),
                User.full_name.ilike(like_q),
                User.email.ilike(like_q),
            )
        )

    # Filtro opzionale per ruolo ('admin' o 'dipendente')
    role_filter = request.args.get('role', '').strip()
    if role_filter:
        query = query.filter(User.role == role_filter)

    # Filtro opzionale per stato account attivo/disattivato
    active_filter = request.args.get('is_active', '').strip().lower()
    if active_filter in ('true', '1'):
        query = query.filter(User.is_active.is_(True))
    elif active_filter in ('false', '0'):
        query = query.filter(User.is_active.is_(False))

    # Query aggregata per contare i dispositivi assegnati a ciascun utente senza query N+1
    counts_by_user_id = dict(
        db.session.query(Asset.assigned_user_id, func.count(Asset.id))
        .filter(Asset.assigned_user_id.isnot(None))
        .group_by(Asset.assigned_user_id)
        .all()
    )

    def _serialize_user(u):
        return {
            "id": u.id,
            "username": u.username,
            "full_name": u.full_name,
            "email": u.email,
            "role": u.role,
            "is_active": u.is_active,
            "must_change_password": u.must_change_password,
            "gdpr_erased_at": u.gdpr_erased_at.isoformat() if u.gdpr_erased_at else None,
            "devices_count": counts_by_user_id.get(u.id, 0)
        }

    # Se viene passata la paginazione (?page=1&per_page=20), restituisce oggetto paginato
    if 'page' in request.args or 'per_page' in request.args:
        page = max(1, request.args.get('page', default=1, type=int))
        per_page = min(100, max(1, request.args.get('per_page', default=20, type=int)))
        pagination = query.order_by(User.id).paginate(page=page, per_page=per_page, error_out=False)
        return jsonify({
            "items": [_serialize_user(u) for u in pagination.items],
            "page": pagination.page,
            "per_page": pagination.per_page,
            "total": pagination.total,
            "pages": pagination.pages
        }), 200

    users = query.order_by(User.id).all()
    return jsonify([_serialize_user(u) for u in users]), 200


@api_bp.route('/users', methods=['POST'])
@admin_required
def create_user():
    # Crea un nuovo utente (inizialmente disattivato e senza password).
    # Valida il ruolo consentito ('admin' o 'dipendente') e genera un codice monouso.
    data = request.get_json()

    if not data or not data.get('username') or not data.get('email') or not data.get('full_name'):
        return jsonify({"error": "Dati obbligatori mancanti."}), 400

    # Validazione esplicita del ruolo ammesso
    allowed_roles = {'admin', 'dipendente'}
    role = data.get('role', 'dipendente')
    if role not in allowed_roles:
        return jsonify({"error": "Ruolo non valido. Valori ammessi: admin, dipendente."}), 400

    if User.query.filter_by(username=data['username']).first():
        return jsonify({"error": "Username già in uso."}), 409
    if User.query.filter_by(email=data['email']).first():
        return jsonify({"error": "Email già associata."}), 409

    nuovo_utente = User(
        username=data['username'],
        email=data['email'],
        full_name=data['full_name'],
        role=role,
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
        after_json=_audit_json({"username": nuovo_utente.username, "role": nuovo_utente.role})
    )
    db.session.add(log)
    db.session.commit()

    return jsonify({
        "message": "Utente creato! Comunicagli il codice di attivazione. ATTENZIONE! Questo codice lo vedrai solo ora!",
        "id": nuovo_utente.id,
        "activation_code": codice_in_chiaro
    }), 201


@api_bp.route('/users/<int:user_id>/assets', methods=['GET'])
@admin_required
def get_user_assets(user_id):
    # Restituisce tutti i dispositivi associati a uno specifico utente (vista Admin)
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "Utente non trovato."}), 404

    assets = Asset.query.filter(
        (Asset.assigned_user_id == user.id) | (Asset.assigned_to == user.username)
    ).order_by(Asset.id).all()

    return jsonify([a.to_dict() for a in assets]), 200


@api_bp.route('/users/<int:user_id>/deactivate', methods=['PATCH'])
@api_bp.route('/users/<int:user_id>', methods=['DELETE'])
@admin_required
def deactivate_user(user_id):
    # Gestisce la rimozione di un utente tramite disattivazione logica (mai delete fisica) preservando lo storico.
    # Se l'utente ha beni assegnati, richiede riassegnazione controllata ('reassign_to' o 'reassign_to_user_id')
    # oppure sgancio in magazzino ('unassign_assets': true).
    current_admin_id = int(get_jwt_identity())
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "Utente non trovato."}), 404

    if user.id == current_admin_id:
        return jsonify({"error": "Non puoi disattivare il tuo stesso account."}), 400

    if not user.is_active:
        return jsonify({"error": "L'utente è già disattivato."}), 400

    data = request.get_json(silent=True) or {}

    # Recupera gli eventuali dispositivi ancora assegnati a questo utente
    user_assets = Asset.query.filter(
        (Asset.assigned_user_id == user.id) | (Asset.assigned_to == user.username)
    ).all()

    reassign_user_id = data.get('reassign_to_user_id')
    reassign_username = data.get('reassign_to')
    unassign_assets = bool(data.get('unassign_assets', False))

    if user_assets:
        if reassign_user_id or reassign_username:
            # Riassegnazione controllata verso un altro utente attivo
            target_user = (
                db.session.get(User, int(reassign_user_id))
                if reassign_user_id
                else User.query.filter_by(username=reassign_username).first()
            )
            if not target_user:
                return jsonify({"error": "Utente destinatario per la riassegnazione non trovato."}), 404
            if not target_user.is_active or target_user.id == user.id:
                return jsonify({"error": "L'utente destinatario deve essere diverso e attivo."}), 400

            for asset in user_assets:
                before_asset = _audit_json({
                    "assigned_user_id": asset.assigned_user_id,
                    "assigned_to": asset.assigned_to
                })
                asset.assigned_user_id = target_user.id
                asset.assigned_to = target_user.username
                db.session.add(AuditLog(
                    actor_user_id=current_admin_id,
                    action="REASSIGN_ASSET",
                    entity_type="Asset",
                    entity_id=asset.id,
                    before_json=before_asset,
                    after_json=_audit_json({
                        "assigned_user_id": target_user.id,
                        "assigned_to": target_user.username
                    })
                ))
        elif unassign_assets:
            # Rientro controllato dei beni in magazzino
            for asset in user_assets:
                before_asset = _audit_json({
                    "assigned_user_id": asset.assigned_user_id,
                    "assigned_to": asset.assigned_to,
                    "status": asset.status
                })
                asset.assigned_user_id = None
                asset.assigned_to = None
                if asset.status == "In uso":
                    asset.status = "In magazzino"
                db.session.add(AuditLog(
                    actor_user_id=current_admin_id,
                    action="UNASSIGN_ASSET",
                    entity_type="Asset",
                    entity_id=asset.id,
                    before_json=before_asset,
                    after_json=_audit_json({
                        "assigned_user_id": None,
                        "assigned_to": None,
                        "status": asset.status
                    })
                ))
        else:
            # Blocca la disattivazione finché non viene scelta una destinazione per i beni
            return jsonify({
                "error": (
                    f"L'utente ha {len(user_assets)} dispositivi assegnati. "
                    "Specifica 'reassign_to' (o 'reassign_to_user_id') oppure 'unassign_assets': true."
                )
            }), 409

    now = utcnow_naive()
    before_user = _audit_json({"username": user.username, "is_active": user.is_active})

    # Disattivazione logica + revoca immediata di tutti i token e codici pendenti
    user.is_active = False
    user.token_version += 1
    RefreshToken.query.filter_by(user_id=user.id, revoked_at=None).update({"revoked_at": now})
    ActivationToken.query.filter_by(user_id=user.id, used_at=None).delete()

    # --- AUDIT LOG: Registriamo la disattivazione logica dell'utente ---
    db.session.add(AuditLog(
        actor_user_id=current_admin_id,
        action="DEACTIVATE_USER",
        entity_type="User",
        entity_id=user.id,
        before_json=before_user,
        after_json=_audit_json({
            "username": user.username,
            "is_active": False,
            "reassigned_assets_count": len(user_assets)
        })
    ))
    db.session.commit()

    return jsonify({
        "message": f"Utente {user.username} disattivato con successo.",
        "reassigned_assets_count": len(user_assets)
    }), 200


@api_bp.route('/users/me/gdpr-export', methods=['GET'])
@jwt_required()
def export_my_gdpr_data():
    # Consente a qualsiasi utente autenticato di esportare tutti i propri dati personali (Art. 15 e 20 GDPR)
    current_user_id = int(get_jwt_identity())
    user = db.session.get(User, current_user_id)
    if not user or not user.is_active:
        return jsonify({"error": "Utente non valido o disattivato."}), 401

    export_data = _build_gdpr_export_data(user)
    formato = request.args.get('format', 'json').strip().lower()

    db.session.add(AuditLog(
        actor_user_id=current_user_id,
        action="GDPR_EXPORT",
        entity_type="User",
        entity_id=user.id,
        after_json=_audit_json({"target_user_id": user.id, "format": formato})
    ))
    db.session.commit()

    if formato == 'pdf':
        return _export_gdpr_pdf(export_data)
    return jsonify(export_data), 200


@api_bp.route('/users/<int:user_id>/gdpr-export', methods=['GET'])
@admin_required
def export_user_gdpr_data(user_id):
    # Consente all'Admin di esportare i dati personali di uno specifico utente (Art. 15 e 20 GDPR)
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "Utente non trovato."}), 404

    current_admin_id = int(get_jwt_identity())
    export_data = _build_gdpr_export_data(user)
    formato = request.args.get('format', 'json').strip().lower()

    db.session.add(AuditLog(
        actor_user_id=current_admin_id,
        action="GDPR_EXPORT",
        entity_type="User",
        entity_id=user.id,
        after_json=_audit_json({"target_user_id": user.id, "format": formato})
    ))
    db.session.commit()

    if formato == 'pdf':
        return _export_gdpr_pdf(export_data)
    return jsonify(export_data), 200


@api_bp.route('/users/<int:user_id>/gdpr-erase', methods=['DELETE'])
@admin_required
def gdpr_erase_user(user_id):
    # Anonimizzazione definitiva dei dati personali dell'utente (Art. 17 GDPR - Diritto all'oblio),
    # riservata all'Admin: prima recupera/riassegna eventuali dispositivi aziendali,
    # poi sostituisce i dati identificativi mantenendo l'integrità referenziale e l'immutabilità di AuditLog.
    current_admin_id = int(get_jwt_identity())
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "Utente non trovato."}), 404

    if user.id == current_admin_id:
        return jsonify({"error": "Non puoi anonimizzare il tuo stesso account."}), 400

    if user.gdpr_erased_at is not None:
        return jsonify({"error": "L'utente è già stato anonimizzato secondo il GDPR."}), 400

    data = request.get_json(silent=True) or {}
    user_assets = Asset.query.filter(
        (Asset.assigned_user_id == user.id) | (Asset.assigned_to == user.username)
    ).all()

    reassign_user_id = data.get('reassign_to_user_id')
    reassign_username = data.get('reassign_to')
    unassign_assets = bool(data.get('unassign_assets', False))

    if user_assets:
        if reassign_user_id or reassign_username:
            target_user = (
                db.session.get(User, int(reassign_user_id))
                if reassign_user_id
                else User.query.filter_by(username=reassign_username).first()
            )
            if not target_user:
                return jsonify({"error": "Utente destinatario per la riassegnazione non trovato."}), 404
            if not target_user.is_active or target_user.id == user.id:
                return jsonify({"error": "L'utente destinatario deve essere diverso e attivo."}), 400

            for asset in user_assets:
                before_asset = _audit_json({
                    "assigned_user_id": asset.assigned_user_id,
                    "status": asset.status
                })
                asset.assigned_user_id = target_user.id
                asset.assigned_to = target_user.username
                db.session.add(AuditLog(
                    actor_user_id=current_admin_id,
                    action="REASSIGN_ASSET",
                    entity_type="Asset",
                    entity_id=asset.id,
                    before_json=before_asset,
                    after_json=_audit_json({
                        "assigned_user_id": target_user.id,
                        "assigned_to": target_user.username
                    })
                ))
        elif unassign_assets:
            for asset in user_assets:
                before_asset = _audit_json({
                    "assigned_user_id": asset.assigned_user_id,
                    "status": asset.status
                })
                asset.assigned_user_id = None
                asset.assigned_to = None
                if asset.status == "In uso":
                    asset.status = "In magazzino"
                db.session.add(AuditLog(
                    actor_user_id=current_admin_id,
                    action="UNASSIGN_ASSET",
                    entity_type="Asset",
                    entity_id=asset.id,
                    before_json=before_asset,
                    after_json=_audit_json({
                        "assigned_user_id": None,
                        "assigned_to": None,
                        "status": asset.status
                    })
                ))
        else:
            return jsonify({
                "error": (
                    f"L'utente ha {len(user_assets)} dispositivi assegnati. "
                    "Specifica 'reassign_to' (o 'reassign_to_user_id') oppure 'unassign_assets': true."
                )
            }), 409

    now = utcnow_naive()
    user.username = f"deleted_user_{user.id}"
    user.email = f"deleted_{user.id}@anonymized.local"
    user.full_name = "Utente Rimosso"
    user.password_hash = None
    user.is_active = False
    user.must_change_password = False
    user.gdpr_erased_at = now
    user.token_version += 1

    RefreshToken.query.filter_by(user_id=user.id, revoked_at=None).update({"revoked_at": now})
    ActivationToken.query.filter_by(user_id=user.id).delete()

    # Rimuove eventuali testi con riferimenti personali dalle notifiche account create dall'utente
    personal_notifs = Notification.query.filter(
        Notification.user_id == user.id,
        Notification.type.in_(("Recupero Password", "Cambio Credenziali"))
    ).all()
    for notif in personal_notifs:
        notif.message = f"[{notif.type}] Dati utente anonimizzati (GDPR)"

    db.session.add(AuditLog(
        actor_user_id=current_admin_id,
        action="GDPR_ERASE",
        entity_type="User",
        entity_id=user.id,
        after_json=_audit_json({
            "erased_user_id": user.id,
            "reassigned_assets_count": len(user_assets)
        })
    ))
    db.session.commit()

    return jsonify({
        "message": f"Dati personali utente anonimizzati secondo il GDPR ({user.username}).",
        "anonymized_username": user.username,
        "reassigned_assets_count": len(user_assets)
    }), 200


@api_bp.route('/users/<int:user_id>/reset', methods=['POST'])
@admin_required
def reset_user_password(user_id):
    # L'Admin forza il reset della password: revoca ogni sessione attiva e richiede nuova attivazione
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "Utente non trovato"}), 404

    if user.gdpr_erased_at is not None:
        return jsonify({"error": "Impossibile resettare un utente già anonimizzato (GDPR)."}), 400

    now = utcnow_naive()
    before_state = _audit_json({"is_active": user.is_active})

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
        after_json=_audit_json({"username": user.username, "is_active": False, "status": "resetted"})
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
    # Attiva l'account usando il codice temporaneo monouso e imposta la password personale.
    # Verifica la robustezza della password lato server prima di salvare l'hash Argon2id.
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
    # Rinnova l'access_token usando un refresh_token valido (cookie HttpOnly o header Bearer).
    # Applica la refresh token rotation: il vecchio refresh token viene revocato subito e ne viene emesso uno nuovo.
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

    data = request.get_json(silent=True) or {}
    if _is_cookie_auth_request(data):
        resp = jsonify({
            "message": "Sessione rinnovata",
            "auth_mode": "cookies"
        })
        set_access_cookies(resp, new_access)
        set_refresh_cookies(resp, new_refresh)
        return resp, 200

    return jsonify({
        "access_token": new_access,
        "refresh_token": new_refresh
    }), 200


@api_bp.route('/auth/logout', methods=['POST'])
@jwt_required(verify_type=False)
def logout_route():
    # Effettua il logout lato server: accetta sia cookie HttpOnly sia header Bearer,
    # revoca tutti i refresh token attivi dell'utente, incrementa token_version
    # ed elimina eventuali cookie JWT nel browser.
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

    resp = jsonify({"message": "Logout effettuato con successo."})
    unset_jwt_cookies(resp)
    return resp, 200


@api_bp.route('/auth/change-password', methods=['POST'])
@jwt_required()
@limiter.limit("10 per minute")
def change_password_route():
    # Permette all'utente autenticato di cambiare la propria password
    # (obbligatorio al primo accesso per l'admin iniziale con must_change_password=True).
    # Revoca tutti i vecchi token ed emette una nuova coppia valida (in cookie HttpOnly o JSON).
    data = request.get_json() or {}
    current_password = data.get('current_password') or data.get('old_password')
    new_password = data.get('new_password')

    if not current_password or not new_password:
        return jsonify({"error": "Inserisci la password attuale e la nuova password."}), 400

    current_user_id = int(get_jwt_identity())
    user = db.session.get(User, current_user_id)
    if not user or not user.is_active:
        return jsonify({"error": "Utente non valido o disattivato."}), 401

    # Verifica che la password attuale corrisponda all'hash salvato
    if not verify_password(user.password_hash, current_password):
        return jsonify({"error": "Password attuale non corretta."}), 401

    # Impedisce di reimpostare la stessa identica password
    if verify_password(user.password_hash, new_password):
        return jsonify({"error": "La nuova password deve essere diversa da quella attuale."}), 400

    # Controllo robustezza della nuova password
    is_strong, pwd_error = validate_password_strength(new_password)
    if not is_strong:
        return jsonify({"error": pwd_error}), 400

    now = utcnow_naive()
    before_state = _audit_json({"must_change_password": user.must_change_password})

    # Aggiorna password, sblocca must_change_password e revoca tutte le sessioni precedenti
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    user.password_changed_at = now
    user.token_version += 1
    RefreshToken.query.filter_by(user_id=user.id, revoked_at=None).update({"revoked_at": now})

    # Emette nuovi token già aggiornati con il nuovo token_version
    new_access, new_refresh = _issue_tokens_for_user(user)

    # --- AUDIT LOG: Registriamo il cambio password ---
    log = AuditLog(
        actor_user_id=user.id,
        action="CHANGE_PASSWORD",
        entity_type="User",
        entity_id=user.id,
        before_json=before_state,
        after_json=_audit_json({"must_change_password": False})
    )
    db.session.add(log)
    db.session.commit()

    if _is_cookie_auth_request(data):
        resp = jsonify({
            "message": "Password aggiornata con successo.",
            "auth_mode": "cookies",
            "must_change_password": False
        })
        set_access_cookies(resp, new_access)
        set_refresh_cookies(resp, new_refresh)
        return resp, 200

    return jsonify({
        "message": "Password aggiornata con successo.",
        "access_token": new_access,
        "refresh_token": new_refresh,
        "must_change_password": False
    }), 200


# =====================================================================
# 2. GESTIONE DISPOSITIVI (ASSETS)
# =====================================================================

@api_bp.route('/assets', methods=['GET'])
@jwt_required()
def get_assets():
    # Restituisce i dispositivi visibili all'utente loggato (tutti per Admin, solo propri per Dipendente).
    # Supporta ricerca testuale (q), filtri per categoria/modello/seriale/stato/garanzia/assegnatario
    # e paginazione opzionale (?page=1&per_page=20).
    current_user_id = int(get_jwt_identity())
    role = get_jwt().get("role")

    if role == "admin":
        query = Asset.query.outerjoin(User, Asset.assigned_user_id == User.id)
    else:
        user = db.session.get(User, current_user_id)
        if not user:
            return jsonify({"msg": "Utente non valido"}), 401
        # Il dipendente vede solo i dispositivi assegnati al suo ID o username
        query = Asset.query.outerjoin(User, Asset.assigned_user_id == User.id).filter(
            (Asset.assigned_user_id == user.id) | (Asset.assigned_to == user.username)
        )

    # Ricerca testuale libera su nome, categoria, produttore, modello, seriale, tag e assegnatario
    q = request.args.get('q', '').strip()
    if q:
        like_q = f"%{q}%"
        query = query.filter(
            or_(
                Asset.name.ilike(like_q),
                Asset.asset_type.ilike(like_q),
                Asset.brand.ilike(like_q),
                Asset.model.ilike(like_q),
                Asset.serial_number.ilike(like_q),
                Asset.asset_tag.ilike(like_q),
                Asset.assigned_to.ilike(like_q),
                User.full_name.ilike(like_q),
            )
        )

    # Filtri specifici per singolo campo
    asset_type = (request.args.get('asset_type') or request.args.get('category') or '').strip()
    if asset_type:
        query = query.filter(func.lower(Asset.asset_type) == asset_type.lower())

    model_filter = request.args.get('model', '').strip()
    if model_filter:
        query = query.filter(Asset.model.ilike(f"%{model_filter}%"))

    serial_filter = (request.args.get('serial_number') or request.args.get('serial') or '').strip()
    if serial_filter:
        query = query.filter(Asset.serial_number.ilike(f"%{serial_filter}%"))

    status_filter = request.args.get('status', '').strip()
    if status_filter:
        query = query.filter(func.lower(Asset.status) == status_filter.lower())

    serial_missing_filter = request.args.get('serial_missing', '').strip().lower()
    if serial_missing_filter in ('true', '1'):
        query = query.filter(Asset.serial_missing.is_(True))
    elif serial_missing_filter in ('false', '0'):
        query = query.filter(Asset.serial_missing.is_(False))

    warranty_filter = request.args.get('warranty', '').strip().lower()
    if warranty_filter:
        today_start = utcnow_naive().replace(hour=0, minute=0, second=0, microsecond=0)
        if warranty_filter == 'valid':
            query = query.filter(Asset.warranty_until.isnot(None), Asset.warranty_until >= today_start)
        elif warranty_filter == 'expired':
            query = query.filter(Asset.warranty_until.isnot(None), Asset.warranty_until < today_start)
        elif warranty_filter == 'none':
            query = query.filter(Asset.warranty_until.is_(None))

    # I filtri per assegnatario sono applicabili solo lato Admin
    if role == "admin":
        assigned_to = request.args.get('assigned_to', '').strip()
        if assigned_to:
            query = query.filter(Asset.assigned_to.ilike(f"%{assigned_to}%"))

        assigned_user_id = request.args.get('assigned_user_id', type=int)
        if assigned_user_id:
            query = query.filter(Asset.assigned_user_id == assigned_user_id)

    # Paginazione attiva quando richiesta esplicitamente con page o per_page
    if 'page' in request.args or 'per_page' in request.args:
        page = max(1, request.args.get('page', default=1, type=int))
        per_page = min(100, max(1, request.args.get('per_page', default=20, type=int)))
        pagination = query.order_by(Asset.id).paginate(page=page, per_page=per_page, error_out=False)
        return jsonify({
            "items": [a.to_dict() for a in pagination.items],
            "page": pagination.page,
            "per_page": pagination.per_page,
            "total": pagination.total,
            "pages": pagination.pages
        }), 200

    assets = query.order_by(Asset.id).all()
    return jsonify([a.to_dict() for a in assets]), 200


@api_bp.route('/assets/<int:asset_id>', methods=['GET'])
@jwt_required()
def get_asset_detail(asset_id):
    # Restituisce il dettaglio di un singolo dispositivo (admin tutto, dipendente solo se assegnatario)
    asset = db.session.get(Asset, asset_id)
    if not asset:
        return jsonify({"error": "Dispositivo non trovato"}), 404

    role = get_jwt().get("role")
    current_user_id = int(get_jwt_identity())
    current_user = db.session.get(User, current_user_id)
    if not current_user:
        return jsonify({"error": "Utente non valido"}), 401

    is_owner = (asset.assigned_user_id == current_user.id) or (asset.assigned_to == current_user.username)
    if role != 'admin' and not is_owner:
        return jsonify({"error": "Non hai i permessi"}), 403

    return jsonify(asset.to_dict()), 200


@api_bp.route('/assets', methods=['POST'])
@jwt_required()
def create_asset():
    # Crea un nuovo dispositivo. Se il seriale manca, genera una notifica per l'Admin.
    # Solo l'Admin può impostare la data di scadenza garanzia.
    data = request.get_json()
    current_user_id = int(get_jwt_identity())
    role = get_jwt().get("role")

    if not data or not data.get('name') or not data.get('asset_type') or not data.get('model'):
        return jsonify({"error": "Nome, tipo e modello sono obbligatori."}), 400

    if data.get('warranty_until') not in (None, '') and role != 'admin':
        return jsonify({"error": "Solo l'amministratore può impostare la garanzia."}), 403

    try:
        warranty_until = _parse_warranty_until(data.get('warranty_until')) if role == 'admin' else None
    except ValueError:
        return jsonify({"error": "Formato data garanzia non valido (atteso YYYY-MM-DD)."}), 400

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
    if isinstance(serial, str):
        serial = serial.strip() or None
    is_missing = bool(data.get('serial_missing', False) or not serial)

    if is_missing:
        serial = None
        stato_iniziale = "Da verificare"
    else:
        if Asset.query.filter_by(serial_number=serial).first():
            return jsonify({"error": "Seriale già esistente."}), 409
        stato_iniziale = data.get('status', 'In uso')
        # Verifica che lo stato iniziale rientri tra i valori ammessi
        if stato_iniziale not in ALLOWED_ASSET_STATUSES:
            return jsonify({"error": "Stato dispositivo non valido."}), 400

    nuovo_asset = Asset(
        name=data['name'],
        # Usiamo uuid per evitare duplicati di tag anche per creazioni nello stesso secondo
        asset_tag=f"ASSET-{uuid.uuid4().hex[:8].upper()}",
        serial_number=serial,
        serial_missing=is_missing,
        warranty_until=warranty_until,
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
        after_json=_audit_json(nuovo_asset.to_dict())
    )
    db.session.add(log)
    db.session.commit()

    return jsonify({"message": "Dispositivo aggiunto!", "id": nuovo_asset.id}), 201


@api_bp.route('/assets/<int:asset_id>', methods=['PUT'])
@jwt_required()
def update_asset(asset_id):
    # Modifica un dispositivo esistente con controllo duplicati seriale (409),
    # riassegnazione e garanzia riservate all'Admin, apertura notifica se il seriale viene rimosso
    # o se il dipendente segnala cessato utilizzo (stopped_using), risoluzione automatica
    # se il seriale viene inserito dall'Admin, e audit log completo (before/after).
    data = request.get_json() or {}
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

    # Snapshot dello stato precedente per l'Audit Log
    before_snapshot = asset.to_dict()
    reassigned = False

    # Gestione riassegnazione: consentita solo all'Admin
    if 'assigned_user_id' in data or 'assigned_to' in data:
        req_user_id = data.get('assigned_user_id')
        req_username = data.get('assigned_to')

        if role != 'admin':
            # Blocchiamo qualsiasi tentativo del dipendente di riassegnare a terzi o sganciare il bene
            changing_id = ('assigned_user_id' in data and req_user_id != current_user.id)
            changing_username = ('assigned_to' in data and req_username != current_user.username)
            if changing_id or changing_username:
                return jsonify({"error": "Non hai i permessi per riassegnare il dispositivo."}), 403
        else:
            if not req_user_id and not req_username:
                # Spostamento in magazzino (nessun assegnatario)
                if asset.assigned_user_id is not None or asset.assigned_to is not None:
                    reassigned = True
                asset.assigned_user_id = None
                asset.assigned_to = None
            else:
                target_user = (
                    db.session.get(User, int(req_user_id))
                    if req_user_id
                    else User.query.filter_by(username=req_username).first()
                )
                if not target_user:
                    return jsonify({"error": "Utente assegnatario non trovato."}), 404
                if not target_user.is_active:
                    return jsonify({"error": "Impossibile assegnare un dispositivo a un utente disattivato."}), 400
                if asset.assigned_user_id != target_user.id:
                    reassigned = True
                asset.assigned_user_id = target_user.id
                asset.assigned_to = target_user.username

    # Aggiornamento dei campi descrittivi (solo se presenti nel payload)
    if 'name' in data:
        asset.name = data['name']
    if 'asset_type' in data:
        asset.asset_type = data['asset_type']
    if 'brand' in data:
        asset.brand = data['brand']
    if 'model' in data:
        asset.model = data['model']
    if 'warranty_until' in data:
        if role != 'admin':
            return jsonify({"error": "Solo l'amministratore può impostare o modificare la garanzia."}), 403
        try:
            asset.warranty_until = _parse_warranty_until(data.get('warranty_until'))
        except ValueError:
            return jsonify({"error": "Formato data garanzia non valido (atteso YYYY-MM-DD)."}), 400

    # Gestione presenza, assenza e unicità del numero seriale
    raw_serial = data.get('serial_number')
    if isinstance(raw_serial, str):
        raw_serial = raw_serial.strip() or None

    if data.get('serial_missing') or not raw_serial:
        asset.serial_number = None
        asset.serial_missing = True
        asset.status = "Da verificare"

        # Se non esiste già una notifica aperta per questo dispositivo, la creiamo
        existing_notif = Notification.query.filter_by(
            asset_id=asset.id,
            type="Seriale Mancante",
            status="aperta"
        ).first()
        if not existing_notif:
            db.session.add(Notification(
                type="Seriale Mancante",
                message=f"Il dispositivo {asset.name} è senza seriale.",
                priority="alta",
                asset_id=asset.id,
                user_id=current_user_id,
                status="aperta"
            ))
    else:
        # Verifica che il nuovo stato rientri tra i valori ammessi
        new_status = data.get('status', 'In uso')
        if new_status not in ALLOWED_ASSET_STATUSES:
            return jsonify({"error": "Stato dispositivo non valido."}), 400

        # Controllo duplicati escludendo il dispositivo stesso
        duplicate = Asset.query.filter(
            Asset.serial_number == raw_serial,
            Asset.id != asset.id
        ).first()
        if duplicate:
            return jsonify({"error": "Seriale già esistente."}), 409

        asset.serial_number = raw_serial
        asset.serial_missing = False
        asset.status = new_status

        # Risoluzione automatica della notifica aperta per seriale mancante quando l'Admin inserisce il seriale
        if role == 'admin':
            notifica = Notification.query.filter_by(
                asset_id=asset.id,
                type="Seriale Mancante",
                status="aperta"
            ).first()
            if notifica:
                notifica.mark_as_resolved(current_user)

    # Se l'utente segnala che ha smesso di usare il dispositivo, apre notifica per l'Admin (senza duplicati)
    if bool(data.get('stopped_using', False)):
        existing_stop = Notification.query.filter_by(
            asset_id=asset.id,
            type="Cessato Utilizzo",
            status="aperta"
        ).first()
        if not existing_stop:
            msg_stop = f"L'utente {current_user.username} ha segnalato la fine utilizzo di {asset.name}."
            db.session.add(Notification(
                type="Cessato Utilizzo",
                message=msg_stop[:255],
                priority="normale",
                asset_id=asset.id,
                user_id=current_user_id,
                status="aperta"
            ))

    db.session.commit()
    after_snapshot = asset.to_dict()

    # --- AUDIT LOG: Registriamo modifica e/o riassegnazione con stato prima e dopo ---
    action_name = "REASSIGN_ASSET" if reassigned else "UPDATE_ASSET"
    db.session.add(AuditLog(
        actor_user_id=current_user_id,
        action=action_name,
        entity_type="Asset",
        entity_id=asset.id,
        before_json=_audit_json(before_snapshot),
        after_json=_audit_json(after_snapshot)
    ))
    db.session.commit()

    return jsonify({"message": "Dispositivo aggiornato!"}), 200


@api_bp.route('/assets/<int:asset_id>', methods=['DELETE'])
@admin_required
def delete_asset(asset_id):
    # Elimina definitivamente un dispositivo (solo Admin).
    # Pulisce eventuali notifiche collegate per rispettare i vincoli di Foreign Key
    # e conserva lo snapshot completo nell'AuditLog prima della cancellazione.
    asset = db.session.get(Asset, asset_id)
    if not asset:
        return jsonify({"error": "Dispositivo non trovato"}), 404

    current_user_id = int(get_jwt_identity())
    before_snapshot = asset.to_dict()

    # Rimuoviamo eventuali notifiche legate all'asset prima di eliminarlo
    Notification.query.filter_by(asset_id=asset.id).delete()
    db.session.delete(asset)

    # --- AUDIT LOG: Registriamo l'eliminazione preservando lo snapshot del bene ---
    db.session.add(AuditLog(
        actor_user_id=current_user_id,
        action="DELETE_ASSET",
        entity_type="Asset",
        entity_id=asset_id,
        before_json=_audit_json(before_snapshot),
        after_json=None
    ))
    db.session.commit()

    return jsonify({"message": "Dispositivo eliminato con successo."}), 200


# =====================================================================
# 3. NOTIFICHE
# =====================================================================

@api_bp.route('/notifications', methods=['GET'])
@admin_required
def get_notifications():
    # Restituisce le notifiche dalla più recente (con filtro opzionale per stato)
    query = Notification.query
    status_filter = request.args.get('status', '').strip()
    if status_filter:
        query = query.filter(Notification.status == status_filter)

    # Ordiniamo per data decrescente e poi per ID decrescente come spareggio
    # nel caso due notifiche vengano create nello stesso secondo
    notifiche = query.order_by(Notification.created_at.desc(), Notification.id.desc()).all()
    return jsonify([n.to_dict() for n in notifiche]), 200


@api_bp.route('/notifications', methods=['POST'])
@jwt_required()
def create_notification():
    # Consente a qualsiasi utente autenticato di inviare richieste controllate all'Admin
    # (solo tipi in whitelist: 'Cambio Credenziali', 'Richiesta Dispositivo', 'Richiesta Riparazione').
    data = request.get_json(silent=True) or {}
    notif_type = (data.get('type') or '').strip()
    message = (data.get('message') or '').strip()
    asset_id = data.get('asset_id')

    if notif_type not in ALLOWED_USER_NOTIFICATION_TYPES:
        return jsonify({
            "error": "Tipo notifica non valido. Valori ammessi: Cambio Credenziali, Richiesta Dispositivo, Richiesta Riparazione."
        }), 400

    if not message:
        return jsonify({"error": "Il messaggio della richiesta è obbligatorio."}), 400

    if notif_type == 'Richiesta Riparazione' and asset_id is None:
        return jsonify({"error": "Seleziona il dispositivo per la richiesta di riparazione."}), 400

    current_user_id = int(get_jwt_identity())
    role = get_jwt().get("role")
    current_user = db.session.get(User, current_user_id)
    if not current_user:
        return jsonify({"error": "Utente non valido."}), 401

    if asset_id is not None:
        asset = db.session.get(Asset, int(asset_id))
        if not asset:
            return jsonify({"error": "Dispositivo non trovato."}), 404
        is_owner = (asset.assigned_user_id == current_user.id) or (asset.assigned_to == current_user.username)
        if role != 'admin' and not is_owner:
            return jsonify({"error": "Non hai i permessi per associare questo dispositivo."}), 403

    nuova_notifica = Notification(
        type=notif_type,
        message=message[:255],
        priority="alta" if notif_type in ("Cambio Credenziali", "Richiesta Riparazione") else "normale",
        asset_id=int(asset_id) if asset_id is not None else None,
        user_id=current_user_id,
        status="aperta"
    )
    db.session.add(nuova_notifica)
    db.session.commit()

    # --- AUDIT LOG: Registriamo la richiesta aperta dall'utente ---
    db.session.add(AuditLog(
        actor_user_id=current_user_id,
        action="CREATE_NOTIFICATION",
        entity_type="Notification",
        entity_id=nuova_notifica.id,
        after_json=_audit_json(nuova_notifica.to_dict())
    ))
    db.session.commit()

    return jsonify({
        "message": "Richiesta inviata all'amministratore.",
        "id": nuova_notifica.id,
        "notification": nuova_notifica.to_dict()
    }), 201


@api_bp.route('/notifications/<int:notif_id>/resolve', methods=['PUT'])
@admin_required
def resolve_notification(notif_id):
    # Segna una notifica come risolta dall'Admin.
    # Supporta sia chiamate senza body, sia payload opzionali dal frontend con
    # { "action": "approvata"|"rifiutata", "serial_number": "..." } per completare
    # direttamente il seriale mancante, sganciare l'asset in caso di "Cessato Utilizzo"
    # oppure impostarlo su "In riparazione" in inventario per "Richiesta Riparazione".
    notifica = db.session.get(Notification, notif_id)
    if not notifica:
        return jsonify({"error": "Notifica non trovata"}), 404

    if notifica.status != 'aperta':
        return jsonify({"error": "La notifica è già stata gestita."}), 400

    current_user_id = int(get_jwt_identity())
    current_user = db.session.get(User, current_user_id)
    data = request.get_json(silent=True) or {}

    action = data.get('action')
    if action is not None and action not in ('approvata', 'rifiutata'):
        return jsonify({"error": "Azione non valida. Valori ammessi: approvata, rifiutata."}), 400

    serial_number = data.get('serial_number')
    if isinstance(serial_number, str):
        serial_number = serial_number.strip() or None

    # Se l'Admin ha fornito un seriale approvando la notifica, aggiorniamo anche il dispositivo
    if serial_number and action != 'rifiutata' and notifica.asset:
        duplicate = Asset.query.filter(
            Asset.serial_number == serial_number,
            Asset.id != notifica.asset.id
        ).first()
        if duplicate:
            return jsonify({"error": "Seriale già esistente."}), 409

        before_asset = notifica.asset.to_dict()
        notifica.asset.serial_number = serial_number
        notifica.asset.serial_missing = False
        if notifica.asset.status == "Da verificare":
            notifica.asset.status = "In uso"

        db.session.add(AuditLog(
            actor_user_id=current_user_id,
            action="UPDATE_ASSET",
            entity_type="Asset",
            entity_id=notifica.asset.id,
            before_json=_audit_json(before_asset),
            after_json=_audit_json(notifica.asset.to_dict())
        ))

    # Se è una segnalazione di cessato utilizzo approvata, sgancia il dispositivo in magazzino
    if notifica.type == "Cessato Utilizzo" and action == "approvata" and notifica.asset:
        before_asset = notifica.asset.to_dict()
        notifica.asset.assigned_user_id = None
        notifica.asset.assigned_to = None
        notifica.asset.status = "In magazzino"

        db.session.add(AuditLog(
            actor_user_id=current_user_id,
            action="UNASSIGN_ASSET",
            entity_type="Asset",
            entity_id=notifica.asset.id,
            before_json=_audit_json(before_asset),
            after_json=_audit_json(notifica.asset.to_dict())
        ))

    # Se è una richiesta di riparazione approvata, imposta il dispositivo in inventario su "In riparazione"
    if notifica.type == "Richiesta Riparazione" and action == "approvata" and notifica.asset:
        before_asset = notifica.asset.to_dict()
        notifica.asset.status = "In riparazione"

        db.session.add(AuditLog(
            actor_user_id=current_user_id,
            action="UPDATE_ASSET",
            entity_type="Asset",
            entity_id=notifica.asset.id,
            before_json=_audit_json(before_asset),
            after_json=_audit_json(notifica.asset.to_dict())
        ))

    before_notif = notifica.to_dict()
    final_status = action if action in ('approvata', 'rifiutata') else 'risolta'
    notifica.mark_as_resolved(current_user, status=final_status)
    db.session.commit()

    # --- AUDIT LOG: Registriamo la risoluzione della notifica ---
    db.session.add(AuditLog(
        actor_user_id=current_user_id,
        action="RESOLVE_NOTIFICATION",
        entity_type="Notification",
        entity_id=notifica.id,
        before_json=_audit_json(before_notif),
        after_json=_audit_json(notifica.to_dict())
    ))
    db.session.commit()

    return jsonify({"message": "Notifica risolta", "status": notifica.status}), 200


# =====================================================================
# 4. AUDIT LOG (Visualizzazione del registro da parte dell'Admin)
# =====================================================================

@api_bp.route('/audit-logs', methods=['GET'])
@admin_required
def get_audit_logs():
    # Restituisce il registro audit (solo lettura) con filtri e paginazione opzionali
    query = AuditLog.query.outerjoin(User, AuditLog.actor_user_id == User.id)

    action_filter = request.args.get('action', '').strip()
    if action_filter:
        query = query.filter(AuditLog.action == action_filter)

    entity_filter = request.args.get('entity_type', '').strip()
    if entity_filter:
        query = query.filter(AuditLog.entity_type == entity_filter)

    actor_filter = request.args.get('actor', '').strip()
    if actor_filter:
        query = query.filter(User.username.ilike(f"%{actor_filter}%"))

    def _serialize_log(log):
        return {
            "id": log.id,
            "actor": log.actor.username if log.actor else "Sistema",
            "action": log.action,
            "entity_type": log.entity_type,
            "entity_id": log.entity_id,
            "timestamp": log.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
            "before": log.before_json,
            "details": log.after_json
        }

    if 'page' in request.args or 'per_page' in request.args:
        page = max(1, request.args.get('page', default=1, type=int))
        per_page = min(100, max(1, request.args.get('per_page', default=25, type=int)))
        # Ordine per timestamp e ID decrescenti per garantire l'ordine esatto anche nello stesso secondo
        pagination = query.order_by(AuditLog.timestamp.desc(), AuditLog.id.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
        return jsonify({
            "items": [_serialize_log(log) for log in pagination.items],
            "page": pagination.page,
            "per_page": pagination.per_page,
            "total": pagination.total,
            "pages": pagination.pages
        }), 200

    # Ordine per timestamp e ID decrescenti per mostrare sempre l'operazione più recente per prima
    logs = query.order_by(AuditLog.timestamp.desc(), AuditLog.id.desc()).limit(100).all()
    return jsonify([_serialize_log(log) for log in logs]), 200


# =====================================================================
# 5. IMPORTAZIONE ED ESPORTAZIONE (Excel, LibreOffice, CSV, PDF)
# =====================================================================

@api_bp.route('/assets/import', methods=['POST'])
@admin_required
def import_assets():
    # Importa dispositivi in blocco da file .xlsx, .csv o .ods
    # Supporta il controllo preventivo tramite ?dry_run=true senza scrivere sul database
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

    # Controlla in un'unica chiamata che l'estensione del file rientri nei formati ammessi
    filename = file.filename.lower()
    if not filename.endswith(('.xlsx', '.csv', '.ods')):
        return jsonify({"error": "Formati supportati: .xlsx, .csv, .ods"}), 400

    is_dry_run = request.args.get('dry_run', 'false').lower() in ('true', '1')

    try:
        current_user_id = int(get_jwt_identity())
        righe_importate = 0
        totale_righe_lette = 0
        errori = []
        seen_serials = set()  # Controlla duplicati anche all'interno dello stesso file
        missing_serial_assets = []

        # Leggiamo tutte le colonne come testo (dtype=str) per preservare eventuali zeri iniziali
        # nei numeri seriali ed evitare che colonne vuote vengano interpretate come float64
        if filename.endswith('.xlsx'):
            df = pd.read_excel(file, dtype=str)
        elif filename.endswith('.csv'):
            df = pd.read_csv(file, dtype=str)
        elif filename.endswith('.ods'):
            df = pd.read_excel(file, engine='odf', dtype=str)

        # Cast esplicito al tipo stringa prima di fillna('') per azzerare i warning di Pandas
        df = df.astype("string").fillna('')

        # Carica gli utenti attivi censiti a sistema per validazione rapida
        utenti_attivi = {
            u.username.lower(): u
            for u in User.query.filter_by(is_active=True).all()
        }

        for index, row in df.iterrows():
            totale_righe_lette += 1
            try:
                name = str(row.iloc[0]).strip()
                asset_type = str(row.iloc[1]).strip()
                model = str(row.iloc[2]).strip()
                serial = str(row.iloc[3]).strip() if str(row.iloc[3]).strip() != '' else None
                status = str(row.iloc[4]).strip() if str(row.iloc[4]).strip() != '' else "In uso"
                assigned_raw = str(row.iloc[5]).strip() if len(row) > 5 and str(row.iloc[5]).strip() != '' else "admin"
            except IndexError:
                errori.append(f"Riga {index+2} incompleta. Saltata.")
                continue

            if name.lower() in ['nome', 'name']:
                continue

            if not name or not asset_type or not model:
                errori.append(f"Riga {index+2} saltata (dati mancanti).")
                continue

            # Riconoscimento intelligente dello stato (accetta anche "in uso", "in magazzino", ecc.)
            status_map = {s.lower(): s for s in ALLOWED_ASSET_STATUSES}
            if status.lower() not in status_map:
                errori.append(f"Riga {index+2} saltata (stato non valido: '{status}').")
                continue

            # Normalizza automaticamente con la prima lettera maiuscola corretta (es. "In uso")
            status = status_map[status.lower()]

            if serial:
                if serial in seen_serials or Asset.query.filter_by(serial_number=serial).first():
                    errori.append(f"Seriale duplicato saltato: {serial}")
                    continue
                seen_serials.add(serial)

            # Controllo esistenza dell'utente designato
            target_user = None
            if assigned_raw:
                target_user = utenti_attivi.get(assigned_raw.lower())
                if not target_user:
                    errori.append(f"Riga {index+2}: utente assegnatario '{assigned_raw}' non esiste o non è attivo.")
                    continue
                assigned_to = target_user.username
            else:
                assigned_to = None

            righe_importate += 1

            # In caso di simulazione (dry_run), non istanziamo l'asset né scriviamo nel DB
            if not is_dry_run:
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
                if serial is None:
                    missing_serial_assets.append(nuovo_asset)

        # Risposta per il controllo preventivo (dry-run)
        if is_dry_run:
            return jsonify({
                "dry_run": True,
                "totale_righe": totale_righe_lette,
                "righe_valide": righe_importate,
                "errori_count": len(errori),
                "errori": errori
            }), 200

        db.session.flush()  # Ottiene gli ID generati prima di creare le notifiche

        # Apre una notifica per ogni dispositivo importato privo di seriale
        for asset_senza_seriale in missing_serial_assets:
            db.session.add(Notification(
                type="Seriale Mancante",
                message=f"Il dispositivo {asset_senza_seriale.name} è stato importato senza seriale.",
                priority="alta",
                asset_id=asset_senza_seriale.id,
                user_id=current_user_id,
                status="aperta"
            ))

        db.session.commit()

        # --- AUDIT LOG: Registriamo l'importazione ---
        log = AuditLog(
            actor_user_id=current_user_id,
            action="IMPORT_ASSETS",
            entity_type="Asset",
            after_json=_audit_json({"righe_importate": righe_importate})
        )
        db.session.add(log)
        db.session.commit()

        return jsonify({"message": f"Importati {righe_importate} dispositivi.", "errori": errori}), 200

    # Catch di sicurezza per fare rollback su qualsiasi errore imprevisto dei parser Excel/CSV/ODS
    except Exception as e:  # noqa: BLE001
        db.session.rollback()
        return jsonify({"error": f"Errore durante l'importazione: {e!s}"}), 500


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
            after_json=_audit_json({"format": "pdf"})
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
            after_json=_audit_json({"format": "csv"})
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
            after_json=_audit_json({"format": "ods"})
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
            after_json=_audit_json({"format": "xlsx"})
        )
        db.session.add(log)
        db.session.commit()

        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name='inventario_nexus.xlsx'
        )