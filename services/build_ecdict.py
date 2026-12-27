"""Build bounded learning lists from the exact ECDICT SQLite release; no network needed."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import sqlite3
from collections import Counter
from ecdict_data import to_word

def build(database, destination):
    destination = Path(destination); words_dir = destination/'dicts/en/word'; words_dir.mkdir(parents=True,exist_ok=True)
    db = sqlite3.connect('file:' + str(Path(database).resolve()) + '?mode=ro',uri=True);db.row_factory=sqlite3.Row
    total=db.execute('SELECT count(*) FROM stardict').fetchone()[0]
    candidates={};tags_count=Counter()
    sql="SELECT * FROM stardict WHERE coalesce(tag,'')<>'' OR oxford=1 OR (frq>0 AND frq<=20000) OR (bnc>0 AND bnc<=20000)"
    for row in db.execute(sql):
        word=row['word'].strip()
        if len(word)>50 or not re.fullmatch(r"[A-Za-z]+(?:[-'][A-Za-z]+)*",word) or not (row['translation'] or '').strip():continue
        tags=set((row['tag'] or '').split());tags_count.update(tags)
        def positive(x):return x if isinstance(x,int) and x>0 else 10**9
        rank=(positive(row['frq']),positive(row['bnc']),word.casefold())
        key=word.casefold()
        if key not in candidates or rank<candidates[key]['rank']:
            candidates[key]={'rank':rank,'word':to_word(row),'tags':tags,'oxford':row['oxford']}
    rows=sorted(candidates.values(),key=lambda item:item['rank'])
    definitions=[
      (1001,'ecdict-basic3000','ECDICT 高频 3000','高频词','入门词库',lambda r:r[:3000]),
      (1002,'ecdict-basic10000','ECDICT 高频 10000','高频词','进阶词库',lambda r:r[:10000]),
    ]
    exams=[('zk','中考'),('gk','高考'),('cet4','四级'),('cet6','六级'),('ky','考研'),('toefl','托福'),('ielts','雅思'),('gre','GRE')]
    for i,(tag,title) in enumerate(exams,1010):
        aliases={tag,'tofel'} if tag=='toefl' else {tag}
        definitions.append((i,'ecdict-'+tag,'ECDICT '+title,'考试词库',title,lambda r,aliases=aliases:[x for x in r if x['tags'] & aliases]))
    definitions.append((1018,'ecdict-oxford','ECDICT 牛津核心词','核心词','牛津核心',lambda r:[x for x in r if x['oxford']]))
    catalog=[]
    for ident,slug,name,category,tag,select in definitions:
        selected=select(rows)
        if not selected:continue
        filename=slug+'.json'
        payload=[x['word'] for x in selected]
        (words_dir/filename).write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':')))
        catalog.append({'id':ident,'enName':slug,'name':name,'description':'ECDICT 1.0.28 提取；按当代词频排序，含中文释义及源数据音标。','url':filename,'length':len(payload),'language':'en','translateLanguage':'zh-CN','version':1,'type':'word','custom':False,'hidden':False,'category':category,'tags':[tag],'cover':'/imgs/dictionaries/'+slug+'.svg','source':'ECDICT 1.0.28','license':'MIT'})
    manifest={'release':'1.0.28','database_entries':total,'learning_candidates':len(rows),'tag_counts':dict(tags_count),'dictionaries':catalog,'source':'https://github.com/skywind3000/ECDICT/releases/tag/1.0.28','license':'MIT','notes':'学习列表去重并排除短语、非英文拼写及没有中文释义的词条；词频与考试标签来自 ECDICT，不代表当前考试官方大纲。单套源音标兼容显示，未补造例句。'}
    (destination/'list').mkdir(exist_ok=True)
    (destination/'list/ecdict-dictionaries.json').write_text(json.dumps(catalog,ensure_ascii=False,indent=2)+'\n')
    (destination/'list/ecdict-sources.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    db.close()
    print(json.dumps({'entries':total,'candidates':len(rows),'dictionaries':[(b['name'],b['length']) for b in catalog]},ensure_ascii=False))
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('database');parser.add_argument('destination');args=parser.parse_args();build(args.database,args.destination)
