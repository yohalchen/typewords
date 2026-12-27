import copy
import hashlib
import sqlite3
import unittest
from book_translations import hydrate_books, read_grid, source_hash, split_translation_text

class Tests(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(':memory:')
  self.db.execute('CREATE TABLE translations(user_id INTEGER,hash TEXT,translated TEXT,created INTEGER,PRIMARY KEY(user_id,hash))')
 def tearDown(self):self.db.close()
 def cache(self,text,translated,owner=1):self.db.execute('INSERT INTO translations VALUES (?,?,?,0)',(owner,hashlib.sha256(text.encode()).hexdigest(),translated))
 def test_hydration_restores_cached_cells_preserving_manual_translations_and_empty_positions(self):
  text='Alpha\nBeta\n\nGamma\nDelta'
  self.cache('Beta','乙');self.cache('Delta','丁')
  article={'text':text,'textTranslate':'人工甲\n\n\n\n'}
  books=[{'articles':[article]}]
  self.assertTrue(hydrate_books(books,1,self.db))
  self.assertEqual(read_grid(article,[2,2]),[['人工甲','乙'],['','丁']])
  self.assertEqual(article['translationLayout'],[2,2])
  self.assertFalse(hydrate_books(books,1,self.db))
  self.db.execute('DELETE FROM translations')
  self.assertFalse(hydrate_books(books,1,self.db))
  self.assertEqual(read_grid(article,[2,2]),[['人工甲','乙'],['','丁']])
 def test_owner_isolation_and_long_sentences_require_all_chunks(self):
  text=('hello '*200).strip();pieces=split_translation_text(text)
  self.assertGreater(len(pieces),1)
  books=[{'articles':[{'text':text,'textTranslate':''}]}]
  self.cache(pieces[0],'第一块')
  self.assertFalse(hydrate_books(books,1,self.db))
  for piece in pieces[1:]:self.cache(piece,'后续')
  self.assertFalse(hydrate_books(copy.deepcopy(books),2,self.db))
  self.assertTrue(hydrate_books(books,1,self.db))
  self.assertEqual(books[0]['articles'][0]['textTranslate'],'第一块'+'后续'*(len(pieces)-1))
 def test_layout_rebuild_keeps_entire_empty_paragraph_before_a_translated_paragraph(self):
  article={'text':'Alpha\nBeta\n\nGamma\nDelta','textTranslate':'\n\n\n丙\n丁','translationLayout':[2,2]}
  article['translationSourceHash']=source_hash(article['text'])
  self.assertEqual(read_grid(article,[2,2]),[['',''],['丙','丁']])
 def test_signature_ignores_parser_edge_spaces_and_chunker_preserves_unicode(self):
  self.assertEqual(source_hash('Alpha \nBeta\n\nGamma'),source_hash('Alpha\nBeta\n\nGamma'))
  text='A'*899+'🙂'+'B'*10
  self.assertEqual(''.join(split_translation_text(text)),text)
  self.assertTrue(all(len(part)<=900 for part in split_translation_text(text)))
