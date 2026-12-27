import copy
import json
import sqlite3
import tempfile
import unittest
from book_translation_jobs import BookTranslationWorker,enqueue_changed,enqueue_job,find_book,init_schema,job_view,plan_book

class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.path=self.tmp.name+'/jobs.db'
  self.db=sqlite3.connect(self.path)
  self.db.executescript('CREATE TABLE backups(user_id INTEGER PRIMARY KEY,data TEXT,updated INTEGER); CREATE TABLE translations(user_id INTEGER,hash TEXT,translated TEXT,created INTEGER,PRIMARY KEY(user_id,hash));')
  init_schema(self.db)
  self.book={'id':'custom-dict-test','articles':[{'id':'a','text':'Alpha\nBeta','textTranslate':'人工甲\n'},{'id':'b','text':'Gamma','textTranslate':''}]}
  self.store(self.book);self.worker=BookTranslationWorker(self.path,lambda text:'\n'.join('译'+s for s in text.split('\n')))
 def tearDown(self):self.db.close();self.tmp.cleanup()
 def store(self,book,owner=1):
  with self.db:self.db.execute('INSERT OR REPLACE INTO backups VALUES (?,?,1)',(owner,json.dumps({'books':[book]})))
 def queue(self,owner=1,book=None):
  with self.db:enqueue_job(self.db,owner,copy.deepcopy(book or self.book))
 def ready(self):
  with self.db:self.db.execute('UPDATE book_translation_jobs SET next_run=0,lease_until=0')
 def test_completed_persistent_owner_cache_and_manual_translation(self):
  self.queue();self.assertTrue(self.worker.step())
  view=job_view(self.db,1,self.book['id']);self.assertEqual((view['status'],view['completed'],view['completed_chapters']),('completed',3,2))
  stats,missing=plan_book(self.db,1,find_book(self.db,1,self.book['id']));self.assertFalse(missing)
  self.assertEqual(stats['completed'],3)
  self.assertEqual(find_book(self.db,1,self.book['id'])['articles'][0]['textTranslate'],'人工甲\n')
  self.assertEqual(self.db.execute('SELECT COUNT(*) FROM translations').fetchone()[0],2)
  self.assertEqual(plan_book(self.db,2,copy.deepcopy(self.book))[0]['completed'],1)
 def test_changed_sources_only_and_readded_cancelled_job(self):
  with self.db:enqueue_changed(self.db,1,[copy.deepcopy(self.book)],[])
  self.worker.step();old=copy.deepcopy(self.book);new=copy.deepcopy(old);new['articles'][0]['textTranslate']='甲\n乙'
  with self.db:enqueue_changed(self.db,1,[new],[old])
  self.assertEqual(job_view(self.db,1,old['id'])['status'],'completed')
  with self.db:enqueue_changed(self.db,1,[],[new])
  self.assertEqual(job_view(self.db,1,old['id'])['status'],'cancelled')
  with self.db:enqueue_changed(self.db,1,[old],[])
  self.assertEqual(job_view(self.db,1,old['id'])['status'],'completed')
  new['articles'][1]['text']='New source';self.store(new)
  with self.db:enqueue_changed(self.db,1,[new],[old])
  self.assertEqual(job_view(self.db,1,old['id'])['status'],'queued')
 def test_restart_only_translates_uncached_pieces(self):
  book=copy.deepcopy(self.book);book['articles'][1]['text']='\n'.join('Sentence '+str(i) for i in range(50));self.store(book);self.queue(book=book)
  self.worker.step();self.ready()
  count=self.db.execute('SELECT COUNT(*) FROM translations').fetchone()[0];self.assertEqual(count,24)
  with self.db:self.db.execute("UPDATE book_translation_jobs SET status='running',lease_until=9999999999")
  calls=[]
  def translate(text):calls.extend(text.split('\n'));return '\n'.join('译'+s for s in text.split('\n'))
  worker=BookTranslationWorker(self.path,translate);worker.recover()
  for _ in range(5):worker.step();self.ready()
  self.assertEqual(job_view(self.db,1,book['id'])['status'],'completed');self.assertEqual(len(calls),27)
 def test_mismatched_group_boundaries_fallback_preserves_alignment(self):
  calls=[]
  def translate(text):calls.append(text);return '合并结果' if '\n' in text else '单译'+text
  self.worker.translate=translate;self.queue();self.worker.step()
  self.assertEqual(len(calls),3)
  book=find_book(self.db,1,self.book['id']);plan_book(self.db,1,book)
  self.assertEqual(book['articles'][0]['textTranslate'],'人工甲\n单译Beta')
 def test_failure_backoff_pause_and_retry_keeps_successes(self):
  self.queue();self.worker.cache(1,'Beta','乙')
  self.worker.translate=lambda _:(_ for _ in ()).throw(TimeoutError())
  for i in range(8):self.ready();self.worker.step()
  self.assertEqual(job_view(self.db,1,self.book['id'])['status'],'paused')
  with self.db:enqueue_job(self.db,1,find_book(self.db,1,self.book['id']),reset=True)
  calls=[];self.worker.translate=lambda text:calls.append(text) or '丙';self.worker.step()
  self.assertEqual(calls,['Gamma']);self.assertEqual(job_view(self.db,1,self.book['id'])['status'],'completed')
 def test_deletion_during_translation_cannot_recreate_book(self):
  self.queue()
  def translate(text):
   with self.worker.db() as db:
    db.execute('UPDATE backups SET data=?',(json.dumps({'books':[]}),))
    enqueue_changed(db,1,[],[self.book])
   return '\n'.join('译'+s for s in text.split('\n'))
  self.worker.translate=translate;self.worker.step()
  self.assertIsNone(find_book(self.db,1,self.book['id']));self.assertEqual(job_view(self.db,1,self.book['id'])['status'],'cancelled')
 def test_fair_jobs_belong_to_separate_owners(self):
  book=copy.deepcopy(self.book);book['articles'][1]['text']='\n'.join('Line '+str(i) for i in range(50));self.store(book);self.queue(book=book)
  self.store(self.book,2);self.queue(2)
  self.worker.step();self.worker.step()
  self.assertEqual(job_view(self.db,2,self.book['id'])['status'],'completed')
  self.assertNotEqual(job_view(self.db,1,self.book['id'])['status'],'completed')

 def test_titles_participate_in_progress_and_existing_jobs_resume_only_missing_titles(self):
  self.queue();self.worker.step()
  book=find_book(self.db,1,self.book['id']);book['articles'][0]['title']='My first chapter';book['articles'][1]['title']='Second chapter';book['articles'][1]['titleTranslate']='已有章名'
  self.store(book)
  with self.db:self.db.execute("UPDATE book_translation_jobs SET source='legacy-body-only-hash'")
  calls=[];self.worker.translate=lambda text:calls.append(text) or '我的第一章'
  self.worker.recover();self.worker.step()
  self.assertEqual(calls,['My first chapter'])
  book=find_book(self.db,1,self.book['id']);stats,missing=plan_book(self.db,1,book)
  self.assertFalse(missing);self.assertEqual(stats['completed'],5)
  self.assertEqual(book['articles'][0]['titleTranslate'],'我的第一章')
  self.assertEqual(book['articles'][1]['titleTranslate'],'已有章名')
  self.assertEqual(job_view(self.db,1,self.book['id'])['completed_chapters'],2)

 def test_completion_event_atomic_unique_and_ack_survives_schema_reinitialization(self):
  self.queue();self.assertEqual(self.db.execute('SELECT COUNT(*) FROM book_translation_notifications').fetchone()[0],0)
  self.worker.step()
  self.assertEqual(self.db.execute('SELECT COUNT(*) FROM book_translation_notifications').fetchone()[0],1)
  with self.db:
   self.db.execute('UPDATE book_translation_notifications SET read_at=123')
   enqueue_job(self.db,1,find_book(self.db,1,self.book['id']),reset=True)
   init_schema(self.db)
  self.assertEqual(self.db.execute('SELECT read_at FROM book_translation_notifications').fetchall(),[(123.0,)])
 def test_existing_completed_jobs_receive_one_durable_upgrade_notice(self):
  self.queue();self.worker.step()
  with self.db:
   self.db.execute('DROP TABLE book_translation_notifications')
   init_schema(self.db);init_schema(self.db)
  self.assertEqual(self.db.execute('SELECT COUNT(*) FROM book_translation_notifications WHERE read_at=0').fetchone()[0],1)
