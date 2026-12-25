"""Constraint adapter for the original scheduling data structures.

Legacy genetic/LSTM code remains in app/blueprints/algorithm. This explicit engine
implements the configurable web contract without claiming to execute that engine.
"""
from collections import defaultdict
from dataclasses import dataclass
import re
from ortools.sat.python import cp_model
from .schema import Plan


@dataclass
class Event:
    id: str
    task: object
    week: int
    index: int
    duration: int


def events_for(plan):
    events = []
    for task in plan.tasks:
        hours = {}
        pattern=task.week_hours.strip()
        if not pattern or pattern==':' or re.fullmatch(r'(?:\d+(?:-\d+)?)?:\d*',pattern) and (pattern.startswith(':') or pattern.endswith(':')):
            if task.open_hours is None:
                raise ValueError(f'{task.id}: 省略周次或周学时时必须填写 open_hours')
            week_text, _, hour_text=pattern.partition(':')
            if week_text:
                parts=week_text.split('-'); first=int(parts[0]);last=int(parts[-1])
            else: first,last=plan.week_range
            if not plan.week_range[0]<=first<=last<=plan.week_range[1]:
                raise ValueError(f'{task.id}: 任务周次必须位于方案周次内')
            remaining=task.open_hours
            if hour_text:
                per_week=int(hour_text)
                if not 1<=per_week<=84: raise ValueError('每周课时必须在 1–84 之间')
                for week in range(first,last+1):
                    if not remaining: break
                    hours[week]=min(per_week,remaining);remaining-=hours[week]
                if remaining: raise ValueError(f'{task.id}: 周次不足以完成 open_hours')
            else:
                base,extra=divmod(remaining,last-first+1)
                hours={w:base+(w-first<extra) for w in range(first,last+1)}
            pattern=''
        for segment in pattern.split(',') if pattern else []:
            match = re.fullmatch(r'\s*(\d+)(?:-(\d+))?:(\d+)\s*', segment)
            if not match:
                raise ValueError(f'{task.id}: 周学时格式应为 1-2:4，允许逗号分段')
            first, last, count = int(match[1]), int(match[2] or match[1]), int(match[3])
            if not 1 <= first <= last <= 52 or not 1 <= count <= 84:
                raise ValueError(f'{task.id}: 周次或周学时超出范围')
            for week in range(first,last+1):
                if week in hours:
                    raise ValueError(f'{task.id}: 周次范围重叠')
                if not plan.week_range[0] <= week <= plan.week_range[1]:
                    raise ValueError(f'{task.id}: 任务周次必须位于方案周次内')
                hours[week] = count
        if task.open_hours is not None and sum(hours.values())!=task.open_hours:
            raise ValueError(f'{task.id}: week_hours 总课时与 open_hours 不一致')
        duration = task.consecutive_periods or plan.basic_settings.consecutive_settings.get(task.course_code,{}).get('periods',2)
        for week, count in hours.items():
            if count % duration and plan.basic_settings.remainder_handling == 'reject':
                raise ValueError(f'{task.id}: 周学时不能整除连排节数，当前余数策略为 reject')
            sizes = [duration] * (count // duration) + ([count % duration] if count % duration else [])
            for i, size in enumerate(sizes):
                events.append(Event(f'{task.id}:{week}:{i+1}',task,week,i+1,size))
    if len(events) > 600:
        raise ValueError('交互版一次最多 600 个周课次，请按院系或周次拆分方案')
    return events


def matches(rule, task, room=None):
    kind, key = rule.entity_type, str(rule.entity_id)
    return (kind == 'school' or
            kind == 'teacher' and key == task.teacher_id or
            kind == 'class' and key in task.class_ids or
            kind == 'student' and key in task.student_ids or
            kind == 'role' and key in task.roles or
            kind == 'course' and key == task.course_code or
            kind == 'classroom' and room is not None and key in (room.id,room.name))


def time_match(tc, week, day, periods, all_periods=False):
    if tc.get('weeks') and week not in tc['weeks']:
        return False
    if tc.get('days') and day not in tc['days']:
        return False
    if tc.get('periods'):
        return all(p in tc['periods'] for p in periods) if all_periods else any(p in tc['periods'] for p in periods)
    return True


def period_group(plan, period):
    bell = plan.class_schedule
    return 'morning' if period <= bell.morning_periods else 'afternoon' if period <= bell.morning_periods + bell.afternoon_periods else 'evening'


def candidate_cost(plan, event, room, day, start):
    """Return hard rejection reasons and soft penalties for one placement."""
    task, b, limits = event.task, plan.basic_settings, plan.time_constraints
    periods = list(range(start,start+event.duration))
    hard, soft = [], []
    if not room.enabled: hard.append('教室停用')
    if task.campus != room.campus: hard.append('校区不符')
    if b.enforce_capacity and room.capacity < task.class_size: hard.append('教室容量不足')
    if task.assigned_room and task.assigned_room not in (room.id,room.name): hard.append('指定教室不符')
    if task.assigned_room_type and task.assigned_room_type != room.room_type: hard.append('指定教室类型不符')
    if task.assigned_building and task.assigned_building != room.building: hard.append('指定教学楼不符')
    if b.use_fixed_classroom and task.fixed_classroom and task.fixed_classroom not in (room.id,room.name): hard.append('固定教室不符')
    if task.assigned_time and (day != task.assigned_time['day'] or start != task.assigned_time['period']): hard.append('指定时间不符')
    cs = b.consecutive_settings.get(str(event.duration))
    if cs and (not cs.get('enabled',True) or 'start_periods' in cs and start not in cs['start_periods']): hard.append('连排起始节次不符')
    if len({period_group(plan,p) for p in periods}) > 1: hard.append('连排跨越午休或晚间边界')
    for rule in plan.forbidden_settings:
        if matches(rule,task,room) and time_match(rule.model_dump(),event.week,day,periods):
            hard.append('禁排: ' + (rule.reason or rule.entity_type))
    if limits.sport_class_only_afternoon and task.category == 'sport' and any(period_group(plan,p) != 'afternoon' for p in periods):
        (hard if limits.is_hard_constraint else soft).append('体育课仅下午' if limits.is_hard_constraint else ('体育课仅下午', limits.priority))
    if limits.lab_class_only_evening and task.category == 'lab' and any(period_group(plan,p) != 'evening' for p in periods):
        (hard if limits.is_hard_constraint else soft).append('实验课仅晚上' if limits.is_hard_constraint else ('实验课仅晚上', limits.priority))
    for i, rule in enumerate(plan.special_rules):
        if not matches(rule,task,room): continue
        violated = False
        if rule.rule_type == 'prefer_time': violated = not time_match(rule.time_constraint,event.week,day,periods,True)
        elif rule.rule_type == 'avoid_time': violated = time_match(rule.time_constraint,event.week,day,periods)
        elif rule.rule_type == 'location': violated = rule.location_constraint not in (room.id,room.name,room.building,room.campus)
        if violated:
            label = f'规则 {i+1}: {rule.description or rule.rule_type}'
            if rule.is_hard_constraint: hard.append(label)
            else: soft.append((label,rule.priority))
    # A bounded capacity-fit penalty; a low-capacity room is legal only if enforcement is off.
    fit = round(min(1,abs(room.capacity-task.class_size)/max(room.capacity,task.class_size))*10)
    if fit: soft.append(('容量匹配偏好',fit*plan.priority_settings.classroom_utilization_weight))
    return hard, soft


def solve(plan: Plan):
    events = events_for(plan)
    model = cp_model.CpModel()
    options, by_event, event_ok = [], defaultdict(list), {}
    occupancy = defaultdict(list)
    daily, weekly, divided = defaultdict(list), defaultdict(list), defaultdict(list)
    class_load = defaultdict(list)
    used_rooms = defaultdict(list)
    special_load = defaultdict(list)
    penalties, diagnostic = [], {}
    locks = {}
    if not plan.basic_settings.clear_existing_schedule:
        event_ids = {e.id for e in events}
        for row in plan.existing_schedule:
            if not {'event_id','room_id','day','period_start'} <= row.keys():
                raise ValueError('已有课表需包含 event_id/room_id/day/period_start')
            if row['event_id'] not in event_ids or row['event_id'] in locks:
                raise ValueError('已有课表包含不存在或重复的课次')
            locks[row['event_id']] = row
    for event in events:
        rejected = defaultdict(int)
        for room in plan.rooms:
            for day in plan.days:
                for start in range(1,plan.class_schedule.total_periods-event.duration+2):
                    reasons, costs = candidate_cost(plan,event,room,day,start)
                    lock = locks.get(event.id)
                    if lock and (room.id != lock['room_id'] or day != lock['day'] or start != lock['period_start']):
                        reasons.append('保留已有排课位置')
                    if reasons:
                        for reason in reasons: rejected[reason] += 1
                        continue
                    x = model.new_bool_var(f'x{len(options)}')
                    option = {'event':event,'room':room,'day':day,'start':start,'x':x,'costs':costs}
                    options.append(option)
                    by_event[event.id].append(option)
                    for label,cost in costs: penalties.append((label,cost,x))
                    task = event.task
                    resources = [('teacher',task.teacher_id),('room',room.id)]
                    resources += [('class',c) for c in task.class_ids] if plan.basic_settings.min_unit == 'class' else [('student',s) for s in task.student_ids]
                    for period in range(start,start+event.duration):
                        for kind,key in resources: occupancy[(kind,key,event.week,day,period)].append(x)
                        divided[(task.teacher_id,event.week,day,period_group(plan,period))].append(x)
                    daily[(task.teacher_id,event.week,day)].append(event.duration*x)
                    weekly[(task.teacher_id,event.week)].append(event.duration*x)
                    for c in task.class_ids: class_load[(c,event.week,day)].append(event.duration*x)
                    if plan.basic_settings.centralize_class_classrooms:
                        for c in task.class_ids: used_rooms[('class',c,room.id)].append(x)
                    if plan.basic_settings.centralize_teacher_classrooms: used_rooms[('teacher',task.teacher_id,room.id)].append(x)
                    for i,rule in enumerate(plan.special_rules):
                        if rule.rule_type == 'max_daily_periods' and matches(rule,task,room):
                            special_load[(i,event.week,day)].append(event.duration*x)
        if len(options) > 100000:
            raise ValueError('候选位置超过 100000，请缩小任务/周次/教室范围')
        ok = model.new_bool_var('assigned_'+event.id)
        model.add(sum(o['x'] for o in by_event[event.id]) == ok)
        if plan.require_all or event.id in locks: model.add(ok == 1)
        event_ok[event.id] = ok
        if not by_event[event.id]: diagnostic[event.id] = dict(sorted(rejected.items(),key=lambda x:-x[1]))
    for variables in occupancy.values():
        if len(variables)>1: model.add_at_most_one(variables)

    limits = plan.time_constraints
    max_load = sum(e.duration for e in events)
    def cap(values, upper, label, hard, weight):
        if hard: model.add(sum(values) <= upper)
        else:
            excess = model.new_int_var(0,max_load,'excess')
            model.add_max_equality(excess,[0,sum(values)-upper])
            penalties.append((label,weight,excess))
    for key,values in daily.items(): cap(values,limits.teacher_max_daily_periods,'教师每日课时上限',limits.is_hard_constraint,limits.priority)
    for key,values in weekly.items(): cap(values,limits.teacher_max_weekly_periods,'教师每周课时上限',limits.is_hard_constraint,limits.priority)
    for key,values in divided.items(): cap(values,getattr(limits,key[-1]+'_max_periods'),'教师分时段课时上限',limits.is_hard_constraint,limits.priority)
    for (i,week,day),values in special_load.items():
        rule=plan.special_rules[i]
        cap(values,rule.time_constraint['value'],f'规则 {i+1}: 每日课时上限',rule.is_hard_constraint,rule.priority)
    for key,variables in used_rooms.items():
        used=model.new_bool_var('used_room')
        model.add_max_equality(used,variables)
        penalties.append(('班级教室集中' if key[0]=='class' else '教师教室集中',3,used))
    # Penalize the weekly max-min daily load for each class, including days without classes.
    for cls,week in {(k[0],k[1]) for k in class_load}:
        loads=[]
        for day in plan.days:
            load=model.new_int_var(0,max_load,'class_load')
            model.add(load == sum(class_load[(cls,week,day)])); loads.append(load)
        hi=model.new_int_var(0,max_load,'max_load'); lo=model.new_int_var(0,max_load,'min_load')
        model.add_max_equality(hi,loads); model.add_min_equality(lo,loads)
        penalties.append(('课程分布均匀度',plan.priority_settings.course_distribution_weight,hi-lo))

    # Day indicators make interval rules independent of classroom choices.
    day_vars={}; start_vars={}
    for e in events:
        for day in plan.days:
            v=model.new_bool_var('event_day'); model.add(v == sum(o['x'] for o in by_event[e.id] if o['day']==day)); day_vars[(e.id,day)]=v
        st=model.new_int_var(0,100,'start')
        model.add(st == sum(((o['day']-1)*plan.class_schedule.total_periods+o['start'])*o['x'] for o in by_event[e.id]))
        start_vars[e.id]=st
    def forbid_pair(a,b,label,hard,weight):
        if hard: model.add(a+b<=1)
        else:
            together=model.new_bool_var('together'); model.add(together>=a+b-1); model.add(together<=a); model.add(together<=b)
            penalties.append((label,weight,together))
    for i,rule in enumerate(plan.special_rules):
        if rule.rule_type != 'min_day_gap': continue
        relevant=[e for e in events if matches(rule,e.task) or rule.entity_type=='classroom']
        for j,a in enumerate(relevant):
            for b in relevant[j+1:]:
                if a.week != b.week: continue
                for da in plan.days:
                    for db in plan.days:
                        if abs(da-db) < rule.time_constraint['value']:
                            # Classroom rules apply only when that classroom is selected.
                            def indicator(e,d):
                                if rule.entity_type!='classroom': return day_vars[(e.id,d)]
                                v=model.new_bool_var('room_day'); model.add(v==sum(o['x'] for o in by_event[e.id] if o['day']==d and matches(rule,e.task,o['room']))); return v
                            forbid_pair(indicator(a,da),indicator(b,db),f'规则 {i+1}: 课次间隔',rule.is_hard_constraint,rule.priority)
    if not limits.allow_class_after_sport:
        for a in events:
            if a.task.category!='sport': continue
            for b in events:
                shared = set(a.task.class_ids)&set(b.task.class_ids) if plan.basic_settings.min_unit=='class' else set(a.task.student_ids)&set(b.task.student_ids)
                if a.id==b.id or a.week!=b.week or not shared: continue
                for day in plan.days:
                    active=[day_vars[(a.id,day)],day_vars[(b.id,day)]]
                    if limits.is_hard_constraint: model.add(start_vars[b.id] < start_vars[a.id]).only_enforce_if(active)
                    else:
                        violation=model.new_bool_var('after_sport')
                        model.add(start_vars[b.id] < start_vars[a.id]).only_enforce_if(active+[violation.Not()])
                        penalties.append(('体育课后不排课',limits.priority,violation))
    if plan.basic_settings.consecutive_arrangement:
        groups=defaultdict(list)
        for e in events: groups[(e.task.course_code,tuple(sorted(e.task.class_ids)),e.week,e.index)].append(e)
        for group in groups.values():
            group.sort(key=lambda e:(0 if e.task.hour_type=='理论' else 1,e.task.id))
            for a,b in zip(group,group[1:]):
                if a.task.hour_type==b.task.hour_type: continue
                for day in plan.days: model.add(day_vars[(a.id,day)]==day_vars[(b.id,day)]).only_enforce_if([event_ok[a.id],event_ok[b.id]])
                model.add(start_vars[b.id]==start_vars[a.id]+a.duration).only_enforce_if([event_ok[a.id],event_ok[b.id]])

    # Lexicographic completion: solve assigned periods first, then lock that objective
    # while optimizing preferences. No soft preference can cause a missing period.
    completion=sum(e.duration*event_ok[e.id] for e in events)
    model.maximize(completion)
    solver=cp_model.CpSolver(); solver.parameters.max_time_in_seconds=plan.time_limit_seconds/2
    solver.parameters.num_search_workers=4; solver.parameters.random_seed=42
    status=solver.solve(model)
    if status not in (cp_model.OPTIMAL,cp_model.FEASIBLE):
        return {'status':'infeasible' if status==cp_model.INFEASIBLE else 'unknown','engine':'constraint_adapter_cp_sat','schedule':[], 'diagnostics':diagnostic, 'message':'硬约束无法同时满足' if status==cp_model.INFEASIBLE else '在时间限制内尚未找到可行解','solver_status':solver.status_name(status)}
    best=solver.value(completion)
    completion_status=solver.status_name(status)
    model.add(completion==best)
    priority_terms=[]
    fields=[('class_department_priority','class_department'),('course_department_priority','teaching_department'),('major_type_priority','major'),('hour_type_priority','hour_type'),('course_nature_priority','course_nature')]
    for e in events:
        weight=e.task.priority + sum(10 for p,t in fields if getattr(plan.priority_settings,p) and getattr(plan.priority_settings,p)==getattr(e.task,t))
        priority_terms.append(weight*event_ok[e.id])
    model.maximize(sum(priority_terms)*100 - sum(weight*var for _,weight,var in penalties))
    second=cp_model.CpSolver(); second.parameters.max_time_in_seconds=plan.time_limit_seconds/2
    second.parameters.num_search_workers=4; second.parameters.random_seed=42
    second_status=second.solve(model)
    if second_status in (cp_model.OPTIMAL,cp_model.FEASIBLE): solver,status=second,second_status
    selected=[o for o in options if solver.value(o['x'])]
    schedule=[]
    for o in selected:
        e,t,r=o['event'],o['event'].task,o['room']
        schedule.append({'event_id':e.id,'task_id':t.id,'course_code':t.course_code,'course_name':t.course_name,'teacher_id':t.teacher_id,'teacher_name':t.teacher_name or t.teacher_id,'class_ids':t.class_ids,'student_ids':t.student_ids,'week':e.week,'day':o['day'],'period_start':o['start'],'period_end':o['start']+e.duration-1,'room_id':r.id,'room_name':r.name,'campus':r.campus,'building':r.building})
    report=defaultdict(int)
    for label,weight,var in penalties: report[label]+=weight*solver.value(var)
    pending=[{'event_id':e.id,'task_id':e.task.id,'course_name':e.task.course_name,'reason':diagnostic.get(e.id) or '资源竞争或约束组合下未排入；不代表已证明此课次不可排'} for e in events if not solver.value(event_ok[e.id])]
    validation=audit(plan,schedule)
    if not validation['valid']: raise RuntimeError('内部校验未通过，拒绝返回成功课表: '+str(validation))
    return {'status':'complete' if not pending else 'partial','engine':'constraint_adapter_cp_sat','solver_status':solver.status_name(status),'completion_search_status':completion_status,'preference_search_status':second.status_name(second_status),'summary':{'tasks':len(plan.tasks),'required_events':len(events),'scheduled_events':len(schedule),'required_periods':sum(e.duration for e in events),'scheduled_periods':best},'schedule':sorted(schedule,key=lambda r:(r['week'],r['day'],r['period_start'],r['task_id'])),'unassigned':pending,'diagnostics':diagnostic,'soft_penalties':[{'rule':k,'weighted_penalty':v} for k,v in report.items()],'validation':validation}


def audit(plan, schedule):
    """Independently recheck selected records, including aggregate hard constraints."""
    events={e.id:e for e in events_for(plan)}; rooms={r.id:r for r in plan.rooms}
    occupied=set(); violations=[]; seen=set()
    day_load=defaultdict(int);week_load=defaultdict(int);division_load=defaultdict(int)
    for row in schedule:
        e=events[row['event_id']]; t=e.task
        if e.id in seen: violations.append('重复课次 '+e.id)
        seen.add(e.id)
        if row['week']!=e.week or row['day'] not in plan.days or row['period_end']-row['period_start']+1!=e.duration or not 1<=row['period_start']<=row['period_end']<=plan.class_schedule.total_periods:
            violations.append('时间范围或课时长度错误 '+e.id)
        hard,_=candidate_cost(plan,e,rooms[row['room_id']],row['day'],row['period_start'])
        violations.extend(hard)
        day_load[(t.teacher_id,e.week,row['day'])]+=e.duration
        week_load[(t.teacher_id,e.week)]+=e.duration
        resources=[('teacher',t.teacher_id),('room',row['room_id'])]
        resources += [('class',c) for c in t.class_ids] if plan.basic_settings.min_unit=='class' else [('student',s) for s in t.student_ids]
        for period in range(row['period_start'],row['period_end']+1):
            division_load[(t.teacher_id,e.week,row['day'],period_group(plan,period))]+=1
            for kind,key in resources:
                item=(kind,key,row['week'],row['day'],period)
                if item in occupied: violations.append('时间冲突 '+str(item))
                occupied.add(item)
    if plan.require_all and seen!=set(events): violations.append('必须排完全部课时，但有缺失课次')
    limits=plan.time_constraints
    if limits.is_hard_constraint:
        if any(v>limits.teacher_max_daily_periods for v in day_load.values()): violations.append('教师每日课时超限')
        if any(v>limits.teacher_max_weekly_periods for v in week_load.values()): violations.append('教师每周课时超限')
        if any(v>getattr(limits,k[-1]+'_max_periods') for k,v in division_load.items()): violations.append('教师分时段课时超限')
        if not limits.allow_class_after_sport:
            for a in schedule:
                ta=events[a['event_id']].task
                if ta.category!='sport': continue
                for b in schedule:
                    tb=events[b['event_id']].task
                    shared=set(ta.class_ids)&set(tb.class_ids) if plan.basic_settings.min_unit=='class' else set(ta.student_ids)&set(tb.student_ids)
                    if a['event_id']!=b['event_id'] and a['week']==b['week'] and a['day']==b['day'] and shared and b['period_start']>a['period_start']: violations.append('体育课后安排了课程')
    for i,rule in enumerate(plan.special_rules):
        if not rule.is_hard_constraint: continue
        selected=[r for r in schedule if matches(rule,events[r['event_id']].task,rooms[r['room_id']])]
        if rule.rule_type=='max_daily_periods':
            loads=defaultdict(int)
            for row in selected: loads[(row['week'],row['day'])]+=events[row['event_id']].duration
            if any(v>rule.time_constraint['value'] for v in loads.values()): violations.append(f'特殊规则 {i+1} 每日负荷超限')
        if rule.rule_type=='min_day_gap':
            for j,a in enumerate(selected):
                for b in selected[j+1:]:
                    if a['week']==b['week'] and abs(a['day']-b['day'])<rule.time_constraint['value']: violations.append(f'特殊规则 {i+1} 间隔不足')
    if not plan.basic_settings.clear_existing_schedule:
        indexed={row['event_id']:row for row in schedule}
        for lock in plan.existing_schedule:
            if lock['event_id'] not in indexed or any(indexed[lock['event_id']][k]!=lock[k] for k in ('room_id','day','period_start')): violations.append('已有课次锁定位置被改变')
    if plan.basic_settings.consecutive_arrangement:
        groups=defaultdict(list)
        for e in events.values(): groups[(e.task.course_code,tuple(sorted(e.task.class_ids)),e.week,e.index)].append(e)
        indexed={row['event_id']:row for row in schedule}
        for group in groups.values():
            group.sort(key=lambda e:(0 if e.task.hour_type=='理论' else 1,e.task.id))
            for a,b in zip(group,group[1:]):
                if a.task.hour_type!=b.task.hour_type and a.id in indexed and b.id in indexed:
                    ra,rb=indexed[a.id],indexed[b.id]
                    if ra['day']!=rb['day'] or rb['period_start']!=ra['period_end']+1: violations.append('多学时类型课程未连续安排')
    return {'valid':not violations,'violations':violations,'checked_events':len(schedule),'scope':'时间冲突、课时完整性、单课次与聚合硬约束、已有课表锁定'}
