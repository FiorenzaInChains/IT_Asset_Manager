

from datetime import datetime

from database import db


class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False) #tabellautenti
    email = db.Column(db.String(120), unique=True, nullable=False)
    role = db.Column(db.String(30), nullable=False)  
    full_name = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)



    def __repr__(self):
        return f'<User {self.username} - {self.role}>'

class Asset(db.Model):
    __tablename__ = 'assets'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    asset_tag = db.Column(db.String(50), unique=True, nullable=False, index=True) #es. "ASSET-001" pc. "002"
    serial_number = db.Column(db.String(100), unique=True, nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    warranty_until = db.Column(db.DateTime, nullable=True)
    asset_type = db.Column(db.String(50), nullable=False) #es. "PC"
    model = db.Column(db.String(90), nullable=False) #es. "Dell XPS 13" 
    status = db.Column(db.String(50), nullable=False) #es. "In Storage" 
    assigned_to = db.Column(db.String(110), nullable=True) #es. "alfrix"
    up_created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<Asset {self.name} - {self.serial_number} - {self.status}>'

class Notification(db.Model):
    __tablename__ = 'notifications'
    id = db.Column(db.Integer, primary_key=True)
    type = db.Column(db.String(50), nullable=False, index = True) #tipo di notica es. "Seriale" ecc.ù
    message = db.Column(db.String(255), nullable=False) #messaggio visualizzato dall'utente
    priority = db.Column(db.String(20), nullable=False) #è urgente? alta o bassa

#---E' COLLEGATA ALLA TABELLA ASSET, QUINDI OGNI NOTIFICA E' RELATIVA AD UN ASSET SPECIFICO ---
asset_id = db.Column(db.Integer, db.ForeignKey('assets.id'), nullable=False) ##E' COLEGATA AL PC/ASSET DI CUI PARLA LA NOTIFICA
asset = db.relationship('Asset', backref=db.backref('notifications')) #collego direttamente all'Asset, così si può fare notifica.asset.name

user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)#chi ha creato la notifica 
user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('notifications_created')) #collegamento diretto all'utente che l'ha creata.

#STATO

status = db.Column(db.String(20), nullable=False, default='aperta', index=True) #se da risolvere aperta, risolta se è già sistemata
created_at = db.Column(db.DateTime, default=datetime.utcnow)
resolved_at = db.Column(db.DateTime, nullable=True) #data e ora in cui è stata risolta
resolver_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True) #id dell'utente che ha risolto  
resolved_by = db.relationship('User', foreign_keys=[resolver_by_id]) #collegamento diretto all'utente che l'ha risolta

def __repr__(self):
        return f'<Notification {self.type} - Asset {self.asset_id} - {self.status}>'  #come si mostra nel terminale

#Segna come risolta la notifica, impostando lo stato su risolta

def mark_as_resolved(self, user):
        self.status = 'risolta'
        self.resolved_at = datetime.utcnow()
        self.resolver_by_id = user.id

#Trasforma in dizionario per l'API/sito, senza Flask non sa come mandare la notifica al browser

def to_dict(self):
        return {
            'id': self.id, #id della notifica
            'type': self.type,
            'message': self.message,
            'priority': self.priority, 
            'asset_id': self.asset_id,
            'status': self.status, #stato aperta o risolta
            'asset_tag': self.asset.asset_tag if self.asset else None,
            'asset_name': self.asset.name if self.asset else None, #id del pc collegato
            'user_id': self.user_id, 
            'created_by': self.user.username if self.user else None,
            #chi l'ha creata id e nome utente
            #usiamo il ciclo if per non andare in errore se asset è vuoto 
            #chi l'ha risolta se c'è altrimenti None
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'resolved_at': self.resolved_at.isoformat() if self.resolved_at else None,
            'resolved_by': self.resolved_by.username if self.resolved_by else None,
        } 
