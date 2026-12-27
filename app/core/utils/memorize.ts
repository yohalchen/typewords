import type { Word } from '../types/types'
export type MemoryCard = {
  due: number
  interval: number
  repetitions: number
  firstStudied: string
  lastStudied: string
  // Optional so existing accounts keep their saved progress without a migration.
  stage?: number
  relearning?: 'retry' | 'confirm'
}
export type DictionaryMemory = { cards: Record<string, MemoryCard> }
export type MemoryState = {
  dailyLimit: number
  planConfigured?: boolean
  sourceChosen?: boolean
  selectedId?: string
  dictionaries: Record<string, DictionaryMemory>
}
export function localDay(now = new Date()) {
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
}
export function wordKey(word: Word) {
  return word.word.trim().toLowerCase()
}
export function buildMemoryQueue(words: Word[], cards: Record<string, MemoryCard>, limit: number, now = Date.now()) {
  const day = localDay(new Date(now))
  const freshToday = Object.values(cards).filter(card => card.firstStudied === day).length
  const byWord = new Map<string, Word>()
  for (const word of words) if (!byWord.has(wordKey(word))) byWord.set(wordKey(word), word)
  const unique = [...byWord.values()]
  const due = unique
    .filter(word => Object.hasOwn(cards, wordKey(word)) && cards[wordKey(word)].due <= now)
    .sort((a, b) => cards[wordKey(a)].due - cards[wordKey(b)].due)
  const fresh = unique.filter(word => !Object.hasOwn(cards, wordKey(word))).slice(0, Math.max(0, limit - freshToday))
  return [...due, ...fresh]
}
export type MemoryRating = 'know' | 'fuzzy' | 'forgot'
const REVIEW_DAYS = [1, 3, 7, 14, 30, 60, 90] as const
const DAY = 86400000
const MINUTE = 60000

export function rateMemoryCard(previous: MemoryCard | undefined, rating: MemoryRating, now = Date.now()): MemoryCard {
  const day = localDay(new Date(now))
  // Infer the stage of old cards from their interval, retaining their existing due date until graded.
  const legacyStage = REVIEW_DAYS.reduce(
    (stage, days, index) => (days <= (previous?.interval || 0) ? index : stage),
    -1
  )
  const oldStage = Math.min(REVIEW_DAYS.length - 1, Math.max(0, previous?.stage ?? legacyStage))
  let stage = 0
  let interval = 0
  let delay = MINUTE
  let relearning: MemoryCard['relearning']
  if (rating === 'forgot') {
    relearning = 'retry'
  } else if (rating === 'fuzzy') {
    delay = 10 * MINUTE
    relearning = 'confirm'
  } else if (previous?.relearning === 'retry') {
    // Seeing an answer once is not enough: confirm recall again after ten minutes.
    delay = 10 * MINUTE
    relearning = 'confirm'
  } else {
    const reviewing = previous && previous.interval > 0
    // Multiple same-day taps cannot push a familiar word months into the future.
    stage = reviewing ? Math.min(oldStage + (previous.lastStudied === day ? 0 : 1), REVIEW_DAYS.length - 1) : 0
    interval = REVIEW_DAYS[stage]
    delay = interval * DAY
  }
  return {
    due: now + delay,
    interval,
    stage,
    ...(relearning ? { relearning } : {}),
    repetitions: (previous?.repetitions || 0) + 1,
    firstStudied: previous?.firstStudied || day,
    lastStudied: day,
  }
}

export function memoryRatingDelay(previous: MemoryCard | undefined, rating: MemoryRating, now = Date.now()) {
  const next = rateMemoryCard(previous, rating, now)
  return next.interval ? `${next.interval} 天后` : `${Math.round((next.due - now) / MINUTE)} 分钟后`
}

export function pendingMemoryReviews(words: Word[], cards: Record<string, MemoryCard>, now = Date.now()) {
  const keys = new Set(words.map(wordKey))
  const pending = Object.entries(cards).filter(([key, card]) => keys.has(key) && card.due > now)
  return {
    // Minute-scale retries must be finished before showing today's completion message.
    relearning: pending.filter(([, card]) => card.interval === 0).length,
    nextDue: pending.length ? Math.min(...pending.map(([, card]) => card.due)) : undefined,
    nextRetry: pending
      .filter(([, card]) => card.interval === 0)
      .reduce<number | undefined>((next, [, card]) => Math.min(next ?? Infinity, card.due), undefined),
  }
}

// A daily quota or a legacy default ID does not mean the user chose a dictionary.
export function resolveMemorySource(state: MemoryState, validIds: string[]) {
  return state.sourceChosen === true && state.selectedId && validIds.includes(state.selectedId)
    ? state.selectedId
    : '__collected__'
}
