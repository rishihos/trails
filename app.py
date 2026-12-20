import verify,base64
"""CrawlPay 0.5 isolated sandbox. Integer money in thousandths of INR."""
import hashlib, secrets, sqlite3, os, time, re
from pathlib import Path
from contextlib import contextmanager
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from typing import Literal

ROOT=Path(__file__).resolve().parent
DATABASE_URL=os.getenv('DATABASE_URL','').strip()
DB=os.getenv('CRAWLPAY_PORTAL_DB',str(ROOT/'portals.db'))
USE_POSTGRES=bool(DATABASE_URL)
if DATABASE_URL.startswith('postgres://'): DATABASE_URL='postgresql://'+DATABASE_URL[len('postgres://'):]
app=FastAPI(docs_url=None,redoc_url=None)
ACCESS=os.environ.get('PILOT_PASSWORD','')
OWNER=os.environ.get('OWNER_PASSWORD','')
TEST=os.environ.get('WP_TRIAL_KEY','')
HOST=os.getenv('WP_TRIAL_HOST','').lower().strip()
if not (16<=len(ACCESS)<=128 and 16<=len(OWNER)<=128 and ACCESS!=OWNER and ACCESS.isascii() and OWNER.isascii()):
    raise RuntimeError('Set PILOT_PASSWORD and OWNER_PASSWORD to different ASCII strings of 16 to 128 characters')
if TEST and (len(TEST)<24 or TEST in (ACCESS,OWNER) or not HOST):
    raise RuntimeError('WP_TRIAL_KEY requires a separate 24+ character secret and an explicit WP_TRIAL_HOST')
def now(): return int(time.time())
def key(): return secrets.token_urlsafe(32)
def digest(x): return hashlib.sha256(x.encode()).hexdigest()
def require(condition,message='Access denied',code=403):
    if not condition: raise HTTPException(code,message)

# PostgreSQL adapter; the same SQL parameter style works with SQLite and PostgreSQL.
class HybridRow(dict):
    def __getitem__(self,k): return list(self.values())[k] if isinstance(k,int) else super().__getitem__(k)
class PgCursor:
    def __init__(self,c): self.c=c
    def fetchone(self):
        r=self.c.fetchone()
        return HybridRow(r) if r is not None else None
    def fetchall(self): return [HybridRow(r) for r in self.c.fetchall()]
    @property
    def rowcount(self): return self.c.rowcount
class PgConnection:
    def __init__(self,c): self.c=c
    def execute(self,sql,params=()):
        try: return PgCursor(self.c.execute(sql.replace('?','%s'),params))
        except Exception as e:
            try:
                import psycopg
                if isinstance(e,psycopg.errors.UniqueViolation): raise sqlite3.IntegrityError(str(e)) from e
            except ImportError: pass
            raise
    def commit(self): self.c.commit()
    def rollback(self): self.c.rollback()
    def close(self): self.c.close()
def connect_db():
    if USE_POSTGRES:
        import psycopg
        from psycopg.rows import dict_row
        return PgConnection(psycopg.connect(DATABASE_URL,row_factory=dict_row,connect_timeout=10))
    c=sqlite3.connect(DB,timeout=10); c.row_factory=sqlite3.Row; return c
