from flask import Flask
from database import db
from models import User, Asset
from routes import api_bp
import os

def create_app():
    app = Flask(__name__)
    
    # Configurazione URI SQL
    app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv(
        'DATABASE_URL',
        'mysql+pymysql://root:password@db:3306/it-asset-manager'
    )
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    
    # Inizializzazione del database
    db.init_app(app)
    
    # Registrazione delle rotte (Blueprint)
    app.register_blueprint(api_bp)
    
    # Creazione automatica tabelle al primo avvio
    with app.app_context():
        db.create_all()
        
    return app

app = create_app()

if __name__ == ' __main__':
    app.run(host='0.0.0.0', port=5000, debug = True)