import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from 'typescript'
const src=readFileSync(new URL('../app/core/hooks/event.ts',import.meta.url),'utf8')
const code=src.slice(src.indexOf('export function focusPracticeInput'),src.indexOf('export function getShortcutKey'))
function compile(code){return 'data:text/javascript;base64,'+Buffer.from(ts.transpileModule(code,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ESNext}}).outputText).toString('base64')}
test('a practice tap focuses synchronously; soft input preserves every character and backspace',async()=>{
 const windowHandlers={},inputHandlers={},timers=[];let focused=0
 const input={style:{},value:'',parentNode:null,setAttribute(){},focus(){focused++},addEventListener:(n,f)=>inputHandlers[n]=f,removeEventListener(){},remove(){}}
 globalThis.document={querySelector:()=>input.parentNode?input:null,createElement:()=>input,body:{appendChild(){input.parentNode={}}}}
 globalThis.window={disableEventListener:false,location:{pathname:'/practice-words/1001'},addEventListener:(n,f)=>windowHandlers[n]=f,removeEventListener(){}}
 const prefix="const onMounted=fn=>fn();const onUnmounted=()=>{};const onDeactivated=()=>{};const getSelectedText=()=>'';const charToCode=c=>c==='Backspace'?'Backspace':c===' '?'Space':'Key'+c.toUpperCase();const Toast={warning(){}};"
 const module=await import(compile(prefix+code))
 const received=[];module.useEventListener('keydown',e=>received.push(e.key))
 assert.equal(focused,0,'mount must not steal focus')
 const target={closest:s=>s==='#PracticeArea'?{}:null}
 windowHandlers.click({target})
 assert.equal(focused,1,'tap must focus before the click callback returns')
 module.focusPracticeInput();assert.equal(focused,2)
 inputHandlers.input({target:input,inputType:'insertText',data:'cat'})
 assert.deepEqual(received,['c','a','t'])
 assert.equal(input.value,' ')
 inputHandlers.input({target:input,inputType:'deleteContentBackward'})
 assert.equal(received.at(-1),'Backspace')
 input.value='  ';inputHandlers.input({target:input,inputType:'insertText',data:null})
 assert.equal(received.at(-1),' ')
 window.disableEventListener=true;module.focusPracticeInput();assert.equal(focused,2)
})
