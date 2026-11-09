# backend/app.py

import os
from flask import Flask
from database import db
from models import User, Asset
from routes import api_bp

def create_app():
    app = Flask(__name__)

    # Configurazione dinamica che legge dal file .env (supporta asset_user)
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

    # Creazione automatica delle tabelle al primo avvio
    with app.app_context():
        db.create_all()

    return app

app = create_app()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)