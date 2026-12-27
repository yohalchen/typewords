import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import ecdict_data as dictionary

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'TYPEWORDS_ECDICT_ZH_DB': str(Path(self.tmp.name)/'reverse.sqlite3')})
        self.env.start()
        self.database = str(Path(self.tmp.name)/'dictionary.sqlite3')
        self.dbpatch = patch.object(dictionary, 'ECDICT_DB', self.database)
        self.dbpatch.start()
        with sqlite3.connect(self.database) as db:
            db.execute('CREATE TABLE stardict(id INTEGER PRIMARY KEY,word TEXT COLLATE NOCASE UNIQUE,phonetic TEXT,translation TEXT,definition TEXT,frq INTEGER)')
            db.executemany('INSERT INTO stardict VALUES (?,?,?,?,?,?)', [
                (1, 'computer', 'kəmˈpjuːtə', 'n. 电脑；计算机', '', 100),
                (2, 'laptop', 'læptɒp', 'n. 笔记本电脑；手提电脑', '', 200),
                (3, 'computer science', '', 'n. 计算机科学', '', 150),
                (4, 'water', 'wɔːtə', 'n. 水', '', 20),
                (5, 'computerize', '', 'v. 使用电脑处理', '', 0),
                (6, 'lovely', '', 'adj. 可爱的', '', 60),
                (7, 'love', 'lʌv', 'n. 爱；爱情', '', 10),
                (8, 'unrelated', '', 'n. 电力与大脑', '', 10),
                (9, 'unsafe<script>', '', 'n. 电脑', '', 1),
            ])
        self.build()
    def tearDown(self):
        self.dbpatch.stop(); self.env.stop(); self.tmp.cleanup()
    def build(self):
        return dictionary.build_chinese_index(self.database, dictionary.reverse_index_path())
    def words(self, query, limit=15):
        return dictionary.search_words(query, limit)
    def test_chinese_search_ranks_exact_senses_then_common_words_and_keeps_word_details(self):
        found = self.words('电脑')
        self.assertEqual([w['word'] for w in found], ['computer', 'laptop', 'computerize'])
        self.assertEqual(found[0]['phonetic0'], 'kəmˈpjuːtə')
        self.assertEqual(found[0]['trans'][0], {'pos':'n.', 'cn':'电脑；计算机'})
        self.assertEqual(self.words('计算机')[0]['word'], 'computer')
        self.assertEqual(self.words('笔记本电脑')[0]['word'], 'laptop')
        self.assertNotIn('unrelated', [w['word'] for w in found])
    def test_single_character_multi_term_limits_invalid_and_no_match(self):
        self.assertEqual(self.words('水')[0]['word'], 'water')
        self.assertEqual(self.words('爱')[0]['word'], 'love')
        self.assertEqual(self.words('  笔记本  电脑 ')[0]['word'], 'laptop')
        self.assertEqual(len(self.words('电脑',1)),1)
        for value in ['不存在的中文词','电脑 OR 1=1','电脑"','电'*41]: self.assertEqual(self.words(value),[])
    def test_english_spelling_search_still_works_without_reverse_index(self):
        dictionary.reverse_index_path().unlink()
        self.assertEqual(self.words('laptpo')[0]['word'], 'laptop')
        with self.assertRaises(FileNotFoundError): self.words('电脑')
    def test_cache_is_mutation_safe_and_detects_stale_source_and_rebuilt_index(self):
        self.words('电脑')[0]['trans'][0]['cn']='changed'
        self.assertNotEqual(self.words('电脑')[0]['trans'][0]['cn'],'changed')
        with sqlite3.connect(self.database) as db: db.execute("UPDATE stardict SET translation='n. 计算机' WHERE word='computer'")
        with self.assertRaises(FileNotFoundError): self.words('电脑')
        self.build()
        self.assertEqual(self.words('电脑')[0]['word'], 'laptop')
    def test_index_uses_fts_not_translation_scan_and_failed_build_preserves_previous(self):
        original = sqlite3.connect; queries=[]
        def traced(*args, **kwargs):
            db=original(*args, **kwargs); db.set_trace_callback(queries.append); return db
        dictionary._search_chinese.cache_clear()
        with patch.object(dictionary.sqlite3,'connect',side_effect=traced): self.words('电脑')
        self.assertTrue(any('terms MATCH' in sql for sql in queries))
        self.assertFalse(any(' LIKE ' in sql for sql in queries))
        with self.assertRaises(ValueError): dictionary.build_chinese_index(self.database,self.database)
        self.assertEqual(self.words('电脑')[0]['word'],'computer')

if __name__ == '__main__': unittest.main()
