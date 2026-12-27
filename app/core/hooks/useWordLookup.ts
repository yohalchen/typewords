import { reactive } from 'vue'
import type { Word } from '../types'
import { resolveWordLookup, stripWordPunctuation } from '../utils/wordLookup.ts'

export const wordLookupState = reactive({
  visible: false,
  loading: false,
  notFound: false,
  error: '',
  queryWord: '',
  data: null as Word | null,
  x: 0,
  y: 0,
})

function updatePosition(target: HTMLElement) {
  const rect = target.getBoundingClientRect()
  wordLookupState.x = rect.left + rect.width / 2
  wordLookupState.y = rect.bottom + 8
}

let requestId = 0
async function fetchWordData(rawWord: string, id: number) {
  try {
    const result = await resolveWordLookup(rawWord)
    if (id !== requestId) return
    wordLookupState.queryWord = result.query
    wordLookupState.data = result.data
    wordLookupState.notFound = !result.data
  } catch (error) {
    if (id !== requestId) return
    wordLookupState.error = error instanceof Error ? error.message : '查词失败，请重试'
  } finally {
    if (id === requestId) wordLookupState.loading = false
  }
}

export function closeWordLookup() {
  requestId++
  wordLookupState.visible = false
}

export async function retryWordLookup() {
  const id = ++requestId
  wordLookupState.error = ''
  wordLookupState.loading = true
  await fetchWordData(wordLookupState.queryWord, id)
}

export async function lookupWord(e: MouseEvent, rawWord: string, playAudio?: (word: string) => void) {
  e.stopPropagation()
  const target = e.currentTarget as HTMLElement | null
  if (!target) return

  const id = ++requestId
  updatePosition(target)
  wordLookupState.queryWord = rawWord.trim()
  wordLookupState.error = ''
  wordLookupState.visible = true
  wordLookupState.loading = true
  wordLookupState.notFound = false
  wordLookupState.data = null

  const stripped = stripWordPunctuation(rawWord)
  if (stripped) {
    playAudio?.(stripped)
  }

  await fetchWordData(rawWord, id)
  if (id === requestId && wordLookupState.visible && target.isConnected) {
    updatePosition(target)
  }
}

export function useWordLookup() {
  return {
    state: wordLookupState,
    lookupWord,
    close: closeWordLookup,
  }
}
