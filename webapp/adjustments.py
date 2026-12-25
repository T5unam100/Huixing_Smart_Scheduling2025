"""Manual adjustments preserve the original task/week and audit the full timetable."""
from copy import deepcopy
from scheduling_module.engine import audit


def move_course(plan, original, body, parent_id):
    if not isinstance(body,dict) or set(body)!={'event_id','day','period_start','room_id'}:
        raise ValueError('调课需要课次 ID、星期、起始节次和教室 ID')
    if type(body['day']) is not int or type(body['period_start']) is not int:
        raise ValueError('星期和起始节次必须为整数')
    if not isinstance(body['event_id'],str) or not isinstance(body['room_id'],str):
        raise ValueError('课次和教室 ID 必须为字符串')
    if not 1<=body['day']<=7 or not 1<=body['period_start']<=plan.class_schedule.total_periods:
        raise ValueError('调课时间超出范围')
    room=next((r for r in plan.rooms if r.id==body['room_id']),None)
    if room is None: raise ValueError('教室不在该方案的配置快照中')
    result=deepcopy(original)
    row=next((r for r in result.get('schedule',[]) if r['event_id']==body['event_id']),None)
    if row is None: raise ValueError('课次不存在于该方案中')
    before={k:row[k] for k in ('day','period_start','room_id')}
    if all(before[k]==body[k] for k in before): raise ValueError('课次位置没有变化')
    duration=row['period_end']-row['period_start']+1
    row.update(day=body['day'],period_start=body['period_start'],period_end=body['period_start']+duration-1,
               room_id=room.id,room_name=room.name,campus=room.campus,building=room.building)
    validation=audit(plan,result['schedule'])
    if not validation['valid']:
        raise ValueError('调课未通过硬约束校验：'+'；'.join(dict.fromkeys(validation['violations'])))
    result['schedule'].sort(key=lambda r:(r['week'],r['day'],r['period_start'],r['task_id']))
    result['validation']=validation
    result['solver_status']='MANUALLY_ADJUSTED'
    result.pop('completion_search_status',None);result.pop('preference_search_status',None)
    result['soft_penalties']=[]
    result['soft_evaluation_status']='not_recomputed_after_manual_edit'
    result['adjustment']={'parent_run_id':parent_id,'event_id':body['event_id'],'before':before,
                          'after':{k:body[k] for k in before}}
    return result
