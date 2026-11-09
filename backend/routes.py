# backend/routes.py

from flask import Blueprint, request, jsonify
from flask_jwt_extended import create_access_token
from models import User
from security import verify_password

# Blueprint per le API
api_bp = Blueprint('api', __name__)


@api_bp.route('/login', methods=['POST'])
def login():
    """
    Endpoint API per il login.
    Accetta solo POST con body JSON: {"username": "...", "password": "..."}
    Restituisce un token JWT e il ruolo.
    """
    data = request.get_json()

    # Validazione input
    if not data or not data.get('username') or not data.get('password'):
        return jsonify({"error": "Inserisci username e password"}), 400

    username = data.get('username')
    password = data.get('password')

    # Cerca l'utente nel database
    user = User.query.filter_by(username=username).first()

    # Verifica credenziali
    if not user or not verify_password(user.password_hash, password):
        return jsonify({"error": "Credenziali non valide."}), 401

    # Genera token JWT con claim aggiuntivo per il ruolo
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