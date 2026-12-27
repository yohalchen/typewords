import type { Dict } from '@/core/types'

const managed = new Set(['cover', 'coverSource', 'coverManual'])
const progress = new Set(['lastLearnIndex', 'complete', 'length'])
export function copyBookSnapshot<T>(value: T): T {
  return JSON.parse(JSON.stringify(value))
}
function stable(value: any, omitManaged = false): string {
  return JSON.stringify(value, (_key, item) => {
    if (!item || Array.isArray(item) || typeof item !== 'object') return item
    return Object.fromEntries(
      Object.keys(item)
        .sort()
        .filter(key => !omitManaged || !managed.has(key))
        .map(key => [key, item[key]])
    )
  })
}
export function samePrivateBooks(a: unknown, b: unknown, omitManaged = true) {
  return stable(a, omitManaged) === stable(b, omitManaged)
}

// Rebase local changes onto the latest account snapshot, keeping remote-only edits.
// Overlapping content edits retain the remote original and a separate local copy.
export function mergePrivateBookSnapshots(base: Dict[], local: Dict[], remote: Dict[]) {
  const copies: Dict[] = []
  let preservedRemote = false
  function mergeValue(b: any, l: any, r: any, conflict: () => void, field = ''): any {
    if (samePrivateBooks(l, b, false)) return r
    if (samePrivateBooks(r, b, false) || samePrivateBooks(l, r, false)) return l
    if (field === 'statistics' && Array.isArray(l) && Array.isArray(r)) {
      const rows = new Map<string, any>()
      for (const entry of [...r, ...l]) {
        const key = `${entry.startDate}:${entry.title || ''}`
        const previous = rows.get(key)
        if (!previous) {
          rows.set(key, entry)
          continue
        }
        const merged = { ...previous, ...entry }
        for (const name of ['spend', 'total', 'new', 'review', 'wrong'])
          merged[name] = Math.max(previous[name] || 0, entry[name] || 0)
        if (previous.segments || entry.segments)
          merged.segments = [
            ...new Map(
              [...(previous.segments || []), ...(entry.segments || [])].map(segment => [
                JSON.stringify(segment),
                segment,
              ])
            ).values(),
          ]
        rows.set(key, merged)
      }
      return [...rows.values()].sort((a, b) => a.startDate - b.startDate)
    }
    if (
      field === 'articles' &&
      [b, l, r].every(
        a =>
          Array.isArray(a) &&
          a.every(item => item?.id !== undefined) &&
          new Set(a.map(item => String(item.id))).size === a.length
      )
    ) {
      return mergeList(b, l, r, conflict)
    }
    if ([b, l, r].every(v => v && typeof v === 'object' && !Array.isArray(v))) {
      const out: Record<string, any> = {}
      for (const key of new Set([...Object.keys(b), ...Object.keys(l), ...Object.keys(r)])) {
        if (field === 'book' && managed.has(key)) {
          if (key in r) out[key] = r[key]
          continue
        }
        const value = mergeValue(b[key], l[key], r[key], conflict, key)
        if (value !== undefined) out[key] = value
      }
      return out
    }
    if (progress.has(field)) return l
    conflict()
    return r
  }
  function mergeList(b: any[], l: any[], r: any[], conflict: () => void) {
    const bm = new Map(b.map(item => [String(item.id), item]))
    const lm = new Map(l.map(item => [String(item.id), item]))
    const rm = new Map(r.map(item => [String(item.id), item]))
    const out: any[] = []
    for (const id of new Set([...rm.keys(), ...lm.keys()])) {
      const before = bm.get(id),
        mine = lm.get(id),
        theirs = rm.get(id)
      if (!mine) {
        if (!before || !samePrivateBooks(before, theirs)) {
          if (before) conflict()
          out.push(theirs)
        }
      } else if (!theirs) {
        if (!before) out.push(mine)
        else if (!samePrivateBooks(before, mine)) conflict()
      } else out.push(mergeValue(before, mine, theirs, conflict))
    }
    return out
  }
  const bm = new Map(base.map(book => [String(book.id), book]))
  const lm = new Map(local.map(book => [String(book.id), book]))
  const rm = new Map(remote.map(book => [String(book.id), book]))
  const books: Dict[] = []
  function preserveLocal(book: Dict) {
    const suffix = '（本机修改副本）'
    copies.push({
      ...copyBookSnapshot(book),
      id: 'custom-dict-' + crypto.randomUUID(),
      name: book.name.slice(0, 120 - suffix.length) + suffix,
    })
  }
  for (const id of new Set([...rm.keys(), ...lm.keys()])) {
    const before = bm.get(id),
      mine = lm.get(id),
      theirs = rm.get(id)
    if (!mine) {
      if (!before || !samePrivateBooks(before, theirs)) {
        books.push(theirs)
        if (before) preservedRemote = true
      }
      continue
    }
    if (!theirs) {
      if (!before) books.push(mine)
      else if (!samePrivateBooks(before, mine)) preserveLocal(mine)
      continue
    }
    let conflict = false
    const merged = mergeValue(
      before,
      mine,
      theirs,
      () => {
        conflict = true
      },
      'book'
    )
    // A poll can already have a newer public version than a pending backup reply.
    const version = (value = '') => Number(new URLSearchParams(value.split('?')[1] || '').get('v')) || 0
    const cover = version(mine.cover) > version(theirs.cover) ? mine : theirs
    const resolved = copyBookSnapshot(merged)
    for (const key of managed) {
      if (key in cover) resolved[key] = (cover as any)[key]
      else delete resolved[key]
    }
    books.push(resolved)
    if (conflict) preserveLocal(mine)
  }
  return { books: copyBookSnapshot([...books, ...copies]), copies: copies.length, preservedRemote }
}
