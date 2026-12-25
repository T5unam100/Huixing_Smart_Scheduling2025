"""Start local MySQL (if needed) and the Flask website. Ctrl-C shuts down owned processes."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]


def port_open(port):
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=1): return True
    except OSError: return False


def main():
    os.chdir(ROOT)
    owned=[]
    try:
        if not os.environ.get('SCHEDULER_DATABASE_URL'):
            if not port_open(3307):
                binaries=list((ROOT/'.runtime').glob('mysql-*/bin/mysqld'))
                if not binaries or not (ROOT/'.runtime/mysql-local/mysql').exists():
                    raise SystemExit('Initialize MySQL first; see docs/WEB.md, or set SCHEDULER_DATABASE_URL.')
                binary=binaries[0]
                process=subprocess.Popen([str(binary),'--no-defaults',f'--basedir={binary.parent.parent}',f'--datadir={ROOT}/.runtime/mysql-local','--bind-address=127.0.0.1','--port=3307',f'--socket={ROOT}/.runtime/mysql.sock','--mysqlx=OFF',f'--pid-file={ROOT}/.runtime/mysql.pid',f'--log-error={ROOT}/.runtime/mysql.log'])
                owned.append(process)
                for _ in range(60):
                    if port_open(3307): break
                    if process.poll() is not None: raise SystemExit('MySQL failed. See .runtime/mysql.log.')
                    time.sleep(.5)
                else: raise SystemExit('MySQL startup timed out.')
            if not (ROOT/'.runtime/web-db.json').exists():
                subprocess.run([sys.executable,'scripts/bootstrap_web_db.py'],check=True)
        if port_open(5050):
            raise SystemExit('Port 5050 is already in use. The website may already be running.')
        print('Website: http://127.0.0.1:5050 — Ctrl-C to stop',flush=True)
        web=subprocess.Popen([sys.executable,'-m','webapp.server']);owned.append(web);web.wait()
    except KeyboardInterrupt:
        print('\nStopping processes started by this launcher.')
    finally:
        for process in reversed(owned):
            if process.poll() is None:
                process.terminate()
                try: process.wait(timeout=20)
                except subprocess.TimeoutExpired: print(f'Process {process.pid} is still shutting down; check its log.')


if __name__=='__main__': main()
