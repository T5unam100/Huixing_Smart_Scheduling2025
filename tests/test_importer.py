import io
import json
import pytest
from werkzeug.datastructures import FileStorage
from webapp.importer import preview
from scheduling_module.sample import sample_plan
from scheduling_module.schema import Plan
from scheduling_module.engine import solve


def file(name,text,encoding='utf-8'):
    return FileStorage(stream=io.BytesIO(text.encode(encoding)),filename=name)


def empty():
    p=sample_plan()
    for key in ('tasks','rooms','forbidden_settings','special_rules'):
        p[key]=[]
    return p


def test_batch_csv_to_schedule():
    result=preview([
        file('tasks.csv','任务编号,课程编号,课程名称,教师编号,班级,人数,周学时\n001,MATH,数学,001,一班;二班,40,1-2:2\n','gb18030'),
        file('rooms.tsv','教室编号\t教室名称\t容量\n001\t教室一\t50\n')
    ],empty())
    assert result['valid']
    assert result['config']['tasks'][0]['teacher_id']=='001'
    assert result['config']['tasks'][0]['class_ids']==['一班','二班']
    assert solve(Plan.model_validate(result['config']))['status']=='complete'


@pytest.mark.parametrize('text',[
    'id,name,capacity,unknown\nR,A,50,x',
    'id,教室编号,name,capacity\nR,R,A,50',
    'id,name,capacity\nR,A',
    'id,name,capacity\nR,A,-1',
])
def test_invalid_table(text):
    with pytest.raises(ValueError):
        preview([file('rooms.csv',text)],empty())


def test_duplicates_do_not_overwrite():
    p=sample_plan();room=p['rooms'][0]
    r=preview([file('rooms.csv',f'id,name,capacity\n{room["id"]},A,60')],p)
    assert not r['valid'] and 'config' not in r
    assert p['rooms'][0]['name']==room['name']


def test_json_and_unsupported():
    assert preview([file('session.json',json.dumps(sample_plan()))],{})['valid']
    with pytest.raises(ValueError,match='支持 CSV'):
        preview([file('unsafe.sql','DROP DATABASE x')],empty())


def test_preview_http_has_no_database_write():
    from webapp.server import create_app
    client=create_app().test_client()
    response=client.post('/api/import/preview',data={
        'config':json.dumps(sample_plan()),
        'files':(io.BytesIO(b'id,name,capacity\nNEW,New room,80'),'rooms.csv'),
    })
    assert response.status_code==200 and response.json['valid']
    assert len(response.json['config']['rooms'])==4
