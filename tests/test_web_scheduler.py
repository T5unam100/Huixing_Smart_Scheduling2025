import copy
import json
import os
import pytest
from pydantic import ValidationError
from scheduling_module.schema import Plan
from scheduling_module.engine import solve, events_for, candidate_cost
from scheduling_module.sample import sample_plan


def tiny():
    return {'name':'Test','week_range':[1,1],'days':[1,2],
            'rooms':[{'id':'R','name':'Room','capacity':40}],
            'tasks':[{'id':'A','course_code':'C','course_name':'Course','teacher_id':'T','class_ids':['K'],'class_size':30,'week_hours':'1:2','consecutive_periods':2}],
            'time_limit_seconds':2,'basic_settings':{'centralize_class_classrooms':False,'centralize_teacher_classrooms':False},
            'priority_settings':{'classroom_utilization_weight':1,'course_distribution_weight':1}}


def run(data): return solve(Plan.model_validate(data))


def test_sample_complete():
    r=run(sample_plan())
    assert r['status']=='complete'
    assert r['summary']['scheduled_periods']==32
    assert r['validation']['valid']
    assert all(row['period_start']<=3 for row in r['schedule'] if row['course_code']=='MATH')


@pytest.mark.parametrize('kind,key', [('school',''),('teacher','T'),('class','K'),('course','C'),('classroom','R'),('student','S'),('role','external')])
def test_forbidden_all_entity_types(kind,key):
    p=tiny();p['tasks'][0].update(student_ids=['S'],roles=['external'])
    p['forbidden_settings']=[{'entity_type':kind,'entity_id':key,'days':[1]}]
    r=run(p);assert r['status']=='complete'
    assert r['schedule'][0]['day']==2


def test_no_hard_relaxation():
    p=tiny();p['forbidden_settings']=[{'entity_type':'school'}]
    assert run(p)['status']=='infeasible'
    p['require_all']=False
    r=run(p);assert r['status']=='partial';assert len(r['unassigned'])==1


@pytest.mark.parametrize('field,value', [('assigned_room','missing'),('assigned_room_type','机房'),('assigned_building','other'),('campus','other')])
def test_task_hard_filters(field,value):
    p=tiny();p['tasks'][0][field]=value
    assert run(p)['status']=='infeasible'


def test_capacity_switch():
    p=tiny();p['tasks'][0]['class_size']=50
    assert run(p)['status']=='infeasible'
    p['basic_settings']['enforce_capacity']=False
    assert run(p)['status']=='complete'


def test_fixed_room_switch():
    p=tiny();p['tasks'][0]['fixed_classroom']='missing'
    assert run(p)['status']=='complete'
    p['basic_settings']['use_fixed_classroom']=True
    assert run(p)['status']=='infeasible'


def test_assigned_time_and_consecutive_starts():
    p=tiny();p['tasks'][0]['assigned_time']={'day':2,'period':3}
    r=run(p);assert r['schedule'][0]['day']==2;assert r['schedule'][0]['period_start']==3
    p['basic_settings']['consecutive_settings']={'2':{'enabled':True,'start_periods':[1]}}
    assert run(p)['status']=='infeasible'


def test_remainder_and_course_default():
    p=tiny();p['tasks'][0].update(week_hours='1:3',consecutive_periods=None)
    p['basic_settings']['consecutive_settings']={'C':{'periods':2}}
    assert sorted(e.duration for e in events_for(Plan.model_validate(p)))==[1,2]
    p['basic_settings']['remainder_handling']='reject'
    with pytest.raises(ValueError): run(p)


def test_student_unit():
    p=tiny();p['tasks'][0].update(student_ids=['S'],assigned_time={'day':1,'period':1})
    b=copy.deepcopy(p['tasks'][0]);b.update(id='B',teacher_id='T2',class_ids=['Other'])
    p['tasks'].append(b);p['rooms'].append({'id':'R2','name':'Room 2','capacity':40})
    assert run(p)['status']=='complete'  # classes are different
    p['basic_settings']['min_unit']='student'
    assert run(p)['status']=='infeasible'  # shared student


@pytest.mark.parametrize('field,value',[('teacher_max_daily_periods',1),('teacher_max_weekly_periods',1),('morning_max_periods',1)])
def test_teacher_limits_hard_soft(field,value):
    p=tiny();p['tasks'][0]['assigned_time']={'day':1,'period':1}
    p['time_constraints']={field:value}
    assert run(p)['status']=='infeasible'
    p['time_constraints']['is_hard_constraint']=False
    r=run(p);assert r['status']=='complete';assert any(x['weighted_penalty']>0 and '上限' in x['rule'] for x in r['soft_penalties'])