PG_SCHEMA=""" 
CREATE TABLE IF NOT EXISTS users(id BIGSERIAL PRIMARY KEY,name TEXT UNIQUE,salt TEXT,pw TEXT,role TEXT NOT NULL,display TEXT,email TEXT DEFAULT '',active INTEGER DEFAULT 1);
CREATE UNIQUE INDEX IF NOT EXISTS only_owner ON users(role) WHERE role='management';
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,uid BIGINT,until BIGINT);
CREATE TABLE IF NOT EXISTS sites(id BIGSERIAL PRIMARY KEY,owner BIGINT,domain TEXT,challenge TEXT,verified INTEGER,secret TEXT UNIQUE,UNIQUE(owner,domain));
CREATE UNIQUE INDEX IF NOT EXISTS domain_owner ON sites(domain) WHERE verified=1;
CREATE TABLE IF NOT EXISTS packs(id TEXT PRIMARY KEY,buyer BIGINT,qty BIGINT,until BIGINT);
CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,ticket TEXT UNIQUE,buyer BIGINT,site BIGINT,path TEXT,pack TEXT,ts BIGINT,until BIGINT,state TEXT,flag INTEGER);
CREATE INDEX IF NOT EXISTS by_pack ON events(pack,state);
CREATE INDEX IF NOT EXISTS by_buyer ON events(buyer,ts);
CREATE TABLE IF NOT EXISTS ledger(event TEXT PRIMARY KEY,owner BIGINT,gross BIGINT,publisher BIGINT,platform BIGINT,reserve BIGINT,CHECK(gross=publisher+platform+reserve));
CREATE TABLE IF NOT EXISTS checks(site BIGINT PRIMARY KEY,method TEXT,verified_at BIGINT);
CREATE TABLE IF NOT EXISTS signals(site BIGINT,day BIGINT,kind TEXT,total BIGINT,last BIGINT,PRIMARY KEY(site,day,kind));
CREATE TABLE IF NOT EXISTS connections(site BIGINT PRIMARY KEY,ts BIGINT,enabled INTEGER);
CREATE TABLE IF NOT EXISTS payouts(id TEXT PRIMARY KEY,owner BIGINT,amount BIGINT,ts BIGINT);
"""
@contextmanager
def tx():
    c=connect_db()
    try:
        c.execute('BEGIN' if USE_POSTGRES else 'BEGIN IMMEDIATE')
        c.execute("UPDATE events SET state='expired' WHERE state IN ('issued','held') AND until<=?",(now(),))
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally: c.close()

