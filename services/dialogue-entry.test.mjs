import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'
import { spokenArticleText } from '../app/core/utils/spoken-article-text.ts'
let serial=0
function compile(code){return 'data:text/javascript;base64,'+Buffer.from(ts.transpileModule(code,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ESNext}}).outputText).toString('base64')}
async function harness(file){
 const defaults=readFileSync(new URL('../app/core/utils/default-page.ts',import.meta.url),'utf8').replace(/^export /gm,'')
 const source=readFileSync(new URL('../app/'+file,import.meta.url),'utf8').replace(/^import .*\n/gm,'')
 return await import(compile(`${defaults};const defaultEntryPage=()=>resolveDefaultPage(currentAccount.value?.default_page);export const currentAccount={value:null},authReady={value:true},listeners={},redirects=[];export let nextUser=null;export function setNext(user){nextUser=user};const checkSession=async()=>{currentAccount.value=nextUser;authReady.value=true;return nextUser};const defineNuxtRouteMiddleware=fn=>fn;const defineNuxtPlugin=fn=>fn;const navigateTo=(path,options)=>({path,options});const abortNavigation=()=> 'aborted';export const location={replace:path=>redirects.push(path),pathname:'/articles',search:'',reload(){}};const window={addEventListener:(event,fn)=>listeners[event]=fn};const document={hidden:false,documentElement:{style:{}},addEventListener:(event,fn)=>listeners[event]=fn};${source}\n// ${serial++}`))
}
test('dialogue speech omits known labels without removing headings, URLs, or ordinary colons',()=>{
 assert.equal(spokenArticleText("GRANDMOTHER:Read Jimmy's card to me please, Penny."),"Read Jimmy's card to me please, Penny.")
 assert.equal(spokenArticleText('MRS. WILLIAMS: Hello.\nPENNY：Yes, Grandma.'),'Hello.\nYes, Grandma.')
 for(const text of ['Question: Why not?','NOTE: Keep this sentence.','https://example.com','Grandmother is at home.','It is 10:30.'])assert.equal(spokenArticleText(text),text)
 assert.equal(spokenArticleText('GRANDMOTHER:'),'')
 assert.equal(spokenArticleText('MRS . WILLIAMS : Good morning.'),'Good morning.')
})
test('verified homepage and automatic account entry go to articles while explicit My remains accessible',async()=>{
 const m=await harness('middleware/auth.global.ts');m.currentAccount.value={id:1,email_verified:1}
 for(const path of ['/','/account','/account/'])assert.equal((await m.default({path,query:{}})).path,'/articles')
 assert.equal(await m.default({path:'/account',query:{view:'profile'}}),undefined)
 m.currentAccount.value=null;m.setNext(null)
 assert.equal(await m.default({path:'/account',query:{}}),undefined)
 const guest=await m.default({path:'/articles',fullPath:'/articles',query:{}})
 assert.deepEqual(guest.path,{path:'/account',query:{next:'/articles'}})
})
test('account changes reload to articles for verified users and login for guests',async()=>{
 const m=await harness('middleware/auth.global.ts');m.currentAccount.value={id:1,email_verified:1};m.setNext({id:2,email_verified:1})
 assert.equal(await m.default({path:'/articles',fullPath:'/articles',query:{}}),'aborted');assert.equal(m.redirects.at(-1),'/articles')
 const p=await harness('plugins/account.client.ts');p.setNext({id:1,email_verified:1});await p.default()
 p.setNext({id:2,email_verified:1});await p.listeners.storage({key:'typewords-session-change'});assert.equal(p.redirects.at(-1),'/articles')
 p.setNext(null);await p.listeners.storage({key:'typewords-session-change'});assert.equal(p.redirects.at(-1),'/account')
 p.currentAccount.value={id:1,email_verified:1};p.setNext({id:2,email_verified:1});await p.listeners.visibilitychange();assert.equal(p.redirects.at(-1),'/articles')
})

test('guest My settings survive visibility checks while private settings stay protected',async()=>{
 const m=await harness('middleware/auth.global.ts');m.setNext(null)
 assert.equal(await m.default({path:'/setting',query:{index:'10'}}),undefined)
 assert.deepEqual((await m.default({path:'/setting',fullPath:'/setting?index=6',query:{index:'6'}})).path,{path:'/account',query:{next:'/setting?index=6'}})
 const p=await harness('plugins/account.client.ts');p.setNext(null);await p.default()
 p.location.pathname='/setting';p.location.search='?index=10';await p.listeners.visibilitychange();assert.equal(p.redirects.length,0)
 p.location.search='?index=6';await p.listeners.visibilitychange();assert.equal(p.redirects.at(-1),'/account')
})

test('configured entry pages apply to automatic entry while manual routes remain accessible',async()=>{
 const m=await harness('middleware/auth.global.ts')
 for(const page of ['/memorize','/words','/word-search','/?view=home']){
  m.currentAccount.value={id:1,email_verified:1,default_page:page}
  assert.equal((await m.default({path:'/',query:{}})).path,page)
  assert.equal((await m.default({path:'/account',query:{}})).path,page)
  assert.equal(await m.default({path:'/',query:{view:'home'}}),undefined)
  assert.equal(await m.default({path:'/account',query:{view:'profile'}}),undefined)
  m.setNext(m.currentAccount.value)
  assert.equal(await m.default({path:'/articles',fullPath:'/articles',query:{}}),undefined)
 }
 const p=await harness('plugins/account.client.ts');p.setNext({id:2,email_verified:1,default_page:'/memorize'});await p.default()
 await p.listeners.storage({key:'typewords-session-change'});assert.equal(p.redirects.at(-1),'/memorize')
})
