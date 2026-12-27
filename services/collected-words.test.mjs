import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from 'typescript'
const source=readFileSync(new URL('../app/core/utils/collected-words.ts',import.meta.url),'utf8').replace(/^import .*$/gm,'')
const setup=`const {privateApi,currentAccount,get,set,useBaseStore,getDefaultWord,Toast}=globalThis.__collectionTest;\n`
let sequence=0
async function load(env){globalThis.__collectionTest=env;return import('data:text/javascript;base64,'+Buffer.from(ts.transpileModule(setup+source+`\n//${sequence++}`,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ESNext}}).outputText).toString('base64'))}
function env(){const store={collectWord:{words:Array.from({length:201},(_,i)=>({word:'word'+i})),length:201}};const calls=[];return {calls,currentAccount:{value:{id:1}},get:async()=>false,set:async()=>{},useBaseStore:()=>store,getDefaultWord:x=>x,Toast:{success(){},error(){}},privateApi:async(...args)=>{calls.push(args);return {collectedWords:[]}}}}
test('account switch while reading migration status never uploads the previous account favorites',async()=>{
 const e=env();let resolve;e.get=()=>new Promise(r=>{resolve=r});const module=await load(e);const task=module.syncCollectedWords();e.currentAccount.value={id:2};resolve(false);await task;assert.equal(e.calls.length,0)
})
test('account switch between migration batches stops all subsequent uploads',async()=>{
 const e=env();e.privateApi=async(...args)=>{e.calls.push(args);e.currentAccount.value={id:2};return {}};const module=await load(e);await module.syncCollectedWords();assert.equal(e.calls.length,1);assert.equal(e.calls[0][2].words.length,100)
})
