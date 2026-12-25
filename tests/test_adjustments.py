from copy import deepcopy
import pytest
from scheduling_module.schema import Plan
from scheduling_module.engine import solve
from webapp.adjustments import move_course


@pytest.fixture
def scheduled():
    p=Plan.model_validate({'name':'调课测试','week_range':[1,1],'days':[1,2],
        'rooms':[{'id':'R','name':'Room','capacity':40},{'id':'R2','name':'Other','capacity':50}],
        'tasks':[{'id':'A','course_code':'C','course_name':'Course','teacher_id':'T','class_ids':['K'],
                  'class_size':30,'week_hours':'1:2','consecutive_periods':2}],
        'time_limit_seconds':2})
    return p,solve(p)


def change(r):
    row=r['schedule'][0]
    return dict(event_id=row['event_id'],day=3-row['day'],period_start=1,room_id='R2')


def test_move_preserves_original_and_duration(scheduled):
    p,r=scheduled;before=deepcopy(r)
    edited=move_course(p,r,change(r),'parent')
    assert r==before
    assert edited['validation']['valid']
    assert edited['schedule'][0]['period_end']==2
    assert edited['adjustment']['parent_run_id']=='parent'
    assert edited['schedule'][0]['room_name']=='Other'
    assert edited['soft_penalties']==[]


@pytest.mark.parametrize('patch',[{'day':7},{'period_start':8},{'room_id':'missing'},
    {'event_id':'missing'},{'day':True},{'week':2}])
def test_invalid_move(scheduled,patch):
    p,r=scheduled
    with pytest.raises(ValueError):move_course(p,r,{**change(r),**patch},'parent')


def test_locked_and_conflicting_move(scheduled):
    p,r=scheduled;row=r['schedule'][0]
    p.basic_settings.clear_existing_schedule=False
    p.existing_schedule=[{k:row[k] for k in ('event_id','room_id','day','period_start')}]
    with pytest.raises(ValueError,match='锁定'):move_course(p,r,change(r),'parent')
    p.basic_settings.clear_existing_schedule=True
    p.tasks.append(p.tasks[0].model_copy(update={'id':'B','teacher_id':'OTHER','class_ids':['OTHER']}))
    r=solve(p);first,second=r['schedule']
    with pytest.raises(ValueError,match='冲突'):
        move_course(p,r,dict(event_id=first['event_id'],day=second['day'],period_start=second['period_start'],room_id=second['room_id']),'parent')
