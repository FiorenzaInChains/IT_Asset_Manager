# backend/seed.py
import os

from sqlalchemy.exc import IntegrityError

from app import app
from database import db
from models import User
from security import hash_password


def _assicura_utente(username, email, full_name, password, role, must_change_password):
    # Crea l'utente in modo idempotente e sicuro anche in caso di avvio simultaneo
    # di più repliche Kubernetes sullo stesso database
    if User.query.filter_by(username=username).first():
        print(f"L'utente {username} esiste già.")
        return

    try:
        utente = User(
            username=username,
            email=email,
            full_name=full_name,
            password_hash=hash_password(password),
            role=role,
            is_active=True,
            must_change_password=must_change_password
        )
        db.session.add(utente)
        db.session.commit()
        if must_change_password:
            print(f"Utente {username} creato (con cambio password obbligatorio al primo accesso).")
        else:
            print(f"Utente {username} ({role}) creato.")
    except IntegrityError:
        db.session.rollback()
        print(f"L'utente {username} è già stato creato da un'altra replica.")


def crea_utenti():
    # In produzione aziendale impostare SEED_DEMO_USERS=false per creare SOLO il primo admin di bootstrap
    seed_demo = os.getenv('SEED_DEMO_USERS', 'true').lower() == 'true'

    with app.app_context():
        # --- CREAZIONE ADMIN DI BOOTSTRAP (specifiche §3: cambio password obbligatorio al primo accesso) ---
        _assicura_utente(
            username='admin',
            email='admin@azienda.com',
            full_name='Amministratore',
            password='admin',
            role='admin',
            must_change_password=True
        )

        # --- CREAZIONE DIPENDENTE DEMO (solo in ambiente sviluppo/demo) ---
        if seed_demo:
            _assicura_utente(
                username='mario',
                email='mario.rossi@azienda.com',
                full_name='Mario Rossi',
                password='mario',
                role='dipendente',
                must_change_password=False
            )

        print("Database popolato con successo!")


if __name__ == '__main__':
    crea_utenti()