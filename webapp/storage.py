import json
import os
from pathlib import Path
from contextlib import contextmanager
from urllib.parse import urlparse, unquote
import pymysql


@contextmanager
def connection():
    configured = os.environ.get('SCHEDULER_DATABASE_URL')
    if not configured:
        path=Path(__file__).resolve().parents[1]/'.runtime/web-db.json'
        if not path.exists(): raise ValueError('请配置 SCHEDULER_DATABASE_URL 或运行本地数据库初始化脚本')
        configured=json.loads(path.read_text())['url']
    url = urlparse(configured)
    if url.scheme not in ('mysql','mysql+pymysql'):
        raise ValueError('SCHEDULER_DATABASE_URL must use MySQL')
    con=pymysql.connect(host=url.hostname or '127.0.0.1',port=url.port or 3306,user=unquote(url.username or ''),password=unquote(url.password or ''),database=url.path.lstrip('/'),charset='utf8mb4',cursorclass=pymysql.cursors.DictCursor,connect_timeout=5)
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback(); raise
    finally: con.close()


def initialize():
    with connection() as con, con.cursor() as cur:
        cur.execute('''CREATE TABLE IF NOT EXISTS web_plans (
          id CHAR(36) PRIMARY KEY, name VARCHAR(120) NOT NULL,
          config JSON NOT NULL, revision INT NOT NULL DEFAULT 1,
          created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
          updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4''')
        cur.execute('''CREATE TABLE IF NOT EXISTS web_runs (
          id CHAR(36) PRIMARY KEY, plan_id CHAR(36) NOT NULL,
          plan_revision INT NOT NULL, input_snapshot JSON NOT NULL,
          status VARCHAR(30) NOT NULL, result JSON NULL,
          created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY (plan_id) REFERENCES web_plans(id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4''')
        cur.execute('''CREATE TABLE IF NOT EXISTS web_scheme_meta (
          run_id CHAR(36) PRIMARY KEY, name VARCHAR(120) NOT NULL,
          favorite BOOLEAN NOT NULL DEFAULT FALSE,
          archived BOOLEAN NOT NULL DEFAULT FALSE,
          FOREIGN KEY (run_id) REFERENCES web_runs(id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4''')


def query(sql, args=(), one=False):
    with connection() as con, con.cursor() as cur:
        cur.execute(sql,args)
        return cur.fetchone() if one else cur.fetchall()


def encode(obj): return json.dumps(obj,ensure_ascii=False)
