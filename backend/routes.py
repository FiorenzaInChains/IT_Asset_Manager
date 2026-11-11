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
import secrets  # Per generare stringhe casuali sicure (codici di attivazione).
import hashlib  # Per calcolare l'hash (SHA256) dei codici temporanei.

# Creazione del Blueprint per raggruppare tutte le rotte dell'API sotto un unico modulo.
api_bp = Blueprint('api', __name__)

# =====================================================================
# 1. AUTENTICAZIONE E GESTIONE UTENTI
# =====================================================================

@api_bp.route('/login', methods=['POST'])
def login():
    """
    Endpoint per il login. Riceve username e password, verifica l'hash 
    con Argon2 (tramite security.py) e genera un token JWT con il ruolo.
    """
    data = request.get_json()
    
    # 1. Controllo di validità della richiesta.
    if not data or not data.get('username') or not data.get('password'):
        return jsonify({"error": "Inserisci username e password"}), 400
    
    # 2. Ricerca dell'utente nel database.
    user = User.query.filter_by(username=data.get('username')).first()
    
    # 3. Verifica della password tramite la funzione Argon2.
    if not user or not verify_password(user.password_hash, data.get('password')):
        return jsonify({"error": "Credenziali non valide."}), 401
    
    # 4. Controllo se l'account è attivo (ha completato il flusso di attivazione).
    if not user.is_active:
        return jsonify({"error": "Account non attivo. Usa il codice di attivazione."}), 403
    
    # 5. Generazione del token JWT (JSON Web Token).
    # L'identità (identity) è l'ID dell'utente. Nel payload (additional_claims) 
    # inseriamo il ruolo, così le rotte successive sapranno chi sta facendo la richiesta.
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
@admin_required # Sicurezza: solo l'admin può vedere tutti gli utenti.
def get_users():
    """Restituisce la lista completa degli utenti (solo per l'Admin)."""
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
            "devices_count": 0 # Placeholder (in futuro qui andrebbe una query COUNT sugli asset).
        })
    return jsonify(result), 200

@api_bp.route('/users', methods=['POST'])
@admin_required
def create_user():
    
    # Crea un nuovo utente (disattivato di default). 
    #Genera un codice di attivazione usa-e-getta e lo restituisce in chiaro all'Admin.
    data = request.get_json()
    
    # Validazione dei campi obbligatori.
    if not data or not data.get('username') or not data.get('email') or not data.get('full_name'):
        return jsonify({"error": "Dati obbligatori mancanti."}), 400
    
    # Controllo dei duplicati.
    if User.query.filter_by(username=data['username']).first():
        return jsonify({"error": "Username già in uso."}), 409
    if User.query.filter_by(email=data['email']).first():
        return jsonify({"error": "Email già associata."}), 409

    # Creazione dell'utente: password vuota e is_active=False.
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

    # --- LOGICA DI ATTIVAZIONE ---
    # Genera un codice casuale diviso in due blocchi (es. A1B2C3-D4E5).
    codice_in_chiaro = secrets.token_hex(3).upper() + "-" + secrets.token_hex(2).upper()
    
    # Come per le password, NON salviamo il codice in chiaro nel DB per sicurezza.
    # Ne calcoliamo l'hash SHA256.
    codice_hash = hashlib.sha256(codice_in_chiaro.encode()).hexdigest()
    
    # Salviamo il token con scadenza a 2 giorni.
    token = ActivationToken(
        user_id=nuovo_utente.id,
        token_hash=codice_hash,
        expires_at=datetime.utcnow() + timedelta(days=2)
    )
    db.session.add(token)
    db.session.commit()
    
    # Restituiamo il codice in chiaro: questa è l'UNICA volta che l'admin potrà vederlo.
    return jsonify({
        "message": "Utente creato! Comunicagli il codice di attivazione. ATTENZIONE: Questo codice lo vedrai solo stavolta!", 
        "id": nuovo_utente.id,
        "activation_code": codice_in_chiaro
    }), 201

