import { currentAccount, privateApi } from './account'
export type ReadingProgress = { article_id: string; chapter_index: number }
// Serialize rapid chapter changes so a slower earlier request cannot overwrite the latest one.
const writes = new Map<string, Promise<unknown>>()
export async function loadReadingProgress(book: string): Promise<ReadingProgress | null> {
  const owner = currentAccount.value?.id
  await writes.get(`${owner}:${book}`)
  if (owner !== currentAccount.value?.id) throw new Error('登录账号已改变，请重新打开书籍')
  const result = await privateApi(`reading-progress?book=${encodeURIComponent(book)}`)
  if (owner !== currentAccount.value?.id) throw new Error('登录账号已改变，请重新打开书籍')
  return result.progress
}
export function readingChapterIndex(
  articles: { id: string | number }[],
  progress: ReadingProgress | null,
  fallback = 0
) {
  if (!articles.length) return -1
  const byId = progress ? articles.findIndex(a => String(a.id) === progress.article_id) : -1
  return byId >= 0 ? byId : Math.min(articles.length - 1, Math.max(0, progress?.chapter_index ?? fallback))
}
export function saveReadingProgress(book: string, article: string, index: number) {
  const owner = currentAccount.value?.id
  const key = `${owner}:${book}`
  const request = (writes.get(key) || Promise.resolve())
    .catch(() => {})
    .then(async () => {
      if (!owner || owner !== currentAccount.value?.id) throw new Error('登录账号已改变，请重新打开书籍')
      return privateApi('reading-progress', 'PUT', { book, article, index })
    })
  writes.set(key, request)
  void request
    .finally(() => {
      if (writes.get(key) === request) writes.delete(key)
    })
    .catch(() => {})
  return request
}
