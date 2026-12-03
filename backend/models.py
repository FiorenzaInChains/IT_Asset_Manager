# backend/models.py
from datetime import UTC, datetime

from sqlalchemy import event

from database import db

# Chiavi contenenti dati personali o credenziali da oscurare nei log di Audit (Art. 5(1)(c) GDPR)
AUDIT_PII_KEYS = frozenset({
    'email',
    'full_name',
    'password',
    'password_hash',
    'current_password',
    'new_password',
    'activation_code',
    'code',
    'access_token',
    'refresh_token',
    'token_hash',
})


# Funzione helper per ottenere l'orario UTC corrente senza fuso orario (naive),
# compatibile con Python 3.13+ e con le colonne DATETIME di MySQL
def utcnow_naive():
    return datetime.now(UTC).replace(tzinfo=None)


# =====================================================================
# MODELLO UTENTI (Tabella: users)
# =====================================================================
class User(db.Model):
    __tablename__ = 'users'

    # Identificativo univoco interno dell'utente (chiave primaria)
    id = db.Column(db.Integer, primary_key=True)

    # Credenziali anagrafiche e ruolo ('admin' oppure 'dipendente')
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    role = db.Column(db.String(30), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)

    # Sicurezza: salviamo solo l'hash Argon2id, mai la password in chiaro.
    # È nullable=True perché alla creazione/reset l'utente non ha ancora una password
    password_hash = db.Column(db.String(256), nullable=True)

    # Se True, l'utente deve cambiare obbligatoriamente la password al primo accesso (es. admin iniziale)
    must_change_password = db.Column(
        db.Boolean,
        default=False,
        server_default=db.false(),
        nullable=False
    )

    # Stato dell'account (False finché il dipendente non completa l'attivazione o se viene disattivato)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow_naive)

    # Data e ora dell'ultimo cambio password (utile per audit e storico)
    password_changed_at = db.Column(db.DateTime, default=utcnow_naive)

    # Data di eventuale anonimizzazione per richiesta/procedura GDPR Art. 17 (NULL = mai anonimizzato)
    gdpr_erased_at = db.Column(db.DateTime, nullable=True)

    # Contatore incrementato a ogni reset/logout/cambio password per revocare all'istante tutti i vecchi JWT
    token_version = db.Column(db.Integer, default=0, server_default='0', nullable=False)

    def __repr__(self):
        return f'<User {self.username} - {self.role}>'


# =====================================================================
# MODELLO REFRESH TOKEN (Tabella: refresh_tokens)
# =====================================================================
class RefreshToken(db.Model):
    __tablename__ = 'refresh_tokens'

    # Chiave primaria del record
    id = db.Column(db.Integer, primary_key=True)

    # Collegamento all'utente proprietario della sessione
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    user = db.relationship('User', backref=db.backref('refresh_tokens', lazy=True))

    # jti: ID univoco inserito nel payload JWT; token_hash: hash SHA-256 del token (mai salvato in chiaro)
    jti = db.Column(db.String(64), unique=True, nullable=False, index=True)
    token_hash = db.Column(db.String(256), nullable=False, index=True)

    # Scadenza del refresh token e data di eventuale revoca (NULL = ancora valido)
    expires_at = db.Column(db.DateTime, nullable=False)
    revoked_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow_naive)

    def __repr__(self):
        return f'<RefreshToken {self.id} - User {self.user_id}>'


