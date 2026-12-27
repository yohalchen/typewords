import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'
let sequence=0
const word={word:'informational',trans:[{pos:'adj.',cn:'信息的'}],sentences:[],etymology:[]}
async function harness(savedHistory=null,inline=false){
 const source=readFileSync(new URL('../app/components/word/WordSearchPanel.vue',import.meta.url),'utf8').split('<script setup lang="ts">')[1].split('</script>')[0].replace(/^import .*\n/gm,'')
 const search=readFileSync(new URL('../app/core/utils/dictionary-search.ts',import.meta.url),'utf8').replace(/^import .*\n/gm,'').replace(/^export /gm,'')
 const historySource=readFileSync(new URL('../app/core/utils/search-history.ts',import.meta.url),'utf8').replace(/^export /gm,'')
 const syncSource=readFileSync(new URL('../app/core/utils/search-history-sync.ts',import.meta.url),'utf8').replace(/^import .*\n/gm,'').replace(/^export /gm,'')
 const prefix=`${historySource};${syncSource};const defineProps=()=>({inline:${inline}}),withDefaults=(p,d)=>({...d,...p}),defineEmits=()=>((event,value)=>state.emitted.push([event,value]));const currentAccount={value:{id:1}};const useRoute=()=>({query:{}});const window={addEventListener(){},removeEventListener(){}};const document={hidden:false,addEventListener(){},removeEventListener(){}};export const state={savedHistory:${JSON.stringify(savedHistory)},stored:null,emitted:[],cloud:[],meta:null,lookup:${JSON.stringify(word)},calls:[],played:[],wait:null};const ref=v=>{let value=v;const listeners=[];return {listeners,get value(){return value},set value(v){if(v===value)return;value=v;listeners.forEach(f=>f())}}};const computed=f=>({get value(){return f()}});const watch=(r,f)=>r.listeners.push(f);const onMounted=f=>f();const onUnmounted=()=>{};const useBaseStore=()=>({collectWord:{words:[]}});const accountStorageKey=k=>'qa:'+k;const localStorage={getItem:key=>key.endsWith('sync-v1')?null:JSON.stringify(state.savedHistory),setItem(key,value){if(key.endsWith('sync-v1'))state.meta=JSON.parse(value);else state.stored=JSON.parse(value)}};const setTimeout=()=>1,clearTimeout=()=>{};const usePlayWordAudio=()=>word=>state.played.push(word);const usePlayArticleTextAudio=()=>({playArticleTextAudio(){}});const collectForMemory=async()=>{};const privateApi=async (route,method,data)=>{state.calls.push(route);if(route==='search-history'){if(method==='POST'){if(data.importWords)state.cloud=englishSearchHistory([...state.cloud,...data.importWords]);else state.cloud=englishSearchHistory([data.word,...state.cloud])}return {words:state.cloud}};if(route.startsWith('dictionary/lookup')){if(state.wait)return await state.wait;return {success:!!state.lookup,data:state.lookup}}if(route.startsWith('dictionary/search'))return {words:[${JSON.stringify(word)}]};if(route.startsWith('dictionary/detail'))return {success:true,data:{...state.lookup,detailStatus:'ready'}};return {translations:[]}};`
 const code=ts.transpileModule(prefix+search+source+'\nexport {repeatSearch,query,selected,results,history,open,backToResults,search,rememberSearch,addResult,historySync,expanded,expandSearch,closeSearch};\n//'+sequence++,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ESNext}}).outputText
 const module=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));await module.historySync.sync();return module
}
test('recent word opens exact details directly without filling the input or rerunning fuzzy search',async()=>{
 const m=await harness();await m.repeatSearch('informational')
 assert.equal(m.query.value,'');assert.equal(m.selected.value.word,'informational');assert.deepEqual(m.state.played,['informational'])
 assert.ok(!m.state.calls.some(p=>p.startsWith('dictionary/search')));assert.equal(m.history.value[0],'informational')
 m.backToResults();assert.equal(m.selected.value,null);assert.equal(m.results.value[0].word,'informational')
})
test('a misspelled historical query offers candidates without opening the wrong word',async()=>{
 const m=await harness();m.state.lookup=null;await m.repeatSearch('informatoinal')
 assert.equal(m.selected.value,null);assert.equal(m.results.value[0].word,'informational');assert.equal(m.query.value,'')
})
test('an older history reply cannot reopen a detail after the user starts another query',async()=>{
 const m=await harness();let finish;m.state.wait=new Promise(resolve=>finish=resolve)
 const pending=m.repeatSearch('informational');m.query.value='different'
 finish({success:true,data:word});await pending;assert.equal(m.selected.value,null)
})
test('Chinese input is never stored; English selections are retained and old Chinese history is removed',async()=>{
 const m=await harness(['电脑','Laptop','信息','laptop',' computer ','你好'])
 assert.deepEqual(m.history.value,['laptop','computer']);assert.deepEqual(m.state.stored,['laptop','computer'])
 m.query.value='信息';await m.search()
 assert.deepEqual(m.history.value,['laptop','computer'])
 m.open(word,false);assert.equal(m.history.value[0],'informational')
 await m.addResult({word:'water'});assert.equal(m.history.value[0],'water')
 const calls=m.state.calls.length;await m.repeatSearch('信息')
 assert.equal(m.state.calls.length,calls)
})

test('inline search stays collapsed until focused and closing clears search without navigating',async()=>{
 const m=await harness(['water'],true)
 assert.equal(m.expanded.value,false)
 m.expandSearch();assert.equal(m.expanded.value,true)
 m.query.value='computer';m.open(word,false);assert.ok(m.selected.value)
 m.closeSearch();assert.equal(m.expanded.value,false);assert.equal(m.selected.value,null);assert.equal(m.query.value,'')
 assert.deepEqual(m.state.emitted,[['expanded',true],['expanded',false]])
 m.expandSearch();assert.equal(m.expanded.value,true)
})
