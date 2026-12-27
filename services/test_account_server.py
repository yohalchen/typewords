import concurrent.futures
import http.client
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
spec=importlib.util.spec_from_file_location('api',Path(__file__).with_name('account_server.py'))
api=importlib.util.module_from_spec(spec);spec.loader.exec_module(api)
class Tests(unittest.TestCase):
 def test_google_upstream_limit_has_a_distinct_retryable_response(self):
  from unittest.mock import patch
  with patch.object(api,'translate_many',side_effect=api.UpstreamRateLimited()), patch.object(api,'rate_limit_remaining',return_value=60):
   result,_=self.call('POST','quiettranslate/translate',{'texts':['environment']},expected=429)
  self.assertEqual(result['code'],'GOOGLE_RATE_LIMITED')
  self.assertEqual(result['retryAfter'],60)
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();api.DB=self.tmp.name+'/accounts.db';api.OTP_SECRET='test-only-secret';api.init_db()
  self.codes={};api.send_code_mail=lambda email,code,*args:self.codes.__setitem__(email,code)
  self.server=ThreadingHTTPServer(('127.0.0.1',0),api.Handler);self.port=self.server.server_address[1]
  threading.Thread(target=self.server.serve_forever,daemon=True).start()
 def tearDown(self):
  self.server.shutdown();self.server.server_close();self.tmp.cleanup()
 def call(self,method,path,data=None,cookie='',origin=True,owner=None,expected=200):
  c=http.client.HTTPConnection('127.0.0.1',self.port)
  headers={'Content-Type':'application/json','Cookie':cookie}
  if origin:headers['Origin']=api.ORIGIN
  if owner is not None:headers['X-TypeWords-User']=str(owner)
  c.request(method,'/api/'+path,json.dumps(data) if data is not None else None,headers)
  r=c.getresponse();result=json.loads(r.read());cookie=r.getheader('Set-Cookie');status=r.status;c.close()
  self.assertEqual(status,expected,(path,result))
  return result,cookie
 def register(self,email):
  self.call('POST','auth/send-code',{'email':email})
  result,cookie=self.call('POST','auth/register',{'email':email,'code':self.codes[email],'password':'test-only-long-password'})
  self.assertTrue(result['user']['email_verified']);self.assertEqual(result['user']['email'],email)
  self.assertIn('Secure',cookie);self.assertIn('HttpOnly',cookie);self.assertIn('SameSite=Strict',cookie)
  return result['user'],cookie.split(';')[0]
 def test_quiettranslate_config_is_encrypted_and_shared_only_by_account(self):
  from unittest.mock import patch
  import os
  config={'endpoint':'https://api.example.com/v1/chat/completions','model':'fake-model','apiKey':'fixture-key-never-real'}
  with patch.dict(os.environ, {'CREDENTIALS_DIRECTORY':self.tmp.name}):
   path=Path(self.tmp.name)/'quiettranslate-ai'
   path.write_bytes(bytes(range(32)))
   resource='quiettranslate/ai-config'
   user,cookie=self.register('sync-owner@example.com')
   other,other_cookie=self.register('sync-other@example.com')
   self.call('GET',resource,expected=401)
   self.call('PUT',resource,config,cookie=cookie,origin=False,expected=403)
   self.call('PUT',resource,config,cookie=cookie,owner=other['id'],expected=409)
   self.call('PUT',resource,{**config,'endpoint':'http://api.example.com'},cookie=cookie,expected=400)
   self.assertIsNone(self.call('GET',resource,cookie=cookie)[0]['configuration'])
   self.assertTrue(self.call('PUT',resource,config,cookie=cookie)[0]['saved'])
   with api.connect() as db:
    vault=db.execute('SELECT ciphertext FROM quiettranslate_ai_configs WHERE user_id=?',(user['id'],)).fetchone()[0]
    self.assertNotIn(b'fixture-key-never-real',vault)
    self.assertNotIn(b'fake-model',vault)
   _,second=self.call('POST','auth/login',{'email':user['email'],'password':'test-only-long-password'})
   fresh=second.split(';')[0]
   self.assertEqual(self.call('GET',resource,cookie=fresh)[0]['configuration'],config)
   self.assertIsNone(self.call('GET',resource,cookie=other_cookie)[0]['configuration'])
   self.call('GET',resource,cookie=other_cookie,owner=user['id'],expected=409)
   path.write_bytes(bytes(reversed(range(32))))
   self.call('GET',resource,cookie=fresh,expected=503)
   path.write_bytes(bytes(range(32)))
   self.call('DELETE',resource,cookie=fresh)
   self.assertIsNone(self.call('GET',resource,cookie=cookie)[0]['configuration'])
 def test_search_history_is_english_private_deduplicated_and_shared_between_sessions(self):
  self.call('GET','search-history',expected=401)
  user,cookie=self.register('history-owner@example.com');other,other_cookie=self.register('history-other@example.com')
  self.call('POST','search-history',{'word':'computer'},cookie=cookie,origin=False,expected=403)
  self.call('POST','search-history',{'word':'computer'},cookie=cookie,owner=other['id'],expected=409)
  self.call('POST','search-history',{'word':'电脑'},cookie=cookie,expected=400)
  self.call('POST','search-history',{'importWords':'not-list'},cookie=cookie,expected=400)
  self.call('POST','search-history',{'importWords':['hello']*31},cookie=cookie,expected=400)
  self.call('POST','search-history',{'importWords':['电脑','Laptop','laptop','water']},cookie=cookie)
  first,_=self.call('GET','search-history',cookie=cookie);self.assertEqual(first['words'],['laptop','water'])
  self.call('POST','search-history',{'word':' COMPUTER '},cookie=cookie)
  self.call('POST','search-history',{'importWords':['water','love','laptop']},cookie=cookie)
  merged,_=self.call('GET','search-history',cookie=cookie);self.assertEqual(merged['words'],['computer','laptop','water','love'])
  self.call('POST','search-history',{'word':'WATER'},cookie=cookie)
  _,fresh=self.call('POST','auth/login',{'email':user['email'],'password':'test-only-long-password'})
  api.init_db()
  shared,_=self.call('GET','search-history',cookie=fresh.split(';')[0]);self.assertEqual(shared['words'],['water','computer','laptop','love'])
  isolated,_=self.call('GET','search-history',cookie=other_cookie);self.assertEqual(isolated['words'],[])
  for index in range(35):self.call('POST','search-history',{'word':'word '+chr(97+index//26)+chr(97+index%26)},cookie=cookie)
  latest,_=self.call('GET','search-history',cookie=cookie);self.assertEqual(len(latest['words']),30);self.assertEqual(latest['words'][0],'word bi');self.assertNotIn('water',latest['words'])
 def test_default_page_preferences_persist_per_account_validate_and_require_verified_owner(self):
  self.call('GET','preferences',expected=401)
  user,cookie=self.register('page-owner@example.com');other,other_cookie=self.register('page-other@example.com')
  result,_=self.call('GET','preferences',cookie=cookie);self.assertEqual(result['defaultPage'],'/articles')
  self.call('PUT','preferences',{'defaultPage':'/memorize'},cookie=cookie,origin=False,expected=403)
  self.call('PUT','preferences',{'defaultPage':'/memorize'},cookie=cookie,owner=other['id'],expected=409)
  for bad in ['https://example.com','//example.com','/account','/setting?index=10','/','/memorize?x=1',None,True]:
   self.call('PUT','preferences',{'defaultPage':bad},cookie=cookie,expected=400)
  for page in ['/words','/memorize','/word-search','/?view=home','/articles']:
   self.call('PUT','preferences',{'defaultPage':page},cookie=cookie)
   result,_=self.call('GET','auth/me',cookie=cookie);self.assertEqual(result['user']['default_page'],page)
  self.call('PUT','preferences',{'defaultPage':'/memorize'},cookie=cookie)
  api.init_db()
  _,fresh=self.call('POST','auth/login',{'email':user['email'],'password':'test-only-long-password'})
  result,_=self.call('GET','auth/me',cookie=fresh.split(';')[0]);self.assertEqual(result['user']['default_page'],'/memorize')
  isolated,_=self.call('GET','preferences',cookie=other_cookie);self.assertEqual(isolated['defaultPage'],'/articles')
 def test_account_profile_and_security_require_session_owner_origin_and_password(self):
  self.call('GET','auth/account',expected=401)
  user,cookie=self.register('security@example.com')
  profile,_=self.call('GET','auth/account',cookie=cookie)
  self.assertEqual(profile['user']['id'],user['id']);self.assertEqual(profile['sessions'],1)
  self.assertNotIn('password',json.dumps(profile));self.assertNotIn('salt',json.dumps(profile))
  body={'currentPassword':'wrong-password','newPassword':'new-test-only-password'}
  self.call('POST','auth/change-password',body,cookie=cookie,origin=False,expected=403)
  self.call('POST','auth/change-password',body,cookie=cookie,owner=user['id']+1,expected=409)
  self.call('POST','auth/change-password',body,cookie=cookie,expected=403)
  self.call('GET','auth/me',cookie=cookie)
  for new in ['short','test-only-long-password',None]:
   self.call('POST','auth/change-password',{'currentPassword':'test-only-long-password','newPassword':new},cookie=cookie,expected=400)
 def test_remembered_device_session_survives_web_expiry_and_logout_revokes_it(self):
  from unittest.mock import patch
  user,web=self.register('remember-device@example.com')
  _,device=self.call('POST','auth/login',{'email':user['email'],'password':'test-only-long-password','remember_device':True})
  device=device.split(';')[0]
  with patch.object(api.time,'time',return_value=time.time()+api.TTL+60):
   self.call('GET','auth/me',cookie=web,expected=401)
   self.call('GET','auth/me',cookie=device)
   self.call('POST','auth/logout',{},cookie=device)
   self.call('GET','auth/me',cookie=device,expected=401)
 def test_quiettranslate_release_is_available_without_sign_in(self):
  self.call('GET','quiettranslate/update',expected=503)
  Path(self.tmp.name,'quiettranslate-release.json').write_text('{"version":"0.9.0"}')
  result,_=self.call('GET','quiettranslate/update')
  self.assertEqual(result,{'version':'0.9.0'})
 def test_quiettranslate_registration_handoff_is_verified_bound_and_single_use(self):
  from unittest.mock import patch
  verifier='a'*43
  challenge=api.base64.urlsafe_b64encode(api.hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
  authorize={'challenge':challenge}
  self.call('POST','quiettranslate/authorize',authorize,expected=401)
  user,web=self.register('quiettranslate-handoff@example.com')
  self.call('POST','quiettranslate/authorize',authorize,cookie=web,origin=False,expected=403)
  issued,_=self.call('POST','quiettranslate/authorize',authorize,cookie=web)
  exchange={'code':issued['code'],'verifier':verifier}
  with api.connect() as db:
   self.assertNotEqual(db.execute('SELECT digest FROM quiettranslate_codes').fetchone()[0],issued['code'])
  self.call('POST','quiettranslate/exchange',dict(exchange,verifier='b'*43),expected=401)
  self.call('POST','quiettranslate/exchange',exchange,origin=False,expected=403)
  result,device=self.call('POST','quiettranslate/exchange',exchange)
  self.assertEqual(result['user']['id'],user['id']);self.assertTrue(result['user']['email_verified'])
  self.assertIn('HttpOnly',device);device=device.split(';')[0]
  self.call('POST','quiettranslate/exchange',exchange,expected=401)
  self.call('GET','auth/me',cookie=web)
  issued,_=self.call('POST','quiettranslate/authorize',authorize,cookie=web)
  with patch.object(api.time,'time',return_value=time.time()+api.DESKTOP_CODE_TTL+1):
   self.call('POST','quiettranslate/exchange',dict(exchange,code=issued['code']),expected=401)
  issued,_=self.call('POST','quiettranslate/authorize',authorize,cookie=web)
  self.call('POST','auth/logout',{},cookie=web)
  self.call('POST','quiettranslate/exchange',dict(exchange,code=issued['code']),expected=401)
  with patch.object(api.time,'time',return_value=time.time()+api.TTL+60):
   restored,_=self.call('GET','auth/me',cookie=device)
   self.assertEqual(restored['user']['id'],user['id'])
   self.call('POST','auth/logout',{},cookie=device)
   self.call('GET','auth/me',cookie=device,expected=401)
 def test_password_change_revokes_old_sessions_keeps_new_cookie_and_private_data(self):
  user,cookie=self.register('password-change@example.com')
  _,other=self.call('POST','auth/login',{'email':user['email'],'password':'test-only-long-password'})
  self.call('PUT','reading-progress',{'book':'1001','article':'lesson1','index':3},cookie=cookie)
  _,fresh=self.call('POST','auth/change-password',{'currentPassword':'test-only-long-password','newPassword':'new-test-only-password'},cookie=cookie)
  self.assertIn('Secure',fresh);fresh=fresh.split(';')[0]
  self.call('GET','auth/me',cookie=cookie,expected=401);self.call('GET','auth/me',cookie=other.split(';')[0],expected=401)
  result,_=self.call('GET','auth/me',cookie=fresh);self.assertEqual(result['user']['id'],user['id'])
  progress,_=self.call('GET','reading-progress?book=1001',cookie=fresh);self.assertEqual(progress['progress']['chapter_index'],3)
  self.call('POST','auth/login',{'email':user['email'],'password':'test-only-long-password'},expected=401)
  self.call('POST','auth/login',{'email':user['email'],'password':'new-test-only-password'})
 def test_email_password_reset_is_private_single_use_and_revokes_old_sessions(self):
  user,cookie=self.register('password-reset@example.com')
  email=user['email']
  self.call('PUT','reading-progress',{'book':'1001','article':'lesson1','index':3},cookie=cookie)
  received=threading.Event()
  deliveries=[]
  def deliver(address,code,purpose):
   deliveries.append((address,code,purpose))
   received.set()
  api.send_code_mail=deliver
  path='auth/reset-password'
  self.call('POST',path+'/send-code',{'email':email},origin=False,expected=403)
  missing,_=self.call('POST',path+'/send-code',{'email':'unknown@example.com'})
  sent,_=self.call('POST',path+'/send-code',{'email':email})
  self.assertEqual(missing,sent)
  self.assertTrue(received.wait(2))
  self.assertEqual(len(deliveries),1)
  address,code,purpose=deliveries[0]
  self.assertEqual((address,purpose),(email,'重置密码'))
  self.call('POST',path+'/send-code',{'email':email},expected=429)
  with api.connect() as db:
   self.assertNotEqual(db.execute('SELECT digest FROM password_reset_codes WHERE email=?',(email,)).fetchone()[0],code)
   self.assertIsNone(db.execute('SELECT 1 FROM email_codes WHERE email=?',(email,)).fetchone())
  payload={'email':email,'code':code,'newPassword':'new-test-only-password'}
  wrong='111111' if code!='111111' else '222222'
  self.call('POST',path,dict(payload,code=wrong),expected=400)
  self.call('POST',path,dict(payload,email='unknown@example.com'),expected=400)
  self.call('POST',path,payload,origin=False,expected=403)
  self.call('POST',path,payload)
  self.call('POST',path,payload,expected=400)
  self.call('GET','auth/me',cookie=cookie,expected=401)
  self.call('POST','auth/login',{'email':email,'password':'test-only-long-password'},expected=401)
  account,fresh=self.call('POST','auth/login',{'email':email,'password':payload['newPassword']})
  self.assertEqual(account['user']['id'],user['id'])
  progress,_=self.call('GET','reading-progress?book=1001',cookie=fresh.split(';')[0])
  self.assertEqual(progress['progress']['chapter_index'],3)
  c=http.client.HTTPConnection('127.0.0.1',self.port)
  c.request('GET','/api/'+path)
  response=c.getresponse()
  self.assertEqual(response.status,200)
  self.assertIn('text/html',response.getheader('Content-Type'))
  self.assertIn("frame-ancestors 'none'",response.getheader('Content-Security-Policy'))
  self.assertNotIn(b'__CSP_NONCE__',response.read())
  c.close()
 def test_email_change_bound_code_updates_same_account_and_releases_old_email(self):
  user,cookie=self.register('old-email@example.com')
  _,other=self.call('POST','auth/login',{'email':user['email'],'password':'test-only-long-password'})
  self.call('PUT','reading-progress',{'book':'1001','article':'lesson1','index':2},cookie=cookie)
  body={'currentPassword':'test-only-long-password','email':'new-email@example.com'}
  self.call('POST','auth/change-email/send-code',body,cookie=cookie)
  code=self.codes[body['email']]
  with api.connect() as db:
   challenge=db.execute('SELECT * FROM account_email_changes WHERE user_id=?',(user['id'],)).fetchone()
   self.assertNotEqual(challenge['digest'],code)
   self.assertIsNone(db.execute('SELECT 1 FROM email_codes WHERE email=?',(body['email'],)).fetchone())
  self.call('POST','auth/register',{'email':body['email'],'code':code,'password':'test-only-long-password'},expected=400)
  self.call('POST','auth/change-email',dict(body,code=code,email='different@example.com'),cookie=cookie,expected=400)
  changed,fresh=self.call('POST','auth/change-email',dict(body,code=code),cookie=cookie)
  self.assertEqual(changed['user']['id'],user['id']);self.assertEqual(changed['user']['email'],body['email']);self.assertEqual(changed['user']['username'],body['email'])
  self.call('GET','auth/me',cookie=cookie,expected=401);self.call('GET','auth/me',cookie=other.split(';')[0],expected=401)
  fresh=fresh.split(';')[0]
  progress,_=self.call('GET','reading-progress?book=1001',cookie=fresh);self.assertEqual(progress['progress']['chapter_index'],2)
  self.call('POST','auth/login',{'email':user['email'],'password':'test-only-long-password'},expected=401)
  self.call('POST','auth/login',{'email':body['email'],'password':'test-only-long-password'})
  self.register(user['email'])
 def test_email_code_attempts_expiry_cooldown_and_owner_binding(self):
  user,cookie=self.register('code-owner@example.com');other,other_cookie=self.register('code-other@example.com')
  body={'currentPassword':'test-only-long-password','email':'changed@example.com'}
  self.call('POST','auth/change-email/send-code',body,cookie=cookie)
  actual=self.codes[body['email']]
  self.call('POST','auth/change-email/send-code',body,cookie=cookie,expected=429)
  self.call('POST','auth/change-email',dict(body,code=actual),cookie=other_cookie,expected=400)
  wrong='000000' if actual!='000000' else '999999'
  for _ in range(5):self.call('POST','auth/change-email',dict(body,code=wrong),cookie=cookie,expected=400)
  self.call('POST','auth/change-email',dict(body,code=actual),cookie=cookie,expected=429)
  with api.connect() as db:
   self.assertEqual(db.execute('SELECT attempts FROM account_email_changes WHERE user_id=?',(user['id'],)).fetchone()[0],5)
   db.execute('UPDATE account_email_changes SET sent=0 WHERE user_id=?',(user['id'],))
  self.call('POST','auth/change-email/send-code',dict(body,email='latest@example.com'),cookie=cookie)
  self.call('POST','auth/change-email',dict(body,code=actual),cookie=cookie,expected=400)
  with api.connect() as db:db.execute('UPDATE account_email_changes SET expires=0 WHERE user_id=?',(user['id'],))
  self.call('POST','auth/change-email',dict(body,email='latest@example.com',code=self.codes['latest@example.com']),cookie=cookie,expected=400)
 def test_email_change_duplicate_smtp_failure_and_password_change_clear_challenge(self):
  user,cookie=self.register('change-owner@example.com');other,_=self.register('taken@example.com')
  body={'currentPassword':'test-only-long-password','email':other['email']}
  self.call('POST','auth/change-email/send-code',body,cookie=cookie,expected=409)
  self.call('POST','auth/change-email/send-code',dict(body,currentPassword='wrong-password',email='free@example.com'),cookie=cookie,expected=403)
  def fail(*args):raise RuntimeError('test mail failure')
  saved=api.send_code_mail;api.send_code_mail=fail
  self.call('POST','auth/change-email/send-code',dict(body,email='free@example.com'),cookie=cookie,expected=503)
  api.send_code_mail=saved
  with api.connect() as db:self.assertIsNone(db.execute('SELECT 1 FROM account_email_changes').fetchone())
  self.call('POST','auth/change-email/send-code',dict(body,email='free@example.com'),cookie=cookie)
  self.call('POST','auth/change-password',dict(body,newPassword='new-test-only-password'),cookie=cookie)
  with api.connect() as db:self.assertIsNone(db.execute('SELECT 1 FROM account_email_changes').fetchone())
 def test_logout_others_keeps_current_session_and_legacy_email_change_keeps_username(self):
  user,cookie=self.register('legacy-email@example.com')
  with api.connect() as db:db.execute('UPDATE users SET username=? WHERE id=?',('legacy-user',user['id']))
  _,other=self.call('POST','auth/login',{'email':user['email'],'password':'test-only-long-password'})
  result,_=self.call('POST','auth/logout-others',{'currentPassword':'test-only-long-password'},cookie=cookie)
  self.assertEqual(result['removed'],1);self.call('GET','auth/me',cookie=cookie);self.call('GET','auth/me',cookie=other.split(';')[0],expected=401)
  body={'currentPassword':'test-only-long-password','email':'legacy-changed@example.com'}
  self.call('POST','auth/change-email/send-code',body,cookie=cookie)
  result,_=self.call('POST','auth/change-email',dict(body,code=self.codes[body['email']]),cookie=cookie)
  self.assertEqual(result['user']['username'],'legacy-user')
 def test_background_book_job_autoqueue_private_progress_and_durable_selected_translation(self):
  from book_translation_jobs import BookTranslationWorker
  self.call('GET','book-translation?book=custom-dict-jobs',expected=401)
  user,cookie=self.register('book-jobs@example.com');other,other_cookie=self.register('book-jobs-other@example.com')
  book={'id':'custom-dict-jobs','custom':True,'name':'Public example','articles':[{'id':'a','title':'Public','text':'Hello world.','textTranslate':''}]}
  saved,_=self.call('PUT','books',{'books':[book],'expectedUpdated':None},cookie=cookie)
  progress,_=self.call('GET','book-translation?book=custom-dict-jobs&article=a',cookie=cookie)
  self.assertEqual(progress['job']['status'],'queued');self.assertEqual(progress['job']['total'],2)
  listed,_=self.call('GET','book-translations',cookie=cookie)
  self.assertEqual(listed['jobs'][book['id']]['status'],'queued')
  isolated,_=self.call('GET','book-translations',cookie=other_cookie)
  self.assertEqual(isolated['jobs'],{})
  self.assertNotIn('Hello world',json.dumps(progress))
  self.call('GET','book-translation?book=custom-dict-jobs',cookie=other_cookie,expected=404)
  self.call('POST','book-translation',{'book_id':'custom-dict-jobs'},cookie=other_cookie,expected=404)
  worker=BookTranslationWorker(api.DB,lambda text: '\n'.join('你好，世界。' for _ in text.split('\n')));worker.step()
  done,_=self.call('GET','book-translation?book=custom-dict-jobs&article=a',cookie=cookie)
  self.assertEqual(done['job']['percent'],100);self.assertEqual(done['translation']['textTranslate'],'你好，世界。')
  with api.connect() as db:self.assertEqual(db.execute('SELECT updated FROM backups WHERE user_id=?',(user['id'],)).fetchone()[0],saved['updated'])
  with __import__('unittest.mock',fromlist=['patch']).patch.object(api,'translate_many',side_effect=AssertionError('must use durable cache')):
   restored,_=self.call('GET','books',cookie=cookie)
  self.assertEqual(restored['backup']['books'][0]['articles'][0]['textTranslate'],'你好，世界。')
 def test_offline_notifications_persist_across_login_ack_and_isolate_accounts(self):
  from book_translation_jobs import BookTranslationWorker,enqueue_job
  self.call('GET','translation-notifications',expected=401)
  user,cookie=self.register('notice-owner@example.com');other,other_cookie=self.register('notice-other@example.com')
  book={'id':'custom-dict-notice','custom':True,'name':'Offline example','articles':[{'id':'a','title':'','text':'Hello world.','textTranslate':''}]}
  self.call('PUT','books',{'books':[book],'expectedUpdated':None},cookie=cookie)
  before,_=self.call('GET','translation-notifications',cookie=cookie);self.assertEqual(before['notifications'],[])
  # Worker completes without any browser polling, representing an offline user.
  BookTranslationWorker(api.DB,lambda _: '你好。').step()
  _,fresh_cookie=self.call('POST','auth/login',{'email':'notice-owner@example.com','password':'test-only-long-password'})
  fresh_cookie=fresh_cookie.split(';')[0]
  first,_=self.call('GET','translation-notifications',cookie=fresh_cookie)
  self.assertEqual(len(first['notifications']),1);notice=first['notifications'][0]
  self.assertEqual(notice['book_id'],book['id']);self.assertEqual(notice['book_name'],book['name'])
  repeated,_=self.call('GET','translation-notifications',cookie=fresh_cookie);self.assertEqual(repeated,first)
  isolated,_=self.call('GET','translation-notifications',cookie=other_cookie);self.assertEqual(isolated['notifications'],[])
  self.call('POST','translation-notifications/read',{'id':notice['id']},cookie=other_cookie,expected=404)
  self.call('POST','translation-notifications/read',{'id':True},cookie=fresh_cookie,expected=400)
  self.call('POST','translation-notifications/read',{'id':notice['id']},cookie=fresh_cookie,origin=False,expected=403)
  self.call('POST','translation-notifications/read',{'id':notice['id']},cookie=fresh_cookie)
  self.call('POST','translation-notifications/read',{'id':notice['id']},cookie=fresh_cookie)
  api.init_db()
  _,again_cookie=self.call('POST','auth/login',{'email':'notice-owner@example.com','password':'test-only-long-password'})
  after,_=self.call('GET','translation-notifications',cookie=again_cookie.split(';')[0]);self.assertEqual(after['notifications'],[])
  # New source hides stale notices; deletion also hides them without exposing another account's data.
  book['articles'][0]['text']='Another public sentence.'
  with api.connect() as db:
   db.execute('UPDATE backups SET data=? WHERE user_id=?',(json.dumps({'books':[book]}),user['id']))
   enqueue_job(db,user['id'],book,reset=True)
  BookTranslationWorker(api.DB,lambda _: '另一句。').step()
  newer,_=self.call('GET','translation-notifications',cookie=fresh_cookie);self.assertEqual(len(newer['notifications']),1)
  with api.connect() as db:db.execute('UPDATE backups SET data=? WHERE user_id=?',(json.dumps({'books':[]}),user['id']))
  gone,_=self.call('GET','translation-notifications',cookie=fresh_cookie);self.assertEqual(gone['notifications'],[])
 def test_book_cover_is_owner_only_binary_persistent_and_not_stale_overwritten(self):
  import base64
  from urllib.parse import urlsplit
  image=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jT1sAAAAASUVORK5CYII=')
  self.call('GET','book-cover?book=custom-dict-cover',expected=401)
  user,cookie=self.register('cover-owner@example.com');other,other_cookie=self.register('cover-other@example.com')
  book={'id':'custom-dict-cover','name':'Public cover','custom':True,'cover':'data:image/png;base64,'+base64.b64encode(image).decode(),'articles':[]}
  saved,_=self.call('PUT','books',{'books':[book],'expectedUpdated':None},cookie=cookie)
  loaded,_=self.call('GET','books',cookie=cookie)
  url=loaded['backup']['books'][0]['cover'];self.assertTrue(url.startswith('/api/book-cover?'))
  connection=http.client.HTTPConnection('127.0.0.1',self.port)
  connection.request('GET',url,headers={'Cookie':cookie})
  response=connection.getresponse();self.assertEqual(response.status,200);self.assertEqual(response.read(),image)
  self.assertEqual(response.getheader('Cache-Control'),'private, no-store');connection.close()
  self.call('GET',url.removeprefix('/api/'),cookie=other_cookie,expected=404)
  book['cover']=''
  self.call('PUT','books',{'books':[book],'expectedUpdated':loaded['updated']},cookie=cookie)
  again,_=self.call('GET','books',cookie=cookie);self.assertEqual(again['backup']['books'][0]['cover'],url)
  self.call('PUT','books',{'books':[],'expectedUpdated':again['updated']},cookie=cookie)
  self.call('GET',url.removeprefix('/api/'),cookie=cookie,expected=404)
 def test_manual_cover_metadata_is_durable_owner_scoped_and_preserves_latest_book_content(self):
  import base64,copy
  image=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jT1sAAAAASUVORK5CYII=')
  user,cookie=self.register('manual-cover@example.com');other,other_cookie=self.register('manual-cover-other@example.com')
  book={'id':'custom-dict-manual-cover','name':'Public cover example','description':'Before','custom':True,'lastLearnIndex':1,'statistics':[{'spend':90}],'articles':[{'id':'a','title':'Public chapter','text':'Hello.','textTranslate':'人工译文'},{'id':'b','title':'Public second','text':'Read books.','textTranslate':'已有译文'}]}
  saved,_=self.call('PUT','books',{'books':[book],'expectedUpdated':None},cookie=cookie)
  before,_=self.call('GET','books',cookie=cookie)
  latest=before['backup']['books'][0]
  body={'book_id':book['id'],'name':'A longer public book title that can still be edited','description':'After','cover':'data:image/png;base64,'+base64.b64encode(image).decode(),'articles':[],'lastLearnIndex':0}
  self.call('PUT','book-metadata',body,expected=401)
  self.call('PUT','book-metadata',body,cookie=other_cookie,expected=404)
  self.call('PUT','book-metadata',body,cookie=cookie,origin=False,expected=403)
  edited,_=self.call('PUT','book-metadata',body,cookie=cookie)
  actual=edited['book'];self.assertEqual(actual['articles'],latest['articles']);self.assertEqual(actual['lastLearnIndex'],1);self.assertEqual(actual['statistics'],book['statistics'])
  self.assertEqual(actual['coverSource'],'手动上传封面');self.assertTrue(actual['coverManual'])
  self.assertEqual(actual['name'],body['name']);self.assertEqual(actual['description'],'After')
  _,second_cookie=self.call('POST','auth/login',{'email':'manual-cover@example.com','password':'test-only-long-password'})
  restored,_=self.call('GET','books',cookie=second_cookie.split(';')[0]);self.assertEqual(restored['backup']['books'][0]['cover'],actual['cover'])
  self.call('PUT','books',{'books':[book],'expectedUpdated':saved['updated']},cookie=cookie,expected=409)
  self.call('PUT','book-metadata',{**body,'cover':'data:image/svg+xml;base64,PHN2Zy8+'},cookie=cookie,expected=400)
  second_image=image+b'replacement'
  changed,_=self.call('PUT','book-metadata',{'book_id':book['id'],'cover':'data:image/png;base64,'+base64.b64encode(second_image).decode()},cookie=second_cookie.split(';')[0])
  self.assertNotEqual(changed['book']['cover'],actual['cover'])
  with api.connect() as db:
   row=db.execute('SELECT image,kind FROM book_covers WHERE user_id=? AND book_id=?',(user['id'],book['id'])).fetchone()
   self.assertEqual(tuple(row),(second_image,'manual'))
  final,_=self.call('GET','books',cookie=cookie);self.assertEqual(final['backup']['books'][0]['cover'],changed['book']['cover'])
 def test_translation_is_authenticated_cached_isolated_and_bounded(self):
  from unittest.mock import patch
  self.call('POST','translate',{'texts':['Hello']},expected=401)
  a,ca=self.register('translate-a@example.com');b,cb=self.register('translate-b@example.com')
  with patch.object(api,'translate_many',return_value=['你好']) as translate:
   result,_=self.call('POST','translate',{'texts':['Hello']},cookie=ca)
   self.assertEqual(result['translations'],['你好'])
   self.call('POST','translate',{'texts':['Hello']},cookie=ca)
   self.assertEqual(translate.call_count,1)
   self.call('POST','translate',{'texts':['Hello']},cookie=cb)
   self.assertEqual(translate.call_count,2)
   self.call('POST','translate',{'texts':['x'*1001]},cookie=ca,expected=400)
   self.call('POST','translate',{'texts':[]},cookie=ca,expected=400)
  with patch.object(api,'translate_many',side_effect=TimeoutError()):
   self.call('POST','translate',{'texts':['Uncached text']},cookie=ca,expected=503)
 def test_quiettranslate_guest_translates_both_directions_without_account_cache(self):
  from unittest.mock import patch
  route='quiettranslate/translate'
  capabilities,_=self.call('GET',route)
  self.assertEqual(capabilities['targets'],['zh','en'])
  self.call('POST',route,{'texts':['Hello']},origin=False,expected=403)
  self.call('POST','memory/collect',{'word':{'word':'hello'}},expected=401)
  with patch.object(api,'translate_many',side_effect=[['你好'],['Hello']]) as upstream:
   forward,_=self.call('POST',route,{'texts':['Hello']})
   reverse,_=self.call('POST',route,{'texts':['你好'],'target':'en'})
   self.call('POST',route,{'texts':['x'*1001]},expected=400)
   self.assertEqual(forward['translations'],['你好'])
   self.assertEqual(reverse['translations'],['Hello'])
   self.assertEqual(reverse['target'],'en')
   self.assertEqual(upstream.call_count,2)
  with api.connect() as db:
   self.assertEqual(db.execute('SELECT count(*) FROM translations').fetchone()[0],0)
   db.execute("UPDATE attempts SET count=20 WHERE bucket LIKE 'guest-translation:POST:%'")
  self.call('POST',route,{'texts':['Hello']},expected=429)
 def test_reverse_translation_requires_auth_and_uses_separate_cache(self):
  from unittest.mock import patch
  self.call('GET','translate',expected=401)
  user,cookie=self.register('translation-direction@example.com')
  capabilities,_=self.call('GET','translate',cookie=cookie)
  self.assertEqual(capabilities['targets'],['zh','en'])
  with patch.object(api,'translate_many',side_effect=[['中文'],['English']]) as translate:
   original,_=self.call('POST','translate',{'texts':['test']},cookie=cookie)
   reverse,_=self.call('POST','translate',{'texts':['test'],'target':'en'},cookie=cookie)
   cached,_=self.call('POST','translate',{'texts':['test'],'target':'en'},cookie=cookie)
   self.assertEqual(original['translations'],['中文'])
   self.assertEqual(reverse, cached)
   self.assertEqual(reverse['translations'],['English'])
   self.assertEqual(reverse['target'],'en')
   self.assertEqual(translate.call_count,2)
   self.assertEqual(translate.call_args.kwargs['target'],'en')
   self.call('POST','translate',{'texts':['test'],'target':'fr'},cookie=cookie,expected=400)
 def test_partial_translation_results_survive_failed_peers_and_retry_only_missing_text(self):
  from unittest.mock import patch
  user,cookie=self.register('partial-translation@example.com')
  def one(text):
   if text=='Alpha':return '甲'
   raise TimeoutError()
  with patch('translation.translate_one',side_effect=one):
   result,_=self.call('POST','translate',{'texts':['Alpha','Beta']},cookie=cookie)
  self.assertEqual(result['translations'],['甲',None]);self.assertFalse(result['complete'])
  with patch('translation.translate_one',return_value='乙') as upstream:
   result,_=self.call('POST','translate',{'texts':['Alpha','Beta']},cookie=cookie)
   self.assertEqual(result['translations'],['甲','乙']);self.assertTrue(result['complete'])
   upstream.assert_called_once_with('Beta')
 def test_book_reload_recovers_translation_cache_without_provider_and_does_not_erase_progress(self):
  from unittest.mock import patch
  import hashlib
  user,cookie=self.register('restore-translation@example.com')
  book={'id':'custom-dict-translation-test','custom':True,'name':'Public test','articles':[{'id':'chapter','title':'Public test','text':'Alpha\nBeta\n\nGamma\nDelta','textTranslate':''}]}
  first,_=self.call('PUT','books',{'books':[book],'expectedUpdated':None},cookie=cookie)
  with api.connect() as db:
   for text,value in [('Beta','乙'),('Delta','丁')]:db.execute('INSERT INTO translations VALUES (?,?,?,0)',(user['id'],hashlib.sha256(text.encode()).hexdigest(),value))
  with patch.object(api,'translate_many') as provider:
   recovered,_=self.call('GET','books',cookie=cookie)
   provider.assert_not_called()
  from book_translations import read_grid
  chapter=recovered['backup']['books'][0]['articles'][0]
  self.assertEqual(read_grid(chapter,[2,2]),[['','乙'],['','丁']])
  self.assertGreater(recovered['updated'],first['updated'])
  again,_=self.call('GET','books',cookie=cookie)
  self.assertEqual(again['updated'],recovered['updated'])
  # A delayed browser snapshot must not erase fragments already stored on the server.
  saved,_=self.call('PUT','books',{'books':[book],'expectedUpdated':again['updated']},cookie=cookie)
  with api.connect() as db:db.execute('DELETE FROM translations WHERE user_id=?',(user['id'],))
  final,_=self.call('GET','books',cookie=cookie)
  self.assertEqual(read_grid(final['backup']['books'][0]['articles'][0],[2,2]),[['','乙'],['','丁']])
 def test_reading_progress_is_private_per_book_persistent_and_validated(self):
  self.call('GET','reading-progress?book=NCE_4',expected=401)
  a,ca=self.register('reading-a@example.com');b,cb=self.register('reading-b@example.com')
  empty,_=self.call('GET','reading-progress?book=NCE_4',cookie=ca)
  self.assertIsNone(empty['progress'])
  self.call('PUT','reading-progress',{'book':'NCE_4','article':'803','index':2},cookie=ca)
  self.call('PUT','reading-progress',{'book':'NCE_3','article':'703','index':4},cookie=ca)
  stored,_=self.call('GET','reading-progress?book=NCE_4',cookie=ca)
  self.assertEqual(stored['progress']['article_id'],'803')
  self.assertEqual(stored['progress']['chapter_index'],2)
  other,_=self.call('GET','reading-progress?book=NCE_4',cookie=cb)
  self.assertIsNone(other['progress'])
  self.call('GET','reading-progress?book=NCE_4',cookie=ca,owner=b['id'],expected=409)
  for invalid in [-1,100001,True,'2']:
   self.call('PUT','reading-progress',{'book':'NCE_4','article':'803','index':invalid},cookie=ca,expected=400)
  self.call('GET','reading-progress',cookie=ca,expected=400)
  api.init_db()
  stored,_=self.call('GET','reading-progress?book=NCE_4',cookie=ca)
  self.assertEqual(stored['progress']['chapter_index'],2)
 def test_memory_progress_is_account_owned_and_conflict_checked(self):
  self.call('GET','memory',expected=401)
  a,ca=self.register('memory-a@example.com');b,cb=self.register('memory-b@example.com')
  state={'dailyLimit':20,'dictionaries':{'1001':{'cards':{'my':{'due':100}}}}}
  result,_=self.call('PUT','memory',{'state':state,'revision':1},cookie=ca)
  stored,_=self.call('GET','memory',cookie=ca)
  self.assertEqual(stored['state'],state)
  other,_=self.call('GET','memory',cookie=cb)
  self.assertEqual(other['state']['dictionaries'],{})
  self.call('PUT','memory',{'state':state,'revision':None},cookie=ca,expected=409)
  self.call('PUT','memory',{'state':{**state,'dailyLimit':0},'revision':result['revision']},cookie=ca,expected=400)
  self.call('GET','memory',cookie=ca,owner=b['id'],expected=409)
 def test_collection_is_account_owned_idempotent_and_not_lost_by_plan_writes(self):
  a,ca=self.register('collect-a@example.com');b,cb=self.register('collect-b@example.com')
  word={'word':'across','trans':[{'pos':'prep.','cn':'横过'}]}
  self.call('POST','memory/collect',{'word':word},expected=401)
  self.call('POST','memory/collect',{'word':word},cookie=ca)
  self.call('POST','memory/collect',{'word':{**word,'word':'Across'}},cookie=ca)
  result,_=self.call('GET','memory',cookie=ca)
  self.assertEqual(len(result['collectedWords']),1)
  other,_=self.call('GET','memory',cookie=cb)
  self.assertEqual(other['collectedWords'],[])
  self.call('POST','memory/collect',{'word':word},cookie=ca,owner=b['id'],expected=409)
  self.call('PUT','memory',{'state':result['state'],'revision':result['revision']},cookie=ca)
  updated,_=self.call('GET','memory',cookie=ca)
  self.assertEqual(len(updated['collectedWords']),1)
  self.call('POST','memory/collect',{'remove':'across'},cookie=cb)
  unchanged,_=self.call('GET','memory',cookie=ca)
  self.assertEqual(len(unchanged['collectedWords']),1)
  self.call('POST','memory/collect',{'remove':'Across'},cookie=ca)
  empty,_=self.call('GET','memory',cookie=ca)
  self.assertEqual(empty['collectedWords'],[])
 def test_speech_requires_account_and_returns_audio(self):
  from unittest.mock import patch
  from io import BytesIO
  self.call('GET','speech?text=Hello',expected=401)
  user,cookie=self.register('audio-qa@example.com')
  self.call('GET','speech?text=',cookie=cookie,expected=400)
  class Audio(BytesIO):
   headers={'Content-Type':'audio/mpeg'}
  with patch.object(api,'get_speech',return_value=(b'\xff\xfbtest-mp3',True)) as speech:
   c=http.client.HTTPConnection('127.0.0.1',self.port)
   c.request('GET','/api/speech?text=Why%20should%20spiders%20be%20our%20friends',headers={'Cookie':cookie})
   response=c.getresponse()
   self.assertEqual(response.status,200)
   self.assertEqual(response.getheader('Content-Type'),'audio/mpeg')
   self.assertEqual(response.getheader('X-TypeWords-Speech-Provider'),'azure')
   self.assertEqual(response.getheader('X-TypeWords-Speech-Cache'),'hit')
   self.assertEqual(response.getheader('Cache-Control'),'private, no-store')
   self.assertEqual(response.read(),b'\xff\xfbtest-mp3');c.close()
   self.assertEqual(speech.call_args.args[:3],(user['id'],'Why should spiders be our friends','us'))
   self.call('GET','speech?text=Hello&accent=fr',cookie=cookie,expected=400)
   self.call('GET',f"speech?text=Hello&owner={user['id']+1}",cookie=cookie,expected=409)
   self.call('GET','speech?text=Hello',cookie=cookie,owner=user['id']+1,expected=409)
 def test_registration_persists_learning_plan(self):
  email='new-plan@example.com'
  self.call('POST','auth/send-code',{'email':email})
  _,cookie=self.call('POST','auth/register',{'email':email,'code':self.codes[email],'password':'test-only-long-password','dailyLimit':30})
  result,_=self.call('GET','memory',cookie=cookie.split(';')[0])
  self.assertEqual(result['state']['dailyLimit'],30)
  self.assertTrue(result['state']['planConfigured'])
  self.assertEqual(result['state']['selectedId'],'__collected__')
  self.assertFalse(result['state']['sourceChosen'])
 def test_verified_registration_required_and_single_use(self):
  creds={'email':'reader@example.com','password':'test-only-long-password'}
  self.call('POST','auth/register',creds,expected=400)
  self.call('POST','auth/register',{**creds,'code':'123456'},expected=400)
  self.call('POST','auth/send-code',{'email':creds['email']},origin=False,expected=403)
  self.call('POST','auth/send-code',{'email':creds['email']})
  self.call('POST','auth/send-code',{'email':creds['email']},expected=429)
  wrong='000000' if self.codes[creds['email']]!='000000' else '111111'
  self.call('POST','auth/register',{**creds,'code':wrong},expected=400)
  with api.connect() as db:self.assertEqual(db.execute('SELECT attempts FROM email_codes').fetchone()[0],1)
  result,cookie=self.call('POST','auth/register',{**creds,'code':self.codes[creds['email']]})
  self.call('GET','auth/check',cookie=cookie.split(';')[0])
  self.call('POST','auth/register',{**creds,'code':self.codes[creds['email']]},expected=400)
  with api.connect() as db:
   self.assertEqual(db.execute('SELECT count(*) FROM users').fetchone()[0],1)
   self.assertNotEqual(db.execute('SELECT password FROM users').fetchone()[0],creds['password'])
 def test_email_codes_expire_and_lock_after_five_guesses(self):
  email='expired@example.com';self.call('POST','auth/send-code',{'email':email})
  creds={'email':email,'password':'test-only-long-password','code':self.codes[email]}
  with api.connect() as db:db.execute('UPDATE email_codes SET expires=?',(int(time.time())-1,))
  self.call('POST','auth/register',creds,expected=400)
  with api.connect() as db:db.execute('UPDATE email_codes SET expires=?,attempts=5',(int(time.time())+600,))
  self.call('POST','auth/register',creds,expected=400)
 def test_books_are_account_owned_and_stale_tabs_cannot_cross_accounts(self):
  a,ca=self.register('a@example.com');b,cb=self.register('b@example.com')
  self.call('GET','books',expected=401)
  book={'id':'custom-dict-private','name':'Only A','custom':True,'articles':[{'title':'One','text':'Private A text.'}]}
  first,_=self.call('PUT','books',{'books':[book],'expectedUpdated':None},cookie=ca,owner=a['id'])
  result,_=self.call('GET','books',cookie=cb,owner=b['id']);self.assertIsNone(result['backup'])
  self.call('GET','books',cookie=cb,owner=a['id'],expected=409)
  self.call('PUT','books',{'books':[book],'expectedUpdated':None},cookie=cb,owner=a['id'],expected=409)
  result,_=self.call('GET','books',cookie=ca,owner=a['id']);self.assertEqual(result['backup']['books'][0]['name'],'Only A')
  self.call('PUT','books',{'books':[book],'expectedUpdated':None},cookie=ca,expected=409)
  def save(_):
   try:self.call('PUT','books',{'books':[book],'expectedUpdated':first['updated']},cookie=ca);return 200
   except AssertionError:return 409
  with concurrent.futures.ThreadPoolExecutor(2) as pool:self.assertEqual(sorted(pool.map(save,range(2))),[200,409])
  self.call('POST','auth/logout',{},cookie=ca)
  self.call('GET','auth/check',cookie=ca,expected=401)
  self.call('POST','auth/login',{'email':'a@example.com','password':'test-only-long-password'})
 def test_legacy_account_must_bind_verified_email(self):
  salt='00'*16
  with api.connect() as db:db.execute('INSERT INTO users(username,salt,password,created) VALUES (?,?,?,?)',('legacy',salt,api.digest('test-only-long-password',salt),int(time.time())))
  result,cookie=self.call('POST','auth/login',{'email':'legacy','password':'test-only-long-password'});cookie=cookie.split(';')[0]
  self.assertFalse(result['user']['email_verified'])
  self.call('GET','auth/check',cookie=cookie,expected=403)
  self.call('GET','books',cookie=cookie,expected=403)
  self.call('POST','auth/send-code',{'email':'legacy@example.com','purpose':'bind'},cookie=cookie)
  _,cookie=self.call('POST','auth/bind-email',{'email':'legacy@example.com','code':self.codes['legacy@example.com']},cookie=cookie)
  self.call('GET','auth/check',cookie=cookie.split(';')[0])
 def test_registration_code_can_verify_legacy_binding(self):
  salt='00'*16
  with api.connect() as db:db.execute('INSERT INTO users(username,salt,password,created) VALUES (?,?,?,?)',('legacy-cross-flow',salt,api.digest('test-only-long-password',salt),int(time.time())))
  _,cookie=self.call('POST','auth/login',{'email':'legacy-cross-flow','password':'test-only-long-password'});cookie=cookie.split(';')[0]
  email='cross-flow@example.com'
  self.call('POST','auth/send-code',{'email':email,'purpose':'register'})
  _,cookie=self.call('POST','auth/bind-email',{'email':email,'code':self.codes[email]},cookie=cookie)
  self.call('GET','auth/check',cookie=cookie.split(';')[0])
 def test_latest_legacy_code_migrates_and_resend_replaces_all_purposes(self):
  email='migration@example.com';code='123456';now=int(time.time())
  with api.connect() as db:
   db.execute('INSERT INTO email_codes VALUES (?,?,?,?,?,?)',(email,'register',api.code_digest(email,'register',code),now+600,0,now-120))
  # A code issued before deployment still proves the email with its original signed purpose.
  self.call('POST','auth/register',{'email':email,'code':code,'password':'test-only-long-password'})
  other='newest@example.com'
  with api.connect() as db:
   for purpose in ['register','bind']:
    db.execute('INSERT INTO email_codes VALUES (?,?,?,?,?,?)',(other,purpose,api.code_digest(other,purpose,'123456'),now+600,0,now-120))
  self.call('POST','auth/send-code',{'email':other,'purpose':'verify'})
  with api.connect() as db:
   rows=db.execute('SELECT purpose FROM email_codes WHERE email=?',(other,)).fetchall()
   self.assertEqual([r[0] for r in rows],['verify'])
  self.call('POST','auth/register',{'email':other,'code':self.codes[other],'password':'test-only-long-password'})
 def test_dictionary_endpoint_requires_session_and_returns_lookup(self):
  import ecdict_data
  dictionary=self.tmp.name+'/lookup.db'
  with api.sqlite3.connect(dictionary) as db:
   db.execute('CREATE TABLE stardict(id INTEGER PRIMARY KEY, word TEXT COLLATE NOCASE UNIQUE, phonetic TEXT, translation TEXT)')
   db.execute('INSERT INTO stardict VALUES (1,?,?,?)',('hello','hello','int. 你好'))
  original=ecdict_data.ECDICT_DB;ecdict_data.ECDICT_DB=dictionary
  try:
   self.call('GET','dictionary/lookup?word=hello',expected=401)
   user,cookie=self.register('lookup@example.com')
   result,_=self.call('GET','dictionary/lookup?word=HELLO',cookie=cookie)
   self.assertTrue(result['success']);self.assertEqual(result['data']['word'],'hello')
   result,_=self.call('GET','dictionary/lookup?word=definitelymissing',cookie=cookie)
   self.assertFalse(result['success']);self.assertIsNone(result['data'])
   self.call('GET','dictionary/lookup?word=',cookie=cookie,expected=400)
  finally:ecdict_data.ECDICT_DB=original
 def test_chinese_dictionary_search_auth_owner_and_result_can_be_collected(self):
  import ecdict_data
  from unittest.mock import patch
  from urllib.parse import urlencode
  dictionary=self.tmp.name+'/chinese.db'
  with api.sqlite3.connect(dictionary) as db:
   db.execute('CREATE TABLE stardict(id INTEGER PRIMARY KEY, word TEXT COLLATE NOCASE UNIQUE, phonetic TEXT, translation TEXT)')
   db.execute('INSERT INTO stardict VALUES (1,?,?,?)',('computer','kəmˈpjuːtə','n. 电脑；计算机'))
  with patch.object(ecdict_data,'ECDICT_DB',dictionary):
   ecdict_data.build_chinese_index(dictionary,dictionary+'.zh.sqlite3')
   path='dictionary/search?'+urlencode({'q':'电脑'})
   self.call('GET',path,expected=401)
   user,cookie=self.register('chinese-search@example.com')
   self.call('GET',path,cookie=cookie,owner=user['id']+1,expected=409)
   result,_=self.call('GET',path,cookie=cookie)
   self.assertEqual(result['words'][0]['word'],'computer')
   self.call('POST','memory/collect',{'word':result['words'][0]},cookie=cookie)
   memory,_=self.call('GET','memory',cookie=cookie)
   self.assertEqual(memory['collectedWords'][0]['word'],'computer')
   self.call('GET','dictionary/search?'+urlencode({'q':'电'*41}),cookie=cookie,expected=400)
 def test_mail_failure_does_not_leave_a_usable_code(self):
  def fail(email,code):raise api.APIError(503,'test failure')
  api.send_code_mail=fail
  self.call('POST','auth/send-code',{'email':'failure@example.com'},expected=503)
  with api.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM email_codes').fetchone()[0],0)
 def test_dictionary_detail_requires_session_and_returns_public_enrichment(self):
  from unittest.mock import patch
  self.call('GET','dictionary/detail?word=informational',expected=401)
  user,cookie=self.register('word-detail@example.com')
  with patch.object(api,'get_word_details',return_value={'word':'informational','phonetic1':'IPA','sentences':[{'c':'An informational guide.','cn':''}]}):
   result,_=self.call('GET','dictionary/detail?word=informational',cookie=cookie,owner=user['id'])
   self.assertTrue(result['success']);self.assertEqual(result['data']['phonetic1'],'IPA')
   self.call('GET','dictionary/detail?word=informational',cookie=cookie,owner=user['id']+1,expected=409)
   self.call('GET','dictionary/detail?word=',cookie=cookie,expected=400)
   self.call('GET','dictionary/detail?word='+('x'*129),cookie=cookie,expected=400)
  with patch.object(api,'get_word_details',return_value=None):
   result,_=self.call('GET','dictionary/detail?word=unknown',cookie=cookie)
   self.assertFalse(result['success']);self.assertEqual(result['code'],404)
if __name__=='__main__':unittest.main()