# =====================================================================
# MODELLO DISPOSITIVI / ASSET (Tabella: assets)
# =====================================================================
class Asset(db.Model):
    __tablename__ = 'assets'

    # Identificativo univoco del dispositivo (chiave primaria)
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)

    # Tag univoco interno generato dal sistema per identificare il bene (es. ASSET-A1B2C3D4)
    asset_tag = db.Column(db.String(50), unique=True, nullable=False, index=True)

    # Numero seriale del produttore: nullable=True perché il dipendente potrebbe non trovarlo
    serial_number = db.Column(db.String(100), unique=True, nullable=True)

    # Flag esplicito che segnala un dispositivo censito senza numero seriale ("Non ho trovato il seriale")
    serial_missing = db.Column(
        db.Boolean,
        default=False,
        server_default=db.false(),
        nullable=False
    )

    # Date di creazione, ultima modifica automatica e scadenza garanzia (opzionale)
    created_at = db.Column(db.DateTime, default=utcnow_naive)
    updated_at = db.Column(db.DateTime, default=utcnow_naive, onupdate=utcnow_naive)
    warranty_until = db.Column(db.DateTime, nullable=True)

    # Tipologia/categoria, produttore (facoltativo), modello e stato ('In uso', 'Da verificare', ecc.)
    asset_type = db.Column(db.String(50), nullable=False)
    brand = db.Column(db.String(90), nullable=True)
    model = db.Column(db.String(90), nullable=False)
    status = db.Column(db.String(50), nullable=False)

    # Collegamento relazionale all'utente assegnatario (NULL se il bene è in magazzino)
    assigned_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    assigned_user = db.relationship(
        'User',
        foreign_keys=[assigned_user_id],
        backref=db.backref('assigned_assets', lazy=True)
    )
    # Campo username mantenuto sincronizzato per compatibilità con API esistenti e frontend
    assigned_to = db.Column(db.String(110), nullable=True)

    # Converte il modello in dizionario JSON per le risposte delle API REST
    def to_dict(self):
        owner_username = self.assigned_user.username if self.assigned_user else self.assigned_to
        return {
            "id": self.id,
            "asset_tag": self.asset_tag,
            "name": self.name,
            "asset_type": self.asset_type,
            "brand": self.brand,
            "model": self.model,
            # Restituiamo None quando manca il seriale (lo stato resta "Da verificare" e serial_missing=True)
            "serial_number": self.serial_number,
            "serial_missing": self.serial_missing,
            "warranty_until": self.warranty_until.strftime("%Y-%m-%d") if self.warranty_until else None,
            "status": self.status,
            "assigned_user_id": self.assigned_user_id,
            "assigned_to": owner_username,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

    def __repr__(self):
        return f'<Asset {self.name} - {self.serial_number} - {self.status}>'


# =====================================================================
# MODELLO NOTIFICHE (Tabella: notifications)
# =====================================================================
class Notification(db.Model):
    __tablename__ = 'notifications'

    # Identificativo univoco della notifica
    id = db.Column(db.Integer, primary_key=True)
    type = db.Column(db.String(50), nullable=False, index=True)       # Es. 'Seriale Mancante', 'Cessato Utilizzo'
    message = db.Column(db.String(255), nullable=False)
    priority = db.Column(db.String(20), nullable=False, default="normale")

    # Collegamento opzionale all'Asset (nullable=True per richieste credenziali, recupero password o nuovi beni)
    asset_id = db.Column(db.Integer, db.ForeignKey('assets.id'), nullable=True)
    asset = db.relationship('Asset', backref=db.backref('notifications'))

    # Collegamento all'Utente che ha aperto/generato la notifica
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('notifications_created'))

    # Stato ('aperta', 'risolta', 'approvata' o 'rifiutata') e timestamp di creazione/risoluzione
    status = db.Column(db.String(20), nullable=False, default='aperta', index=True)
    created_at = db.Column(db.DateTime, default=utcnow_naive)
    resolved_at = db.Column(db.DateTime, nullable=True)

    # Collegamento all'Admin che ha risolto la notifica (NULL finché resta aperta)
    resolver_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    resolved_by = db.relationship('User', foreign_keys=[resolver_by_id])

    def __repr__(self):
        return f'<Notification {self.type} - Asset {self.asset_id} - {self.status}>'

    # Segna la notifica come risolta registrando esito, chi l'ha chiusa e quando
    def mark_as_resolved(self, user, status='risolta'):
        self.status = status if status in ('approvata', 'rifiutata', 'risolta') else 'risolta'
        self.resolved_at = utcnow_naive()
        self.resolver_by_id = user.id

    # Converte la notifica in dizionario JSON per l'API
    def to_dict(self):
        return {
            'id': self.id,
            'type': self.type,
            'message': self.message,
            'priority': self.priority,
            'asset_id': self.asset_id,
            'status': self.status,
            'asset_name': self.asset.name if self.asset else None,
            'created_by': self.user.username if self.user else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'resolved_at': self.resolved_at.isoformat() if self.resolved_at else None,
            'resolved_by': self.resolved_by.username if self.resolved_by else None,
        }


