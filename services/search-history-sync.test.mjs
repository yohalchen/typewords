import test from 'node:test'
import assert from 'node:assert/strict'
import { createSearchHistorySync } from '../app/core/utils/search-history-sync.ts'
function fixture(options={}) {
 const state={remote:options.remote||[],saved:null,published:[],error:'',active:true,offline:false,calls:[]}
 const history=createSearchHistorySync({
  initial:options.initial||[],meta:options.meta,
  active:()=>state.active,
  publish:words=>state.published=words,
  persist:(words,meta)=>{state.saved={words:[...words],meta:structuredClone(meta)}},
  error:message=>state.error=message,
  request:async(method,data)=>{
   state.calls.push({method,data});if(state.offline)throw Error('offline')
   if(options.wait)await options.wait(method,data)
   if(method==='POST')state.remote=data.importWords?[...new Set([...state.remote,...data.importWords])].slice(0,30):[data.word,...state.remote.filter(w=>w!==data.word)].slice(0,30)
   return {words:[...state.remote]}
  },
 })
 return {state,history}
}
test('old English history migrates behind cloud history once and Chinese never uploads',async()=>{
 const {state,history}=fixture({initial:['电脑','Laptop','water'],remote:['computer','laptop']})
 await history.sync();assert.deepEqual(state.published,['computer','laptop','water'])
 assert.deepEqual(state.calls[1].data,{importWords:['laptop','water']});assert.equal(state.saved.meta.migrated,true)
 state.remote=['love'];await history.sync(true);assert.deepEqual(state.published,['love'])
 assert.equal(state.calls.filter(c=>c.method==='POST').length,1)
})
test('an offline English query stays pending and retries after a page reopening',async()=>{
 const first=fixture({meta:{migrated:true},remote:['laptop']});first.state.offline=true
 first.history.record('WATER');await first.history.sync()
 assert.deepEqual(first.state.saved.meta.pending,['water']);assert.match(first.state.error,/未同步/)
 first.history.dispose()
 const next=fixture({initial:first.state.saved.words,meta:first.state.saved.meta,remote:['computer']})
 await next.history.sync();assert.deepEqual(next.state.published,['water','computer']);assert.deepEqual(next.state.saved.meta.pending,[])
})
test('a word selected while cloud history is loading is never overwritten by the response',async()=>{
 let resolve;const gate=new Promise(r=>resolve=r)
 const {state,history}=fixture({remote:['computer'],meta:{migrated:true},wait:method=>method==='GET'?gate:undefined})
 const load=history.sync();history.record('water');assert.equal(state.published[0],'water')
 resolve();await load;assert.deepEqual(state.remote,['water','computer']);assert.deepEqual(state.published,state.remote)
})
test('a later repeat of the same word remains queued while an older write is in flight',async()=>{
 let resolve;const gate=new Promise(r=>resolve=r);let block=false
 const {state,history}=fixture({meta:{migrated:true},wait:method=>method==='POST'&&block?gate:undefined})
 await history.sync();block=true;history.record('water');history.record('computer');history.record('water')
 resolve();await history.sync()
 assert.deepEqual(state.remote,['water','computer']);assert.deepEqual(state.saved.meta.pending,[])
})
test('late replies after account change or unmount cannot write another account cache',async()=>{
 let resolve;const gate=new Promise(r=>resolve=r)
 const {state,history}=fixture({initial:['water'],remote:['computer'],wait:()=>gate})
 const load=history.sync();const saved=state.saved;state.active=false;history.dispose();resolve();await load
 assert.equal(state.saved,saved);assert.deepEqual(state.published,['water'])
 const count=state.calls.length;history.record('love');await history.sync();assert.equal(state.calls.length,count)
})
test('pending events and history remain bounded and Chinese inputs are ignored',async()=>{
 const {state,history}=fixture({meta:{migrated:true}});state.offline=true
 history.record('电脑');assert.equal(state.calls.length,0)
 for(let i=0;i<35;i++)history.record('word '+String.fromCharCode(97+Math.floor(i/26))+String.fromCharCode(97+i%26))
 await history.sync();assert.equal(state.saved.meta.pending.length,30);assert.equal(state.published.length,30)
 state.offline=false;await history.sync();assert.equal(state.remote.length,30);assert.equal(state.remote[0],'word bi')
})
