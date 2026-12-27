import base64,copy,json,sqlite3,tempfile,unittest,urllib.request
from book_covers import CoverWorker,NoRedirect,generated_cover,image_type,init_schema,metadata,pick_match,put_image,signature,sync_covers
PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jT1sAAAAASUVORK5CYII=')
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.path=self.tmp.name+'/test.db';self.db=sqlite3.connect(self.path)
  self.db.execute('CREATE TABLE backups(user_id INTEGER PRIMARY KEY,data TEXT,updated INTEGER)');init_schema(self.db)
  self.book={'id':'custom-dict-public-cover','name':'Public Cover Example','author':'Example Author','custom':True,'articles':[]}
  self.store(self.book)
 def tearDown(self):self.db.close();self.tmp.cleanup()
 def store(self,book):
  with self.db:self.db.execute('INSERT OR REPLACE INTO backups VALUES (1,?,1)',(json.dumps({'books':[book]}),))
 def queue(self):
  with self.db:sync_covers(self.db,1,[self.book])
 def test_embedded_image_persisted_privately_and_stale_backup_cannot_erase_it(self):
  self.book['cover']='data:image/png;base64,'+base64.b64encode(PNG).decode();self.queue()
  self.assertTrue(self.book['cover'].startswith('/api/book-cover?'))
  self.assertNotIn('base64',self.book['cover']);self.assertEqual(self.db.execute('SELECT image,kind FROM book_covers').fetchone(),(PNG,'epub'))
  stale=copy.deepcopy(self.book);stale['cover']=''
  with self.db:sync_covers(self.db,1,[stale])
  self.assertIn('owner=1',stale['cover'])
  with self.db:sync_covers(self.db,2,[copy.deepcopy(stale)])
  self.assertIsNone(self.db.execute('SELECT image FROM book_covers WHERE user_id=2').fetchone()[0])
 def test_exact_metadata_match_and_ambiguous_title_is_not_guessed(self):
  docs=[{'title':'Public Cover Example','author_name':['Other Author'],'cover_i':1,'key':'/works/OL1W'},{'title':'Public Cover Example','author_name':['Example Author'],'cover_i':2,'key':'/works/OL2W'}]
  self.assertEqual(pick_match(metadata(self.book),docs)['cover_i'],2)
  self.assertIsNone(pick_match({'title':'Public Cover Example','author':'','isbn':''},docs))
  self.assertIsNone(pick_match({'title':'Different title','author':'','isbn':''},docs))
  docs[0]['isbn']=['9781234567890'];self.assertEqual(pick_match({'title':'Other edition','author':'','isbn':'9781234567890'},docs)['cover_i'],1)
 def test_download_success_is_cached_without_rewriting_book_progress(self):
  self.queue();calls=[];worker=CoverWorker(self.path,lambda meta:calls.append(meta) or (PNG,'https://openlibrary.org/works/OL1W'))
  worker.step();self.assertEqual(len(calls),1);self.assertFalse(worker.step())
  self.assertEqual(self.db.execute('SELECT image,kind,status FROM book_covers').fetchone(),(PNG,'openlibrary','ready'))
  self.assertEqual(self.db.execute('SELECT updated FROM backups').fetchone()[0],1)
 def test_no_match_saves_escaped_title_cover_and_temporary_failure_retains_fallback(self):
  self.queue();CoverWorker(self.path,lambda _:None).step()
  image,kind,status=self.db.execute('SELECT image,kind,status FROM book_covers').fetchone();self.assertEqual((kind,status),('generated','ready'))
  self.assertIn(b'Public Cover Example'[:12],image)
  self.assertNotIn(b'<script>',generated_cover({'name':'<script>','author':'A&B'}))
  with self.db:self.db.execute("UPDATE book_covers SET status='queued'")
  CoverWorker(self.path,lambda _:(_ for _ in ()).throw(TimeoutError())).step()
  self.assertEqual(self.db.execute('SELECT status,attempts FROM book_covers').fetchone(),('retrying',1))
  self.assertTrue(self.db.execute('SELECT length(image) FROM book_covers').fetchone()[0])
 def test_late_download_cannot_overwrite_new_embedded_image(self):
  self.queue()
  def fetch(_):
   with self.db:put_image(self.db,1,self.book['id'],PNG,source=signature(self.book))
   return PNG,'https://openlibrary.org/works/OL1W'
  CoverWorker(self.path,fetch).step();self.assertEqual(self.db.execute('SELECT kind FROM book_covers').fetchone()[0],'epub')
 def test_deleted_book_is_removed_and_bad_image_is_rejected(self):
  self.queue()
  with self.db:sync_covers(self.db,1,[])
  self.assertFalse(CoverWorker(self.path,lambda _:None).step())
  for value in [b'<svg onload="alert(1)"></svg>',b'bad',PNG*20000]:
   with self.assertRaises(ValueError):image_type(value)
  self.assertEqual(image_type(PNG),'image/png')

 def test_explicit_existing_cover_is_preserved_instead_of_polled_auto_cover(self):
  self.queue();CoverWorker(self.path,lambda _:None).step()
  self.book['cover']='/imgs/my-chosen-cover.jpg'
  with self.db:sync_covers(self.db,1,[self.book])
  self.assertEqual(self.book['cover'],'/imgs/my-chosen-cover.jpg')
  self.assertEqual(self.db.execute('SELECT COUNT(*) FROM book_covers').fetchone()[0],0)

 def test_only_official_https_cover_redirects_are_followed(self):
  request=urllib.request.Request('https://covers.openlibrary.org/b/id/1-M.jpg')
  handler=NoRedirect()
  allowed=handler.redirect_request(request,None,302,'',{},'https://archive.org/download/public/cover.jpg')
  self.assertEqual(allowed.full_url,'https://archive.org/download/public/cover.jpg')
  for url in ['http://archive.org/test','https://evil.test/test','https://archive.org.evil.test/test','https://user:secret@archive.org/test','https://127.0.0.1/test']:
   self.assertIsNone(handler.redirect_request(request,None,302,'',{},url))

 def test_manual_cover_survives_stale_embedded_external_and_renamed_book_snapshots(self):
  with self.db:put_image(self.db,1,self.book['id'],PNG,kind='manual',source=signature(self.book))
  for cover in ['', '/imgs/old-auto-cover.jpg', 'data:image/png;base64,'+base64.b64encode(PNG+b'old').decode()]:
   stale=copy.deepcopy(self.book);stale['cover']=cover;stale['name']='Renamed public example'
   with self.db:sync_covers(self.db,1,[stale])
   self.assertTrue(stale['cover'].startswith('/api/book-cover?'))
   self.assertTrue(stale['coverManual']);self.assertEqual(stale['coverSource'],'手动上传封面')
   self.assertEqual(self.db.execute('SELECT image,kind,status FROM book_covers').fetchone(),(PNG,'manual','ready'))

 def test_inflight_automatic_download_cannot_replace_new_manual_cover(self):
  self.queue()
  chosen=PNG+b'manual'
  def fetch(_):
   with self.db:put_image(self.db,1,self.book['id'],chosen,kind='manual',source=signature(self.book))
   return PNG+b'automatic','https://openlibrary.org/works/OL1W'
  CoverWorker(self.path,fetch).step()
  self.assertEqual(self.db.execute('SELECT image,kind,status FROM book_covers').fetchone(),(chosen,'manual','ready'))
