"""Build a small read-only seed index from already-bundled public learning data."""
import argparse,json,sqlite3
from pathlib import Path

def build(public,output):
 root=Path(public);words={}
 for item in json.loads((root/'dicts/en/word/CET4_T.json').read_text()):
  key=item['word'].lower();row={k:item[k] for k in ('phonetic0','phonetic1','sentences','phrases','relWords') if k in item}
  row['etymology']=[e for e in item.get('etymology',[]) if e.get('t','').lower().split(':')[0].strip()==key]
  words[key]=row
 for word,examples in json.loads((root/'list/word-examples.json').read_text()).items():
  row=words.setdefault(word.lower(),{});row['sentences']=[*row.get('sentences',[]),*examples]
 path=Path(output);path.parent.mkdir(parents=True,exist_ok=True)
 with sqlite3.connect(path) as db:
  db.execute('CREATE TABLE IF NOT EXISTS seed(word TEXT PRIMARY KEY,data TEXT NOT NULL)');db.execute('DELETE FROM seed')
  for word,row in words.items():
   row['sentences']=sorted({e['c']:e for e in row.get('sentences',[]) if e.get('c')}.values(),key=lambda s:len(s['c']))[:3]
   db.execute('INSERT INTO seed VALUES (?,?)',(word,json.dumps(row,ensure_ascii=False)))
 print(json.dumps({'seed_words':len(words),'bytes':path.stat().st_size}))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('public');p.add_argument('output');a=p.parse_args();build(a.public,a.output)
