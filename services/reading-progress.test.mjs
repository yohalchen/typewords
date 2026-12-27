import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from 'typescript'
let sequence=0
async function harness(){
 const source=readFileSync(new URL('../app/core/utils/reading-progress.ts',import.meta.url),'utf8').replace(/^import .*\n/,'')
 const stub=`export const currentAccount={value:{id:1}};export const calls=[];export let unblock;let gate=new Promise(r=>unblock=r);const privateApi=async(path,method,data)=>{calls.push({path,method,data});if(method==='PUT')await gate;return {progress:{article_id:'b',chapter_index:1}}};\n`
 const output=ts.transpileModule(stub+source+`\n// ${sequence++}`,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ESNext}}).outputText
 return import('data:text/javascript;base64,'+Buffer.from(output).toString('base64'))
}
test('chapter IDs survive reordered content and removed IDs fall back within bounds',async()=>{
 const m=await harness(),chapters=[{id:'a'},{id:'b'}]
 assert.equal(m.readingChapterIndex(chapters,{article_id:'b',chapter_index:0}),1)
 assert.equal(m.readingChapterIndex(chapters,{article_id:'removed',chapter_index:999}),1)
 assert.equal(m.readingChapterIndex([],null),-1)
})
test('reading the bookmark waits for in-flight chapter saves and serializes fast changes',async()=>{
 const m=await harness()
 const a=m.saveReadingProgress('book','a',0),b=m.saveReadingProgress('book','b',1)
 const read=m.loadReadingProgress('book')
 await Promise.resolve();await Promise.resolve()
 assert.equal(m.calls.length,1)
 m.unblock();await Promise.all([a,b,read])
 assert.deepEqual(m.calls.map(c=>c.method),['PUT','PUT',undefined])
 assert.equal(m.calls[1].data.article,'b')
})
test('queued saves are stopped if the signed-in account changes',async()=>{
 const m=await harness();const write=m.saveReadingProgress('book','a',0)
 m.currentAccount.value.id=2;m.unblock()
 await assert.rejects(write,/登录账号已改变/)
 assert.equal(m.calls.length,0)
})
