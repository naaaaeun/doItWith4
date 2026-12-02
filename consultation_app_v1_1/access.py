"""Trial access and request budgets. Stores counters only, never consultation data."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException

current_user=ContextVar('trial_user',default='local')
LOCAL_SECRET=secrets.token_hex(32)
COOKIE='consultation_session'

def public_mode(): return os.getenv('PUBLIC_DEPLOYMENT')=='1' or bool(os.getenv('RENDER'))
def parse_codes(variable):
    try:
        value=json.loads(os.getenv(variable,'{}'))
        if not isinstance(value,dict) or any(not isinstance(k,str) or not k or not isinstance(v,str) or len(v)<12 for k,v in value.items()): raise ValueError()
        return value
    except (ValueError,TypeError): raise RuntimeError(variable+' must be a JSON object; each code needs at least 12 characters.')
def codes():return parse_codes('TEST_ACCESS_CODES')
def developer_codes():return parse_codes('DEVELOPER_ACCESS_CODES')
def code_records():
    result={identity(name):(value,'trial') for name,value in codes().items()}
    result.update({'dev:'+identity(name):(value,'developer') for name,value in developer_codes().items()})
    return result
def secret(): return os.getenv('SESSION_SECRET') or LOCAL_SECRET

def validate_config():
    value=codes();developers=developer_codes()
    all_values=list(value.values())+list(developers.values())
    if len(set(all_values))!=len(all_values):raise RuntimeError('Each trial/developer code must be unique.')
    for key,default in [('DAILY_API_LIMIT','50'),('USER_DAILY_API_LIMIT','8'),('USER_MINUTE_API_LIMIT','3')]:
        if not os.getenv(key,default).isdigit() or not 1<=int(os.getenv(key,default))<=10000:
            raise RuntimeError(key+' must be an integer between 1 and 10000.')
    if public_mode() and (not (value or developers) or len(os.getenv('SESSION_SECRET',''))<32):
        raise RuntimeError('Public deployment needs access codes and SESSION_SECRET (32+ characters). See RENDER_DEPLOY.md.')

def identity(name):return hashlib.sha256(name.encode()).hexdigest()[:24]

def make_cookie(user):
    value=base64.urlsafe_b64encode(json.dumps({'u':user,'v':hashlib.sha256(code_records()[user][0].encode()).hexdigest(),'exp':int(time.time())+4*3600}).encode()).decode().rstrip('=')
    sig=hmac.new(secret().encode(),value.encode(),hashlib.sha256).hexdigest()
    return value+'.'+sig

def read_cookie(value):
    if not value:return None
    try:
        body,sig=value.rsplit('.',1)
        expected=hmac.new(secret().encode(),body.encode(),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig,expected):return None
        data=json.loads(base64.urlsafe_b64decode(body+'='*(-len(body)%4)))
        record=code_records().get(data['u'])
        if not record:return None
        current_version=hashlib.sha256(record[0].encode()).hexdigest()
        return data['u'] if data['exp']>time.time() and hmac.compare_digest(data['v'],current_version) else None
    except (ValueError,TypeError,KeyError):return None

def request_user(request):
    if not public_mode() and not (codes() or developer_codes()):return 'local'
    return read_cookie(request.cookies.get(COOKIE))

def require_access(request):
    user=request_user(request)
    if not user:raise HTTPException(401,'실제 분석은 체험 코드로 로그인한 뒤 사용할 수 있습니다.')
    return user

def db():
    path=Path(os.getenv('USAGE_DB_PATH',str(Path(__file__).parent/'.data/usage.sqlite3')))
    path.parent.mkdir(parents=True,exist_ok=True)
    conn=sqlite3.connect(path,timeout=10,isolation_level=None)
    conn.execute('CREATE TABLE IF NOT EXISTS counters (period TEXT, subject TEXT, amount INTEGER NOT NULL, PRIMARY KEY(period,subject))')
    return conn

def reserve_api_call(count=1):
    if not isinstance(count,int) or isinstance(count,bool) or not 1<=count<=2:raise ValueError("count must be 1 or 2")
    user=current_user.get()
    # Role is rechecked against server-side settings; never accept a client role claim.
    if user.startswith('dev:') and user in code_records():return
    day=datetime.now(timezone.utc).strftime('%Y-%m-%d')
    minute=int(time.time()//60)
    global_limit=int(os.getenv('DAILY_API_LIMIT','50'))
    user_limit=int(os.getenv('USER_DAILY_API_LIMIT','8'))
    minute_limit=int(os.getenv('USER_MINUTE_API_LIMIT','3'))
    conn=db()
    try:
        conn.execute('BEGIN IMMEDIATE')
        keys=[('day:'+day,'all',global_limit),('day:'+day,'user:'+user,user_limit),('minute:'+str(minute),'user:'+user,minute_limit)]
        for period,subject,limit in keys:
            row=conn.execute('SELECT amount FROM counters WHERE period=? AND subject=?',(period,subject)).fetchone()
            if limit<1 or (row[0] if row else 0)+count>limit:
                raise HTTPException(429,'체험 API 요청 한도에 도달했습니다. 녹음 분석은 2회, 요약은 1회입니다. 분당 제한이면 잠시 후 다시 시도하세요.')
        for period,subject,_ in keys:
            conn.execute('INSERT INTO counters VALUES (?,?,?) ON CONFLICT(period,subject) DO UPDATE SET amount=amount+excluded.amount',(period,subject,count))
        conn.execute('DELETE FROM counters WHERE period LIKE ? AND period != ?',('minute:%','minute:'+str(minute)))
        conn.execute('COMMIT')
    except Exception:
        conn.execute('ROLLBACK');raise
    finally:conn.close()

def login_code(code):
    # A service-wide fixed-window limit protects against repeated invalid code guesses.
    conn=db();period='login:'+str(int(time.time()//600))
    try:
        conn.execute('BEGIN IMMEDIATE')
        count=conn.execute('SELECT amount FROM counters WHERE period=? AND subject=?',(period,'login')).fetchone()
        if count and count[0]>=20:raise HTTPException(429,'로그인 요청이 많습니다. 최대 10분 후 다시 시도해 주세요.')
        conn.execute('INSERT INTO counters VALUES (?,?,1) ON CONFLICT(period,subject) DO UPDATE SET amount=amount+1',(period,'login'))
        conn.execute('DELETE FROM counters WHERE period LIKE ? AND period != ?',('login:%',period))
        conn.execute('COMMIT')
    except Exception:
        conn.execute('ROLLBACK');raise
    finally:conn.close()
    for user,(value,role) in code_records().items():
        if hmac.compare_digest(code.encode(),value.encode()):return user
    raise HTTPException(401,'체험 코드가 올바르지 않습니다.')
