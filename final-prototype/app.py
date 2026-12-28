"""MIT 103 KHub engagement analytics demonstrator.

Runs locally with FastAPI and SQLite. All seeded records are synthetic.
Not connected to or authorized for production KHub/Moodle.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape

BASE = Path(__file__).resolve().parent
TEMPLATES = Environment(loader=FileSystemLoader(str(BASE / 'templates')),
                        autoescape=select_autoescape(['html', 'xml']))
DB_DEFAULT = BASE / 'instance' / 'khub_demo.sqlite3'
COOKIE_SECURE = os.getenv('COOKIE_SECURE', '0') == '1'
app = FastAPI(title='KHub Cross-Section Engagement Analytics - Prototype', version='0.1.0')


def db_path() -> Path:
    return Path(os.getenv('KHUB_DB_PATH', str(DB_DEFAULT)))


@contextmanager
def connection():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=30)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    try:
        yield con
        con.commit()
    finally:
        con.close()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def pw_hash(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 260000).hex()


def add_user(con: sqlite3.Connection, username: str, password: str, display_name: str, role: str) -> int:
    salt = secrets.token_hex(16)
    cur = con.execute('INSERT INTO users(username,salt,password_hash,display_name,role) VALUES(?,?,?,?,?)',
                      (username, salt, pw_hash(password, salt), display_name, role))
    return cur.lastrowid


def init_db() -> None:
    with connection() as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
          salt TEXT NOT NULL, password_hash TEXT NOT NULL,
          display_name TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('teacher','admin')));
        CREATE TABLE IF NOT EXISTS sections(id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, name TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS user_sections(user_id INTEGER NOT NULL, section_id INTEGER NOT NULL,
          PRIMARY KEY(user_id,section_id), FOREIGN KEY(user_id) REFERENCES users(id), FOREIGN KEY(section_id) REFERENCES sections(id));
        CREATE TABLE IF NOT EXISTS learners(id INTEGER PRIMARY KEY, learner_code TEXT UNIQUE NOT NULL);
        CREATE TABLE IF NOT EXISTS enrollments(learner_id INTEGER NOT NULL, section_id INTEGER NOT NULL,
          PRIMARY KEY(learner_id,section_id), FOREIGN KEY(learner_id) REFERENCES learners(id), FOREIGN KEY(section_id) REFERENCES sections(id));
        CREATE TABLE IF NOT EXISTS activities(id INTEGER PRIMARY KEY, section_id INTEGER NOT NULL,
          name TEXT NOT NULL, type TEXT NOT NULL CHECK(type IN ('reading','quiz','assignment')),
          completion_enabled INTEGER NOT NULL CHECK(completion_enabled IN (0,1)), FOREIGN KEY(section_id) REFERENCES sections(id));
        CREATE TABLE IF NOT EXISTS source_records(
          id INTEGER PRIMARY KEY, activity_id INTEGER NOT NULL, learner_id INTEGER NOT NULL,
          event_date TEXT NOT NULL, viewed INTEGER CHECK(viewed IN (0,1)),
          submitted INTEGER CHECK(submitted IN (0,1)), completed INTEGER CHECK(completed IN (0,1)),
          FOREIGN KEY(activity_id) REFERENCES activities(id), FOREIGN KEY(learner_id) REFERENCES learners(id));
        CREATE TABLE IF NOT EXISTS sessions(
          token_digest TEXT PRIMARY KEY, user_id INTEGER NOT NULL, csrf_token TEXT NOT NULL,
          expires_at TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id));
        CREATE TABLE IF NOT EXISTS saved_reports(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, created_at TEXT NOT NULL,
          start_date TEXT NOT NULL,end_date TEXT NOT NULL,indicator TEXT NOT NULL,
          section_ids_json TEXT NOT NULL,results_json TEXT NOT NULL,
          FOREIGN KEY(user_id) REFERENCES users(id));
        CREATE TABLE IF NOT EXISTS audit_events(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, event TEXT NOT NULL,
          metadata TEXT NOT NULL, created_at TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id));
        CREATE INDEX IF NOT EXISTS idx_source_records_date ON source_records(event_date);
        CREATE INDEX IF NOT EXISTS idx_reports_user ON saved_reports(user_id, created_at);
        ''')
        if db.execute('SELECT COUNT(*) FROM users').fetchone()[0]:
            return
        t1 = add_user(db, 'teacher1', 'KHubDemo!2026', 'Teacher A (synthetic)', 'teacher')
        t2 = add_user(db, 'teacher2', 'KHubDemo!2026', 'Teacher B (synthetic)', 'teacher')
        add_user(db, 'admin', 'KHubAdmin!2026', 'LMS Administrator (demo)', 'admin')
        names = [('CS7-A', 'Computer Science 7 - A'),('CS7-B', 'Computer Science 7 - B'),
                 ('CS8-A','Computer Science 8 - A'),('CS8-B','Computer Science 8 - B'),
                 ('CS9-A','Computer Science 9 - A'),('CS9-B','Computer Science 9 - B')]
        today = utc_now().date()
        learner_id = 0
        for i, (code, name) in enumerate(names, start=1):
            db.execute('INSERT INTO sections(id,code,name) VALUES(?,?,?)', (i, code, name))
            db.execute('INSERT INTO user_sections(user_id,section_id) VALUES(?,?)', (t1 if i <= 4 else t2, i))
            for a, (aname,typ,completion) in enumerate([
                ('Study Guide 01', 'reading', 0),('Knowledge Check','quiz',1),('Programming Output','assignment',1)
            ],start=1):
                db.execute('INSERT INTO activities(id,section_id,name,type,completion_enabled) VALUES(?,?,?,?,?)',
                           (i*10+a,i,aname,typ,completion))
            for j in range(1,9):
                learner_id+=1
                db.execute('INSERT INTO learners(id,learner_code) VALUES(?,?)',(learner_id,f'SIM-{learner_id:03d}'))
                db.execute('INSERT INTO enrollments(learner_id,section_id) VALUES(?,?)',(learner_id,i))
                for a in range(1,4):
                    if j==8 and a==1:  # An absent record is unknown, never automatically treated as no view.
                        continue
                    viewed = 0 if (j+a+i)%5==0 else 1
                    submitted = (0 if (j+i)%4==0 else 1) if a==3 else None
                    completed = (0 if (j+a)%4==0 else 1) if a!=1 else None
                    when = (today-timedelta(days=(j+a+i)%13)).isoformat()
                    db.execute('INSERT INTO source_records(activity_id,learner_id,event_date,viewed,submitted,completed) VALUES(?,?,?,?,?,?)',
                               (i*10+a,learner_id,when,viewed,submitted,completed))


def audit(db: sqlite3.Connection, user_id, event: str, metadata: dict | None = None):
    db.execute('INSERT INTO audit_events(user_id,event,metadata,created_at) VALUES(?,?,?,?)',
               (user_id,event,json.dumps(metadata or {},sort_keys=True),utc_now().isoformat()))


def active_user(request: Request):
    token=request.cookies.get('khub_demo_session')
    if not token:
        return None
    digest=hashlib.sha256(token.encode()).hexdigest()
    with connection() as db:
        row=db.execute('''SELECT u.id,u.username,u.display_name,u.role,s.csrf_token,s.expires_at
        FROM sessions s JOIN users u ON s.user_id=u.id WHERE s.token_digest=?''',(digest,)).fetchone()
        if not row or row['expires_at'] <= utc_now().isoformat():
            return None
        return dict(row)


def template(name, status_code=200, **context):
    return HTMLResponse(TEMPLATES.get_template(name).render(**context),status_code=status_code)


def redirect(where: str):
    return RedirectResponse(where,status_code=303)


async def body_params(request: Request) -> dict[str,list[str]]:
    raw=(await request.body()).decode('utf-8')
    if len(raw)>16000:
        raise ValueError('Request too large')
    return parse_qs(raw,keep_blank_values=True)


def first(params, key, default='') -> str:
    return params.get(key,[default])[0]


def check_csrf(params, user):
    return secrets.compare_digest(first(params,'csrf'),user['csrf_token'])


def allowed_sections(db, user_id):
    rows=db.execute('''SELECT s.id,s.code,s.name FROM sections s
      JOIN user_sections us ON us.section_id=s.id WHERE us.user_id=? ORDER BY s.code''',(user_id,)).fetchall()
    return [dict(x) for x in rows]


def validation(params, authorized: set[int]):
    ids_raw=params.get('section_ids', [])
    if not ids_raw or len(ids_raw)>20 or not all(x.isdigit() for x in ids_raw):
        raise ValueError('Select at least one valid course-section.')
    ids=sorted(set(map(int,ids_raw)))
    if not set(ids).issubset(authorized):
        raise PermissionError('One or more requested sections are outside your authorization.')
    start=first(params,'start_date')
    end=first(params,'end_date')
    try:
        start_date=date.fromisoformat(start)
        end_date=date.fromisoformat(end)
    except Exception:
        raise ValueError('Enter valid start and end dates.') from None
    if start_date>end_date or (end_date-start_date).days>365:
        raise ValueError('The reporting period must be valid and no longer than 365 days.')
    indicator=first(params,'indicator','all')
    if indicator not in ('all','view','submission','completion'):
        raise ValueError('Select a supported follow-up indicator.')
    return ids,start,end,indicator


def compute_report(db: sqlite3.Connection, ids:list[int], start:str, end:str, indicator:str):
    """Build a read-only analytics report from synthetic source records.

    Snapshot persisted later; source tables are never modified by this function.
    """
    summaries=[]; candidates=[]
    for section_id in ids:
        section=db.execute('SELECT id,code,name FROM sections WHERE id=?',(section_id,)).fetchone()
        enrolled=db.execute('SELECT COUNT(*) FROM enrollments WHERE section_id=?',(section_id,)).fetchone()[0]
        activities=db.execute('SELECT COUNT(*) FROM activities WHERE section_id=?',(section_id,)).fetchone()[0]
        rows=db.execute('''SELECT r.id,r.viewed,r.submitted,r.completed,r.event_date,
            l.learner_code,a.name as activity_name,a.type as activity_type,a.completion_enabled
            FROM source_records r JOIN activities a ON r.activity_id=a.id
            JOIN enrollments e ON e.learner_id=r.learner_id AND e.section_id=a.section_id
            JOIN learners l ON l.id=r.learner_id
            WHERE a.section_id=? AND r.event_date>=? AND r.event_date<=?
            ORDER BY l.learner_code,a.name''',(section_id,start,end)).fetchall()
        n=len(rows)
        viewed=sum(1 for r in rows if r['viewed']==1)
        submitted_ok=sum(1 for r in rows if r['activity_type']=='assignment' and r['submitted']==1)
        relevant_submissions=sum(1 for r in rows if r['activity_type']=='assignment' and r['submitted'] is not None)
        completed_ok=sum(1 for r in rows if r['completion_enabled']==1 and r['completed']==1)
        completion_total=sum(1 for r in rows if r['completion_enabled']==1 and r['completed'] is not None)
        summaries.append({'section':section['code'],'section_name':section['name'],
            'enrolled':enrolled,'available_records':n,'expected_records':enrolled*activities,
            'recorded_views':viewed,'view_rate':round(100*viewed/n,1) if n else None,
            'recorded_submissions':submitted_ok,'submission_denominator':relevant_submissions,
            'completion_records':completed_ok,'completion_denominator':completion_total,
            'unknown_records':max(0,enrolled*activities-n)})
        for r in rows:
            reasons=[]
            if indicator in ('all','view') and r['viewed']==0:
                reasons.append('No recorded view')
            if indicator in ('all','submission') and r['activity_type']=='assignment' and r['submitted']==0:
                reasons.append('No recorded submission')
            if indicator in ('all','completion') and r['completion_enabled']==1 and r['completed']==0:
                reasons.append('Incomplete status recorded')
            if reasons:
                candidates.append({'learner':r['learner_code'],'section':section['code'],
                    'activity':r['activity_name'],'event_date':r['event_date'],
                    'reason':'; '.join(reasons)})
    return {'sections':summaries,'candidates':candidates,
            'criteria':{'start_date':start,'end_date':end,'indicator':indicator},
            'source_notice':'Synthetic demonstration records. A missing record is unknown, not proof of nonparticipation.',
            'generated_at':utc_now().isoformat()}


@app.get('/health')
def health():
    with connection() as db:
        db.execute('SELECT 1').fetchone()
    return JSONResponse({'status':'ok','database':'connected','data_source':'synthetic'})


@app.get('/login')
def login_page(request: Request):
    if active_user(request):
        return redirect('/')
    return template('login.html',title='Sign in',error=None)


@app.post('/login')
async def login_submit(request: Request):
    params=await body_params(request)
    username=first(params,'username').strip()
    password=first(params,'password')
    with connection() as db:
        user=db.execute('SELECT * FROM users WHERE username=?',(username,)).fetchone()
        if not user or not secrets.compare_digest(user['password_hash'],pw_hash(password,user['salt'])):
            return template('login.html',title='Sign in',error='Invalid username or password.',status_code=401)
        token=secrets.token_urlsafe(32)
        digest=hashlib.sha256(token.encode()).hexdigest()
        db.execute('INSERT INTO sessions(token_digest,user_id,csrf_token,expires_at) VALUES(?,?,?,?)',
                   (digest,user['id'],secrets.token_urlsafe(32),(utc_now()+timedelta(hours=8)).isoformat()))
        audit(db,user['id'],'LOGIN')
    response=redirect('/')
    response.set_cookie('khub_demo_session',token,httponly=True,samesite='lax',secure=COOKIE_SECURE,max_age=8*3600)
    return response


@app.post('/logout')
async def logout(request: Request):
    user=active_user(request)
    params=await body_params(request)
    if not user or not check_csrf(params,user):
        return HTMLResponse('Not authorized.',status_code=403)
    token=request.cookies.get('khub_demo_session','')
    with connection() as db:
        db.execute('DELETE FROM sessions WHERE token_digest=?',(hashlib.sha256(token.encode()).hexdigest(),))
        audit(db,user['id'],'LOGOUT')
    response=redirect('/login')
    response.delete_cookie('khub_demo_session')
    return response


@app.get('/')
def dashboard(request: Request):
    user=active_user(request)
    if not user:
        return redirect('/login')
    with connection() as db:
        if user['role']=='admin':
            audit_count=db.execute('SELECT COUNT(*) FROM audit_events').fetchone()[0]
            report_count=db.execute('SELECT COUNT(*) FROM saved_reports').fetchone()[0]
            return template('admin.html',title='Administrator status',user=user,
                            audit_count=audit_count,report_count=report_count)
        sections=allowed_sections(db,user['id'])
        reports=[dict(r) for r in db.execute('''SELECT id,created_at,start_date,end_date,indicator
           FROM saved_reports WHERE user_id=? ORDER BY id DESC LIMIT 15''',(user['id'],)).fetchall()]
    return template('dashboard.html',title='New analytics report',user=user,sections=sections,
                    reports=reports,start_date=(utc_now().date()-timedelta(days=30)).isoformat(),
                    end_date=utc_now().date().isoformat(),error=None)


@app.post('/reports')
async def create_report(request: Request):
    user=active_user(request)
    if not user or user['role']!='teacher':
        return HTMLResponse('Teacher login required.',status_code=403)
    params=await body_params(request)
    if not check_csrf(params,user):
        return HTMLResponse('Invalid form token.',status_code=403)
    with connection() as db:
        authorized={x['id'] for x in allowed_sections(db,user['id'])}
        try:
            ids,start,end,indicator=validation(params,authorized)
        except PermissionError as exc:
            audit(db,user['id'],'DENIED_SECTION',{'reason':'out_of_scope'})
            return HTMLResponse(escape(str(exc)),status_code=403)
        except ValueError as exc:
            return HTMLResponse(escape(str(exc)),status_code=422)
        result=compute_report(db,ids,start,end,indicator)
        now=utc_now().isoformat()
        cur=db.execute('''INSERT INTO saved_reports(user_id,created_at,start_date,end_date,indicator,
          section_ids_json,results_json) VALUES(?,?,?,?,?,?,?)''',
          (user['id'],now,start,end,indicator,json.dumps(ids),json.dumps(result)))
        audit(db,user['id'],'REPORT_SAVED',{'report_id':cur.lastrowid,'section_count':len(ids)})
        report_id=cur.lastrowid
    return redirect(f'/reports/{report_id}')


@app.get('/reports/{report_id}')
def show_report(request: Request, report_id:int):
    user=active_user(request)
    if not user:
        return redirect('/login')
    if user['role']!='teacher':
        return HTMLResponse('Teacher login required.',status_code=403)
    with connection() as db:
        report=db.execute('''SELECT * FROM saved_reports WHERE id=? AND user_id=?''',
                          (report_id,user['id'])).fetchone()
        if not report:
            return HTMLResponse('Report not found.',status_code=404)
        data=json.loads(report['results_json'])
        report=dict(report)
    return template('report.html',title=f'Saved report #{report_id}',user=user,report=report,
                    data=data)


init_db()
