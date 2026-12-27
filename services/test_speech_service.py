import concurrent.futures
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch, MagicMock
import speech_service as speech

MP3=b'\xff\xfb'+b'audio-test'*12
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'audio.sqlite3'
  self.config=speech.Config('test-only-secret','https://eastus.tts.speech.microsoft.com/cognitiveservices/v1')
 def tearDown(self):self.tmp.cleanup()
 def test_account_voice_and_text_isolation_and_persistent_cache(self):
  with patch.object(speech,'config_from_env',return_value=self.config),patch.object(speech,'synthesize',return_value=MP3) as upstream:
   self.assertEqual(speech.get_speech(1,'Hello world','us',self.path),(MP3,False))
   self.assertEqual(speech.get_speech(1,'Hello world','us',self.path),(MP3,True))
   speech.get_speech(2,'Hello world','us',self.path)
   speech.get_speech(1,'Hello world','uk',self.path)
   speech.get_speech(1,'Different text','us',self.path)
   self.assertEqual(upstream.call_count,4)
  with sqlite3.connect(self.path) as db:
   self.assertEqual(db.execute('SELECT COUNT(*) FROM audio').fetchone()[0],4)
  self.assertEqual(self.path.stat().st_mode&0o777,0o600)
  self.assertNotIn('Hello world',self.path.read_bytes().decode('latin1'))
 def test_concurrent_requests_charge_and_synthesize_once(self):
  def synth(*args):time.sleep(.03);return MP3
  with patch.object(speech,'config_from_env',return_value=self.config),patch.object(speech,'synthesize',side_effect=synth) as upstream:
   with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
    results=list(pool.map(lambda _:speech.get_speech(1,'Same sentence','us',self.path),range(8)))
   self.assertEqual(upstream.call_count,1)
   self.assertEqual(sum(not hit for audio,hit in results),1)
  with sqlite3.connect(self.path) as db:self.assertEqual(db.execute('SELECT chars FROM usage').fetchone()[0],len('Same sentence'))
 def test_lru_owner_global_limits_and_expiration(self):
  cache=speech.SpeechCache(self.path,max_bytes=30,owner_bytes=20,ttl=100)
  cache.put(1,'a',b'a'*10,100);cache.put(1,'b',b'b'*10,101)
  self.assertEqual(cache.get(1,'a',102),b'a'*10)
  cache.put(1,'c',b'c'*10,103)
  self.assertIsNone(cache.get(1,'b',104))
  cache.put(2,'d',b'd'*10,105);cache.put(2,'e',b'e'*10,106)
  with sqlite3.connect(self.path) as db:self.assertLessEqual(db.execute('SELECT SUM(size) FROM audio').fetchone()[0],30)
  self.assertIsNone(cache.get(2,'d',206))
 def test_budget_does_not_charge_cache_hits_and_failures_are_not_cached(self):
  config=speech.Config('test','https://eastus.tts.speech.microsoft.com/cognitiveservices/v1',daily_chars=5)
  with patch.object(speech,'config_from_env',return_value=config),patch.object(speech,'synthesize',return_value=MP3) as upstream:
   speech.get_speech(1,'Hello','us',self.path)
   self.assertTrue(speech.get_speech(1,'Hello','us',self.path)[1])
   with self.assertRaisesRegex(speech.SpeechError,'额度'):speech.get_speech(1,'Other','us',self.path)
   self.assertEqual(upstream.call_count,1)
  with patch.object(speech,'config_from_env',return_value=self.config),patch.object(speech,'synthesize',side_effect=speech.SpeechError('failure')):
   with self.assertRaises(speech.SpeechError):speech.get_speech(2,'Retry me','us',self.path)
  with speech.SpeechCache(self.path).db() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM audio WHERE owner=2').fetchone()[0],0)
 def test_ssml_is_escaped_and_azure_key_is_only_in_server_request_header(self):
  response=MagicMock();response.__enter__.return_value=response
  response.headers={'Content-Type':'audio/mpeg'};response.read.return_value=MP3
  opener=MagicMock();opener.open.return_value=response
  with patch.object(speech.urllib.request,'build_opener',return_value=opener):
   self.assertEqual(speech.synthesize(self.config,'A < B & "hello"','en-US-JennyNeural','us'),MP3)
  req=opener.open.call_args.args[0]
  self.assertIn('A &lt; B &amp; "hello"',req.data.decode())
  self.assertEqual(req.get_header('Ocp-apim-subscription-key'),'test-only-secret')
  self.assertNotIn('test-only-secret',req.full_url)
  self.assertNotIn('test-only-secret',repr(self.config))
  self.assertIsNone(speech._NoRedirect().redirect_request(None,None,302,'',{},'https://evil.test'))
 def test_config_supports_public_and_china_and_rejects_untrusted_endpoints(self):
  with patch.dict(os.environ,{'AZURE_SPEECH_KEY':'test','AZURE_SPEECH_REGION':'eastus'},clear=True):
   self.assertIn('eastus.tts.speech.microsoft.com',speech.config_from_env().endpoint)
  with patch.dict(os.environ,{'AZURE_SPEECH_KEY':'test','AZURE_SPEECH_REGION':'chinanorth3','AZURE_SPEECH_ENDPOINT':'https://chinanorth3.api.cognitive.azure.cn/'},clear=True):
   self.assertIn('chinanorth3.tts.speech.azure.cn',speech.config_from_env().endpoint)
  with patch.dict(os.environ,{'AZURE_SPEECH_KEY':'test','AZURE_SPEECH_REGION':'eastus','AZURE_SPEECH_ENDPOINT':'https://my-speech.cognitiveservices.azure.com/'},clear=True):
   self.assertEqual(speech.config_from_env().endpoint,'https://my-speech.cognitiveservices.azure.com/cognitiveservices/v1')
  for endpoint in ['https://evil.test/','http://eastus.tts.speech.microsoft.com/','https://eastus.tts.speech.microsoft.com.evil.test/','https://user:pass@eastus.tts.speech.microsoft.com/']:
   with patch.dict(os.environ,{'AZURE_SPEECH_KEY':'test','AZURE_SPEECH_REGION':'eastus','AZURE_SPEECH_ENDPOINT':endpoint},clear=True):
    with self.assertRaises(speech.SpeechError):speech.config_from_env()
 def test_missing_credentials_or_invalid_text_never_calls_a_provider(self):
  with patch.dict(os.environ,{},clear=True),patch.object(speech,'synthesize') as upstream:
   with self.assertRaisesRegex(speech.SpeechError,'尚未配置'):speech.get_speech(1,'Hello','us',self.path)
   upstream.assert_not_called()
  for owner,text,accent in [(0,'Hello','us'),(1,'','us'),(1,'x'*2001,'us'),(1,'a\x00b','us'),(1,'Hello','fr')]:
   with self.assertRaises(speech.SpeechError):speech.get_speech(owner,text,accent,self.path)
 def test_non_audio_and_network_errors_never_leak_secrets(self):
  response=MagicMock();response.__enter__.return_value=response;response.headers={'Content-Type':'text/html'};response.read.return_value=b'error'
  opener=MagicMock();opener.open.return_value=response
  with patch.object(speech.urllib.request,'build_opener',return_value=opener):
   with self.assertRaises(speech.SpeechError):speech.synthesize(self.config,'Hello','en-US-JennyNeural','us')
  opener.open.side_effect=RuntimeError('test-only-secret')
  with patch.object(speech.urllib.request,'build_opener',return_value=opener):
   with self.assertRaises(speech.SpeechError) as result:speech.synthesize(self.config,'Hello','en-US-JennyNeural','us')
   self.assertNotIn('test-only-secret',str(result.exception))
if __name__=='__main__':unittest.main()
