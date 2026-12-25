"""Typed public contract for the fields in the original scheduling models."""
from typing import Literal
import re
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Record(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Room(Record):
    id: str
    name: str
    campus: str = '主校区'
    building: str = '教学楼'
    room_type: str = '普通教室'
    capacity: int = Field(ge=1, le=10000)
    enabled: bool = True


class Task(Record):
    id: str
    course_code: str
    course_name: str
    teacher_id: str
    teacher_name: str = ''
    class_ids: list[str] = Field(min_length=1)
    student_ids: list[str] = []
    roles: list[str] = []
    class_size: int = Field(ge=1, le=10000)
    campus: str = '主校区'
    week_hours: str = '1-2:2'
    open_hours: int | None = Field(default=None, ge=1, le=4368)
    consecutive_periods: int | None = Field(default=None, ge=1, le=12)
    assigned_room_type: str = ''
    assigned_room: str = ''
    assigned_building: str = ''
    # A structured equivalent of the legacy ambiguous string.
    assigned_time: dict[str, int] | None = None
    fixed_classroom: str = ''
    priority: int = Field(default=5, ge=1, le=10)
    class_department: str = ''
    teaching_department: str = ''
    major: str = ''
    hour_type: str = '理论'
    course_nature: str = '必修课'
    category: Literal['normal', 'sport', 'lab'] = 'normal'


class Basic(Record):
    min_unit: Literal['class', 'student'] = 'class'
    enforce_capacity: bool = True
    centralize_class_classrooms: bool = True
    centralize_teacher_classrooms: bool = True
    consecutive_settings: dict = {'2': {'enabled': True, 'start_periods': [1, 3, 5, 7]}}
    consecutive_arrangement: bool = False
    remainder_handling: Literal['split', 'reject'] = 'split'
    use_fixed_classroom: bool = False
    clear_existing_schedule: bool = True


class Bell(Record):
    total_periods: int = Field(default=8, ge=1, le=12)
    morning_periods: int = Field(default=4, ge=0, le=12)
    afternoon_periods: int = Field(default=4, ge=0, le=12)
    evening_periods: int = Field(default=0, ge=0, le=12)
    morning_start_times: str = '08:00'
    afternoon_start_times: str = '14:00'
    evening_start_times: str = '19:00'
    class_duration: int = Field(default=45, ge=1, le=180)
    break_duration: int = Field(default=10, ge=0, le=120)

    @model_validator(mode='after')
    def check(self):
        if self.total_periods != self.morning_periods + self.afternoon_periods + self.evening_periods:
            raise ValueError('上午、下午、晚间节数之和必须等于每日总节数')
        end = -1
        for name in ('morning', 'afternoon', 'evening'):
            text = getattr(self, name + '_start_times')
            if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', text):
                raise ValueError('作息时间必须是 HH:MM')
            count = getattr(self, name + '_periods')
            if not count:
                continue
            hour, minute = map(int, text.split(':'))
            start = hour * 60 + minute
            if start < end:
                raise ValueError('上下午和晚间作息不能重叠')
            end = start + count * self.class_duration + (count - 1) * self.break_duration
            if end > 1440:
                raise ValueError('作息不能跨越午夜')
        return self


class Forbidden(Record):
    entity_type: Literal['school', 'teacher', 'class', 'student', 'course', 'classroom', 'role'] = 'school'
    entity_id: str = ''
    weeks: list[int] = []
    days: list[int] = []
    periods: list[int] = []
    reason: str = ''


class Priority(Record):
    class_department_priority: str = ''
    course_department_priority: str = ''
    major_type_priority: str = ''
    hour_type_priority: str = ''
    course_nature_priority: str = ''
    classroom_utilization_weight: int = Field(default=3, ge=1, le=10)
    course_distribution_weight: int = Field(default=3, ge=1, le=10)


class Limits(Record):
    teacher_max_daily_periods: int = Field(default=6, ge=1, le=12)
    teacher_max_weekly_periods: int = Field(default=24, ge=1, le=84)
    morning_max_periods: int = Field(default=4, ge=0, le=12)
    afternoon_max_periods: int = Field(default=4, ge=0, le=12)
    evening_max_periods: int = Field(default=0, ge=0, le=12)
    sport_class_only_afternoon: bool = False
    allow_class_after_sport: bool = True
    lab_class_only_evening: bool = False
    is_hard_constraint: bool = True
    priority: int = Field(default=5, ge=1, le=10)


class Special(Record):
    rule_type: Literal['prefer_time', 'avoid_time', 'location', 'max_daily_periods', 'min_day_gap']
    entity_type: Literal['school', 'teacher', 'class', 'student', 'course', 'classroom', 'role'] = 'teacher'
    entity_id: str = ''
    entity_name: str = ''
    time_constraint: dict = {}
    location_constraint: str = ''
    priority: int = Field(default=5, ge=1, le=10)
    is_hard_constraint: bool = False
    description: str = ''


class Plan(Record):
    name: str = Field(default='新排课方案', min_length=1, max_length=120)
    week_range: list[int] = [1, 2]
    days: list[int] = [1, 2, 3, 4, 5]
    basic_settings: Basic = Field(default_factory=Basic)
    class_schedule: Bell = Field(default_factory=Bell)
    forbidden_settings: list[Forbidden] = []
    priority_settings: Priority = Field(default_factory=Priority)
    time_constraints: Limits = Field(default_factory=Limits)
    special_rules: list[Special] = []
    tasks: list[Task] = Field(min_length=1, max_length=100)
    rooms: list[Room] = Field(min_length=1, max_length=100)
    existing_schedule: list[dict] = []
    require_all: bool = True
    time_limit_seconds: int = Field(default=10, ge=1, le=30)

    @model_validator(mode='after')
    def check(self):
        if len(self.week_range) != 2 or not 1 <= self.week_range[0] <= self.week_range[1] <= 52:
            raise ValueError('week_range 必须为 [开始周, 结束周]，范围 1–52')
        if not self.days or len(set(self.days)) != len(self.days) or any(d not in range(1,8) for d in self.days):
            raise ValueError('上课日必须是 1–7 的不重复列表')
        aliases={'two_periods':'2','three_periods':'3','four_periods':'4','five_periods':'5','six_periods':'6','seven_periods':'7','eight_periods':'8'}
        for old,new in aliases.items():
            if old in self.basic_settings.consecutive_settings:
                if new in self.basic_settings.consecutive_settings:
                    raise ValueError('连排设置出现重复别名: '+old)
                self.basic_settings.consecutive_settings[new]=self.basic_settings.consecutive_settings.pop(old)
        for rows in (self.tasks, self.rooms):
            if any(not r.id.strip() for r in rows):
                raise ValueError('任务或教室 ID 不能为空')
            if len({r.id for r in rows}) != len(rows):
                raise ValueError('任务或教室 ID 重复')
        for task in self.tasks:
            if not task.teacher_id or not all(task.class_ids):
                raise ValueError('教师和班级标识不能为空')
            for ids in (task.class_ids,task.student_ids,task.roles):
                if len(ids)!=len(set(ids)) or any(not x.strip() for x in ids):
                    raise ValueError('班级/学生/角色列表不能有重复或空标识')
            if self.basic_settings.min_unit == 'student' and not task.student_ids:
                raise ValueError('按学生排课时每个任务必须提供 student_ids')
            if task.assigned_time:
                if set(task.assigned_time) - {'day', 'period'} or not all(k in task.assigned_time for k in ('day','period')):
                    raise ValueError('assigned_time 必须为 {day: 星期, period: 起始节次}')
                if task.assigned_time['day'] not in self.days or task.assigned_time['period'] not in range(1,self.class_schedule.total_periods+1):
                    raise ValueError('指定时间不在当前作息范围内')
        for key, value in self.basic_settings.consecutive_settings.items():
            if not (key.isdigit() and 1 <= int(key) <= 12) and key not in {t.course_code for t in self.tasks}:
                raise ValueError('连排设置的键必须为节数或课程编号')
            if not isinstance(value, dict) or set(value) - {'enabled','start_periods','periods'}:
                raise ValueError('连排设置只接受 enabled/start_periods/periods')
            if 'periods' in value and (type(value['periods']) is not int or not 1 <= value['periods'] <= 12):
                raise ValueError('连排节数必须为 1–12 的整数')
            if 'enabled' in value and type(value['enabled']) is not bool:
                raise ValueError('enabled 必须为布尔值')
            if 'start_periods' in value and (not isinstance(value['start_periods'],list) or any(type(x) is not int or x not in range(1,self.class_schedule.total_periods+1) for x in value['start_periods'])):
                raise ValueError('连排起始节次超出范围')
        for rule in self.forbidden_settings + self.special_rules:
            if rule.entity_type != 'school' and not rule.entity_id:
                raise ValueError('非全校规则必须提供对象 ID')
            references={
                'teacher':{t.teacher_id for t in self.tasks},
                'class':{c for t in self.tasks for c in t.class_ids},
                'student':{s for t in self.tasks for s in t.student_ids},
                'role':{r for t in self.tasks for r in t.roles},
                'course':{t.course_code for t in self.tasks},
                'classroom':{r.id for r in self.rooms}|{r.name for r in self.rooms},
            }
            if rule.entity_type!='school' and rule.entity_id not in references[rule.entity_type]:
                raise ValueError(f'规则对象不存在: {rule.entity_type}/{rule.entity_id}')
            tc = rule.time_constraint if isinstance(rule, Special) else rule.model_dump()
            for field, upper in [('weeks',52),('days',7),('periods',self.class_schedule.total_periods)]:
                values = tc.get(field, [])
                if not isinstance(values,list) or any(type(x) is not int or not 1 <= x <= upper for x in values):
                    raise ValueError(f'{field} 必须是有效整数列表')
            if isinstance(rule, Special):
                permitted = {'weeks','days','periods'} if rule.rule_type in ('prefer_time','avoid_time') else {'value'} if rule.rule_type in ('max_daily_periods','min_day_gap') else set()
                if set(tc) - permitted:
                    raise ValueError('特殊规则包含不支持的参数')
                if rule.rule_type in ('max_daily_periods','min_day_gap') and (type(tc.get('value')) is not int or not 1 <= tc['value'] <= 84):
                    raise ValueError('负荷/间隔规则必须提供整数 value (1–84)')
                if rule.rule_type == 'location' and not rule.location_constraint:
                    raise ValueError('地点规则必须指定地点')
                if rule.rule_type in ('prefer_time','avoid_time') and not any(tc.get(k) for k in ('weeks','days','periods')):
                    raise ValueError('时间规则至少指定周次、星期或节次之一')
        return self
