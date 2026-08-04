from app.extensions import db, bcrypt


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    # Unique username for the user
    username = db.Column(db.String(50), unique=True, nullable=False)
    # Unique email address for the user
    email = db.Column(db.String(100), unique=True, nullable=False)
    # Hashed password for secure authentication
    password_hash = db.Column(db.String(128), nullable=False)
    # Role of the user (e.g., 'user', 'admin')
    role = db.Column(db.String(50), nullable=False, default='teacher')

    def set_password(self, password):
        self.password_hash = (
            bcrypt.generate_password_hash(password).decode('utf-8'))

    def check_password(self, password):
        return bcrypt.check_password_hash(self.password_hash, password)