@api_bp.route('/auth/activate', methods=['POST'])
def activate_account():
    
    #Permette all'utente di attivare l'account inserendo username, codice temporaneo e la password che vuole impostare.
    
    data = request.get_json()
    
    if not data or not data.get('username') or not data.get('code') or not data.get('password'):
        return jsonify({"error": "Dati mancanti."}), 400

    user = User.query.filter_by(username=data['username']).first()
    if not user:
        return jsonify({"error": "Utente non trovato."}), 404
    if user.is_active:
        return jsonify({"error": "Questo account è già attivo."}), 400

    # Ricalcoliamo l'hash del codice inserito per confrontarlo con quello salvato nel DB.
    codice_hash = hashlib.sha256(data['code'].encode()).hexdigest()
    
    # Cerchiamo un token corrispondente che non sia già stato usato.
    token = ActivationToken.query.filter_by(
        user_id=user.id, 
        token_hash=codice_hash, 
        used_at=None
    ).first()

    if not token:
        return jsonify({"error": "Codice non valido o già utilizzato."}), 400
    if token.expires_at < datetime.utcnow():
        return jsonify({"error": "Questo codice è scaduto. Chiedi all'Admin di generarne uno nuovo."}), 400

    # Tutto in regola: attiviamo l'utente.
    user.password_hash = hash_password(data['password']) # Cifra la nuova password con Argon2.
    user.is_active = True
    
    # Segna il token come usato (non potrà essere riutilizzato).
    token.used_at = datetime.utcnow()
    db.session.commit()
    
    return jsonify({"message": "Account attivato con successo! Ora puoi fare il login."}), 200

# =====================================================================
# 2. GESTIONE DISPOSITIVI (ASSETS)
# =====================================================================

@api_bp.route('/assets', methods=['GET'])
@jwt_required() # Richiede token valido (sia admin che dipendente).
def get_assets():
    
    # Restituisce la lista dei dispositivi. Applica le regole di visibilità:
    # l'Admin vede tutto, il Dipendente vede solo i dispositivi a lui assegnati.

    current_user_id = get_jwt_identity()
    role = get_jwt().get("role")

    if role == "admin":
        query = Asset.query # L'admin vede l'inventario globale.
    else:
        user = db.session.get(User, current_user_id)
        if not user: 
            return jsonify({"msg": "Utente non valido"}), 401
        # Il dipendente vede solo i suoi beni.
        query = Asset.query.filter(Asset.assigned_to == user.username)

    assets = query.order_by(Asset.id).all()
    return jsonify([a.to_dict() for a in assets]), 200

@api_bp.route('/assets', methods=['POST'])
@jwt_required()
def create_asset():
    
    # Crea un nuovo dispositivo. Se il seriale manca, lo imposta come 
    # "Da verificare" e genera automaticamente una notifica per l'Admin.

    data = request.get_json()
    current_user_id = get_jwt_identity()
    role = get_jwt().get("role")
    
    if not data or not data.get('name') or not data.get('asset_type') or not data.get('model'):
        return jsonify({"error": "Nome, tipo e modello sono obbligatori."}), 400

    # Se è un dipendente, il dispositivo viene assegnato forzatamente a lui.
    assigned_user = data.get('assigned_to') if role == 'admin' else db.session.get(User, current_user_id).username
    
    serial = data.get('serial_number')
    is_missing = data.get('serial_missing', False)
    
    # LOGICA SERIALE MANCANTE 
    if is_missing or not serial:
        serial = None
        stato_iniziale = "Da verificare"
    else:
        # Se il seriale c'è, verifichiamo che non sia duplicato
        if Asset.query.filter_by(serial_number=serial).first():
            return jsonify({"error": "Seriale già esistente."}), 409
        stato_iniziale = data.get('status', 'In uso')

    nuovo_asset = Asset(
        name=data['name'], 
        asset_tag=f"ASSET-{int(time.time())}", # Tag univoco provvisorio
        serial_number=serial, 
        asset_type=data['asset_type'],
        model=data['model'], 
        status=stato_iniziale, 
        assigned_to=assigned_user
    )
    db.session.add(nuovo_asset)
    
    # Eseguiamo il commit per far generare l'ID al database (ci serve per la notifica)
    db.session.commit() 

    # Se il seriale manca, generiamo la notifica per l'Admin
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
    
    # Modifica un dispositivo. Se l'Admin inserisce un seriale mancante, 
    # il sistema chiude automaticamente la notifica associata.
    
    data = request.get_json()
    asset = db.session.get(Asset, asset_id)
    if not asset: 
        return jsonify({"error": "Dispositivo non trovato"}), 404
        
    role = get_jwt().get("role")
    current_user = db.session.get(User, get_jwt_identity())
    
    # Controllo permessi.
    if role != 'admin' and asset.assigned_to != current_user.username:
        return jsonify({"error": "Non hai i permessi"}), 403

    # Aggiornamento dei campi base.
    if 'name' in data: asset.name = data['name']
    if 'asset_type' in data: asset.asset_type = data['asset_type']
    if 'model' in data: asset.model = data['model']
    
    # Aggiornamento logica del seriale.
    if data.get('serial_missing') or not data.get('serial_number'):
        asset.serial_number = None
        asset.status = "Da verificare"
    else:
        asset.serial_number = data['serial_number']
        asset.status = data.get('status', 'In uso')
        
        # Se è l'Admin ad inserire il seriale, risolviamo la notifica aperta.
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
    # Restituisce tutte le notifiche, ordinate dalla più recente.
    notifiche = Notification.query.order_by(Notification.created_at.desc()).all()
    return jsonify([n.to_dict() for n in notifiche]), 200

