# backend/app.py

import os
import time
from flask import Flask
from sqlalchemy.exc import OperationalError
from database import db
from models import User, Asset
from routes import api_bp

def create_app():
    app = Flask(__name__)

    # Configurazione dinamica che legge dal file .env
    db_user = os.getenv('MYSQL_USER', 'root')
    db_password = os.getenv('MYSQL_PASSWORD', '')
    db_host = os.getenv('MYSQL_HOST', 'db')
    db_name = os.getenv('MYSQL_DATABASE', 'it_asset_manager')

    app.config['SQLALCHEMY_DATABASE_URI'] = f"mysql+pymysql://{db_user}:{db_password}@{db_host}:3306/{db_name}"
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    # Inizializzazione del database
    db.init_app(app)

    # Registrazione delle rotte (Blueprint)
    app.register_blueprint(api_bp)

    # Ciclo di attesa robusto per evitare il crash se MySQL ci mette qualche secondo in più ad avviarsi
    with app.app_context():
        retries = 5
        while retries > 0:
            try:
                db.create_all()
                print("Connessione al database riuscita e tabelle verificate/create.")
                break
            except OperationalError as e:
                retries -= 1
                print(f"Database non ancora pronto. Tentativi rimasti: {retries}. Attesa di 3 secondi...")
                time.sleep(3)
        else:
            raise Exception("Impossibile connettersi al database MySQL dopo diversi tentativi.")

    return app

app = create_app()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)