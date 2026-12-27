import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'
import { resolveDefaultPage, defaultPageOptions } from '../app/core/utils/default-page.ts'
test('default entry accepts only the five built-in pages',()=>{
 for(const {value} of defaultPageOptions) assert.equal(resolveDefaultPage(value),value)
 for(const value of [undefined,null,'/','/account','https://example.com','//example.com','/memorize?x=1']) assert.equal(resolveDefaultPage(value),'/articles')
})
test('login uses the saved default while preserving an explicitly requested private page',async()=>{
 const source=readFileSync(new URL('../app/core/utils/account.ts',import.meta.url),'utf8').replace(/^import .*\n/gm,'')
 const defaults=readFileSync(new URL('../app/core/utils/default-page.ts',import.meta.url),'utf8').replace(/^export /gm,'')
 const prefix=`${defaults};const shallowRef=value=>({value}),computed=fn=>({get value(){return fn()}}),activateAccount=()=>{};const localStorage={setItem(){}};export const redirects=[];export const location={search:'',replace:path=>redirects.push(path)};`
 const code=ts.transpileModule(prefix+source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ESNext}}).outputText
 const account=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'))
 account.setAccount({id:1,email_verified:1,default_page:'/memorize'})
 account.afterLogin();assert.equal(account.redirects.at(-1),'/memorize')
 account.location.search='?next='+encodeURIComponent('/book/246?chapter=2');account.afterLogin();assert.equal(account.redirects.at(-1),'/book/246?chapter=2')
 for(const next of ['//example.com','https://example.com','/account','/\\example.com']){
  account.location.search='?next='+encodeURIComponent(next);account.afterLogin();assert.equal(account.redirects.at(-1),'/memorize')
 }
 account.setAccount({id:2,email_verified:1,default_page:'/?view=home'});account.location.search='';account.afterLogin();assert.equal(account.redirects.at(-1),'/?view=home')
})