@api_bp.route('/notifications/<int:notif_id>/resolve', methods=['PUT'])
@admin_required
def resolve_notification(notif_id):
    # Segna manualmente una notifica come risolta.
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
    
    # Importa dispositivi da un file .xlsx o .csv. 
    # Salta le righe vuote e i seriali duplicati, restituendo un report degli errori.
    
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

        # Scegliamo il parser in base all'estensione del file.
        if filename.endswith('.xlsx'):
            wb = load_workbook(file)
            ws = wb.active
            # min_row=2 per saltare l'intestazione.
            righe = ws.iter_rows(min_row=2, values_only=True) 
        else:
            # StringIO ci permette di trattare il file in memoria come un file di testo.
            stream = io.StringIO(file.stream.read().decode("UTF-8"), newline=None)
            reader = csv.reader(stream)
            next(reader, None) # Salta l'intestazione.
            righe = reader

        for row in righe:
            if not row or not row[0]: continue # Salta righe vuote.
            
            # Assicuriamoci che la riga abbia almeno 6 elementi.
            row = list(row) + [None]*6
            name, asset_type, model, serial, status, assigned_to = row[:6]
            
            if not name or not asset_type or not model:
                errori.append(f"Riga saltata (dati mancanti): {row}")
                continue
                
            if serial and Asset.query.filter_by(serial_number=str(serial)).first():
                errori.append(f"Seriale duplicato: {serial}")
                continue

            # Creazione del record.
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
        db.session.rollback() # In caso di errore, non salviamo nulla di parziale.
        return jsonify({"error": f"Errore durante l'importazione: {str(e)}"}), 500

@api_bp.route('/assets/export', methods=['GET'])
@admin_required 
def export_assets():
    
    # Esporta l'inventario completo in formato .xlsx o .csv.
    # Il frontend decide il formato passando ?format=csv o ?format=xlsx (default).
    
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
            
        # utf-8-sig è fondamentale per far leggere correttamente gli accenti (es. "à", "è") a Microsoft Excel e LibreOffice.
        bytes_output = io.BytesIO(output.getvalue().encode('utf-8-sig'))
        
        return send_file(
            bytes_output, 
            mimetype='text/csv', 
            as_attachment=True, 
            download_name='inventario_nexus.csv'
        )
    else:
        # Creazione file Excel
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
        output.seek(0) # Riporta il cursore all'inizio del file in memoria.
        
        return send_file(
            output, 
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 
            as_attachment=True, 
            download_name='inventario_nexus.xlsx'
        )