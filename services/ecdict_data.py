"""ECDICT 1.0.28 to TypeWords adapter; upstream MIT attribution in public/licenses/."""
import copy
import functools
import html
import os
import re
import sqlite3
from pathlib import Path
ECDICT_DB = os.environ.get('TYPEWORDS_ECDICT_DB', '/opt/typewords-data/ecdict/ecdict-1.0.28.db')

def to_word(row):
    values = dict(row)
    def clean(value):
        return re.sub(r'<[^>]*>', '', html.unescape(str(value or ''))).replace('\\n', '\n').strip()
    text = clean(values.get('translation')) or clean(values.get('definition'))
    trans = []
    for line in text.splitlines():
        line = line.strip()
        if not line: continue
        match = re.match(r'^(n\.|v\.|vt\.|vi\.|adj\.|adv\.|prep\.|pron\.|conj\.|interj\.|int\.|num\.|art\.|abbr\.)\s*(.*)$', line, re.I)
        trans.append({'pos': match.group(1) if match else '', 'cn': match.group(2) if match else line})
    phonetic = clean(values.get('phonetic')).strip('/[]')
    return {'source': 'ECDICT 1.0.28', 'id': 'ecdict-' + str(values.get('id', '')), 'custom': False, 'word': values['word'],
            'phonetic0': phonetic, 'phonetic1': phonetic, 'trans': trans,
            'sentences': [], 'phrases': [], 'synos': [], 'relWords': {'root': '', 'rels': []}, 'etymology': []}

