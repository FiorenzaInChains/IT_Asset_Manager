# backend/database.py

from flask_sqlalchemy import SQLAlchemy

# istanza pulita di SQLAlchemy separata dai modelli e dall'app
db = SQLAlchemy()