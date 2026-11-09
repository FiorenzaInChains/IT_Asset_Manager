# backend/routes.py

from flask import Blueprint, request, jsonify
from flask_jwt_extended import create_access_token
from models import User, Asset
from security import verify_password, admin_required
from database import db

# Creazione Blueprint
api_bp = Blueprint('api', __name__)

# =====================================================================
# ROTTA DI LOGIN (Codice originale del progetto)
# =====================================================================
@api_bp.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    
    if not data or not data.get('username') or not data.get('password'):
        return jsonify({"error": "Inserisci username e password"}), 400
    
    username = data.get('username')
    password = data.get('password')
    
    user = User.query.filter_by(username=username).first()
    
    if not user or not verify_password(user.password_hash, password):
        return jsonify({"error": "Credenziali non valide."}), 401
    
    additional_claim = {"role": user.role}
    access_token = create_access_token(
        identity=str(user.id),
        additional_claims=additional_claim
    )
    
    return jsonify({
        "message": "Login effettuato con successo",
        "access_token": access_token,
        "role": user.role
    }), 200


# =====================================================================
# ROTTA GET /users (Il TUO compito)
# Restituisce la lista di tutti gli utenti (solo per admin)
# =====================================================================
@api_bp.route('/users', methods=['GET'])
@admin_required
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
            "devices_count": 0 # Placeholder per ora
        })
    return jsonify(result), 200


# =====================================================================
# ROTTA POST /users (Compito del tuo COLLEGA)
# Crea un nuovo utente (solo per admin)
# =====================================================================
@api_bp.route('/users', methods=['POST'])
@admin_required
def create_user():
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
    
    db.session.add(nuovo_utente)
    db.session.commit()
    
    return jsonify({
        "message": "Utente creato con successo!", 
        "id": nuovo_utente.id
    }), 201