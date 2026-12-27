import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import ecdict_data
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.original=ecdict_data.ECDICT_DB
  ecdict_data.ECDICT_DB=str(Path(self.tmp.name)/'dictionary.db')
  with sqlite3.connect(ecdict_data.ECDICT_DB) as db:
   db.execute('CREATE TABLE stardict(id INTEGER PRIMARY KEY, word TEXT COLLATE NOCASE UNIQUE, phonetic TEXT, translation TEXT, definition TEXT)')
   db.execute('INSERT INTO stardict VALUES (?,?,?,?,?)',(1,'hello','həˈləʊ','int. 你好\\nn. 问候','greeting'))
 def tearDown(self):ecdict_data.ECDICT_DB=self.original;self.tmp.cleanup()
 def test_indexed_case_insensitive_lookup_has_typewords_shape(self):
  word=ecdict_data.lookup_word('HELLO')
  self.assertEqual(word['word'],'hello');self.assertEqual(word['trans'][0],{'pos':'int.','cn':'你好'})
  self.assertEqual(len(word['trans']),2);self.assertEqual(word['phonetic0'],'həˈləʊ')
  for key in ['sentences','phrases','synos','etymology']:self.assertEqual(word[key],[])
  self.assertEqual(word['source'],'ECDICT 1.0.28')
 def test_history_batch_lookup_uses_one_indexed_query_and_preserves_requested_order(self):
  with sqlite3.connect(ecdict_data.ECDICT_DB) as db:db.execute('INSERT INTO stardict VALUES (?,?,?,?,?)',(2,'water','wɔːtə','n. 水',''))
  original=sqlite3.connect;queries=[]
  def traced(*args,**kwargs):
   db=original(*args,**kwargs);db.set_trace_callback(queries.append);return db
  with patch.object(ecdict_data.sqlite3,'connect',side_effect=traced):words=ecdict_data.lookup_words(['WATER','missing','hello'])
  self.assertEqual([w['word'] for w in words],['water','hello']);self.assertEqual(words[0]['trans'][0]['cn'],'水')
  self.assertEqual(len([q for q in queries if q.startswith('SELECT')]),1)
 def test_missing_and_sql_injection_are_not_matches(self):
  self.assertIsNone(ecdict_data.lookup_word('not-a-real-entry'))
  self.assertIsNone(ecdict_data.lookup_word("hello' OR 1=1--"))
 def test_markup_is_text_and_pos_is_separated(self):
  row={'id':2,'word':'test','translation':'n. <b>测试</b> &amp; 检查','phonetic':'/test/'}
  word=ecdict_data.to_word(row)
  self.assertEqual(word['trans'],[{'pos':'n.','cn':'测试 & 检查'}]);self.assertEqual(word['phonetic0'],'test')
 def test_indexed_search_suggests_misspellings_and_rejects_invalid_input(self):
  with sqlite3.connect(ecdict_data.ECDICT_DB) as db:
   db.execute('INSERT INTO stardict VALUES (?,?,?,?,?)',(2,'committee','kəmiti','n. 委员会',''))
  self.assertEqual(ecdict_data.search_words('commitee')[0]['word'],'committee')
  self.assertEqual(ecdict_data.search_words('comm')[0]['word'],'committee')
  self.assertEqual(ecdict_data.search_words('committee')[0]['word'],'committee')
  self.assertEqual(ecdict_data.search_words('123!!!'),[])
  self.assertEqual(ecdict_data.search_words('x'*41),[])
 def test_prefix_names_are_index_only_and_only_final_definitions_are_loaded(self):
  with sqlite3.connect(ecdict_data.ECDICT_DB) as db:
   db.executemany('INSERT INTO stardict VALUES (?,?,?,?,?)',[(i+10,'laptop '+str(i),'','n. 电脑','large definition '*1000) for i in range(100)])
  original=sqlite3.connect;queries=[]
  def traced(*args,**kwargs):
   db=original(*args,**kwargs);db.set_trace_callback(queries.append);return db
  with patch.object(ecdict_data.sqlite3,'connect',side_effect=traced):words=ecdict_data.search_words('laptop')
  self.assertEqual(len(words),15)
  selects=[q for q in queries if q.startswith('SELECT')]
  self.assertEqual(len(selects),2)
  self.assertTrue(selects[0].startswith('SELECT word '))
  self.assertEqual(selects[1].count("'laptop "),15)
 def test_suffix_typos_use_adjacent_stem_index_before_random_spelling_probes(self):
  with sqlite3.connect(ecdict_data.ECDICT_DB) as db:
   db.executemany('INSERT INTO stardict VALUES (?,?,?,?,?)',[(i+10,'committee'+str(i),'','n. 委员会','') for i in range(30)])
  original=sqlite3.connect;queries=[]
  def traced(*args,**kwargs):
   db=original(*args,**kwargs);db.set_trace_callback(queries.append);return db
  with patch.object(ecdict_data.sqlite3,'connect',side_effect=traced):words=ecdict_data.search_words('commitee')
  self.assertEqual(len(words),15)
  self.assertFalse(any(q.startswith('SELECT word ') and ' IN (' in q for q in queries))
 def test_search_cache_is_isolated_from_mutation_and_tracks_database_changes(self):
  first=ecdict_data.search_words('hello');first[0]['trans'][0]['cn']='changed'
  self.assertEqual(ecdict_data.search_words('HELLO')[0]['trans'][0]['cn'],'你好')
  with sqlite3.connect(ecdict_data.ECDICT_DB) as db:db.execute("UPDATE stardict SET translation='int. 您好' WHERE word='hello'")
  self.assertEqual(ecdict_data.search_words('hello')[0]['trans'][0]['cn'],'您好')
 def test_search_handles_transposition_and_missing_database(self):
  self.assertEqual(ecdict_data.search_words('hlelo')[0]['word'],'hello')
  with sqlite3.connect(ecdict_data.ECDICT_DB) as db:db.executemany('INSERT INTO stardict VALUES (?,?,?,?,?)',[(3,'laptop','','n. 电脑',''),(4,'Lappo','','n. 专名','')])
  self.assertEqual(ecdict_data.search_words('laptpo')[0]['word'],'laptop')
  ecdict_data.ECDICT_DB=self.tmp.name+'/absent.db'
  with self.assertRaises(FileNotFoundError):ecdict_data.search_words('hello')
if __name__=='__main__' :unittest.main()
