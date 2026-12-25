import io
import json
import pytest
from werkzeug.datastructures import FileStorage
from webapp import jev
from webapp.importer import preview
from scheduling_module.sample import sample_plan


def upload(text):
    return FileStorage(stream=io.BytesIO(text.encode()),filename='private.csv')


def answer(choice='capacity',confidence=.96):
    return {'answers':{'column_0':{'choice':choice,'confidence':confidence}},'usage':{'cost':.001}}


def test_unknown_header_only(monkeypatch):
    calls=[]
    def mock(payload):
        calls.append(payload)
        return answer()
    monkeypatch.setattr(jev,'request_decisions',mock)
    r=preview([upload('id,name,容纳人数\nNEW,PRIVATE STUDENT NAME,50')],sample_plan(),use_jev=True)
    assert r['valid']
    assert calls[0]['state']=={'headers':['容纳人数']}
    wire=json.dumps(calls)
    assert 'PRIVATE STUDENT NAME' not in wire and 'private.csv' not in wire
    assert r['files'][0]['jev']['mappings'][0]['confidence']==.96
    assert r['config']['rooms'][-1]['capacity']==50


def test_local_bypass_and_opt_out(monkeypatch):
    def forbidden(_):
        pytest.fail('Local import must never contact Jev')
    monkeypatch.setattr(jev,'request_decisions',forbidden)
    assert preview([upload('id,name,capacity\nNEW,A,50')],sample_plan(),use_jev=True)['valid']
    with pytest.raises(ValueError):
        preview([upload('id,name,容纳人数\nNEW,A,50')],sample_plan())


@pytest.mark.parametrize('response',[
    answer(confidence=.3),answer(choice='unmapped'),answer(choice='sql'),
    answer(confidence=True),answer(confidence=float('nan')),answer(confidence=2),
    {'answers':{}}, {'answers':{'column_0':None}},[],
])
def test_bad_or_uncertain_never_accepted(monkeypatch,response):
    monkeypatch.setattr(jev,'request_decisions',lambda _:response)
    with pytest.raises(ValueError):
        jev.suggest(['容纳人数'],{'capacity':'容量'})


def test_duplicate_mapping_rejected(monkeypatch):
    monkeypatch.setattr(jev,'request_decisions',lambda _:answer(choice='name'))
    with pytest.raises(ValueError,match='多个列'):
        preview([upload('id,name,容纳人数\nNEW,A,50')],sample_plan(),use_jev=True)


def test_missing_key_and_status(monkeypatch):
    monkeypatch.delenv('OPENROUTER_API_KEY',raising=False)
    assert not jev.status()['configured']
    with pytest.raises(ValueError,match='尚未配置'):
        jev.request_decisions({})
    monkeypatch.setenv('OPENROUTER_API_KEY','SECRET-TEST-ONLY')
    from webapp.server import create_app
    response=create_app().test_client().get('/api/import/jev-status')
    assert response.json['configured']
    assert b'SECRET-TEST-ONLY' not in response.data


def test_limits_and_cost_missing(monkeypatch):
    with pytest.raises(ValueError):
        jev.suggest(['x']*9,{'id':'编号'})
    monkeypatch.setattr(jev,'request_decisions',lambda _:{'answers':answer()['answers']})
    _,meta=jev.suggest(['容量'],{'capacity':'容量'})
    assert meta['cost_usd'] is None
    with pytest.raises(ValueError,match='一个文件'):
        preview([upload(''),upload('')],sample_plan(),use_jev=True)


def test_http_wire_and_safe_failure(monkeypatch):
    import urllib.error
    monkeypatch.setenv('OPENROUTER_API_KEY','SECRET-TEST-ONLY')
    class FakeOpener:
        def open(self,req,timeout):
            assert req.full_url=='https://openrouter.ai/api/alpha/decisions'
            assert req.get_header('Authorization')=='Bearer SECRET-TEST-ONLY'
            assert timeout==25
            assert json.loads(req.data)['state']=={'headers':['容纳人数']}
            return io.BytesIO(json.dumps(answer()).encode())
    monkeypatch.setattr(jev.urllib.request,'build_opener',lambda *_:FakeOpener())
    assert jev.suggest(['容纳人数'],{'capacity':'容量'})[0]=={'容纳人数':'capacity'}
    class FailedOpener:
        def open(self,*args,**kwargs):
            raise urllib.error.HTTPError(jev.ENDPOINT,401,'SECRET-TEST-ONLY',{},None)
    monkeypatch.setattr(jev.urllib.request,'build_opener',lambda *_:FailedOpener())
    with pytest.raises(ValueError) as exc:
        jev.suggest(['容纳人数'],{'capacity':'容量'})
    assert '401' in str(exc.value) and 'SECRET-TEST-ONLY' not in str(exc.value)
