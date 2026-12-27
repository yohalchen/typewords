"""Read-only TypeWords identity integration, no real accounts or network."""
import pathlib,sys,tempfile,sqlite3,secrets,time,unittest,hashlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'services'))
import ornith_auth as a
class AuthTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name);self.account=self.root/'accounts.db';self.parent=secrets.token_urlsafe(32)
  with sqlite3.connect(self.account) as db:
   db.executescript('CREATE TABLE users(id INTEGER PRIMARY KEY,username TEXT,email TEXT,email_verified INTEGER);CREATE TABLE sessions(token TEXT,user_id INTEGER,expires INTEGER);');db.execute('INSERT INTO users VALUES(1,?,?,1)',('Fixture','fixture@example.invalid'));db.execute('INSERT INTO sessions VALUES(?,1,?)',(a.hashed(self.parent),int(time.time())+3600))
  self.before=hashlib.sha256(self.account.read_bytes()).hexdigest();self.store=a.Store({'account_db':str(self.account),'state_db':str(self.root/'app.db'),'account_origin':'https://account.example.com','app_origin':'https://chat.example.com','all_verified':True})
 def tearDown(self):self.tmp.cleanup()
 def login(self):
  from urllib.parse import urlsplit,parse_qs
  verifier=secrets.token_urlsafe(48);url=self.store.authorize('__Host-typewords_session='+self.parent,a.pkce(verifier),secrets.token_urlsafe(32))['redirectTo'];code=parse_qs(urlsplit(url).query)['code'][0];return code,verifier
 def test_pkce_binding_and_one_use(self):
  code,v=self.login()
  with self.assertRaises(a.AuthError):self.store.exchange(code,secrets.token_urlsafe(48))
  token=self.store.exchange(code,v)['token'];self.assertEqual(self.store.identify(token)['user']['id'],1)
  with self.assertRaises(a.AuthError):self.store.exchange(code,v)
 def test_readonly_account_and_key_hash(self):
  token=self.store.exchange(*self.login())['token'];key=self.store.keys(token,'POST',{'name':'fixture','days':7});self.assertEqual(self.store.identify(key['key'])['kind'],'api')
  with self.store.connect() as db:
   row=db.execute('SELECT digest FROM api_keys').fetchone();self.assertEqual(row['digest'],a.hashed(key['key']))
  self.assertEqual(self.before,hashlib.sha256(self.account.read_bytes()).hexdigest())
 def test_unverified_denied(self):
  with sqlite3.connect(self.account) as db:db.execute('UPDATE users SET email_verified=0')
  with self.assertRaises(a.AuthError) as e:self.login()
  self.assertEqual(e.exception.status,403)
 def test_parent_revocation_and_key_revocation(self):
  token=self.store.exchange(*self.login())['token'];key=self.store.keys(token,'POST',{'name':'fixture','days':7});self.store.keys(token,'DELETE',key_id=key['id'])
  with self.assertRaises(a.AuthError):self.store.identify(key['key'])
  with sqlite3.connect(self.account) as db:db.execute('DELETE FROM sessions')
  with self.assertRaises(a.AuthError):self.store.identify(token)
if __name__=='__main__':unittest.main()