def init():
    if USE_POSTGRES:
        c=connect_db()
        try:
            for statement in PG_SCHEMA.split(';'):
                if statement.strip(): c.execute(statement)
            c.commit()
        finally: c.close()
    else:
        with sqlite3.connect(DB) as c:
            c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,name TEXT UNIQUE,salt TEXT,pw TEXT,role TEXT NOT NULL,display TEXT,email TEXT DEFAULT '',active INTEGER DEFAULT 1);
        CREATE UNIQUE INDEX IF NOT EXISTS only_owner ON users(role) WHERE role='management';
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,uid INTEGER,until INTEGER);
        CREATE TABLE IF NOT EXISTS sites(id INTEGER PRIMARY KEY,owner INTEGER,domain TEXT,challenge TEXT,verified INTEGER,secret TEXT UNIQUE,UNIQUE(owner,domain));
        CREATE UNIQUE INDEX IF NOT EXISTS domain_owner ON sites(domain) WHERE verified=1;
        CREATE TABLE IF NOT EXISTS packs(id TEXT PRIMARY KEY,buyer INTEGER,qty INTEGER,until INTEGER);
        CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,ticket TEXT UNIQUE,buyer INTEGER,site INTEGER,path TEXT,pack TEXT,ts INTEGER,until INTEGER,state TEXT,flag INTEGER);
        CREATE INDEX IF NOT EXISTS by_pack ON events(pack,state);
        CREATE INDEX IF NOT EXISTS by_buyer ON events(buyer,ts);
        CREATE TABLE IF NOT EXISTS ledger(event TEXT PRIMARY KEY,owner INTEGER,gross INTEGER,publisher INTEGER,platform INTEGER,reserve INTEGER,CHECK(gross=publisher+platform+reserve));
        CREATE TABLE IF NOT EXISTS checks(site INTEGER PRIMARY KEY,method TEXT,verified_at INTEGER);
        CREATE TABLE IF NOT EXISTS signals(site INTEGER,day INTEGER,kind TEXT,total INTEGER,last INTEGER,PRIMARY KEY(site,day,kind));
        CREATE TABLE IF NOT EXISTS connections(site INTEGER PRIMARY KEY,ts INTEGER,enabled INTEGER);
        CREATE TABLE IF NOT EXISTS payouts(id TEXT PRIMARY KEY,owner INTEGER,amount INTEGER,ts INTEGER);
        """)
init()
@app.middleware('http')
async def guard(r:Request,call_next):
    public_gateway=r.method=='POST' and r.url.path in ('/gateway/check','/gateway/claim','/gateway/receipt','/gateway/signal')
    if r.url.path!='/health' and not public_gateway:
        expected='Basic '+base64.b64encode(('pilot:'+ACCESS).encode()).decode()
        if not secrets.compare_digest(r.headers.get('authorization','').encode(),expected.encode()):
            return JSONResponse({'detail':'Private trial'},401,headers={'WWW-Authenticate':'Basic realm="CrawlPay trial"','Cache-Control':'no-store'})
    if r.method=='POST' and not public_gateway and r.headers.get('origin') and r.headers['origin']!='https://'+r.headers.get('host',''):
        return JSONResponse({'detail':'Origin rejected'},403)
    if r.method=='POST' and r.headers.get('content-type','').split(';')[0]!='application/json':
        return JSONResponse({'detail':'JSON required'},415)
    out=await call_next(r)
    out.headers['Cache-Control']='no-store'
    out.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
    return out
@app.get('/management')
@app.get('/publisher')
@app.get('/company')
@app.get('/')
def home(): return FileResponse(ROOT/'index.html')
@app.get('/ui.js')
def ui(): return FileResponse(ROOT/'ui.js')
@app.get('/health')
def health(): return {'mode':'trial','version':'0.6','database':'postgresql' if USE_POSTGRES else 'sqlite'}
def user(c,r,role=None):
    row=c.execute('SELECT uid,role FROM sessions JOIN users ON users.id=uid WHERE active=1 AND token=? AND until>?',(digest(r.headers.get('x-session','')),now())).fetchone()
    require(row,'Sign in again',401)
    require(not role or role==row['role'],'Wrong portal')
    return row[0]
class Account(BaseModel):
    role:Literal['company','publisher','management']
    name:str=Field(pattern=r'^[A-Za-z0-9_-]{3,40}$')
    password:str=Field(min_length=12,max_length=128)
@app.post('/account/{mode}')
def account(mode:Literal['register','login'],a:Account):
    name=a.name.lower()
    require(mode!='register' or (a.role!='management' and name!='owner'),'Owner setup is local only')
    with tx() as c:
        row=c.execute('SELECT * FROM users WHERE name=?',(name,)).fetchone()
        salt=row['salt'] if row else key()
        pw=hashlib.scrypt(a.password.encode(),salt=salt.encode(),n=2**15,r=8,p=1,maxmem=67108864).hex()
        if mode=='register':
            require(not row,'Name taken',409)
            uid=c.execute('INSERT INTO users(name,salt,pw,role,display) VALUES(?,?,?,?,?) RETURNING id',(name,salt,pw,a.role,name)).fetchone()[0]
            if a.role=='publisher': c.execute('INSERT INTO sites(owner,domain,challenge,verified) VALUES(?,?,?,1)',(uid,f'site-{uid}.test',key()))
        else:
            require(row and row['active'] and row['role']==a.role and secrets.compare_digest(row['pw'],pw),'Invalid login',401)
            uid=row['id']
        token=key()
        c.execute('INSERT INTO sessions VALUES(?,?,?)',(digest(token),uid,now()+28800))
        return {'token':token}
@app.post('/logout')
def logout(r:Request):
    with tx() as c: c.execute('DELETE FROM sessions WHERE token=?',(digest(r.headers.get('x-session','')),))
    return {}
class Domain(BaseModel):
    domain:str=Field(max_length=240)
@app.post('/sites')
def site(r:Request,d:Domain):
    host=d.domain.lower().strip()
    if host.startswith(('https://','http://')): host=host.split('://',1)[1]
    host=host.rstrip('/')
    require(re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',host) and not host.endswith('.test'),'Enter a public hostname only',422)
    with tx() as c:
        uid=user(c,r,'publisher')
        try: c.execute('INSERT INTO sites(owner,domain,challenge,verified) VALUES(?,?,?,0)',(uid,host,key()))
        except sqlite3.IntegrityError: raise HTTPException(409,'Already added')
    return {}
def lookup(host):
    try:
        import dns.resolver
        return [b''.join(x.strings).decode('ascii','ignore') for x in dns.resolver.resolve('_crawlpay.'+host+'.','TXT',lifetime=5)]
    except ImportError: raise HTTPException(503,'Install dnspython to enable DNS verification')
    except Exception: return []
@app.post('/sites/{sid}/{action}')
def manage(r:Request,sid:int,action:Literal['verify','wordpress','file','meta','rotate','revoke']):
    with tx() as c:
        uid=user(c,r,'publisher')
        s=c.execute('SELECT * FROM sites WHERE id=? AND owner=?',(sid,uid)).fetchone()
        require(s)
        if action in ('rotate','revoke'):
            require(s['verified'])
            secret=key() if action=='rotate' else ''
            c.execute('UPDATE sites SET secret=? WHERE id=?',(digest(secret) if secret else None,sid))
            c.execute('DELETE FROM connections WHERE site=?',(sid,))
            return {'secret':secret}
    if action=='verify':
        require('crawlpay='+s['challenge'] in lookup(s['domain']),'TXT record not found',409)
    else:
        try: valid=verify.check(s['domain'],action,s['challenge'])
        except ValueError as e: raise HTTPException(409,str(e))
        require(valid,'Verification code missing. Check the exact host, saved code, caching and any hosting challenge page.',409)
    with tx() as c:
        try: c.execute('UPDATE sites SET verified=1 WHERE id=? AND owner=?',(sid,user(c,r,'publisher')))
        except sqlite3.IntegrityError: raise HTTPException(409,'Domain already verified')
        c.execute('INSERT INTO checks VALUES(?,?,?) ON CONFLICT(site) DO UPDATE SET method=excluded.method,verified_at=excluded.verified_at',(sid,'dns' if action=='verify' else action,now()))
    return {'verified':True}

PLANS={'Starter':100,'Growth':1000,'Scale':10000}
class Plan(BaseModel):
    plan:Literal['Starter','Growth','Scale']
@app.post('/credits')
def buy(r:Request,p:Plan):
    with tx() as c:
        uid=user(c,r,'company')
        c.execute('INSERT INTO packs VALUES(?,?,?,?)',(key(),uid,PLANS[p.plan],now()+2592000))
    return {'purchased':p.plan}
class Page(BaseModel):
    site:int=Field(gt=0,le=2147483647)
    path:str=Field(pattern=r'^/[A-Za-z0-9_./%~-]*$',max_length=500)
def issue(c,uid,p):
    s=c.execute('SELECT * FROM sites WHERE id=? AND verified=1 AND owner IN (SELECT id FROM users WHERE active=1)',(p.site,)).fetchone()
    require(s,'Unverified site')
    pack_sql="""SELECT * FROM packs p WHERE buyer=? AND until>? AND qty >
        (SELECT count(*) FROM events WHERE pack=p.id AND state IN ('held','issued','paid')) ORDER BY until LIMIT 1"""
    if USE_POSTGRES: pack_sql += " FOR UPDATE"
    pack=c.execute(pack_sql,(uid,now())).fetchone()
    require(pack,'Add test credits first',402)
    n=c.execute('SELECT count(*) FROM events WHERE buyer=? AND ts>?',(uid,now()-60)).fetchone()[0]
    require(n<60,'Sandbox request limit reached',429)
    token=key()
    c.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?)',(key(),digest(token),uid,p.site,digest(p.path),pack['id'],now(),min(now()+120,pack['until']),'issued',int(n>=20)))
    return token
@app.post('/ticket')
def ticket(r:Request,p:Page):
    with tx() as c: return {'ticket':issue(c,user(c,r,'company'),p)}
def gateway(c,r):
    secret=r.headers.get('x-site-key','')
    site=c.execute('SELECT * FROM sites WHERE secret=? AND verified=1 AND owner IN (SELECT id FROM users WHERE active=1)',(digest(secret),)).fetchone()
    require(site and site['domain']==r.headers.get('x-site-host'))
    return site
class Ping(BaseModel):
    enabled:bool
class Signal(Ping):
    kind:Literal['challenge','verified','captcha_failed','blocked','invalid_ticket','human_page']
@app.post('/gateway/check')
def ping(r:Request,p:Ping):
    if TEST and HOST and secrets.compare_digest(TEST.encode(),r.headers.get('x-site-key','').encode()):
        require(not p.enabled and r.headers.get('x-site-host')==HOST)
        return {'ok':True,'host':HOST,'version':'connection-only'}
    with tx() as c:
        site=gateway(c,r)
        c.execute('INSERT INTO connections VALUES(?,?,?) ON CONFLICT(site) DO UPDATE SET ts=excluded.ts,enabled=excluded.enabled',(site['id'],now(),p.enabled))
        return {'ok':True,'host':site['domain'],'version':'0.5'}
@app.post('/gateway/signal')
def signal(r:Request,p:Signal):
    with tx() as c:
        sid=gateway(c,r)['id']
        day=now()//86400
        c.execute('DELETE FROM signals WHERE day<?',(day-29,))
        c.execute('INSERT INTO signals VALUES(?,?,?,1,?) ON CONFLICT(site,day,kind) DO UPDATE SET total=total+1,last=excluded.last',(sid,day,p.kind,now()))
        c.execute('INSERT INTO connections VALUES(?,?,?) ON CONFLICT(site) DO UPDATE SET ts=excluded.ts,enabled=excluded.enabled',(sid,now(),p.enabled))
        return {'ok':True}
class Claim(BaseModel):
    ticket:str=Field(max_length=100)
    path:str=Field(max_length=500)
def reserve(c,site,ticket,path):
    row=c.execute("SELECT * FROM events WHERE ticket=? AND site=? AND path=? AND state='issued' AND buyer IN (SELECT id FROM users WHERE active=1) AND until>?",(digest(ticket),site['id'],digest(path),now())).fetchone()
    require(row,'Ticket unavailable')
    # Atomic compare-and-set prevents two concurrent PostgreSQL requests
    # from claiming the same one-use ticket.
    claimed=c.execute("UPDATE events SET state='held',until=? WHERE id=? AND state='issued' AND until>? RETURNING id",(now()+300,row['id'],now())).fetchone()
    require(claimed,'Ticket already claimed or expired',409)
    return claimed['id']
@app.post('/gateway/claim')
def claim(r:Request,p:Claim):
    with tx() as c: return {'id':reserve(c,gateway(c,r),p.ticket,p.path)}
class Receipt(BaseModel):
    id:str
    success:bool
def settle(c,site,eid,ok):
    row=c.execute('SELECT state FROM events WHERE id=? AND site=?',(eid,site['id'])).fetchone()
    require(row)
    if row[0] in ('paid','failed'): return {'state':row[0]}
    require(row[0]=='held','Reservation expired',409)
    status='paid' if ok else 'failed'
    c.execute('UPDATE events SET state=? WHERE id=?',(status,eid))
    if ok: c.execute('INSERT INTO ledger VALUES(?,?,?,?,?,?)',(eid,site['owner'],100,80,15,5))
    return {'state':status}
@app.post('/gateway/receipt')
def receipt(r:Request,p:Receipt):
    with tx() as c: return settle(c,gateway(c,r),p.id,p.success)
@app.post('/demo/{outcome}')
def demo(r:Request,outcome:Literal['success','fail'],p:Page):
    with tx() as c:
        uid=user(c,r,'company')
        s=c.execute("SELECT * FROM sites WHERE id=? AND domain LIKE '%.test'",(p.site,)).fetchone()
        require(s,'Demo runs only on sample sites')
        token=issue(c,uid,Page(site=s['id'],path='/article'))
        return settle(c,s,reserve(c,s,token,'/article'),outcome=='success')
def balance(c,uid):
    return c.execute('SELECT COALESCE(sum(publisher),0) FROM ledger WHERE owner=?',(uid,)).fetchone()[0]-c.execute('SELECT COALESCE(sum(amount),0) FROM payouts WHERE owner=?',(uid,)).fetchone()[0]
@app.post('/payout')
def payout(r:Request):
    with tx() as c:
        uid=user(c,r,'publisher')
        # Serialize payout requests for this publisher so concurrent
        # requests cannot withdraw the same available balance twice.
        if USE_POSTGRES: c.execute('SELECT id FROM users WHERE id=? FOR UPDATE',(uid,)).fetchone()
        amount=balance(c,uid)
        require(amount>0,'No available balance',409)
        c.execute('INSERT INTO payouts VALUES(?,?,?,?)',(key(),uid,amount,now()))
        return {'simulated':amount}
class Profile(BaseModel):
    display:str=Field(min_length=1,max_length=70)
    email:str=Field(max_length=120)
@app.post('/profile')
def profile(r:Request,p:Profile):
    require(p.display.strip() and (not p.email or re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',p.email)),'Check name and email',422)
    with tx() as c:
        c.execute('UPDATE users SET display=?,email=? WHERE id=?',(p.display.strip(),p.email,user(c,r)))
    return {}
@app.post('/members/{member}/{action}')
def change(r:Request,member:int,action:Literal['suspend','restore']):
    with tx() as c:
        user(c,r,'management')
        require(c.execute("UPDATE users SET active=? WHERE id=? AND role!='management'",(int(action=='restore'),member)).rowcount)
        if action=='suspend':
            c.execute('DELETE FROM sessions WHERE uid=?',(member,))
            c.execute("UPDATE events SET state='expired' WHERE (buyer=? OR site IN (SELECT id FROM sites WHERE owner=?)) AND state IN ('issued','held')",(member,member))
    return {}
@app.get('/dashboard')
def dashboard(r:Request):
    with tx() as c:
        uid=user(c,r)
        def rows(sql,*params): return [dict(x) for x in c.execute(sql,params)]
        public='id,name,role,display,email,active'
        me=rows('SELECT '+public+' FROM users WHERE id=?',uid)[0]
        role=me['role']
        admin=role=='management'
        pub=role=='publisher'
        data=dict(me=me)
        if admin:
            data['members']=rows("SELECT "+public+" FROM users WHERE role!='management' ORDER BY id DESC")
        if not pub:
            data['plans']=PLANS
            data['packs']=rows("""SELECT u.display,qty,until,qty-(SELECT count(*) FROM events WHERE pack=p.id AND state IN ('paid','held','issued')) available
                FROM packs p JOIN users u ON u.id=p.buyer WHERE ? OR buyer=? ORDER BY p.until DESC""",admin,uid)
            data['credits']=sum(p['available'] for p in data['packs'] if p['until']>now())
        if pub or admin:
            data['signals']=rows('SELECT domain,kind,sum(total) total,max(last) last FROM signals JOIN sites ON site=sites.id WHERE day>=? AND (? OR owner=?) GROUP BY domain,kind ORDER BY last DESC',now()//86400-29,admin,uid)
            data['payouts']=rows('SELECT ts,amount,display FROM payouts JOIN users ON owner=users.id WHERE ? OR owner=? ORDER BY ts DESC',admin,uid)
            data['totals']=rows('SELECT count(*) paid,coalesce(sum(gross),0) gross,coalesce(sum(publisher),0) earned,coalesce(sum(platform),0) fee,coalesce(sum(reserve),0) reserve FROM ledger WHERE ? OR owner=?',admin,uid)[0]
            data['balance']=data['totals']['earned']-sum(p['amount'] for p in data['payouts'])
            data['sites']=rows("""SELECT s.id,domain,verified,(SELECT method FROM checks WHERE site=s.id) method,(SELECT ts FROM connections WHERE site=s.id) seen,(SELECT enabled FROM connections WHERE site=s.id) enabled,u.display,CASE WHEN ? THEN challenge END challenge,secret IS NOT NULL AS paired,
                count(l.event) paid,coalesce(sum(l.publisher),0) revenue FROM sites s JOIN users u ON u.id=s.owner
                LEFT JOIN events e ON e.site=s.id LEFT JOIN ledger l ON l.event=e.id WHERE ? OR s.owner=? GROUP BY s.id ORDER BY s.id""",pub,admin,uid)
        else:
            data['sites']=rows('SELECT s.id,domain FROM sites s JOIN users u ON u.id=s.owner WHERE verified AND active ORDER BY s.id')
        data['events']=rows("""SELECT ts,state,flag,domain,u.display AS buyer FROM events e JOIN sites s ON s.id=e.site JOIN users u ON u.id=e.buyer
            WHERE ? OR s.owner=? OR e.buyer=? ORDER BY e.ts DESC LIMIT 100""",admin,uid,uid)
        return data

def make_owner(password):
    if not 12<=len(password)<=128: raise ValueError('Use 12 to 128 characters')
    salt=key()
    pw=hashlib.scrypt(password.encode(),salt=salt.encode(),n=2**15,r=8,p=1,maxmem=67108864).hex()
    with tx() as c:
        c.execute("INSERT INTO users(name,salt,pw,role,display) VALUES('owner',?,?,'management','Owner')",(salt,pw))

with tx() as c:
    first_start=c.execute("SELECT 1 FROM users WHERE role='management'").fetchone() is None
if first_start:
    make_owner(OWNER)
