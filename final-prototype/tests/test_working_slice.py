"""Automated tests of the synthetic demonstration app (NOT 3 user usability tests)."""
import os
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient

from app import app, init_db


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setenv('KHUB_DB_PATH',str(tmp_path/'test.sqlite3'))
    init_db()
    with TestClient(app, follow_redirects=False) as c:
        yield c


def login(c,username='teacher1',password='KHubDemo!2026'):
    r=c.post('/login',data={'username':username,'password':password})
    assert r.status_code==303
    page=c.get('/')
    assert page.status_code==200
    import re
    m=re.search(r'name="csrf" value="([^"]+)"',page.text)
    assert m
    return m.group(1)


def save(c,csrf,ids=('1','2')):
    from datetime import date,timedelta
    return c.post('/reports',data={'csrf':csrf,'section_ids':list(ids),
      'start_date':(date.today()-timedelta(days=30)).isoformat(),
      'end_date':date.today().isoformat(),'indicator':'all'})


def test_health_and_seed(client):
    r=client.get('/health')
    assert r.status_code==200
    assert r.json()['data_source']=='synthetic'


def test_complete_save_and_retrieve(client):
    csrf=login(client)
    created=save(client,csrf)
    assert created.status_code==303
    assert created.headers['location'].startswith('/reports/')
    got=client.get(created.headers['location'])
    assert got.status_code==200
    assert 'Cross-section engagement report' in got.text
    assert 'CS7-A' in got.text and 'CS7-B' in got.text
    # New client with the same authenticated cookie sees saved data from disk.
    with TestClient(app) as fresh:
        fresh.cookies.update(client.cookies)
        again=fresh.get(created.headers['location'])
        assert again.status_code==200 and 'CS7-A' in again.text


def test_unauthorized_section_denied(client):
    csrf=login(client,'teacher2')
    r=save(client,csrf,ids=('1','5'))
    assert r.status_code==403
    assert 'outside your authorization' in r.text


def test_report_ownership_enforced(client):
    csrf=login(client,'teacher1')
    created=save(client,csrf)
    report=created.headers['location']
    client.post('/logout',data={'csrf':csrf})
    login(client,'teacher2')
    r=client.get(report)
    assert r.status_code==404


def test_invalid_date_and_csrf(client):
    csrf=login(client)
    r=client.post('/reports',data={'csrf':'bad','section_ids':['1'],'start_date':'2026-12-01','end_date':'2026-12-31'})
    assert r.status_code==403
    r=client.post('/reports',data={'csrf':csrf,'section_ids':['1'],'start_date':'2026-12-31','end_date':'2026-01-01','indicator':'all'})
    assert r.status_code==422


def test_administrator_cannot_access_teacher_data(client):
    csrf=login(client,'admin','KHubAdmin!2026')
    r=client.get('/')
    assert 'Module status' in r.text
    assert client.get('/reports/1').status_code==403
    assert save(client,csrf).status_code==403


def test_source_tables_unchanged_after_report(client):
    from app import connection
    csrf=login(client)
    with connection() as db:
        before=[tuple(x) for x in db.execute('SELECT * FROM source_records ORDER BY id')]
    r=save(client,csrf)
    assert r.status_code==303
    with connection() as db:
        after=[tuple(x) for x in db.execute('SELECT * FROM source_records ORDER BY id')]
    assert before==after
