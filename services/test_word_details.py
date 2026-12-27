import concurrent.futures,json,sqlite3,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import ecdict_data,word_details
from build_word_details import build
ENTRY={'word':'informational','lang_code':'en','sounds':[{'ipa':'/UK-IPA/','tags':['Received-Pronunciation']},{'ipa':'/US-IPA/','tags':['General-American']}], 'etymology_text':'Etymology tree\nEnglish information\nFrom information + -al.', 'etymology_templates':[{'name':'ety','args':{'1':'en','2':':af','3':'information','4':'-al<id:adjective>'}}], 'senses':[{'examples':[{'text':'This informational guide is short.'},{'text':'A long informational example '+('x'*230)},{'text':'Not the queried word.'}]}]}
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.old=ecdict_data.ECDICT_DB;self.seed=word_details.SEED_DB
  ecdict_data.ECDICT_DB=self.tmp.name+'/ecdict.db';word_details.SEED_DB=self.tmp.name+'/seed.db';self.cache=self.tmp.name+'/cache.db'
  with sqlite3.connect(ecdict_data.ECDICT_DB) as db:
   db.execute('CREATE TABLE stardict(id INTEGER PRIMARY KEY,word TEXT COLLATE NOCASE UNIQUE,phonetic TEXT,translation TEXT,definition TEXT)')
   db.executemany('INSERT INTO stardict VALUES (?,?,?,?,?)',[(1,'informational','','adj. 信息的',''),(2,'information','info','n. 信息',''),(3,'hello','hello','int. 你好','')])
 def tearDown(self):ecdict_data.ECDICT_DB=self.old;word_details.SEED_DB=self.seed;self.tmp.cleanup()
 def test_region_phonetics_short_examples_and_attested_morphemes(self):
  result=word_details.get_word_details('informational',self.cache,lambda _: [ENTRY])
  self.assertEqual(result['phonetic0'],'UK-IPA');self.assertEqual(result['phonetic1'],'US-IPA')
  self.assertEqual(result['trans'][0]['cn'],'信息的');self.assertEqual(len(result['sentences']),1)
  self.assertEqual(result['etymology'][0]['d'],'From information + -al.')
  self.assertIn('information（信息）',result['mnemonics'][0]['d']);self.assertIn('-al',result['mnemonics'][0]['d'])
  self.assertIn('wiktionary.org',result['detailSources'][0]['url']);self.assertEqual(result['detailSources'][0]['license'],'CC BY-SA 4.0')
 def test_repeat_visits_and_different_case_use_persistent_cache(self):
  calls=[]
  def fetch(word):calls.append(word);return [ENTRY]
  first=word_details.get_word_details('informational',self.cache,fetch)
  second=word_details.get_word_details('INFORMATIONAL',self.cache,fetch)
  self.assertEqual(first,second);self.assertEqual(len(calls),1)
 def test_outage_preserves_existing_seed_and_stale_cache_without_caching_failure(self):
  word_details.get_word_details('informational',self.cache,lambda _: [ENTRY])
  with sqlite3.connect(self.cache) as db:db.execute('UPDATE word_details SET updated=0')
  def fail(_):raise TimeoutError('source offline')
  result=word_details.get_word_details('informational',self.cache,fail)
  self.assertEqual(result['detailStatus'],'partial');self.assertEqual(result['phonetic1'],'US-IPA')
  with sqlite3.connect(self.cache) as db:self.assertEqual(db.execute('SELECT updated FROM word_details').fetchone()[0],0)
  self.assertEqual(word_details.get_word_details('informational',self.cache,lambda _: [ENTRY])['detailStatus'],'ready')
 def test_absent_optional_fields_are_not_fabricated_and_misses_are_bounded(self):
  calls=[]
  result=word_details.get_word_details('hello',self.cache,lambda word:calls.append(word) or [])
  self.assertEqual(result['phonetic1'],'hello');self.assertEqual(result['sentences'],[]);self.assertEqual(result['etymology'],[])
  word_details.get_word_details('hello',self.cache,lambda _:self.fail('negative cache missed'))
  self.assertEqual(len(calls),1)
  self.assertIsNone(word_details.get_word_details('missingword',self.cache,lambda _:self.fail('unknown ECDICT word fetched')))
 def test_concurrent_requests_share_one_fetch(self):
  calls=[]
  def fetch(word):calls.append(word);time.sleep(.05);return [ENTRY]
  with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
   results=list(pool.map(lambda _:word_details.get_word_details('informational',self.cache,fetch),range(3)))
  self.assertEqual(len(calls),1);self.assertTrue(all(r['phonetic1']=='US-IPA' for r in results))
 def test_seed_builder_includes_other_bundled_examples_and_does_not_apply_unrelated_etymologies(self):
  root=Path(self.tmp.name)/'public';(root/'dicts/en/word').mkdir(parents=True);(root/'list').mkdir()
  (root/'dicts/en/word/CET4_T.json').write_text(json.dumps([{'word':'hello','phonetic1':'seed-ipa','etymology':[{'t':'different','d':'unrelated'}]}]))
  (root/'list/word-examples.json').write_text(json.dumps({'hello':[{'c':'Hello, everyone.','cn':'大家好。'}]}))
  build(root,word_details.SEED_DB)
  result=word_details.get_word_details('hello',self.cache,lambda _:[])
  self.assertEqual(result['sentences'][0]['cn'],'大家好。');self.assertEqual(result['phonetic1'],'seed-ipa');self.assertEqual(result['etymology'],[])
