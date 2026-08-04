from flask import Flask, send_from_directory, jsonify
from app.extensions import init_extensions, db
from app.config import Config
from app.blueprints import register_blueprints
import pymysql
from app.blueprints.algorithm.routes import run_genetic_schedule
pymysql.install_as_MySQLdb()


def create_app():
    # Initialize Flask app with static file settings
    app = Flask(__name__)
    app.config.from_object(Config)  # Load configuration from Config class

    # 启用调试模式
    app.config['DEBUG'] = True

    # Initialize extensions (e.g., database, authentication, etc.)
    init_extensions(app)

    # Register blueprints for modular routing
    register_blueprints(app)
    print('App created')
    # Create the database and tables within the application context
    with app.app_context():
        db.create_all()  # Ensure all database tables are created

    # Add routes for serving static files
    @app.route('/')
    def serve_vue():
        return send_from_directory(app.static_folder, 'index.html')

    @app.route('/run_schedule', methods=['POST'])
    def run_schedule():
        # 调用算法函数
        result = run_genetic_schedule()
        
        # 返回结果
        return result

    @app.route('/<path:path>')
    def static_files(path):
        # Return files from the dist folder
        return send_from_directory(app.static_folder, path)
    return app
