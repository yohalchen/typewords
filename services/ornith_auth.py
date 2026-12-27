"""TypeWords account-backed Ornith authorization. Existing users/sessions are read-only.
No passwords are accepted, stored or copied. All application tokens are stored as hashes.
"""
import base64,hashlib,hmac,json,os,pathlib,re,secrets,sqlite3,time,socketserver,threading,grp
from contextlib import contextmanager
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit,parse_qs,urlencode
class AuthError(Exception):
    def __init__(self,status,message):self.status=status;self.message=message

def hashed(value):return hashlib.sha256(value.encode()).hexdigest()
def pkce(value):return base64.urlsafe_b64encode(hashlib.sha256(value.encode()).digest()).decode().rstrip('=')
class Store:
    def __init__(self,config):
        self.config=config;self.db=pathlib.Path(config['state_db']);self.db.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with self.connect() as db:db.executescript('''
          PRAGMA journal_mode=WAL;
          CREATE TABLE IF NOT EXISTS codes(digest TEXT PRIMARY KEY,challenge TEXT NOT NULL,parent TEXT NOT NULL,uid INTEGER NOT NULL,expires INTEGER NOT NULL);
          CREATE TABLE IF NOT EXISTS sessions(digest TEXT PRIMARY KEY,parent TEXT NOT NULL,uid INTEGER NOT NULL,expires INTEGER NOT NULL);
          CREATE TABLE IF NOT EXISTS api_keys(id TEXT PRIMARY KEY,digest TEXT UNIQUE NOT NULL,parent TEXT NOT NULL,uid INTEGER NOT NULL,name TEXT NOT NULL,prefix TEXT NOT NULL,created INTEGER NOT NULL,expires INTEGER NOT NULL,last_used INTEGER);
          CREATE TABLE IF NOT EXISTS rates(bucket TEXT PRIMARY KEY,count INTEGER NOT NULL,reset INTEGER NOT NULL);
        ''')
        self.db.chmod(0o600)
    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.db,timeout=15);db.row_factory=sqlite3.Row
        try:
            with db:yield db
        finally:db.close()
    def rate(self,bucket,limit,seconds=60):
        now=int(time.time())
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE');db.execute('DELETE FROM rates WHERE reset<?',(now,));db.execute('INSERT INTO rates VALUES(?,1,?) ON CONFLICT(bucket) DO UPDATE SET count=count+1',(bucket,now+seconds));n=db.execute('SELECT count FROM rates WHERE bucket=?',(bucket,)).fetchone()[0]
        if n>limit:raise AuthError(429,'请求过于频繁，请稍后重试')
    def account(self,parent):
        db=sqlite3.connect('file:'+self.config['account_db']+'?mode=ro',uri=True,timeout=10);db.row_factory=sqlite3.Row
        try:row=db.execute('SELECT u.id,u.username,u.email,u.email_verified,s.expires FROM users u JOIN sessions s ON s.user_id=u.id WHERE s.token=? AND s.expires>?',(parent,int(time.time()))).fetchone()
        finally:db.close()
        if not row:raise AuthError(401,'登录已失效，请重新使用TypeWords登录')
        row=dict(row)
        if not row['email_verified']:raise AuthError(403,'请先在TypeWords验证邮箱')
        if not self.config.get('all_verified',False) and row['id'] not in self.config.get('allowed_user_ids',[]):raise AuthError(403,'此账号尚未获得Ornith使用权限')
        return row
    def authorize(self,cookie,challenge,state):
        if not re.fullmatch('[A-Za-z0-9_-]{43}',challenge or '') or not re.fullmatch('[A-Za-z0-9_-]{32,128}',state or ''):raise AuthError(400,'授权参数无效')
        try:raw=SimpleCookie(cookie)['__Host-typewords_session'].value
        except (KeyError,ValueError):raise AuthError(401,'请先登录TypeWords')
        parent=hashed(raw);user=self.account(parent);self.rate('authorize:'+str(user['id']),12);code=secrets.token_urlsafe(32);now=int(time.time())
        with self.connect() as db:
            db.execute('DELETE FROM codes WHERE expires<?',(now,));db.execute('INSERT INTO codes VALUES(?,?,?,?,?)',(hashed(code),challenge,parent,user['id'],now+120))
        return {'redirectTo':self.config['app_origin'].rstrip('/')+'/auth/callback?'+urlencode({'code':code,'state':state})}
    def exchange(self,code,verifier):
        if not re.fullmatch('[A-Za-z0-9_-]{43}',code or '') or not re.fullmatch('[A-Za-z0-9_-]{43,128}',verifier or ''):raise AuthError(400,'授权码无效')
        now=int(time.time())
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT * FROM codes WHERE digest=? AND expires>?',(hashed(code),now)).fetchone()
            if not row or not hmac.compare_digest(row['challenge'],pkce(verifier)):raise AuthError(401,'授权已失效，请重新登录')
            user=self.account(row['parent']);db.execute('DELETE FROM codes WHERE digest=?',(hashed(code),));raw='osa_'+secrets.token_urlsafe(32);expiry=min(now+30*86400,user['expires']);db.execute('INSERT INTO sessions VALUES(?,?,?,?)',(hashed(raw),row['parent'],user['id'],expiry))
        return {'token':raw,'expires':expiry,'user':{'id':user['id'],'name':user['username']}}
    def identify(self,raw,browser_only=False):
        if not isinstance(raw,str) or not 40<=len(raw)<=100:raise AuthError(401,'API密钥或登录状态无效')
        now=int(time.time());digest=hashed(raw)
        with self.connect() as db:
            row=db.execute('SELECT *,\'browser\' AS kind FROM sessions WHERE digest=? AND expires>?',(digest,now)).fetchone()
            if not row and not browser_only:row=db.execute('SELECT *,\'api\' AS kind FROM api_keys WHERE digest=? AND expires>?',(digest,now)).fetchone()
            if not row:raise AuthError(401,'API密钥或登录状态已失效')
            user=self.account(row['parent'])
            if row['kind']=='api':db.execute('UPDATE api_keys SET last_used=? WHERE digest=?',(now,digest))
        self.rate('requests:'+str(user['id']),120,60)
        return {'user':{'id':user['id'],'name':user['username']},'kind':row['kind'],'expires':row['expires'],'parent':row['parent']}
    def keys(self,raw,method,body=None,key_id=None):
        who=self.identify(raw,browser_only=True);uid=who['user']['id'];now=int(time.time())
        with self.connect() as db:
            if method=='GET':return {'keys':[dict(x) for x in db.execute('SELECT id,name,prefix,created,expires,last_used FROM api_keys WHERE uid=? AND expires>? ORDER BY created DESC',(uid,now))]}
            if method=='DELETE':db.execute('DELETE FROM api_keys WHERE id=? AND uid=?',(key_id,uid));return {'ok':True}
            self.rate('keys:'+str(uid),5,3600);name=body.get('name','我的设备');days=body.get('days',30)
            if not isinstance(name,str) or not 1<=len(name.strip())<=40 or type(days) is not int or days not in [7,30]:raise AuthError(400,'请输入名称并选择7天或30天')
            if db.execute('SELECT count(*) FROM api_keys WHERE uid=? AND expires>?',(uid,now)).fetchone()[0]>=10:raise AuthError(409,'最多保留10个有效密钥，请先撤销旧密钥')
            token='orn_sk_'+secrets.token_urlsafe(32);id=secrets.token_hex(12);expiry=min(who['expires'],now+days*86400);db.execute('INSERT INTO api_keys VALUES(?,?,?,?,?,?,?,?,NULL)',(id,hashed(token),who['parent'],uid,name.strip(),token[:14]+'…',now,expiry))
        return {'id':id,'key':token,'expires':expiry,'name':name.strip()}