def test_sport_and_lab_periods():
    p=tiny();p['tasks'][0]['category']='sport';p['time_constraints']={'sport_class_only_afternoon':True}
    assert run(p)['schedule'][0]['period_start']>=5
    p['tasks'][0]['category']='lab';p['time_constraints']={'lab_class_only_evening':True}
    assert run(p)['status']=='infeasible'  # no evening in this timetable
    p['class_schedule']={'total_periods':10,'evening_periods':2};p['time_constraints']['evening_max_periods']=2
    p['basic_settings']['consecutive_settings']={'2':{'enabled':True,'start_periods':[1,3,5,7,9]}}
    assert run(p)['schedule'][0]['period_start']==9


def test_after_sport():
    p=tiny();p['tasks'][0].update(category='sport',assigned_time={'day':1,'period':1})
    b=copy.deepcopy(p['tasks'][0]);b.update(id='B',category='normal',assigned_time={'day':1,'period':3})
    p['tasks'].append(b);p['time_constraints']={'allow_class_after_sport':False}
    assert run(p)['status']=='infeasible'
    p['time_constraints']['is_hard_constraint']=False
    r=run(p);assert r['status']=='complete';assert any(x['rule']=='体育课后不排课' and x['weighted_penalty']>0 for x in r['soft_penalties'])


@pytest.mark.parametrize('rule_type,tc,location',[('prefer_time',{'days':[2]},''),('avoid_time',{'days':[1]},''),('location',{},'missing'),('max_daily_periods',{'value':1},'')])
def test_special_hard_soft(rule_type,tc,location):
    p=tiny();p['tasks'][0]['assigned_time']={'day':1,'period':1}
    p['special_rules']=[{'rule_type':rule_type,'entity_type':'teacher','entity_id':'T','time_constraint':tc,'location_constraint':location,'is_hard_constraint':True}]
    assert run(p)['status']=='infeasible'
    p['special_rules'][0]['is_hard_constraint']=False
    r=run(p);assert r['status']=='complete';assert any(x['rule'].startswith('规则 1') and x['weighted_penalty']>0 for x in r['soft_penalties'])


def test_day_gap():
    p=tiny();p['tasks'][0]['week_hours']='1:4'
    p['special_rules']=[{'rule_type':'min_day_gap','entity_type':'teacher','entity_id':'T','time_constraint':{'value':1},'is_hard_constraint':True}]
    r=run(p);assert {row['day'] for row in r['schedule']}=={1,2}
    p['special_rules'][0]['time_constraint']['value']=2
    assert run(p)['status']=='infeasible'


def test_consecutive_hour_types():
    p=tiny();b=copy.deepcopy(p['tasks'][0]);b.update(id='B',hour_type='实践');p['tasks'].append(b)
    p['basic_settings']['consecutive_arrangement']=True
    r=run(p);a,b=sorted(r['schedule'],key=lambda x:x['task_id'])
    assert a['day']==b['day'];assert b['period_start']==a['period_end']+1


def test_existing_schedule_lock():
    p=tiny();r=run(p);row=r['schedule'][0]
    p['basic_settings']['clear_existing_schedule']=False
    p['existing_schedule']=[{k:row[k] for k in ('event_id','room_id','day','period_start')}]
    assert run(p)['schedule']==r['schedule']
    p['forbidden_settings']=[{'entity_type':'school','days':[row['day']]}]
    assert run(p)['status']=='infeasible'


def test_priority_in_partial_schedule():
    p=tiny();p['require_all']=False;p['tasks'][0]['assigned_time']={'day':1,'period':1}
    b=copy.deepcopy(p['tasks'][0]);b.update(id='B',major='preferred');p['tasks'].append(b)
    p['priority_settings']['major_type_priority']='preferred'
    r=run(p);assert r['status']=='partial';assert r['schedule'][0]['task_id']=='B'


def test_invalid_inputs_rejected():
    p=tiny();p['special_rules']=[{'rule_type':'unimplemented'}]
    with pytest.raises(ValidationError): Plan.model_validate(p)
    p=tiny();p['basic_settings']['min_unit']='student'
    with pytest.raises(ValidationError): Plan.model_validate(p)
    p=tiny();p['class_schedule']={'total_periods':6}
    with pytest.raises(ValidationError): Plan.model_validate(p)


def test_unknown_entity_rejected():
    p=tiny();p['forbidden_settings']=[{'entity_type':'teacher','entity_id':'TYPO'}]
    with pytest.raises(ValidationError): Plan.model_validate(p)