# =====================================================================
# MODELLO CODICI DI ATTIVAZIONE MONOUSO (Tabella: activation_tokens)
# =====================================================================
class ActivationToken(db.Model):
    __tablename__ = 'activation_tokens'

    id = db.Column(db.Integer, primary_key=True)

    # Utente associato al codice di attivazione
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    user = db.relationship('User', backref=db.backref('activation_tokens', lazy=True))

    # Hash SHA-256 del codice temporaneo (il codice in chiaro non viene mai salvato nel DB)
    token_hash = db.Column(db.String(256), nullable=False, index=True)

    # Scadenza del codice (es. 2 giorni dalla creazione)
    expires_at = db.Column(db.DateTime, nullable=False)

    # Data di utilizzo: NULL se ancora non usato, valorizzato appena l'utente attiva l'account
    used_at = db.Column(db.DateTime, nullable=True)

    # Data di creazione del codice
    created_at = db.Column(db.DateTime, default=utcnow_naive)

    def __repr__(self):
        return f'<ActivationToken {self.id} - User {self.user_id}>'

    # Restituisce True solo se il codice non è ancora stato usato e non è scaduto
    def is_valid(self):
        if self.used_at is not None:
            return False
        # Confronto diretto booleano al posto di if/return True-False (regola SIM103)
        return utcnow_naive() <= self.expires_at

    # Marca il codice come utilizzato così non possa mai essere riusato una seconda volta
    def mark_as_used(self):
        self.used_at = utcnow_naive()

    # Espone solo i metadati sicuri (mai l'hash né il codice in chiaro)
    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'username': self.user.username if self.user else None,
            'expires_at': self.expires_at.isoformat() if self.expires_at else None,
            'used_at': self.used_at.isoformat() if self.used_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'is_valid': self.is_valid(),
            'is_used': self.used_at is not None,
        }


# =====================================================================
# MODELLO REGISTRO AUDIT IMMUTABILE (Tabella: audit_logs)
# =====================================================================
class AuditLog(db.Model):
    __tablename__ = 'audit_logs'

    id = db.Column(db.Integer, primary_key=True)

    # Utente che ha eseguito l'azione (NULL se azione automatica di sistema)
    actor_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    actor = db.relationship('User', foreign_keys=[actor_user_id])

    # Tipo di azione (es. LOGIN, CREATE_ASSET, RESET_PASSWORD) e riferimento al record coinvolto
    action = db.Column(db.String(50), nullable=False)
    entity_type = db.Column(db.String(50), nullable=False)
    entity_id = db.Column(db.Integer, nullable=True)

    # Snapshot JSON dello stato prima e dopo la modifica per garantire piena tracciabilità
    before_json = db.Column(db.Text, nullable=True)
    after_json = db.Column(db.Text, nullable=True)

    # Data e ora esatta in cui è avvenuta l'operazione
    timestamp = db.Column(db.DateTime, default=utcnow_naive)

    @staticmethod
    def redact_pii(data):
        # Oscura eventuali campi personali o credenziali non necessari ai fini dell'audit (Art. 5(1)(c) GDPR)
        if not isinstance(data, dict):
            return data
        cleaned = {}
        for key, value in data.items():
            if key in AUDIT_PII_KEYS:
                cleaned[key] = '[REDACTED]'
            elif isinstance(value, dict):
                cleaned[key] = AuditLog.redact_pii(value)
            else:
                cleaned[key] = value
        return cleaned

    def __repr__(self):
        return f'<AuditLog {self.action} by {self.actor_user_id}>'


# =====================================================================
# PROTEZIONE IMMUTABILITÀ AUDIT LOG (Specifiche sezione 8)
# =====================================================================

@event.listens_for(AuditLog, 'before_update')
def _prevent_audit_log_update(mapper, connection, target):
    # Impedisce a livello applicativo/ORM di alterare un record storico di AuditLog
    raise ValueError("I record di AuditLog sono immutabili e non possono essere modificati.")


@event.listens_for(AuditLog, 'before_delete')
def _prevent_audit_log_delete(mapper, connection, target):
    # Impedisce a livello applicativo/ORM di eliminare un record storico di AuditLog
    raise ValueError("I record di AuditLog sono immutabili e non possono essere eliminati.")