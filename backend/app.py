# backend/app.py

import os
from datetime import timedelta

import click
from flask import Flask, redirect, render_template, url_for
from flask_migrate import Migrate
from werkzeug.middleware.proxy_fix import ProxyFix

from database import db
from extensions import limiter

# Import dei modelli necessario affinché Flask-Migrate/Alembic rilevi tutte le tabelle
from models import (  # noqa: F401
    ActivationToken,
    Asset,
    AuditLog,
    Notification,
    RefreshToken,
    User,
    utcnow_naive,
)
from routes import api_bp
from security import jwt

# Pagina HTML dell'Informativa Privacy aziendale (Art. 13-14 GDPR)
PRIVACY_NOTICE_HTML = """<!DOCTYPE html>
<html lang="it">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Informativa Privacy - Nexus</title>
    <style>
        body {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: #F8F9FA; color: #1F2937; margin: 0; padding: 32px 16px; line-height: 1.6;
        }
        .box {
            max-width: 820px; margin: 0 auto; background: #FFFFFF; border: 1px solid #E5E7EB;
            border-radius: 12px; padding: 32px; box-shadow: 0 4px 15px rgba(0, 0, 0, 0.04);
            border-top: 4px solid #9B72CF;
        }
        h1 { font-size: 24px; margin-top: 0; color: #5E3479; }
        h2 { font-size: 17px; margin-top: 24px; color: #1F2937; }
        ul { padding-left: 20px; }
        li { margin-bottom: 6px; }
        .badge {
            display: inline-block; background: #F5F0FC; color: #7E4D96; border: 1px solid #D9C7F2;
            padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 600;
        }
        a.back {
            display: inline-block; margin-top: 24px; padding: 10px 16px; border-radius: 6px;
            background: linear-gradient(135deg, #B79AE0 0%, #9B72CF 100%); color: #FFFFFF;
            text-decoration: none; font-weight: 500;
        }
    </style>
</head>
<body>
    <div class="box">
        <span class="badge">GDPR · Art. 13-14</span>
        <h1>Informativa sul Trattamento dei Dati Personali — Nexus</h1>
        <p>La piattaforma <strong>Nexus (IT Asset Manager)</strong> è uno strumento aziendale interno utilizzato per il censimento, l'assegnazione e la tracciabilità dei dispositivi informatici aziendali.</p>

        <h2>1. Tipologia di dati trattati</h2>
        <ul>
            <li><strong>Dati anagrafici e account:</strong> username, nome e cognome, email aziendale, ruolo (admin o dipendente) e stato dell'account.</li>
            <li><strong>Credenziali e sicurezza:</strong> password cifrate con algoritmo Argon2id, codici temporanei di attivazione (hash SHA-256), sessioni refresh revocabili e registri di Audit (azioni eseguite, timestamp e indirizzo IP per protezione anti brute-force).</li>
            <li><strong>Dati operativi:</strong> dispositivi IT assegnati, stato e segnalazioni di manutenzione o seriali mancanti.</li>
        </ul>

        <h2>2. Finalità e base giuridica del trattamento</h2>
        <ul>
            <li><strong>Esecuzione del contratto di lavoro (Art. 6(1)(b) GDPR):</strong> gestione e consegna degli strumenti di lavoro aziendali.</li>
            <li><strong>Legittimo interesse e sicurezza IT (Art. 6(1)(f) e Art. 32 GDPR):</strong> protezione degli accessi, tracciabilità delle modifiche (Audit Log) e prevenzione di accessi non autorizzati.</li>
        </ul>

        <h2>3. Cookie utilizzati</h2>
        <p>Nexus utilizza <strong>esclusivamente cookie tecnici strettamente necessari</strong> all'autenticazione sicura e alla protezione anti-CSRF (<code>HttpOnly</code>, <code>SameSite=Lax</code>, <code>Secure</code> su HTTPS). Non vengono utilizzati cookie di profilazione, marketing o tracciamento di terze parti: ai sensi delle linee guida del Garante Privacy non è richiesto alcun banner di consenso.</p>

        <h2>4. Conservazione dei dati (Retention)</h2>
        <p>I dati dell'account sono conservati per la durata del rapporto lavorativo. Alla cessazione, l'amministratore provvede al rientro dei beni, alla disattivazione dell'utenza e, decorsi i termini organizzativi/legali, all'anonimizzazione GDPR. I log di Audit sono conservati secondo il periodo configurato (<code>AUDIT_RETENTION_DAYS</code>, predefinito 365 giorni).</p>

        <h2>5. Diritti dell'interessato (Art. 15–20 GDPR)</h2>
        <p>Ciascun utente può esercitare il diritto di accesso e portabilità esportando i propri dati personali direttamente dall'area riservata (<code>GET /users/me/gdpr-export</code>) o rivolgendosi all'amministratore IT / referente aziendale per rettifica o cancellazione/anonimizzazione al termine del rapporto.</p>

        <a href="/login" class="back">← Torna al Login</a>
    </div>
</body>
</html>
"""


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

    # Giorni di conservazione Audit Log per policy di retention GDPR (Art. 5(1)(e))
    app.config['AUDIT_RETENTION_DAYS'] = int(os.getenv('AUDIT_RETENTION_DAYS', '365'))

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

    # Rotte Web (Frontend e Informativa Privacy)
    @app.route('/login', methods=['GET'])
    def login_page():
        return render_template('pagina_iniziale.html')

    @app.route('/privacy', methods=['GET'])
    def privacy_notice():
        return PRIVACY_NOTICE_HTML, 200, {'Content-Type': 'text/html; charset=utf-8'}

    @app.route('/')
    def index():
        return redirect(url_for('login_page'))

    @app.cli.command('purge-audit-logs')
    @click.option('--days', type=int, default=None, help='Giorni di conservazione (default: AUDIT_RETENTION_DAYS).')
    def purge_audit_logs_command(days):
        # Pulizia amministrativa dei log scaduti secondo la retention GDPR (Art. 5(1)(e)).
        # Eseguita via CLI/CronJob: le rotte HTTP restano immutabili senza endpoint di cancellazione.
        retention_days = days if days is not None else app.config['AUDIT_RETENTION_DAYS']
        if retention_days < 1:
            raise click.ClickException("Il numero di giorni di retention deve essere almeno 1.")

        cutoff = utcnow_naive() - timedelta(days=retention_days)
        deleted_count = AuditLog.query.filter(AuditLog.timestamp < cutoff).delete(synchronize_session=False)
        db.session.commit()
        click.echo(f"Rimossi {deleted_count} record di AuditLog anteriori a {retention_days} giorni.")

    return app


app = create_app()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)