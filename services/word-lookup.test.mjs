import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'
const source = readFileSync(new URL('../app/core/utils/wordLookup.ts',import.meta.url),'utf8').replace("import { queryWord } from '../apis/words.ts'",'const queryWord = globalThis.__lookupQuery')
const code = ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ESNext}}).outputText
let calls=[]
globalThis.__lookupQuery=async ({word})=>{ calls.push(word); if(word==='network')return {success:false,code:503,msg:'服务离线'}; return ['my','here','do','will'].includes(word)?{success:true,code:200,data:{word}}:{success:false,code:404} }
const lookup = await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'))
test('punctuation, mixed case and smart apostrophes find dictionary candidates',async()=>{
 assert.equal((await lookup.resolveWordLookup('“My,”')).data.word,'my')
 assert.equal((await lookup.resolveWordLookup('Here’s')).data.word,'here')
 assert.equal((await lookup.resolveWordLookup("Don't")).data.word,'do')
 assert.equal((await lookup.resolveWordLookup("won't")).data.word,'will')
})
test('transport errors are not cached as missing words',async()=>{
 calls=[]
 await assert.rejects(lookup.resolveWordLookup('network'),/离线/)
 await assert.rejects(lookup.resolveWordLookup('network'),/离线/)
 assert.equal(calls.length,2)
})
