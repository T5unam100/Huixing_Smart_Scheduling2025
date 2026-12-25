"""Bounded, non-executing CSV/TSV/JSON conversion. Preview never writes data."""
import csv
import io
import json
import re
from pathlib import Path
from pydantic import ValidationError
from scheduling_module.schema import Plan, Task, Room, Forbidden, Special
from scheduling_module.engine import events_for

MODELS = {'tasks': Task, 'rooms': Room, 'forbidden_settings': Forbidden, 'special_rules': Special}
ALIASES = {
    '任务编号': 'id', '教室编号': 'id', '编号': 'id', '课程编号': 'course_code',
    '课程名称': 'course_name', '教师编号': 'teacher_id', '教师姓名': 'teacher_name',
    '班级': 'class_ids', '班级列表': 'class_ids', '学生编号': 'student_ids',
    '人数': 'class_size', '教学班人数': 'class_size', '校区': 'campus',
    '周学时': 'week_hours', '周次学时': 'week_hours', '总学时': 'open_hours',
    '连排节数': 'consecutive_periods', '教室名称': 'name', '容量': 'capacity',
    '教学楼': 'building', '教室类型': 'room_type', '启用': 'enabled',
    '指定教室': 'assigned_room', '指定教室类型': 'assigned_room_type',
    '规则类型': 'rule_type', '对象类型': 'entity_type', '对象编号': 'entity_id',
    '周次': 'weeks', '星期': 'days', '节次': 'periods', '原因': 'reason',
    '硬约束': 'is_hard_constraint', '权重': 'priority', '时间条件': 'time_constraint',
    '地点条件': 'location_constraint', '说明': 'description',
}
LISTS = {'class_ids', 'student_ids', 'roles', 'weeks', 'days', 'periods'}
OBJECTS = {'assigned_time', 'time_constraint'}
BOOLS = {'enabled', 'is_hard_constraint'}


def decode(raw):
    if len(raw) > 1500000:
        raise ValueError('单个文件不得超过 1.5 MB')
    for encoding in ('utf-8-sig', 'gb18030'):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass
    raise ValueError('文件编码无法识别，请另存为 UTF-8 CSV')


def table(text, suffix, target, use_jev=False):
    reader = csv.reader(io.StringIO(text, newline=''), delimiter='\t' if suffix=='.tsv' else ',', strict=True)
    try:
        headers = next(reader)
    except StopIteration:
        raise ValueError('文件为空')
    keys = [ALIASES.get(h.strip(), h.strip()) for h in headers]
    if not all(keys) or len(set(keys)) != len(keys):
        raise ValueError('表头为空或多个列映射到同一字段')
    if target!='auto' and target not in MODELS:
        raise ValueError('不支持的数据类型')
    metadata=None
    candidates=set().union(*(set(m.model_fields) for m in MODELS.values())) if target=='auto' else set(MODELS[target].model_fields)
    unknown=[h.strip() for h,k in zip(headers,keys) if k not in candidates]
    if unknown and use_jev:
        from .jev import suggest
        descriptions={key:' / '.join(a for a,k in ALIASES.items() if k==key) or key for key in sorted(candidates)}
        descriptions['id']='当前记录的唯一编号：任务编号或教室编号；不是课程编号或教师编号'
        mapped,metadata=suggest(unknown,descriptions)
        keys=[mapped.get(h.strip(),k) for h,k in zip(headers,keys)]
        if len(set(keys))!=len(keys):
            raise ValueError('Jev 将多个列映射到同一字段；请修改表头后重试，不会合并或覆盖这些列')
    if target == 'auto':
        matches = [k for k,signature in [('tasks',{'course_code','teacher_id'}),('rooms',{'capacity','name'}),('special_rules',{'rule_type'}),('forbidden_settings',{'entity_type','days'})] if signature <= set(keys)]
        if 'special_rules' in matches:
            matches = ['special_rules']
        if len(matches)!=1:
            raise ValueError('无法确定表格类型，请手动选择教学任务、教室或规则')
        target=matches[0]
    if target not in MODELS:
        raise ValueError('不支持的数据类型')
    model=MODELS[target]
    unknown=set(keys)-set(model.model_fields)
    if unknown:
        raise ValueError('未识别的列：'+', '.join(sorted(unknown))+'；请使用系统字段名或支持的中文表头')
    rows=[]
    for line, values in enumerate(reader,2):
        if not any(v.strip() for v in values):
            continue
        if len(rows)>=100:
            raise ValueError('每份表格最多 100 行数据')
        if len(values)!=len(keys):
            raise ValueError(f'第 {line} 行列数不匹配；含逗号的单元格必须加双引号')
        row={}
        try:
            for key, value in zip(keys,values):
                value=value.strip()
                if not value:
                    continue
                if key in LISTS:
                    value=json.loads(value) if value.startswith('[') else [x.strip() for x in re.split(r'[;；,，|]',value) if x.strip()]
                elif key in OBJECTS:
                    value=json.loads(value)
                elif key in BOOLS:
                    booleans={'true':True,'false':False,'1':True,'0':False,'是':True,'否':False,'启用':True,'禁用':False}
                    if value.lower() not in booleans:
                        raise ValueError('布尔值应为 true/false、1/0 或 是/否')
                    value=booleans[value.lower()]
                row[key]=value
            if target=='tasks' and 'week_hours' not in row:
                raise ValueError('必须提供周学时（例如 1-2:2），不能自动猜测教学周')
            rows.append(model.model_validate(row).model_dump())
        except (ValidationError,ValueError) as exc:
            raise ValueError(f'第 {line} 行：{exc}') from exc
    if not rows:
        raise ValueError('表格没有数据行')
    return target,rows,dict(zip(headers,keys)),metadata


def preview(files, base, target='auto', use_jev=False):
    if not isinstance(base,dict):
        raise ValueError('当前会话配置必须是对象')
    if not 1<=len(files)<=10:
        raise ValueError('一次请选择 1–10 个文件')
    if use_jev and len(files)!=1:
        raise ValueError('开启 Jev 时每次只能导入一个文件，以限制外部请求与费用')
    config=json.loads(json.dumps(base));reports=[]
    for file in files:
        name=Path(file.filename or '').name;suffix=Path(name).suffix.lower()
        try:
            text=decode(file.read(1500001))
            if suffix=='.json':
                if len(files)!=1:
                    raise ValueError('完整 JSON 配置须单独导入')
                config=json.loads(text)
                reports.append({'file':name,'type':'完整会话配置（替换）','count':1,'mapping':{}})
            elif suffix in ('.csv','.tsv'):
                kind,rows,mapping,metadata=table(text,suffix,target,use_jev)
                config.setdefault(kind,[]).extend(rows)
                reports.append({'file':name,'type':kind,'count':len(rows),'mapping':mapping,'jev':metadata})
            else:
                raise ValueError('支持 CSV、TSV 和 JSON；Excel 请先另存为 CSV，不接受 SQL 或可执行文件')
        except (ValueError,csv.Error) as exc:
            raise ValueError(f'{name}: {exc}') from exc
    try:
        normalized=Plan.model_validate(config);events_for(normalized)
        return {'valid':True,'config':normalized.model_dump(),'files':reports,'errors':[]}
    except ValidationError as exc:
        errors=[f'{".".join(map(str,e["loc"]))}: {e["msg"]}' for e in exc.errors()]
    except ValueError as exc:
        errors=[str(exc)]
    return {'valid':False,'files':reports,'errors':errors}
