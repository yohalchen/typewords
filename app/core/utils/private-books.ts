import { shallowRef } from 'vue'
import { privateApi, currentAccount } from './account'
import { getDefaultArticle, getDefaultDict } from '@/core/types/func'
import { DictType } from '@/core/types/enum'
import type { Dict } from '@/core/types'
import { copyBookSnapshot, mergePrivateBookSnapshots, samePrivateBooks } from './private-book-merge'
let revision: number | null = null
let baseline: Dict[] = []
let seenBaseline: Dict[] = []
let baselineOwner: number | null = null
let needsRefresh = false
let queue: Promise<unknown> = Promise.resolve()
export const privateBooksSyncNotice = shallowRef({ state: 'idle', message: '' })
export let booksSyncPaused = false
export function pauseBooksSync(value: boolean) {
  booksSyncPaused = value
}
function serial<T>(work: () => Promise<T>): Promise<T> {
  const result = queue.then(work, work)
  queue = result.catch(() => {})
  return result
}
function assertOwner(owner: number) {
  if (currentAccount.value?.id !== owner || !currentAccount.value?.email_verified || booksSyncPaused)
    throw new Error('登录账号已改变，请重新登录后同步')
}
function prepareOwner(owner: number) {
  assertOwner(owner)
  if (baselineOwner !== owner) {
    baselineOwner = owner
    baseline = []
    seenBaseline = []
    revision = null
  }
}
export function compactBooks(books: Dict[]) {
  return books
    .filter(b => b.custom && !b.system)
    .map(b => ({ ...b, words: [], articles: b.articles.map(a => ({ ...a, sections: [] })) }))
}
function normalizeBooks(books: Dict[]): Dict[] {
  return books.map(raw =>
    getDefaultDict({
      ...raw,
      type: DictType.article,
      articles: raw.articles.map(a => getDefaultArticle({ ...a, sections: [] })),
    })
  )
}
async function readRemote(owner: number) {
  assertOwner(owner)
  const result = await privateApi('books')
  assertOwner(owner)
  revision = result.updated
  needsRefresh = false
  baseline = copyBookSnapshot(compactBooks(normalizeBooks(result.backup?.books || [])))
  return copyBookSnapshot(baseline)
}
export async function loadPrivateBooks() {
  const owner = currentAccount.value?.id
  if (!owner) throw new Error('请先登录')
  return serial(async () => {
    prepareOwner(owner)
    const books = await readRemote(owner)
    seenBaseline = copyBookSnapshot(books)
    return books
  })
}
export type PrivateBooksSaveResult = { books: Dict[]; submitted: Dict[]; refreshed: boolean; owner: number }
export async function savePrivateBooks(
  books: Dict[],
  onUploadProgress?: (loaded: number, total: number) => void,
  forceRefresh = false
): Promise<PrivateBooksSaveResult | undefined> {
  const owner = currentAccount.value?.id
  if (!owner || !currentAccount.value?.email_verified || booksSyncPaused) return
  prepareOwner(owner)
  const submitted = copyBookSnapshot(compactBooks(books))
  const ancestor = copyBookSnapshot(seenBaseline)
  const previousRevision = revision
  return serial(async () => {
    assertOwner(owner)
    let refreshed = previousRevision !== revision
    let merged = mergePrivateBookSnapshots(ancestor, submitted, baseline)
    try {
      if (forceRefresh || needsRefresh) {
        await readRemote(owner)
        refreshed = true
        merged = mergePrivateBookSnapshots(ancestor, submitted, baseline)
      }
      for (let retry = 0; retry < 3; retry++) {
        if (samePrivateBooks(merged.books, baseline)) {
          privateBooksSyncNotice.value = { state: 'idle', message: '' }
          return { books: copyBookSnapshot(baseline), submitted, refreshed, owner }
        }
        try {
          const result = await privateApi(
            'books',
            'PUT',
            { books: merged.books, expectedUpdated: revision },
            onUploadProgress
          )
          assertOwner(owner)
          revision = result.updated
          baseline = copyBookSnapshot(merged.books)
          if (refreshed) await readRemote(owner)
          privateBooksSyncNotice.value = merged.copies
            ? { state: 'info', message: '已自动同步；两边同时修改的内容已保留为“本机修改副本”。' }
            : { state: 'idle', message: '' }
          return { books: copyBookSnapshot(baseline), submitted, refreshed, owner }
        } catch (error) {
          if ((error as { status?: number }).status !== 409) throw error
          privateBooksSyncNotice.value = { state: 'refreshing', message: '正在自动获取云端更新并同步…' }
          const latest = await readRemote(owner)
          refreshed = true
          merged = mergePrivateBookSnapshots(ancestor, submitted, latest)
        }
      }
      throw new Error('其他设备仍在更新，暂未完成同步；本机修改已保留，请稍后重试同步。')
    } catch (error) {
      if (currentAccount.value?.id === owner && !booksSyncPaused) {
        baseline = ancestor
        revision = previousRevision
        needsRefresh = true
        privateBooksSyncNotice.value = {
          state: 'error',
          message: error instanceof Error ? error.message : '暂未同步，本机修改已保留。',
        }
      }
      throw error
    }
  })
}
// Apply cloud refresh without discarding edits made while a request was in flight.
export function applyPrivateBooksSave(
  source: { bookList: Dict[]; studyIndex: number },
  result?: PrivateBooksSaveResult
) {
  if (!result || result.owner !== currentAccount.value?.id) return
  seenBaseline = copyBookSnapshot(result.books)
  const current = compactBooks(source.bookList)
  const reconciled = mergePrivateBookSnapshots(result.submitted, current, result.books).books
  if (samePrivateBooks(current, reconciled, false)) return
  const selected = source.bookList[source.studyIndex]?.id
  source.bookList = [...source.bookList.filter(b => !b.custom || b.system), ...normalizeBooks(reconciled)]
  source.studyIndex = source.bookList.findIndex(b => String(b.id) === String(selected))
}
// Import persists to the current account before displaying success.
export async function addPrivateBook(book: Dict, onUploadProgress?: (loaded: number, total: number) => void) {
  const owner = currentAccount.value?.id
  if (!owner || !currentAccount.value?.email_verified || booksSyncPaused)
    throw new Error('登录状态已失效，请重新登录后导入')
  const latest = await loadPrivateBooks()
  assertOwner(owner)
  await savePrivateBooks([...latest.filter(b => b.id !== book.id), book], onUploadProgress)
  return await loadPrivateBooks()
}
export async function savePrivateBookMetadata(
  bookId: string | number,
  metadata: { name: string; description: string; cover?: string }
) {
  const owner = currentAccount.value?.id
  if (!owner) throw new Error('请先登录')
  return serial(async () => {
    prepareOwner(owner)
    const result = await privateApi('book-metadata', 'PUT', { book_id: String(bookId), ...metadata })
    assertOwner(owner)
    revision = result.updated
    needsRefresh = true
    const saved = normalizeBooks([result.book])[0]
    baseline = [...baseline.filter(b => String(b.id) !== String(saved.id)), ...compactBooks([saved])]
    seenBaseline = [...seenBaseline.filter(b => String(b.id) !== String(saved.id)), ...compactBooks([saved])]
    return saved
  })
}
