import test from 'node:test'
import assert from 'node:assert/strict'
import { prepareBookCover } from '../app/core/utils/book-cover.ts'
const png=Uint8Array.from(Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jT1sAAAAASUVORK5CYII=','base64'))
test('manual cover rejects empty, oversized and non-raster files before decoding',async()=>{
 await assert.rejects(prepareBookCover(new File([], 'empty.png')),/非空/)
 await assert.rejects(prepareBookCover({size:11*1024*1024}),/10 MB/)
 await assert.rejects(prepareBookCover(new File(['<svg/>'],'spoof.jpg',{type:'image/jpeg'})),/JPG、PNG、WebP/)
})
test('manual cover normalizes dimensions and releases the temporary object URL',async()=>{
 const previousImage=globalThis.Image,previousDocument=globalThis.document,previousRevoke=URL.revokeObjectURL
 const revoked=[],canvas={getContext:()=>({fillRect(){},drawImage(){}}),toDataURL:()=> 'data:image/jpeg;base64,normalized'}
 globalThis.Image=class {naturalWidth=1200;naturalHeight=1800;set src(value){queueMicrotask(()=>this.onload())}}
 globalThis.document={createElement:()=>canvas};URL.revokeObjectURL=url=>revoked.push(url)
 try{
  assert.equal(await prepareBookCover(new File([png],'cover.png',{type:'image/png'})),'data:image/jpeg;base64,normalized')
  assert.equal(canvas.width,360);assert.equal(canvas.height,540);assert.equal(revoked.length,1)
  globalThis.Image=class {set src(value){queueMicrotask(()=>this.onerror())}}
  await assert.rejects(prepareBookCover(new File([png],'broken.png')),/无法读取/)
  assert.equal(revoked.length,2)
 }finally{globalThis.Image=previousImage;globalThis.document=previousDocument;URL.revokeObjectURL=previousRevoke}
})
