import os

# Get the base directory of the current file
basedir = os.path.abspath(os.path.dirname(__file__))


class Config:
    # Database configuration
    # Use SQLite database and define its location within the 'instance' folder
    SQLALCHEMY_DATABASE_URI = os.getenv(
        'DATABASE_URL',
        'mysql+pymysql://root:password@localhost/smart_scheduler'
    )
    # Disable SQLAlchemy event notifications for better performance
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Application secret keys
    SECRET_KEY = os.getenv('SECRET_KEY', 'development-only-change-me')
    JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY', 'development-only-change-me')

    # Flask-Mail configuration
    # Use qq's SMTP server for sending emails
    MAIL_SERVER = 'smtp.qq.com'
    MAIL_PORT = 465  # SMTP port for SSL
    MAIL_USE_TLS = False  # Do not use TLS encryption
    MAIL_USE_SSL = True  # Use SSL encryption for secure communication
    MAIL_USERNAME = os.getenv('MAIL_USERNAME')
    MAIL_PASSWORD = os.getenv('MAIL_PASSWORD')
    # Default sender for outgoing emails
    MAIL_DEFAULT_SENDER = ('SmartScheduler', os.getenv('MAIL_USERNAME', 'noreply@example.com'))

    # Logging configuration
    # Directory for storing log files
    LOG_FOLDER = os.path.join(os.getcwd(), 'logs')
