import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
const load = path => JSON.parse(readFileSync(new URL('../public/' + path, import.meta.url), 'utf8'))
test('all 11 converted ECDICT lists are selectable and have accurate lengths', () => {
  const catalog = load('list/word.json'), derived = load('list/ecdict-dictionaries.json')
  assert.equal(derived.length, 11)
  assert.equal(new Set(catalog.map(b => b.id)).size, catalog.length)
  for (const book of derived) {
    assert.ok(catalog.some(b => b.id === book.id))
    const words = load('dicts/en/word/' + book.url)
    assert.equal(words.length, book.length)
    assert.equal(new Set(words.map(w => w.word.toLowerCase())).size, words.length)
    assert.ok(words.length > 0 && words.length <= 10000)
    for (const word of words) {
      assert.ok(word.word.trim() && word.trans.length)
      assert.equal(typeof word.phonetic0, 'string')
      for (const key of ['sentences','phrases','synos','etymology']) assert.ok(Array.isArray(word[key]))
    }
  }
  assert.equal(load('list/ecdict-sources.json').database_entries, 3402564)
})
test('starter and existing dictionaries remain available without silent selection', () => {
  const catalog = load('list/word.json')
  assert.equal(catalog.find(b => b.id === 1001).length, 3000)
  assert.ok(catalog.some(b => b.id === 1))
  assert.equal(load('list/recommend_word.json')[0].id, 1001)
  assert.match(readFileSync(new URL('../public/licenses/ECDICT-1.0.28-LICENSE.txt', import.meta.url), 'utf8'), /Copyright \(c\) 2017 Linwei/)
})
