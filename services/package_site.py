"""Create a complete public-build manifest; run after Nuxt generate."""
from pathlib import Path
import argparse,hashlib,json,re,time

def package(directory):
 root=Path(directory).resolve();files={}
 entries=set()
 for path in sorted(root.rglob('*')):
  if not path.is_file() or path.name=='deployment-manifest.json':continue
  rel=str(path.relative_to(root));data=path.read_bytes();files[rel]=hashlib.sha256(data).hexdigest()
  if path.suffix=='.html':
   found=re.findall(r'<script[^>]+src="(/_nuxt/[^\"]+\.js)"',data.decode())
   if found:entries.add(found[0])
 if len(entries)!=1:raise RuntimeError(f'Build has mixed page entry points: {entries}')
 version='default-dictionary-'+str(int(time.time()))
 result={'version':version,'entry':next(iter(entries)),'files':files}
 (root/'deployment-manifest.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps({'version':version,'files':len(files),'entry':result['entry']}))
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('directory');args=parser.parse_args();package(args.directory)
