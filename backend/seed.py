# backend/seed.py

from app import app
from database import db
from models import User
from security import hash_password


def crea_utenti():
    with app.app_context():
        # --- CREAZIONE ADMIN ---
        admin = User.query.filter_by(username='admin').first()
        if not admin:
            admin = User(
                username='admin',
                email='admin@azienda.com',
                full_name='Amministratore',
                password_hash=hash_password('admin'),
                role='admin',
                is_active=True,
                # Da specifiche §3: l'admin iniziale deve cambiare la password al primo accesso
                must_change_password=True
            )
            db.session.add(admin)
            print("Utente admin creato (con cambio password obbligatorio al primo accesso).")
        else:
            print("L'utente admin esiste già.")

        # --- CREAZIONE DIPENDENTE ---
        mario = User.query.filter_by(username='mario').first()
        if not mario:
            mario = User(
                username='mario',
                email='mario.rossi@azienda.com',
                full_name='Mario Rossi',
                password_hash=hash_password('mario'),
                role='dipendente',
                is_active=True,
                must_change_password=False
            )
            db.session.add(mario)
            print("Utente mario (dipendente) creato.")
        else:
            print("L'utente mario esiste già.")

        db.session.commit()
        print("Database popolato con successo!")


if __name__ == '__main__':
    crea_utenti()