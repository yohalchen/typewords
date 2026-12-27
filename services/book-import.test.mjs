import test from 'node:test'
import assert from 'node:assert/strict'
import { splitText, importBook, epubCoverCandidates } from '../app/core/utils/book-import.ts'

test('TXT detects English and Chinese chapter headings without losing prose', () => {
  const result = splitText('\uFEFFPreface\r\nBefore the story.\r\nChapter 1 Start\r\nHello world.\r\n第二章 继续\r\nKeep learning.', 'Example')
  assert.deepEqual(result.map(c => c.title), ['Preface', 'Chapter 1 Start', '第二章 继续'])
  assert.deepEqual(result.map(c => c.text), ['Before the story.', 'Hello world.', 'Keep learning.'])
})
test('long unbroken books split into bounded practice chapters with no lost characters', () => {
  const content = 'a'.repeat(21000)
  const chunks = splitText(content, 'Long book')
  assert.ok(chunks.every(c => c.text.length <= 6000))
  assert.equal(chunks.map(c => c.text).join(''), content)
})
test('empty and oversized text is rejected', () => {
  assert.deepEqual(splitText(' \r\n ', 'Empty'), [])
  assert.throws(() => splitText('a'.repeat(12 * 1024 * 1024 + 1), 'Huge'), /过长/)
})
test('TXT import preserves file title and validates file type, contents, encoding and size', async () => {
  const result = await importBook(new File(['Chapter 1\nHello.'], 'Example.TXT'))
  assert.equal(result.name, 'Example'); assert.equal(result.chapters.length, 1)
  await assert.rejects(importBook(new File(['x'], 'wrong.pdf')), /TXT 或 EPUB/)
  await assert.rejects(importBook(new File([], 'empty.txt')), /非空/)
  await assert.rejects(importBook(new File([new Uint8Array([0xff, 0xff])], 'bad.txt')), /编码/)
  await assert.rejects(importBook({ name: 'huge.txt', size: 21 * 1024 * 1024 }), /20 MB/)
})

test('TXT parsing reports monotonic progress to completion', async () => {
  const updates = []
  const result = await importBook(new File(['Chapter 1\nHello world.'], 'progress.txt'), 'utf-8', p => updates.push(p))
  assert.equal(result.chapters.length, 1)
  assert.equal(updates[0].percent, 0)
  assert.equal(updates.at(-1).percent, 100)
  assert.ok(updates.every((p, i) => !i || p.percent >= updates[i-1].percent))
})
test('a selected package component gives an actionable folder instruction', async () => {
  await assert.rejects(importBook(new File(['application/epub+zip'], 'mimetype')), error => {
    assert.match(error.message, /mimetype/)
    assert.match(error.message, /选择 EPUB 文件夹/)
    return true
  })
})
test('empty or unrelated directory selections are rejected explicitly', async () => {
  await assert.rejects(importBook([]), /EPUB 文件夹/)
  await assert.rejects(importBook([new File(['x'], 'content.opf')]), /EPUB 文件夹/)
})

test('EPUB 3 cover-image and EPUB 2 meta cover resolve without guessing arbitrary chapter images', () => {
 const element = attrs => ({ getAttribute: key => attrs[key] ?? null })
 const document = nodes => ({ getElementsByTagNameNS: (_, tag) => nodes[tag] || [] })
 const opf=document({ item:[element({id:'old-cover',href:'images/legacy.jpg','media-type':'image/jpeg'}),element({id:'new-image',href:'images/front.png',properties:'cover-image','media-type':'image/png'}),element({id:'chapter-picture',href:'illustration.jpg','media-type':'image/jpeg'})], meta:[element({name:'cover',content:'old-cover'})], reference:[element({type:'cover',href:'cover.xhtml'})] })
 assert.deepEqual(epubCoverCandidates(opf),['images/front.png','images/legacy.jpg','cover.xhtml'])
 assert.deepEqual(epubCoverCandidates(document({item:[element({id:'random',href:'random.jpg','media-type':'image/jpeg'})]})),[])
})
