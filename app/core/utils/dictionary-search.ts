import type { Word } from '@/core/types'

// Per-page cache: only public dictionary results, never collection/account state.
export function createDictionarySearch(fetchWords: (query: string) => Promise<Word[]>) {
  const cache = new Map<string, Word[]>()
  const pending = new Map<string, Promise<Word[]>>()
  return function searchWords(query: string): Promise<Word[]> {
    const key = query.trim().toLowerCase()
    if (cache.has(key)) return Promise.resolve(cache.get(key)!)
    if (pending.has(key)) return pending.get(key)!
    const request = fetchWords(key)
      .then(words => {
        cache.set(key, words)
        if (cache.size > 50) cache.delete(cache.keys().next().value!)
        return words
      })
      .finally(() => pending.delete(key))
    pending.set(key, request)
    return request
  }
}
