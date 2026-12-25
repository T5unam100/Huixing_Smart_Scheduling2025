"""Exercise the real HTTP + MySQL workflow and export its actual result."""
import json
from pathlib import Path
from urllib.request import Request, urlopen

BASE='http://127.0.0.1:5050'


def api(path,data=None,method=None):
    request=Request(BASE+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'},method=method)
    with urlopen(request,timeout=60) as response: return json.load(response)


def main():
    sample=api('/api/sample');sample['name']='网站完整流程验证样例'
    created=api('/api/plans',sample)
    assert api('/api/plans/'+created['id'])['config']==sample
    run=api('/api/plans/'+created['id']+'/runs',{})
    result=api('/api/runs/'+run['id']+'/export')
    assert result['status']=='complete' and result['validation']['valid']
    root=Path(__file__).resolve().parents[1]
    (root/'example/input/web_sample.json').write_text(json.dumps(sample,ensure_ascii=False,indent=2)+'\n')
    (root/'output/web_sample_result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'database':api('/api/health'),'plan_id':created['id'],'run_id':run['id'],'summary':result['summary'],'validation':result['validation']},ensure_ascii=False,indent=2))


if __name__=='__main__': main()
