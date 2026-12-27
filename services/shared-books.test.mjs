import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
const load = path => JSON.parse(readFileSync(new URL('../public/' + path, import.meta.url), 'utf8'))
const counts = [72, 96, 60, 47]
test('all four shared book routes and aliases have correct catalog entries', () => {
  const catalog = load('list/article.json')
  assert.deepEqual(catalog.map(b => b.id), [246,247,248,249])
  assert.deepEqual(catalog.map(b => b.enName), ['nce1','nce2','nce3','nce4'])
  assert.deepEqual(load('list/recommend_article.json'), catalog)
  catalog.forEach((book, i) => { assert.equal(book.length, counts[i]); assert.ok(!book.custom) })
})
test('all 275 shared lessons have text, translations and valid audio or an explicit fallback', () => {
  let missing = 0, total = 0
  for (let n = 1; n <= 4; n++) {
    const lessons = load(`dicts/en/article/NCE_${n}.json`)
    assert.equal(lessons.length, counts[n-1])
    assert.equal(new Set(lessons.map(a => a.id)).size, lessons.length)
    for (const lesson of lessons) {
      total++
      assert.ok(lesson.title && lesson.text.trim() && lesson.textTranslate.trim())
      if (lesson.audioUnavailable) { missing++; assert.equal(lesson.audioSrc, '') }
      else assert.ok(lesson.audioSrc.startsWith('https://files.typewords.cc/sound/article/'))
    }
  }
  assert.equal(total, 275); assert.equal(missing, 2)
})

test('all NCE4 lessons keep a nonempty Chinese translation for every displayed English line', () => {
 const lessons = JSON.parse(readFileSync(new URL('../public/dicts/en/article/NCE_4.json', import.meta.url), 'utf8'))
 for (const lesson of lessons) {
  const original = lesson.text.trim().split('\n\n').filter(Boolean)
  const translated = lesson.textTranslate.split('\n\n')
  assert.equal(translated.length, original.length, lesson.title)
  original.forEach((paragraph,index) => {
   const english=paragraph.trim().split('\n').filter(Boolean)
   const chinese=translated[index].split('\n')
   assert.equal(chinese.length,english.length,`${lesson.title} paragraph ${index}`)
   assert.ok(chinese.every(line=>line.trim()),lesson.title)
  })
 }
})
