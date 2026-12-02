# backend/app.py

import os
from datetime import timedelta

from flask import Flask, redirect, render_template, url_for
from flask_migrate import Migrate
from werkzeug.middleware.proxy_fix import ProxyFix

from database import db
from extensions import limiter

# Import dei modelli necessario affinché Flask-Migrate/Alembic rilevi tutte le tabelle
from models import Asset, RefreshToken, User  # noqa: F401
from routes import api_bp
from security import jwt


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
    # Se l'app gira dietro un reverse proxy / Ingress HTTPS (es. MicroK8s),
    # legge l'IP reale del client da X-Forwarded-For (mantenuto disattivo in locale senza proxy)
    if os.getenv('TRUST_PROXY', 'false').lower() == 'true':
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)

    # Configurazione Database
    db_user = os.getenv('MYSQL_USER', 'root')
    db_password = os.getenv('MYSQL_PASSWORD', '')
    db_host = os.getenv('MYSQL_HOST', 'db')
    db_name = os.getenv('MYSQL_DATABASE', 'it_asset_manager')

    app.config['SQLALCHEMY_DATABASE_URI'] = f"mysql+pymysql://{db_user}:{db_password}@{db_host}:3306/{db_name}"
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    # Configurazione JWT (obbligatoria da variabile d'ambiente)
    jwt_secret = os.getenv('JWT_SECRET_KEY')
    if not jwt_secret:
        raise RuntimeError(
            "Variabile d'ambiente JWT_SECRET_KEY mancante. "
            "Impostala nel file .env o nell'ambiente."
        )
    app.config['JWT_SECRET_KEY'] = jwt_secret

    # Scadenze token JWT: access token breve (15 min) e refresh token revocabile (7 giorni)
    app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(minutes=15)
    app.config['JWT_REFRESH_TOKEN_EXPIRES'] = timedelta(days=7)

    # Modalità ibrida: cookie HttpOnly + CSRF per il browser, header Bearer per n8n/API/test
    app.config['JWT_TOKEN_LOCATION'] = ['cookies', 'headers']
    # In locale su http://localhost:5000 resta False; su HTTPS in produzione (MicroK8s/AWS) impostare a true
    app.config['JWT_COOKIE_SECURE'] = os.getenv('JWT_COOKIE_SECURE', 'false').lower() == 'true'
    app.config['JWT_COOKIE_SAMESITE'] = 'Lax'
    app.config['JWT_COOKIE_CSRF_PROTECT'] = True
    app.config['JWT_ACCESS_COOKIE_PATH'] = '/'
    # Path '/' consente al browser di inviare il refresh cookie e leggere csrf_refresh_token da /login
    app.config['JWT_REFRESH_COOKIE_PATH'] = '/'
    app.config['JWT_CSRF_IN_COOKIES'] = True

    # Limite massimo di 5 MB per l'upload di file (protezione da DoS)
    app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024

    # Permette di disattivare il rate limiter (es. nei test)
    app.config['RATELIMIT_ENABLED'] = os.getenv('RATELIMIT_ENABLED', 'true').lower() == 'true'

    # Inizializza il Rate Limiter (evita attacchi brute-force sul login)
    limiter.init_app(app)

    # Inizializzazione Database e JWT
    db.init_app(app)
    jwt.init_app(app)

    # Inizializza Alembic/Flask-Migrate per gestire le migrazioni del database
    Migrate(app, db)
    # -------------------------------

    # Registrazione Rotte API
    app.register_blueprint(api_bp)

    # Rotte Web (Frontend)
    @app.route('/login', methods=['GET'])
    def login_page():
        return render_template('pagina_iniziale.html')

    @app.route('/')
    def index():
        return redirect(url_for('login_page'))

    return app


app = create_app()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)