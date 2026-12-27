import base64,json,os,unittest
from unittest.mock import patch
from test_account_server import Tests as Fixtures,api
class MusicRouteTests(unittest.TestCase):
 setUp=Fixtures.setUp
 tearDown=Fixtures.tearDown
 call=Fixtures.call
 register=Fixtures.register
 def test_origin_verified_session_and_revocation(self):
  with patch.dict(os.environ,{'TYPEWORDS_MUSIC_SECRET':'s'*64}):
   self.call('POST','music/token',{},origin=False,expected=403)
   self.call('POST','music/token',{},expected=401)
   user,cookie=self.register('music-test@example.com')
   result,_=self.call('POST','music/token',{'id':999},cookie=cookie)
   claims=json.loads(base64.urlsafe_b64decode(result['token'].split('.')[1]+'=='))
   self.assertEqual(claims['sub'],str(user['id']))
   self.assertEqual(claims['scope'],'music')
   self.call('POST','auth/logout',{},cookie=cookie)
   self.call('POST','music/token',{},cookie=cookie,expected=401)
 def test_missing_music_configuration_fails_closed(self):
  with patch.dict(os.environ,{'TYPEWORDS_MUSIC_SECRET':''}):
   user,cookie=self.register('music-config@example.com')
   self.call('POST','music/token',{},cookie=cookie,expected=503)
if __name__=='__main__':unittest.main()
