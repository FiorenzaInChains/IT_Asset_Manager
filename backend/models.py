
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
    serial_number = db.Column(db.String(100), unique=True, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    warranty_until = db.Column(db.DateTime, nullable=True)
    asset_type = db.Column(db.String(50), nullable=False) #es. "PC"
    model = db.Column(db.String(90), nullable=False) #es. "Dell XPS 13" 
    status = db.Column(db.String(50), nullable=False) #es. "In Storage" 
    assigned_to = db.Column(db.String(110), nullable=True) #es. "alfrix"
    up_created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<Asset {self.name} - {self.serial_number} - {self.status}>'

