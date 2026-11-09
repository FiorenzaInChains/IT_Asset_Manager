# backend/seed.py
from app import app
from database import db
from models import User
from security import hash_password

def crea_utente_admin():
    with app.app_context():
        print("Controllo se l'utente admin esiste...")
        admin = User.query.filter_by(username='admin').first()
        
        if admin:
            print("L'utente admin esiste già. Aggiorno la password a 'admin'.")
            admin.password_hash = hash_password('admin')
            db.session.commit()
        else:
            print("L'utente admin non esiste. Lo creo da zero.")
            nuovo_admin = User(
                username='admin',
                email='admin@azienda.com',     # Aggiunto: obbligatorio
                full_name='Amministratore',    # Aggiunto: obbligatorio
                password_hash=hash_password('admin'),
                role='admin',
                is_active=True                 # Corretto: si chiama is_active
            )
            db.session.add(nuovo_admin)
            db.session.commit()
            print("Utente admin creato con successo! (Username: admin, Password: admin)")

if __name__ == '__main__':
    crea_utente_admin()