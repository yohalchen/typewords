import { privateApi, currentAccount } from './account'
import { get, set } from './private-storage'
import { useBaseStore } from '../stores/base'
import { getDefaultWord } from '../types/func'
import type { Word } from '../types/types'
import { Toast } from '@/base'
const pending = new Set<string>()
export function applyCollectedWords(words: Word[]) {
  const store = useBaseStore()
  store.collectWord.words = words.map(w => getDefaultWord(w))
  store.collectWord.length = words.length
}
export async function syncCollectedWords() {
  const owner = currentAccount.value?.id
  if (!owner) return
  const store = useBaseStore()
  const migrated = await get('memory-collection-migrated-v1')
  if (owner !== currentAccount.value?.id) return
  if (!migrated) {
    const previous = [...store.collectWord.words]
    for (let i = 0; i < previous.length; i += 100) {
      if (owner !== currentAccount.value?.id) return
      await privateApi('memory/collect', 'POST', { words: previous.slice(i, i + 100) })
    }
    if (owner !== currentAccount.value?.id) return
    await set('memory-collection-migrated-v1', true)
  }
  if (owner !== currentAccount.value?.id) return
  const result = await privateApi('memory')
  if (owner === currentAccount.value?.id) applyCollectedWords(result.collectedWords || [])
}
export async function collectForMemory(word: Word, remove = false) {
  const owner = currentAccount.value?.id
  if (!owner) {
    Toast.error('请先登录')
    return
  }
  const key = `${owner}:${word.word.toLowerCase()}`
  if (pending.has(key)) return
  pending.add(key)
  try {
    const result = await privateApi('memory/collect', 'POST', remove ? { remove: word.word } : { word })
    if (owner !== currentAccount.value?.id) return
    const store = useBaseStore()
    const words = store.collectWord.words.filter(w => w.word.toLowerCase() !== word.word.toLowerCase())
    if (!remove) words.unshift(getDefaultWord(result.words?.[0] || word))
    applyCollectedWords(words)
    Toast.success(remove ? '已移出收藏待背' : '已加入背单词')
  } catch (error) {
    Toast.error(error instanceof Error ? error.message : '收藏保存失败，请重试')
  } finally {
    pending.delete(key)
  }
}
