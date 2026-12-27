import test from 'node:test'
import assert from 'node:assert/strict'
import {
  buildMemoryQueue,
  resolveMemorySource,
  rateMemoryCard,
  localDay,
  memoryRatingDelay,
  pendingMemoryReviews,
} from '../app/core/utils/memorize.ts'
const now = new Date(2026, 10, 2, 12).getTime()
const word = text => ({ word: text })
test('due reviews precede new words and reviews do not consume the daily new quota', () => {
  const cards = {
    old: { due: now - 1, firstStudied: '2026-11-01' },
    today: { due: now + 100, firstStudied: localDay(new Date(now)) },
  }
  assert.deepEqual(
    buildMemoryQueue(['new', 'old', 'today', 'other'].map(word), cards, 2, now).map(x => x.word),
    ['old', 'new']
  )
})
test('reloading does not exceed the new quota; duplicate spellings count only once', () => {
  const cards = { learned: { due: now + 100, firstStudied: localDay(new Date(now)) } }
  assert.equal(buildMemoryQueue([word('a')], cards, 1, now).length, 0)
  assert.deepEqual(
    buildMemoryQueue(['a', 'A', 'b'].map(word), {}, 3, now).map(x => x.word),
    ['a', 'b']
  )
})
test('forgotten words return sooner; subsequent reviews retain the first learning day', () => {
  const first = rateMemoryCard(undefined, 'know', now)
  assert.equal(first.due, now + 86400000)
  const later = rateMemoryCard(first, 'forgot', now + 86400000)
  assert.equal(later.due, now + 86400000 + 60000)
  assert.equal(later.firstStudied, first.firstStudied)
  assert.equal(rateMemoryCard(first, 'fuzzy', now).due, now + 600000)
  assert.ok(rateMemoryCard(first, 'know', now + 86400000).interval > first.interval)
})

test('collected definitions take precedence and ordinary words such as constructor stay learnable', () => {
  const collected = { word: 'across', trans: [{ cn: '收藏释义' }] }
  const dictionary = { word: 'across', trans: [{ cn: '词库释义' }] }
  const queue = buildMemoryQueue([collected, dictionary, word('constructor')], {}, 20, now)
  assert.equal(queue[0].trans[0].cn, '收藏释义')
  assert.equal(queue[1].word, 'constructor')
})
test('a growing saved word list is not truncated by the daily plan', () => {
  const saved = ['one', 'two', 'three', 'four', 'five'].map(word)
  const first = buildMemoryQueue(saved, {}, 2, now)
  assert.equal(first.length, 2)
  const cards = Object.fromEntries(first.map(w => [w.word, rateMemoryCard(undefined, 'know', now)]))
  assert.equal(saved.length, 5)
  assert.equal(buildMemoryQueue(saved, cards, 2, now).length, 0)
  const next = buildMemoryQueue(saved, cards, 2, now + 86400000).filter(w => !cards[w.word])
  assert.deepEqual(
    next.map(w => w.word),
    ['three', 'four']
  )
})

test('known words are never retired; seven stages end at recurring 90-day reviews', () => {
  let card
  let time = now
  for (const days of [1, 3, 7, 14, 30, 60, 90, 90, 90]) {
    card = rateMemoryCard(card, 'know', time)
    assert.equal(card.interval, days)
    assert.equal(card.due, time + days * 86400000)
    time = card.due
  }
  assert.equal(card.firstStudied, localDay(new Date(now)))
})
test('a forgotten mature word needs two short checks then restarts at one day', () => {
  const mature = { ...rateMemoryCard(undefined, 'know', now), interval: 60, stage: 5 }
  const failed = rateMemoryCard(mature, 'forgot', now + 86400000)
  assert.equal(failed.due, now + 86400000 + 60000)
  const firstRecall = rateMemoryCard(failed, 'know', failed.due)
  assert.equal(firstRecall.interval, 0)
  assert.equal(firstRecall.relearning, 'confirm')
  assert.equal(firstRecall.due, failed.due + 600000)
  const confirmed = rateMemoryCard(firstRecall, 'know', firstRecall.due)
  assert.equal(confirmed.interval, 1)
  assert.equal(confirmed.relearning, undefined)
  const fuzzy = rateMemoryCard(mature, 'fuzzy', now)
  assert.equal(rateMemoryCard(fuzzy, 'know', fuzzy.due).interval, 1)
  assert.equal(rateMemoryCard(firstRecall, 'forgot', firstRecall.due).relearning, 'retry')
})
test('same-day repetition cannot accelerate long-term review intervals', () => {
  const first = rateMemoryCard(undefined, 'know', now)
  assert.equal(rateMemoryCard(first, 'know', now + 10000).interval, 1)
  assert.equal(memoryRatingDelay(first, 'know', now), '1 天后')
  const forgot = rateMemoryCard(first, 'forgot', now)
  assert.equal(memoryRatingDelay(forgot, 'know', now), '10 分钟后')
})
test('legacy cards retain learning history and infer a conservative review stage', () => {
  const legacy = { due: now, interval: 5, repetitions: 10, firstStudied: '2026-10-01', lastStudied: '2026-11-01' }
  const next = rateMemoryCard(legacy, 'know', now)
  assert.equal(next.interval, 7)
  assert.equal(next.firstStudied, legacy.firstStudied)
  assert.equal(next.repetitions, 11)
  assert.equal(legacy.interval, 5)
})
test('pending short reviews prevent false completion and survive reloading', () => {
  const saved = JSON.parse(
    JSON.stringify({ a: rateMemoryCard(undefined, 'forgot', now), b: rateMemoryCard(undefined, 'fuzzy', now) })
  )
  assert.equal(buildMemoryQueue(['a', 'b'].map(word), saved, 1, now).length, 0)
  assert.deepEqual(pendingMemoryReviews(['a', 'b'].map(word), saved, now), {
    relearning: 2,
    nextDue: now + 60000,
    nextRetry: now + 60000,
  })
  assert.deepEqual(
    buildMemoryQueue(['a', 'b'].map(word), saved, 1, now + 60000).map(w => w.word),
    ['a']
  )
  assert.equal(pendingMemoryReviews([word('removed')], saved, now).relearning, 0)
  const confirmed = { a: rateMemoryCard(undefined, 'know', now) }
  assert.equal(pendingMemoryReviews([word('a')], confirmed, now).relearning, 0)
  assert.equal(pendingMemoryReviews([word('a')], confirmed, now).nextDue, now + 86400000)
})

test('only an explicit valid dictionary choice can add dictionary words to memory', () => {
  const base = { dailyLimit: 20, dictionaries: {} }
  assert.equal(resolveMemorySource(base, ['1001']), '__collected__')
  assert.equal(resolveMemorySource({ ...base, selectedId: '1001', planConfigured: true }, ['1001']), '__collected__')
  assert.equal(resolveMemorySource({ ...base, selectedId: '1001', sourceChosen: true }, ['1001']), '1001')
  assert.equal(resolveMemorySource({ ...base, selectedId: 'deleted', sourceChosen: true }, ['1001']), '__collected__')
  assert.deepEqual(buildMemoryQueue([], { old: { due: now - 1 } }, 20, now), [])
})
