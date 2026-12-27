import test from 'node:test'
import assert from 'node:assert/strict'
import { createDictionarySearch } from '../app/core/utils/dictionary-search.ts'
import { applyBookCoverViews } from '../app/core/utils/book-cover-sync.ts'
test('duplicate submitted/debounced searches share one request and reuse normalized results',async()=>{
 let calls=0,resolve
 const search=createDictionarySearch(async q=>{calls++;assert.equal(q,'laptop');return await new Promise(r=>resolve=r)})
 const first=search(' Laptop '),second=search('laptop')
 assert.equal(first,second);assert.equal(calls,1)
 resolve([{word:'laptop'}]);assert.deepEqual(await first,[{word:'laptop'}])
 await search('LAPTOP');assert.equal(calls,1)
})
test('failed searches can retry and the result cache is bounded',async()=>{
 let calls=0
 const search=createDictionarySearch(async q=>{calls++;if(calls===1)throw Error('offline');return [{word:q}]})
 await assert.rejects(search('hello'),/offline/);await search('hello');assert.equal(calls,2)
 for(let i=0;i<51;i++)await search('word'+i)
 await search('hello');assert.equal(calls,54)
})
test('shelf and weekly selection share the latest manual cover; late responses cannot undo it',()=>{
 const selected={id:'custom-dict-test',cover:'/api/book-cover?book=test&v=10'}
 const books=[selected],weekly=books[0]
 applyBookCoverViews(books,{'custom-dict-test':{cover:'/api/book-cover?book=test&v=20',coverSource:'手动上传封面',coverManual:true}})
 assert.equal(weekly.cover,books[0].cover);assert.equal(weekly.coverManual,true)
 applyBookCoverViews(books,{'custom-dict-test':{cover:'/api/book-cover?book=test&v=15',coverSource:'旧封面'}})
 assert.equal(weekly.cover,'/api/book-cover?book=test&v=20');assert.equal(weekly.coverManual,true)
 applyBookCoverViews(books,{})
 assert.equal(weekly.cover,'/api/book-cover?book=test&v=20')
})
