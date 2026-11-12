# backend/models.py
from datetime import datetime
from database import db

class User(db.Model):
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False) 
    email = db.Column(db.String(120), unique=True, nullable=False)
    role = db.Column(db.String(30), nullable=False)  
    full_name = db.Column(db.String(120), nullable=False)
    
    # Sicurezza: salviamo solo l'hash (Argon2), mai la password in chiaro
    password_hash = db.Column(db.String(256), nullable=False)
    
    # Stato dell'account (es. False finché il dipendente non lo attiva)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    password_changed_at = db.Column(db.DateTime, default=datetime.utcnow) # Quando l'utente ha cambiato la password l'ultima volta

    def __repr__(self):
        return f'<User {self.username} - {self.role}>'


class Asset(db.Model):
    __tablename__ = 'assets'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    
    # Tag univoco interno usato per identificare il bene (es. ASSET-001)
    asset_tag = db.Column(db.String(50), unique=True, nullable=False, index=True) 
    
    # nullable=True è FONDAMENTALE: il PDF specifica che il seriale può mancare
    serial_number = db.Column(db.String(100), unique=True, nullable=True)
    
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    warranty_until = db.Column(db.DateTime, nullable=True) 
    
    asset_type = db.Column(db.String(50), nullable=False) 
    model = db.Column(db.String(90), nullable=False)  
    status = db.Column(db.String(50), nullable=False) 
    
    # Username della persona a cui è assegnato
    assigned_to = db.Column(db.String(110), nullable=True) 
    up_created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Metodo per convertire l'oggetto in dizionario JSON (usato dalle API)
    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "asset_type": self.asset_type,
            "model": self.model,
            # Se il seriale è NULL nel DB, restituiamo "Da verificare"
            "serial_number": self.serial_number if self.serial_number else "Da verificare",
            "status": self.status,
            "assigned_to": self.assigned_to
        }

    def __repr__(self):
        return f'<Asset {self.name} - {self.serial_number} - {self.status}>'


class Notification(db.Model):
    __tablename__ = 'notifications'
    
    id = db.Column(db.Integer, primary_key=True)
    type = db.Column(db.String(50), nullable=False, index=True) 
    message = db.Column(db.String(255), nullable=False) 
    priority = db.Column(db.String(20), nullable=False, default="normale") 
    
    # Collegamento all'Asset
    asset_id = db.Column(db.Integer, db.ForeignKey('assets.id'), nullable=False)
    asset = db.relationship('Asset', backref=db.backref('notifications'))
    
    # Collegamento all'Utente che ha creato la notifica
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('notifications_created'))
    
    status = db.Column(db.String(20), nullable=False, default='aperta', index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    resolved_at = db.Column(db.DateTime, nullable=True)
    
    # Collegamento all'Utente che ha risolto la notifica (nullable=True perché all'inizio non c'è)
    resolver_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    resolved_by = db.relationship('User', foreign_keys=[resolver_by_id])

    def __repr__(self):
        return f'<Notification {self.type} - Asset {self.asset_id} - {self.status}>'

    # Metodo per segnare la notifica come risolta
    def mark_as_resolved(self, user):
        self.status = 'risolta'
        self.resolved_at = datetime.utcnow()
        self.resolver_by_id = user.id

    # Metodo per l'API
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

#Tabella per i codici di attivazione
class ActivationToken(db.Model):
    __tablename__ = 'activation_tokens'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False) #ForeignKey, guarda nella tabella users, colonna id
    user = db.relationship('User', backref=db.backref('activation_tokens', lazy=True))
    token_hash = db.Column(db.String(256), nullable=False, index=True)
    # Data e ora fino a quando il codice è valido, es. tra 15 minuti
    # Dopo questa data non funziona più, anche se è giusto
    expires_at = db.Column(db.DateTime, nullable=False)

    
    # Data e ora in cui il codice è stato usato
    # Se è NULL / None = ancora non usato, quindi ancora valido
    # Se c'è una data = già usato, non si può riusare
    used_at = db.Column(db.DateTime, nullable=True)

    
    # Data e ora in cui hai creato il codice, si mette da sola
    # Ti serve per capire se è vecchio
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # --- COME SI MOSTRA NEL TERMINALE ---
    def __repr__(self):
        return f'<ActivationToken {self.id} - User {self.user_id}>'

    # Ti dice True / False, così non devi controllare a mano ogni volta
    def is_valid(self):
        # Se è già stato usato, non è valido
        if self.used_at is not None:
            return False
        # Se è scaduto, non è valido
        # datetime.utcnow() = ora esatta di adesso
        if datetime.utcnow() > self.expires_at:
            return False
        # Se non è usato e non è scaduto, è valido
        return True

    # Quando l'utente usa il codice giusto, chiami questa e lui si segna da solo
    def mark_as_used(self):
        # Salva quando è stato usato (ora)
        self.used_at = datetime.utcnow()

    
    # Se lo mandassimo al browser, chiunque potrebbe rubarlo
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

class AuditLog(db.Model):
    __tablename__ = 'audit_logs'
    
    id = db.Column(db.Integer, primary_key=True)
    actor_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    actor = db.relationship('User', foreign_keys=[actor_user_id])
    action = db.Column(db.String(50), nullable=False) #cosa è stato fatto es. Asset User
    entity_type = db.Column(db.String(50), nullable=False) #l'entità su cui è stata fatta l'azione
    entity_id = db.Column(db.Integer, nullable=True) #id del record che è stato modificato

    before_json = db.Column(db.Text, nullable=True)  # JSON prima della modifica 
    after_json = db.Column(db.Text, nullable=True)  # JSON dopo la modifica

    timestamp = db.Column(db.DateTime, default=datetime.utcnow) #dopo la modifica, quando è stata fatta

    def __repr__(self):
        return f'<AuditLog {self.action} by {self.actor_user_id}>'