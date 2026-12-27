import { englishSearchHistory, isEnglishSearchTerm, SEARCH_HISTORY_LIMIT } from './search-history.ts'
type Options = {
  active: () => boolean
  initial: unknown
  meta?: { pending?: unknown; migrated?: boolean }
  request: (method: string, data?: unknown) => Promise<{ words: string[] }>
  publish: (words: string[]) => void
  persist: (words: string[], meta: { pending: string[]; migrated: boolean }) => void
  error: (message: string) => void
}
export function createSearchHistorySync(options: Options) {
  let words = englishSearchHistory(options.initial)
  let migrated = options.meta?.migrated === true
  const legacy = migrated ? [] : [...words]
  let sequence = 0, alive = true, loaded = false, durable = false
  let pending = englishSearchHistory(options.meta?.pending).reverse().map(word => ({ word, version: ++sequence })).reverse()
  let running: Promise<void> | null = null
  const active = () => alive && options.active()
  function publish(remote: unknown) {
    if (!active()) return
    words = englishSearchHistory([...pending.map(event => event.word), ...englishSearchHistory(remote)])
    options.publish(words)
    try { options.persist(words, { pending: pending.map(event => event.word), migrated }); durable = true } catch { durable = false }
  }
  async function flush(refresh: boolean) {
    try {
      options.error('')
      if (!loaded || refresh) {
        const remote = await options.request('GET')
        if (!active()) return
        publish([...remote.words, ...(migrated ? [] : legacy)])
        loaded = true
      }
      if (!migrated) {
        const remote = legacy.length ? await options.request('POST', { importWords: legacy }) : { words }
        if (!active()) return
        migrated = true
        publish(remote.words)
      }
      while (active() && pending.length) {
        // Replay oldest first; a newer tap on the same word must not be lost.
        const event = pending[pending.length - 1]
        const remote = await options.request('POST', { word: event.word })
        if (!active()) return
        pending = pending.filter(item => item.version !== event.version)
        publish(remote.words)
      }
    } catch {
      if (active()) options.error(durable ? '最近查询暂未同步，已保留本机记录，可点击重试。' : '最近查询暂未同步，请保持本页并点击重试。')
    }
  }
  function sync(refresh = false) {
    if (!active()) return Promise.resolve()
    if (!running) running = flush(refresh).finally(() => { running = null })
    return running
  }
  publish(words)
  return {
    sync,
    record(word: string) {
      if (!active() || !isEnglishSearchTerm(word)) return
      word = word.trim().toLowerCase()
      pending = [{ word, version: ++sequence }, ...pending.filter(item => item.word !== word)].slice(0, SEARCH_HISTORY_LIMIT)
      publish([word, ...words])
      void sync()
    },
    dispose() { alive = false },
  }
}