class UnixServer(socketserver.ThreadingMixIn,socketserver.UnixStreamServer):daemon_threads=True
class Handler(BaseHTTPRequestHandler):
    server_version='OrnithAuth';sys_version=''
    def log_message(self,*_):pass
    def reply(self,status,data):
        raw=json.dumps(data,ensure_ascii=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(raw)
    def handle_request(self):
        try:
            self.connection.settimeout(20);store=self.server.store;path=urlsplit(self.path).path;origin=self.headers.get('Origin')
            if origin and origin!=store.config['account_origin']:raise AuthError(403,'来源不允许')
            if self.command=='POST':
                if self.headers.get('Content-Type','').split(';')[0]!='application/json':raise AuthError(415,'需要JSON')
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=8192:raise AuthError(413,'请求大小无效')
                body=json.loads(self.rfile.read(n))
                if not isinstance(body,dict):raise AuthError(400,'参数无效')
            else:body={}
            auth=self.headers.get('Authorization','');token=auth[7:] if auth.startswith('Bearer ') else ''
            if path=='/api/ornith/authorize' and self.command=='POST':result=store.authorize(self.headers.get('Cookie',''),body.get('challenge'),body.get('state'))
            elif path=='/api/ornith/exchange' and self.command=='POST':result=store.exchange(body.get('code'),body.get('verifier'))
            elif path=='/api/ornith/identify' and self.command=='POST':
                result=store.identify(token);result.pop('parent',None)
            elif path=='/api/ornith/keys' and self.command in ['GET','POST']:result=store.keys(token,self.command,body)
            elif re.fullmatch('/api/ornith/keys/[0-9a-f]{24}',path) and self.command=='DELETE':result=store.keys(token,'DELETE',key_id=path.rsplit('/',1)[-1])
            elif path=='/api/ornith/logout' and self.command=='POST':
                store.identify(token,browser_only=True)
                with store.connect() as db:db.execute('DELETE FROM sessions WHERE digest=?',(hashed(token),))
                result={'ok':True}
            else:raise AuthError(404,'接口不存在')
            self.reply(200,result)
        except AuthError as e:self.reply(e.status,{'error':e.message})
        except (ValueError,TypeError,KeyError):self.reply(400,{'error':'参数无效'})
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception:self.reply(503,{'error':'账号验证服务暂不可用'})
    do_GET=do_POST=do_DELETE=handle_request
if __name__=='__main__':
    os.umask(0o077);config=json.loads(pathlib.Path(os.environ['ORNITH_AUTH_CONFIG']).read_text());store=Store(config);path=pathlib.Path(config['socket']);path.unlink(missing_ok=True);server=UnixServer(str(path),Handler)
    if config.get('socket_group'):os.chown(path,-1,grp.getgrnam(config['socket_group']).gr_gid)
    os.chmod(path,0o660);server.store=store;server.serve_forever()