@pytest.mark.parametrize('pattern,expected',[(':2',[2,2,1]),('1-3:',[2,2,1]),(':',[2,2,1])])
def test_total_hours_inference(pattern,expected):
    p=tiny();p['week_range']=[1,3];p['tasks'][0].update(week_hours=pattern,open_hours=5)
    events=events_for(Plan.model_validate(p))
    assert [sum(e.duration for e in events if e.week==w) for w in range(1,4)]==expected


def test_legacy_consecutive_alias():
    p=tiny();p['basic_settings']['consecutive_settings']={'two_periods':{'enabled':True,'start_periods':[3]}}
    assert run(p)['schedule'][0]['period_start']==3


def test_independent_aggregate_audit_detects_corruption():
    from scheduling_module.engine import audit
    p=tiny();r=run(p);p['time_constraints']={'teacher_max_daily_periods':1}
    assert not audit(Plan.model_validate(p),r['schedule'])['valid']


@pytest.mark.skipif(not os.environ.get('TEST_MYSQL'),reason='Set TEST_MYSQL=1 for real database integration')
def test_mysql_full_workflow():
    from webapp.server import create_app
    from webapp import storage
    storage.initialize();app=create_app();client=app.test_client()
    assert client.get('/').status_code==200
    assert client.get('/api/health').json['database']=='MySQL'
    assert client.post('/api/plans',json={'name':'bad'}).status_code==422
    response=client.post('/api/plans',json=tiny());assert response.status_code==201
    key=response.json['id']
    try:
        assert client.get('/api/plans/'+key).json['config']['name']=='Test'
        assert client.put('/api/plans/'+key,json={'revision':99,'config':tiny()}).status_code==409
        assert client.put('/api/plans/'+key,json={'revision':1,'config':tiny()}).json['revision']==2
        response=client.post('/api/plans/'+key+'/runs',json={});assert response.status_code==200
        r=response.json;assert r['result']['status']=='complete'
        assert client.get('/api/runs/'+r['id']).json['input_snapshot']['name']=='Test'
        assert json.loads(client.get('/api/runs/'+r['id']+'/export').data)['validation']['valid']
        assert len(client.get('/api/plans/'+key+'/runs').json)==1
        course=r['result']['schedule'][0]
        adjustment={'event_id':course['event_id'],'day':3-course['day'],'period_start':1,'room_id':'R'}
        adjusted=client.post('/api/runs/'+r['id']+'/adjust',json=adjustment)
        assert adjusted.status_code==201
        child=adjusted.json
        assert child['result']['adjustment']['parent_run_id']==r['id']
        assert client.get('/api/runs/'+r['id']).json['result']==r['result']
        assert client.get('/api/runs/'+child['id']).json['result']['validation']['valid']
        assert client.post('/api/runs/'+r['id']+'/adjust',json={**adjustment,'day':7}).status_code==422
        assert client.get('/api/sessions/'+key).json['id']==key
        schemes=client.get('/api/sessions/'+key+'/schemes').json
        assert {s['id'] for s in schemes}=={r['id'],child['id']}
        meta={'name':'选定课表 A','favorite':True,'archived':True}
        assert client.put('/api/schemes/'+r['id'],json=meta).status_code==200
        updated=next(s for s in client.get('/api/sessions/'+key+'/schemes').json if s['id']==r['id'])
        assert updated['name']==meta['name'] and updated['favorite'] and updated['archived']
        assert client.put('/api/schemes/'+r['id'],json={**meta,'favorite':'yes'}).status_code==422
        modified=tiny();modified['name']='会话已修改'
        assert client.put('/api/sessions/'+key,json={'revision':2,'config':modified}).status_code==200
        assert client.get('/api/runs/'+r['id']).json['input_snapshot']['name']=='Test'
        assert client.put('/api/schemes/'+r['id'],json={**meta,'archived':False}).json['archived'] is False
        other=client.post('/api/sessions',json=tiny()).json['id']
        try:
            assert client.get('/api/sessions/'+other+'/schemes').json==[]
            assert client.get('/api/sessions/'+other).json['config']['name']=='Test'
        finally:
            storage.query('DELETE FROM web_plans WHERE id=%s',(other,))
    finally:
        storage.query('DELETE m FROM web_scheme_meta m JOIN web_runs r ON r.id=m.run_id WHERE r.plan_id=%s',(key,))
        storage.query('DELETE FROM web_runs WHERE plan_id=%s',(key,))
        storage.query('DELETE FROM web_plans WHERE id=%s',(key,))
