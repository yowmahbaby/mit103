"""Repeatable local NFR response-time benchmark on synthetic dataset.
Run from prototype folder: python benchmark.py
Writes standalone temp DB. Never touches school data.
"""
import json,os,statistics,tempfile,time
from datetime import date,timedelta
from pathlib import Path
from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as folder:
    os.environ['KHUB_DB_PATH']=str(Path(folder)/'performance.sqlite3')
    from app import app,init_db
    init_db()
    with TestClient(app,follow_redirects=False) as c:
        response=c.post('/login',data={'username':'teacher1','password':'KHubDemo!2026'})
        assert response.status_code==303
        import re
        csrf=re.search(r'name="csrf" value="([^"]+)"',c.get('/').text).group(1)
        params={'csrf':csrf,'section_ids':['1','2','3','4'],
                'start_date':(date.today()-timedelta(days=30)).isoformat(),
                'end_date':date.today().isoformat(),'indicator':'all'}
        samples=[]
        for _ in range(60):
            a=time.perf_counter()
            r=c.post('/reports',data=params)
            duration=(time.perf_counter()-a)*1000
            assert r.status_code==303
            assert c.get(r.headers['location']).status_code==200
            samples.append(duration)
    sorted_samples=sorted(samples)
    result={'benchmark':'Create and persist four-section report',
            'runs':len(samples),'p50_ms':round(statistics.median(samples),2),
            'p95_ms':round(sorted_samples[int(0.95*len(samples))-1],2),
            'max_ms':round(max(samples),2),'target_p95_ms':2000,
            'pass':sorted_samples[int(0.95*len(samples))-1]<2000,
            'environment':'Local in-process FastAPI TestClient, synthetic SQLite dataset',
            'limitations':'Not representative of browser/network latency, production KHub volume or concurrency'}
    print(json.dumps(result,indent=2))
