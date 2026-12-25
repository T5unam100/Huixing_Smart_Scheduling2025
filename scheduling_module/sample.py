from .schema import Plan


def sample_plan():
    data = {
        'name': '计算机学院 · 两周示例',
        'rooms': [
            {'id':'R101','name':'明理楼 101','capacity':48},
            {'id':'R102','name':'明理楼 102','capacity':64},
            {'id':'LAB1','name':'计算机实验室','capacity':40,'room_type':'机房','building':'实验楼'},
        ],
        'tasks': [
            {'id':'MATH-A','course_code':'MATH','course_name':'高等数学','teacher_id':'T1','teacher_name':'林老师','class_ids':['软件一班'],'class_size':36,'week_hours':'1-2:4'},
            {'id':'PY-A','course_code':'PY','course_name':'Python 程序设计','teacher_id':'T2','teacher_name':'陈老师','class_ids':['软件一班'],'class_size':36,'week_hours':'1-2:2'},
            {'id':'LAB-A','course_code':'LAB','course_name':'程序设计实验','teacher_id':'T2','teacher_name':'陈老师','class_ids':['软件一班'],'class_size':36,'assigned_room_type':'机房','category':'lab'},
            {'id':'MATH-B','course_code':'MATH','course_name':'高等数学','teacher_id':'T1','teacher_name':'林老师','class_ids':['软件二班'],'class_size':40,'week_hours':'1-2:4'},
            {'id':'ENG-B','course_code':'ENG','course_name':'大学英语','teacher_id':'T3','teacher_name':'周老师','class_ids':['软件二班'],'class_size':40},
            {'id':'PE-AB','course_code':'PE','course_name':'体育与健康','teacher_id':'T4','teacher_name':'杨老师','class_ids':['软件一班','软件二班'],'class_size':60,'category':'sport'},
        ],
        'forbidden_settings':[{'entity_type':'teacher','entity_id':'T1','days':[3],'periods':[5,6,7,8],'reason':'教师教研活动'}],
        'special_rules':[{'rule_type':'prefer_time','entity_type':'course','entity_id':'MATH','time_constraint':{'periods':[1,2,3,4]},'priority':8,'is_hard_constraint':False,'description':'数学尽量上午'}],
        'time_constraints':{'sport_class_only_afternoon':True},
    }
    return Plan.model_validate(data).model_dump()
