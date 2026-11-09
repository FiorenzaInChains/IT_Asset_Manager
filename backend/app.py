# backend/app.py
import os
import time
from flask import Flask, render_template, redirect, url_for
from sqlalchemy.exc import OperationalError
from database import db
from models import User, Asset
from routes import api_bp
from security import jwt # <--- 1. IMPORTIAMO L'ISTANZA JWT DAL TUO SECURITY.PY

def create_app():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    template_dir = os.path.join(base_dir, '..', 'frontend', 'templates')
    static_dir = os.path.join(base_dir, '..', 'frontend')

    app = Flask(
        __name__,
        template_folder=template_dir,
        static_folder=static_dir,
        static_url_path=''
    )

    # Configurazione Database
    db_user = os.getenv('MYSQL_USER', 'root')
    db_password = os.getenv('MYSQL_PASSWORD', '')
    db_host = os.getenv('MYSQL_HOST', 'db')
    db_name = os.getenv('MYSQL_DATABASE', 'it_asset_manager')

    app.config['SQLALCHEMY_DATABASE_URI'] = f"mysql+pymysql://{db_user}:{db_password}@{db_host}:3306/{db_name}"
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    # 2. CONFIGURAZIONE JWT (Fondamentale per far funzionare il login)
    app.config['JWT_SECRET_KEY'] = os.getenv('JWT_SECRET_KEY', 'super-segreto-da-cambiare-in-produzione')
    
    # Inizializzazione Database
    db.init_app(app)
    
    # 3. INIZIALIZZAZIONE JWT NELL'APP FLASK
    jwt.init_app(app) 

    # Registrazione Rotte API
    app.register_blueprint(api_bp)

    # Rotte Web (Frontend)
    @app.route('/login', methods=['GET'])
    def login_page():
        return render_template('pagina_iniziale.html')

    @app.route('/')
    def index():
        return redirect(url_for('login_page'))

    # Connessione Database
    with app.app_context():
        retries = 5
        while retries > 0:
            try:
                db.create_all()
                print("Connessione al database riuscita e tabelle verificate/create.")
                break
            except OperationalError:
                retries -= 1
                print(f"Database non ancora pronto. Tentativi rimasti: {retries}. Attesa di 3 secondi...")
                time.sleep(3)
        else:
            raise Exception("Impossibile connettersi al database MySQL dopo diversi tentativi.")

    return app

app = create_app()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)