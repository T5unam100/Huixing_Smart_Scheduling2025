"""Provision only the dedicated local scheduler_web database on port 3307.

Run once after initializing the project-local MySQL instance. Passwords are
generated locally and stored under ignored .runtime/, never in source control.
"""
import json
import secrets
from pathlib import Path
import pymysql

root=Path(__file__).resolve().parents[1]
path=root/'.runtime/web-db.json'
admin_path=root/'.runtime/mysql-admin.json'
admin=json.loads(admin_path.read_text())['password'] if admin_path.exists() else ''
con=pymysql.connect(host='127.0.0.1',port=3307,user='root',password=admin,autocommit=True)
try:
    if path.exists():
        print('Existing configuration retained:',path)
    else:
        password=secrets.token_urlsafe(32)
        with con.cursor() as cur:
            cur.execute('CREATE DATABASE IF NOT EXISTS scheduler_web CHARACTER SET utf8mb4')
            cur.execute("CREATE USER IF NOT EXISTS 'scheduler'@'127.0.0.1' IDENTIFIED BY %s",(password,))
            cur.execute("ALTER USER 'scheduler'@'127.0.0.1' IDENTIFIED BY %s",(password,))
            cur.execute("GRANT ALL PRIVILEGES ON scheduler_web.* TO 'scheduler'@'127.0.0.1'")
        path.write_text(json.dumps({'url':f'mysql://scheduler:{password}@127.0.0.1:3307/scheduler_web'}))
        path.chmod(0o600)
        print('Created scheduler_web and dedicated local application user.')
    if not admin:
        password=secrets.token_urlsafe(32)
        # Store first so initialization can be recovered if the process is interrupted.
        admin_path.write_text(json.dumps({'password':password})); admin_path.chmod(0o600)
        with con.cursor() as cur:
            cur.execute("ALTER USER 'root'@'localhost' IDENTIFIED BY %s",(password,))
        print('Protected local root account with a generated password.')
finally:
    con.close()
