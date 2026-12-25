import json
import uuid
from pathlib import Path
from flask import Flask, jsonify, request, send_from_directory
from pydantic import ValidationError
from werkzeug.exceptions import HTTPException
from scheduling_module.schema import Plan
from scheduling_module.engine import solve, events_for
from scheduling_module.sample import sample_plan
from . import storage as db


def create_app():
    app=Flask(__name__,static_folder='static',static_url_path='/static')
    app.json.sort_keys=False
    app.config['MAX_CONTENT_LENGTH']=2*1024*1024

    @app.errorhandler(ValidationError)
    def invalid(exc):
        return jsonify(error='配置校验失败',details=json.loads(exc.json(include_url=False,include_context=False))),422

    @app.errorhandler(ValueError)
    def invalid_value(exc): return jsonify(error=str(exc)),422

    @app.errorhandler(Exception)
    def unexpected(exc):
        if isinstance(exc,HTTPException): return jsonify(error=exc.description),exc.code
        app.logger.exception('Request failed')
        return jsonify(error='服务执行失败，请查看服务端日志'),500

    @app.before_request
    def same_origin():
        if request.method in ('POST','PUT','DELETE') and request.headers.get('Origin') and request.headers['Origin'] != request.host_url.rstrip('/'):
            return jsonify(error='不允许跨站写入'),403

    @app.after_request
    def headers(response):
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Content-Security-Policy']="default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; frame-ancestors 'none'"
        return response

    @app.get('/')
    def home(): return send_from_directory(app.static_folder,'index.html')

    @app.get('/api/health')
    def health():
        result=db.query('SELECT VERSION() AS version',one=True)
        return jsonify(status='ok',database='MySQL',version=result['version'],module='排课模块',engine='constraint_adapter_cp_sat')

    @app.get('/api/schema')
    def schema(): return jsonify(Plan.model_json_schema())

    @app.get('/api/sample')
    def sample(): return jsonify(sample_plan())

    @app.post('/api/import/preview')
    def import_preview():
        from .importer import preview
        try:
            base=json.loads(request.form.get('config','{}'))
        except json.JSONDecodeError:
            raise ValueError('会话配置不是合法 JSON')
        enabled=request.form.get('use_jev','false')
        if enabled not in ('true','false'):
            raise ValueError('use_jev 必须为 true 或 false')
        return jsonify(preview(request.files.getlist('files'),base,request.form.get('target','auto'),enabled=='true'))

    @app.get('/api/import/jev-status')
    def jev_status():
        from .jev import status
        return jsonify(status())

    @app.post('/api/validate')
    def validate():
        plan=Plan.model_validate(request.get_json())
        events=events_for(plan)
        return jsonify(valid=True,tasks=len(plan.tasks),events=len(events),config=plan.model_dump())

    @app.get('/api/sessions')
    @app.get('/api/plans')
    def plans(): return jsonify(db.query('SELECT id,name,revision,updated_at FROM web_plans ORDER BY updated_at DESC'))

    @app.post('/api/sessions')
    @app.post('/api/plans')
    def save():
        plan=Plan.model_validate(request.get_json()); events_for(plan)
        key=str(uuid.uuid4())
        db.query('INSERT INTO web_plans(id,name,config) VALUES(%s,%s,%s)',(key,plan.name,db.encode(plan.model_dump())))
        return jsonify(id=key,revision=1),201

    @app.get('/api/sessions/<key>')
    @app.get('/api/plans/<key>')
    def get_plan(key):
        row=db.query('SELECT * FROM web_plans WHERE id=%s',(key,),one=True)
        if not row: return jsonify(error='方案不存在'),404
        row['config']=json.loads(row['config']); return jsonify(row)

    @app.put('/api/sessions/<key>')
    @app.put('/api/plans/<key>')
    def update(key):
        body=request.get_json(); revision=body.get('revision')
        plan=Plan.model_validate(body.get('config')); events_for(plan)
        with db.connection() as con,con.cursor() as cur:
            cur.execute('UPDATE web_plans SET name=%s,config=%s,revision=revision+1 WHERE id=%s AND revision=%s',(plan.name,db.encode(plan.model_dump()),key,revision))
            if not cur.rowcount: return jsonify(error='方案已被更新或不存在，请重新加载'),409
        return jsonify(id=key,revision=revision+1)

    @app.post('/api/sessions/<key>/runs')
    @app.post('/api/plans/<key>/runs')
    def run(key):
        row=db.query('SELECT * FROM web_plans WHERE id=%s',(key,),one=True)
        if not row: return jsonify(error='方案不存在'),404
        run_id=str(uuid.uuid4()); payload=json.loads(row['config'])
        db.query('INSERT INTO web_runs(id,plan_id,plan_revision,input_snapshot,status) VALUES(%s,%s,%s,%s,%s)',(run_id,key,row['revision'],db.encode(payload),'running'))
        try:
            result=solve(Plan.model_validate(payload))
            db.query('UPDATE web_runs SET status=%s,result=%s WHERE id=%s',(result['status'],db.encode(result),run_id))
        except Exception:
            db.query('UPDATE web_runs SET status=%s WHERE id=%s',('error',run_id)); raise
        return jsonify(id=run_id,plan_id=key,plan_revision=row['revision'],result=result)

    @app.get('/api/sessions/<key>/runs')
    @app.get('/api/plans/<key>/runs')
    def history(key): return jsonify(db.query('SELECT id,plan_revision,status,created_at FROM web_runs WHERE plan_id=%s ORDER BY created_at DESC',(key,)))

    @app.get('/api/runs/<key>')
    def get_run(key):
        row=db.query('SELECT * FROM web_runs WHERE id=%s',(key,),one=True)
        if not row: return jsonify(error='运行不存在'),404
        row['input_snapshot']=json.loads(row['input_snapshot'])
        row['result']=json.loads(row['result']) if row['result'] else None
        return jsonify(row)

    @app.post('/api/runs/<key>/adjust')
    def adjust_run(key):
        from .adjustments import move_course
        row=db.query('SELECT * FROM web_runs WHERE id=%s',(key,),one=True)
        if not row or row['status'] not in ('complete','partial') or not row['result']:
            return jsonify(error='没有可调整的课表方案'),404
        payload=json.loads(row['input_snapshot'])
        result=move_course(Plan.model_validate(payload),json.loads(row['result']),request.get_json(),key)
        new_id=str(uuid.uuid4())
        with db.connection() as con,con.cursor() as cur:
            cur.execute('INSERT INTO web_runs(id,plan_id,plan_revision,input_snapshot,status,result) VALUES(%s,%s,%s,%s,%s,%s)',
                        (new_id,row['plan_id'],row['plan_revision'],db.encode(payload),result['status'],db.encode(result)))
            cur.execute('INSERT INTO web_scheme_meta(run_id,name) VALUES(%s,%s)',(new_id,'手动调课 · '+new_id[:8]))
        return jsonify(id=new_id,result=result,input_snapshot=payload),201

    @app.get('/api/runs/<key>/export')
    def export(key):
        row=db.query('SELECT result FROM web_runs WHERE id=%s',(key,),one=True)
        if not row or not row['result']: return jsonify(error='结果不存在'),404
        return app.response_class(row['result'],mimetype='application/json',headers={'Content-Disposition':f'attachment; filename="schedule-{key}.json"'})

    @app.get('/api/sessions/<key>/schemes')
    def schemes(key):
        if not db.query('SELECT id FROM web_plans WHERE id=%s',(key,),one=True):
            return jsonify(error='会话不存在'),404
        return jsonify(db.query('''SELECT r.id,r.plan_id AS session_id,r.plan_revision,
          r.status,r.created_at,COALESCE(m.name,CONCAT('课表方案 · ',LEFT(r.id,8))) AS name,
          COALESCE(m.favorite,0) AS favorite,COALESCE(m.archived,0) AS archived
          FROM web_runs r LEFT JOIN web_scheme_meta m ON m.run_id=r.id
          WHERE r.plan_id=%s AND r.status IN ('complete','partial')
          ORDER BY COALESCE(m.favorite,0) DESC,r.created_at DESC''',(key,)))

    @app.put('/api/schemes/<key>')
    def manage_scheme(key):
        body=request.get_json()
        if not isinstance(body,dict) or set(body)!={'name','favorite','archived'}:
            raise ValueError('请提供方案名称、收藏状态和归档状态')
        name=body['name']
        if not isinstance(name,str) or not 1<=len(name.strip())<=120:
            raise ValueError('方案名称须为 1–120 个字符')
        if type(body['favorite']) is not bool or type(body['archived']) is not bool:
            raise ValueError('收藏和归档状态须为布尔值')
        row=db.query('SELECT status FROM web_runs WHERE id=%s',(key,),one=True)
        if not row or row['status'] not in ('complete','partial'):
            return jsonify(error='课表方案不存在；无解或失败的运行不属于课表方案'),404
        db.query('''INSERT INTO web_scheme_meta(run_id,name,favorite,archived) VALUES(%s,%s,%s,%s)
          ON DUPLICATE KEY UPDATE name=%s,favorite=%s,archived=%s''',
          (key,name.strip(),body['favorite'],body['archived'],name.strip(),body['favorite'],body['archived']))
        return jsonify(id=key,name=name.strip(),favorite=body['favorite'],archived=body['archived'])

    return app


if __name__=='__main__':
    db.initialize()
    create_app().run(host='127.0.0.1',port=5050,debug=False,threaded=True)
