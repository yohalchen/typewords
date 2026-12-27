import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'
import { mergePrivateBookSnapshots, samePrivateBooks } from '../app/core/utils/private-book-merge.ts'
const clone=value=>JSON.parse(JSON.stringify(value))
const book=(id='a')=>({id:'custom-dict-'+id,name:'Book '+id,custom:true,system:false,words:[],lastLearnIndex:0,statistics:[],cover:'/api/book-cover?v=1',articles:[{id:'chapter-a',title:'Title',text:'Original.',textTranslate:'原文',sections:[]},{id:'chapter-b',title:'Next',text:'Second.',textTranslate:'第二句',sections:[]}]})
let serial=0
async function harness(){
 const source=readFileSync(new URL('../app/core/utils/private-books.ts',import.meta.url),'utf8').replace(/^import .*\n/gm,'')
 const merge=readFileSync(new URL('../app/core/utils/private-book-merge.ts',import.meta.url),'utf8').replace(/^import .*\n/gm,'').replace(/^export /gm,'')
 const funcs=readFileSync(new URL('../app/core/types/func.ts',import.meta.url),'utf8')
 const defaults=funcs.slice(funcs.indexOf('export function getDefaultArticle('),funcs.indexOf('export function getDefaultSentence('))
 const prefix=`export const currentAccount={value:{id:1,email_verified:1}};const shallowRef=value=>({value});const shallowReactive=v=>v;const cloneDeep=v=>JSON.parse(JSON.stringify(v));const nanoid=()=> 'generated';const DictType={word:'word',article:'article'};export const state={books:[],revision:1,puts:[],gets:0,forced:0,offline:false,onGet:null,onPut:null};const dup=v=>JSON.parse(JSON.stringify(v));const privateApi=async(route,method='GET',data)=>{if(state.offline)throw Error('offline');if(method==='GET'){state.gets++;await state.onGet?.();return {backup:{books:dup(state.books)},updated:state.revision}}if(route==='book-metadata'){const b=state.books.find(b=>b.id===data.book_id);b.name=data.name;b.description=data.description;return {book:dup(b),updated:++state.revision}}state.puts.push(dup(data));await state.onPut?.();if(state.forced-->0 || data.expectedUpdated!==state.revision)throw Object.assign(Error('version changed'),{status:409});state.books=dup(data.books);return {updated:++state.revision}};`
 const code=ts.transpileModule(prefix+merge+defaults+source+'\n// '+serial++,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ESNext}}).outputText
 return import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'))
}
test('three-way merge preserves cloud-only books, translations and manual cover alongside local reading progress',()=>{
 const base=[book()],local=clone(base),remote=clone(base)
 local[0].lastLearnIndex=1;local[0].cover='/api/book-cover?v=0'
 remote[0].cover='/api/book-cover?v=2';remote[0].coverManual=true;remote[0].articles[0].textTranslate='云端完成译文';remote.push(book('b'))
 const merged=mergePrivateBookSnapshots(base,local,remote)
 assert.equal(merged.copies,0);assert.equal(merged.books.length,2);assert.equal(merged.books[0].lastLearnIndex,1)
 assert.equal(merged.books[0].cover,remote[0].cover);assert.equal(merged.books[0].articles[0].textTranslate,'云端完成译文')
 assert.equal(base[0].cover,'/api/book-cover?v=1')
})
test('different chapter edits merge, while overlapping text edits retain both versions',()=>{
 const base=[book()],local=clone(base),remote=clone(base)
 local[0].articles[0].text='Local chapter one.';remote[0].articles[1].text='Remote chapter two.'
 let m=mergePrivateBookSnapshots(base,local,remote);assert.equal(m.copies,0);assert.equal(m.books[0].articles[0].text,'Local chapter one.');assert.equal(m.books[0].articles[1].text,'Remote chapter two.')
 remote[0].articles[0].text='Remote chapter one.'
 m=mergePrivateBookSnapshots(base,local,remote);assert.equal(m.copies,1);assert.equal(m.books[0].articles[0].text,'Remote chapter one.');assert.equal(m.books[1].articles[0].text,'Local chapter one.');assert.match(m.books[1].id,/^custom-dict-/);assert.notEqual(m.books[0].id,m.books[1].id)
})
test('cloud deletion stays deleted; local-only edits to a deleted book survive in a separate copy',()=>{
 const base=[book()]
 assert.deepEqual(mergePrivateBookSnapshots(base,clone(base),[]).books,[])
 const local=clone(base);local[0].description='unsaved edit'
 const m=mergePrivateBookSnapshots(base,local,[]);assert.equal(m.copies,1);assert.equal(m.books[0].description,'unsaved edit');assert.notEqual(m.books[0].id,base[0].id)
})
test('local deletion does not remove a remotely edited book and statistics are not duplicated',()=>{
 const base=[book()],remote=clone(base);remote[0].description='remote edit'
 assert.equal(mergePrivateBookSnapshots(base,[],remote).books.length,1)
 assert.equal(mergePrivateBookSnapshots(base,[],clone(base)).books.length,0)
 base[0].statistics=[{startDate:1,spend:10,total:2}]
 const local=clone(base),other=clone(base);local[0].statistics[0].spend=20;other[0].statistics[0].total=4;other[0].statistics.push({startDate:2,spend:8,total:1})
 const result=mergePrivateBookSnapshots(base,local,other)
 assert.equal(result.copies,0);assert.equal(result.books[0].statistics.length,2);assert.equal(result.books[0].statistics[0].spend,20);assert.equal(result.books[0].statistics[0].total,4)
})
test('409 refreshes and retries automatically, preserving remote updates and updating the displayed shelf',async()=>{
 const m=await harness();m.state.books=[book()];const local=await m.loadPrivateBooks()
 local[0].lastLearnIndex=1;m.state.books[0].articles[0].textTranslate='new cloud translation';m.state.books.push(book('b'));m.state.revision++
 const result=await m.savePrivateBooks(local)
 assert.equal(result.refreshed,true);assert.equal(m.state.puts.length,2);assert.equal(m.state.puts[1].expectedUpdated,2)
 assert.equal(m.state.books.length,2);assert.equal(m.state.books[0].articles[0].textTranslate,'new cloud translation');assert.equal(m.state.books[0].lastLearnIndex,1)
 const source={bookList:local,studyIndex:0};m.applyPrivateBooksSave(source,result);assert.equal(source.bookList.length,2);assert.equal(source.studyIndex,0)
})
test('unchanged books and cover polling do not generate backup writes',async()=>{
 const m=await harness();m.state.books=[book()];const local=await m.loadPrivateBooks()
 await m.savePrivateBooks(local);local[0].cover='/api/book-cover?v=9';await m.savePrivateBooks(local)
 assert.equal(m.state.puts.length,0)
})
test('simultaneous local saves are serialized and both book updates survive',async()=>{
 const m=await harness();m.state.books=[book(),book('b')];const first=await m.loadPrivateBooks(),second=clone(first)
 first[0].lastLearnIndex=1;second[1].lastLearnIndex=2
 await Promise.all([m.savePrivateBooks(first),m.savePrivateBooks(second)])
 assert.equal(m.state.books[0].lastLearnIndex,1);assert.equal(m.state.books[1].lastLearnIndex,2)
})
test('a force refresh imports remote updates without requiring a local edit or another write',async()=>{
 const m=await harness();m.state.books=[book()];const local=await m.loadPrivateBooks();m.state.books.push(book('b'));m.state.revision++
 const result=await m.savePrivateBooks(local,undefined,true)
 assert.equal(result.books.length,2);assert.equal(m.state.puts.length,0)
})
test('metadata changes do not allow an older snapshot to erase updates to a different book',async()=>{
 const m=await harness();m.state.books=[book(),book('b')];const local=await m.loadPrivateBooks()
 m.state.books[1].articles[0].text='changed on another device';m.state.revision++
 local[0]=await m.savePrivateBookMetadata(local[0].id,{name:'New name',description:'new'})
 await m.savePrivateBooks(local)
 assert.equal(m.state.books[1].articles[0].text,'changed on another device')
})
test('retries are bounded, failure offers recovery, and a later retry preserves local edits',async()=>{
 const m=await harness();m.state.books=[book()];const local=await m.loadPrivateBooks();local[0].description='local edit';m.state.forced=3
 await assert.rejects(m.savePrivateBooks(local),/稍后重试/);assert.equal(m.state.puts.length,3);assert.equal(m.privateBooksSyncNotice.value.state,'error')
 m.state.forced=0;await m.savePrivateBooks(local,undefined,true);assert.equal(m.state.books[0].description,'local edit');assert.equal(m.privateBooksSyncNotice.value.state,'idle')
 m.state.offline=true;await assert.rejects(m.savePrivateBooks(local,undefined,true),/offline/);assert.equal(m.privateBooksSyncNotice.value.state,'error')
})
test('late refresh replies after an account switch cannot update the next account or write books',async()=>{
 const m=await harness();m.state.books=[book()];await m.loadPrivateBooks();m.state.onGet=()=>{m.currentAccount.value={id:2,email_verified:1}}
 await assert.rejects(m.loadPrivateBooks(),/账号已改变/);assert.equal(m.state.puts.length,0)
})
test('edits made while a save was in flight survive reconciliation',async()=>{
 const m=await harness();m.state.books=[book()];const local=await m.loadPrivateBooks();local[0].lastLearnIndex=1
 const result=await m.savePrivateBooks(local);local[0].articles[0].text='typed while saving'
 const source={bookList:local,studyIndex:0};m.applyPrivateBooksSave(source,result)
 assert.equal(source.bookList[0].articles[0].text,'typed while saving')
 assert.equal(samePrivateBooks(source.bookList,source.bookList),true)
})
test('a save queued during recovery cannot treat unseen cloud edits as local changes',async()=>{
 const m=await harness();m.state.books=[book()];const local=await m.loadPrivateBooks();local[0].lastLearnIndex=1
 m.state.books[0].description='unseen cloud edit';m.state.revision++
 let queued,once=false
 m.state.onPut=()=>{if(m.state.puts.length===2 && !once){once=true;queued=m.savePrivateBooks(clone(local))}}
 const result=await m.savePrivateBooks(local);m.applyPrivateBooksSave({bookList:local,studyIndex:0},result);await queued
 assert.equal(m.state.books[0].description,'unseen cloud edit')
})
test('newer polled covers do not roll back or mutate snapshot inputs',()=>{
 const base=[book()],local=clone(base),remote=clone(base);local[0].cover='/api/book-cover?v=9';remote[0].cover='/api/book-cover?v=2'
 const m=mergePrivateBookSnapshots(base,local,remote)
 assert.equal(m.books[0].cover,'/api/book-cover?v=9');assert.equal(remote[0].cover,'/api/book-cover?v=2')
})
test('the real private API attaches HTTP status so conflict recovery can distinguish 409',async()=>{
 const account=readFileSync(new URL('../app/core/utils/account.ts',import.meta.url),'utf8').replace(/^import .*\n/gm,'')
 const prefix=`const shallowRef=value=>({value});const computed=fn=>({get value(){return fn()}});const activateAccount=()=>{};const fetch=async()=>new Response(JSON.stringify({error:'version changed'}),{status:409,headers:{'content-type':'application/json'}});`
 const code=ts.transpileModule(prefix+account,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ESNext}}).outputText
 const m=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'))
 await assert.rejects(m.privateApi('books','PUT',{}),error=>error.status===409 && error.message==='version changed')
})
