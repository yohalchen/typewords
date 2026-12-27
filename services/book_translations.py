"""Restore account-owned translations from durable fragments; never calls a provider."""
import hashlib
import re

JS_TRIM="\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"

def sections(text):
    return [[line.strip(JS_TRIM) for line in part.strip(JS_TRIM).split('\n') if line]
            for part in text.strip(JS_TRIM).split('\n\n') if part.strip(JS_TRIM)]

def source_hash(text):
    normalized='\n\n'.join('\n'.join(lines) for lines in sections(text))
    return hashlib.md5(normalized.encode()).hexdigest()

def split_translation_text(text):
    rest=text.strip(JS_TRIM);pieces=[]
    while rest:
        end=min(900,len(rest))
        if end<len(rest):
            space=rest.rfind(' ',0,end+1)
            if space>450:end=space
        pieces.append(rest[:end]);rest=rest[end:].lstrip(JS_TRIM)
    return pieces

def read_grid(article,widths):
    value=article.get('textTranslate')
    text=value if isinstance(value,str) else ''
    if (article.get('translationLayout')==widths and
        article.get('translationSourceHash')==source_hash(article.get('text',''))):
        flat=text.split('\n');cursor=0;grid=[]
        for width in widths:
            grid.append((flat[cursor:cursor+width]+['']*width)[:width]);cursor+=width+1
        return grid
    parts=text.split('\n\n')
    return [(((parts[i] if i<len(parts) else '').split('\n'))+['']*width)[:width] for i,width in enumerate(widths)]

def hydrate_books(books,owner,db):
    changed=False
    for book in books:
        for article in book.get('articles',[]):
            title=article.get('title','')
            if isinstance(title,str) and re.search('[a-zA-Z]',title) and not (article.get('titleTranslate') or '').strip():
                values=[];pieces=split_translation_text(title)
                for piece in pieces:
                    row=db.execute('SELECT translated FROM translations WHERE user_id=? AND hash=?',(owner,hashlib.sha256(piece.encode()).hexdigest())).fetchone()
                    if not row or not row[0]:break
                    values.append(row[0])
                if pieces and len(values)==len(pieces):article['titleTranslate']=''.join(values);changed=True
            text=article.get('text','')
            if not isinstance(text,str) or not text.strip(JS_TRIM):continue
            source=sections(text);widths=list(map(len,source));grid=read_grid(article,widths)
            for i,paragraph in enumerate(source):
                for j,sentence in enumerate(paragraph):
                    if grid[i][j].strip():continue
                    pieces=split_translation_text(sentence);translated=[]
                    for piece in pieces:
                        key=hashlib.sha256(piece.encode()).hexdigest()
                        row=db.execute('SELECT translated FROM translations WHERE user_id=? AND hash=?',(owner,key)).fetchone()
                        if not row or not row[0]:break
                        translated.append(row[0])
                    if pieces and len(translated)==len(pieces):grid[i][j]=''.join(translated)
            if not any(cell.strip() for paragraph in grid for cell in paragraph):continue
            updates={'textTranslate':'\n\n'.join('\n'.join(row) for row in grid),
                     'translationLayout':widths,'translationSourceHash':source_hash(text)}
            for key,value in updates.items():
                if article.get(key)!=value:article[key]=value;changed=True
    return changed
