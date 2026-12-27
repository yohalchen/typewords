import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'
const source = readFileSync(new URL('../app/core/stores/base.ts', import.meta.url), 'utf8').replace(/^import .*\n/gm, '')
const stubs = `const defineStore=(_,options)=>options;const shallowReactive=x=>x;const DictId={};const getDefaultDict=(v={})=>({id:'',articles:[],statistics:[],lastLearnIndex:0,...v});const isSameDictResource=(a,b)=>String(a.id)===String(b.id);`
const code = ts.transpileModule(stubs + source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ESNext } }).outputText
const { useBaseStore } = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'))
const makeBook = (id, extra={}) => ({ id, enName:'nce'+id, name:'Book '+id, cover:'/cover-'+id+'.jpg', url:id+'.json', articles:[{id:'a'},{id:'b'}], length:2, lastLearnIndex:0, statistics:[], ...extra })
function harness(books=[]) {
 const saved=[]
 const store={article:{bookList:[{id:'favorites',system:true,articles:[]} ,...books],studyIndex:-1},...useBaseStore.actions,persistStudySelection:async()=>saved.push(structuredClone(store.article))}
 return {store,saved}
}
test('opening a loaded recommended book selects its cover and durably records the selection',async()=>{
 const {store,saved}=harness()
 await store.changeBook(makeBook('246'))
 assert.equal(store.article.studyIndex,1)
 assert.equal(store.article.bookList[1].cover,'/cover-246.jpg')
 assert.equal(saved[0].bookList[saved[0].studyIndex].id,'246')
})
test('reopening or changing a book preserves prior chapter progress and study statistics',async()=>{
 const previous=makeBook('246',{lastLearnIndex:1,statistics:[{spend:90}]})
 const {store}=harness([previous,makeBook('247')])
 await store.changeBook(makeBook('246',{cover:'/updated-cover.jpg'}))
 assert.equal(store.article.bookList.length,3)
 assert.equal(store.article.bookList[1].lastLearnIndex,1)
 assert.deepEqual(store.article.bookList[1].statistics,[{spend:90}])
 assert.equal(store.article.bookList[1].cover,'/updated-cover.jpg')
 assert.deepEqual(store.article.bookList[2].articles,[])
 await store.changeBook(makeBook('247'))
 assert.equal(store.article.studyIndex,2)
 assert.equal(store.article.bookList[1].lastLearnIndex,1)
})
test('continuing the selected store book does not erase its own chapter contents',async()=>{
 const {store,saved}=harness([makeBook('246')])
 await store.changeBook(store.article.bookList[1])
 assert.equal(store.article.bookList[1].articles.length,2)
 assert.equal(saved[0].bookList[1].articles.length,2)
})