def lookup_word(word):
    if not Path(ECDICT_DB).is_file(): raise FileNotFoundError('ECDICT dictionary not installed')
    db = sqlite3.connect('file:' + ECDICT_DB + '?mode=ro', uri=True, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA cache_size=-2048')
        row = db.execute('SELECT * FROM stardict WHERE word=? COLLATE NOCASE LIMIT 1', (word,)).fetchone()
        return to_word(row) if row else None
    finally:
        db.close()

def lookup_words(words):
    """One indexed dictionary request for history summaries, never one per row."""
    if not words: return []
    if not Path(ECDICT_DB).is_file(): raise FileNotFoundError('ECDICT dictionary not installed')
    with sqlite3.connect('file:' + ECDICT_DB + '?mode=ro', uri=True, timeout=5) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute('SELECT * FROM stardict WHERE word COLLATE NOCASE IN (' + ','.join('?' for _ in words) + ')', words).fetchall()
        mapped = {row['word'].lower(): to_word(row) for row in rows}
        return [mapped[word.lower()] for word in words if word.lower() in mapped]

def search_words(query, limit=15):
    """Rank names from covering indexes; load definitions only for the final results."""
    q = query.strip().lower()
    if re.search(r'[㐀-䶿一-鿿]', q):
        if len(q) > 40 or not re.fullmatch(r'[㐀-䶿一-鿿\s]+', q): return []
        return search_chinese(q, limit)
    if not re.fullmatch(r"[a-z][a-z' -]{0,39}", q): return []
    path=Path(ECDICT_DB)
    if not path.is_file():raise FileNotFoundError('ECDICT dictionary not installed')
    stat=path.stat()
    return copy.deepcopy(list(_search_words(str(path.resolve()),stat.st_mtime_ns,stat.st_size,q,max(1,min(30,limit)))))

@functools.lru_cache(maxsize=256)
def _search_words(path,modified,size,q,limit):
    import difflib
    with sqlite3.connect('file:' + path + '?mode=ro', uri=True, timeout=5) as db:
        db.row_factory = sqlite3.Row
        candidates=set();variants=set()
        def prefix(value, count):
            return [r[0] for r in db.execute('SELECT word FROM stardict WHERE word>=? COLLATE NOCASE AND word<? COLLATE NOCASE ORDER BY word COLLATE NOCASE LIMIT ?', (value,value+'\uffff',count))]
        candidates.update(prefix(q,limit))
        # Full prefix results need no spelling expansion; exact matches remain first.
        if len(candidates)<limit:
            variants={q}
            for i in range(len(q)):
                variants.add(q[:i]+q[i+1:])
                if i+1<len(q):variants.add(q[:i]+q[i+1]+q[i]+q[i+2:])
                for c in 'abcdefghijklmnopqrstuvwxyz':variants.add(q[:i]+c+q[i+1:])
            for i in range(len(q)+1):
                for c in 'abcdefghijklmnopqrstuvwxyz':variants.add(q[:i]+c+q[i:])
            # A short shared stem resolves common suffix typos using adjacent index
            # pages before random probes for every possible letter substitution.
            if len(q)>=4:candidates.update(prefix(q[:-2],250))
            near=sum(w.lower().startswith(q) or difflib.SequenceMatcher(None,q,w.lower()).ratio()>=.55 for w in candidates)
            if near<limit:
                values=sorted(variants)
                for i in range(0,len(values),400):
                    batch=values[i:i+400]
                    candidates.update(r[0] for r in db.execute('SELECT word FROM stardict WHERE word COLLATE NOCASE IN ('+','.join('?' for _ in batch)+')',batch))
            if len(candidates)<limit:candidates.update(prefix(q[:2],250))
        def score(word):
            low=word.lower()
            return (low==q,low.startswith(q),low in variants,-abs(len(low)-len(q)) if low in variants else 0,difflib.SequenceMatcher(None,q,low).ratio(),-len(low),low)
        ordered=sorted(candidates,key=score,reverse=True)
        chosen=[w for w in ordered if w.lower().startswith(q) or difflib.SequenceMatcher(None,q,w.lower()).ratio()>=.55][:limit]
        if not chosen:return ()
        rows={r['word']:r for r in db.execute('SELECT * FROM stardict WHERE word COLLATE NOCASE IN ('+','.join('?' for _ in chosen)+')',chosen)}
        return tuple(to_word(rows[w]) for w in chosen)


def chinese_tokens(text):
    """Explicit unigram/bigram segmentation works with standard SQLite FTS5."""
    tokens = set()
    for part in re.findall(r'[㐀-䶿一-鿿]+', text):
        tokens.update(part)
        tokens.update(part[i:i+2] for i in range(len(part)-1))
    return sorted(tokens)


def reverse_index_path():
    return Path(os.environ.get('TYPEWORDS_ECDICT_ZH_DB', ECDICT_DB + '.zh.sqlite3'))


def build_chinese_index(database, destination):
    """Build atomically offline; request handlers never modify the source dictionary."""
    import tempfile
    source = Path(database).resolve()
    destination = Path(destination).resolve()
    if source == destination: raise ValueError('Index must not overwrite the dictionary')
    destination.parent.mkdir(parents=True, exist_ok=True)
    stat = source.stat()
    handle, temporary = tempfile.mkstemp(prefix=destination.name + '.', dir=destination.parent)
    os.close(handle)
    count = 0
    try:
        with sqlite3.connect('file:' + str(source) + '?mode=ro', uri=True) as original, sqlite3.connect(temporary) as index:
            original.row_factory = sqlite3.Row
            index.executescript("""
                PRAGMA journal_mode=OFF;
                CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE entries (id INTEGER PRIMARY KEY, word TEXT NOT NULL, chinese TEXT NOT NULL, senses TEXT NOT NULL, frequency INTEGER NOT NULL);
                CREATE VIRTUAL TABLE terms USING fts5(tokens, content='', detail=none);
            """)
            for row in original.execute('SELECT * FROM stardict'):
                word = row['word'].strip()
                if not re.fullmatch(r"[a-z][a-z' -]{0,39}", word, re.I): continue
                translated = to_word(row)
                meanings = [t['cn'] for t in translated['trans']]
                chinese = re.sub(r'\s+', '', '；'.join(meanings))
                tokens = chinese_tokens(chinese)
                if not tokens: continue
                senses = []
                for meaning in meanings:
                    cleaned = re.sub(r'\[[^\]]*\]|【[^】]*】', '', meaning)
                    senses.extend(re.sub(r'\s+', '', part).strip('。.!！') for part in re.split(r'[,，;；\n]', cleaned))
                values = dict(row)
                ranks = [values.get(key) for key in ['frq', 'bnc'] if isinstance(values.get(key), int) and values[key] > 0]
                index.execute('INSERT INTO entries VALUES (?,?,?,?,?)', (row['id'], word, chinese, '|' + '|'.join(senses) + '|', min(ranks) if ranks else 1000000000))
                index.execute('INSERT INTO terms(rowid,tokens) VALUES (?,?)', (row['id'], ' '.join(tokens)))
                count += 1
            index.execute("INSERT INTO terms(terms) VALUES ('optimize')")
            index.executemany('INSERT INTO meta VALUES (?,?)', [('version','1'), ('source_size',str(stat.st_size)), ('source_modified',str(stat.st_mtime_ns)), ('entries',str(count))])
        if (source.stat().st_mtime_ns, source.stat().st_size) != (stat.st_mtime_ns, stat.st_size):
            raise ValueError('Source dictionary changed during indexing; retry')
        os.chmod(temporary, 0o644)
        os.replace(temporary, destination)
        return {'entries': count, 'bytes': destination.stat().st_size}
    finally:
        Path(temporary).unlink(missing_ok=True)


def search_chinese(query, limit=15):
    path = Path(ECDICT_DB)
    index = reverse_index_path()
    if not path.is_file() or not index.is_file(): raise FileNotFoundError('Chinese dictionary index not installed')
    source_stat, index_stat = path.stat(), index.stat()
    parts = tuple(query.split())
    return copy.deepcopy(list(_search_chinese(str(path.resolve()), source_stat.st_mtime_ns, source_stat.st_size,
        str(index.resolve()), index_stat.st_mtime_ns, index_stat.st_size, parts, max(1, min(30, limit)))))


@functools.lru_cache(maxsize=256)
def _search_chinese(path, modified, size, index_path, index_modified, index_size, parts, limit):
    # Only adjacent bigrams are needed for phrases; exact containment removes false matches.
    tokens = sorted({part if len(part) == 1 else part[i:i+2] for part in parts for i in range(max(1, len(part)-1))})
    match = ' AND '.join('"' + token + '"' for token in tokens)
    with sqlite3.connect('file:' + index_path + '?mode=ro', uri=True, timeout=5) as db:
        db.execute('PRAGMA query_only=ON')
        meta = dict(db.execute('SELECT key,value FROM meta'))
        if meta.get('version') != '1' or meta.get('source_size') != str(size) or meta.get('source_modified') != str(modified):
            raise FileNotFoundError('Chinese dictionary index needs rebuilding')
        condition = ' AND '.join('instr(e.chinese,?)>0' for _ in parts)
        ids = [row[0] for row in db.execute('SELECT e.id FROM terms JOIN entries e ON e.id=terms.rowid WHERE terms MATCH ? AND ' + condition +
            ' ORDER BY (instr(e.senses,?)>0) DESC,e.frequency,length(e.word),e.word COLLATE NOCASE LIMIT ?',
            (match, *parts, '|' + ''.join(parts) + '|', limit))]
    if not ids: return ()
    with sqlite3.connect('file:' + path + '?mode=ro', uri=True, timeout=5) as db:
        db.row_factory = sqlite3.Row
        rows = {r['id']:r for r in db.execute('SELECT * FROM stardict WHERE id IN (' + ','.join('?' for _ in ids) + ')', ids)}
        return tuple(to_word(rows[ident]) for ident in ids if ident in rows)
