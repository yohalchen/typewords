import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {execFileSync} from 'node:child_process'
import ts from 'typescript'
import {translationSourceHash,readArticleTranslations} from '../app/core/utils/article-translations.ts'
const source=readFileSync(new URL('../app/core/utils/translate-text.ts',import.meta.url),'utf8').replace(/^import .*\n/,'')
let id=0
async function harness(){
 const stub=`export const calls=[];export const replies=[];const privateApi=async(path,method,body)=>{calls.push(body.texts);return replies.length?replies.shift():{translations:body.texts.map((_,i)=>'译文'+i)}};`
 const code=ts.transpileModule(stub+source+`\n//${id++}`,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ESNext}}).outputText
 return import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'))
}
test('successful sentences reach the partial callback before a failed peer throws',async()=>{
 const m=await harness();m.replies.push({translations:['甲',null],warning:'部分失败'})
 const updates=[]
 await assert.rejects(m.translateTexts(['Alpha','Beta'],undefined,undefined,(text,complete)=>updates.push({text,complete})),/部分失败/)
 assert.deepEqual(updates,[{text:['甲',''],complete:[true,false]}])
})
test('server and browser split identical translation fragments, including Unicode boundaries',async()=>{
 const texts=['Hello world.', 'hello '.repeat(400).trim(), 'A'.repeat(899)+'🙂'+'B'.repeat(1000),'\ufeff Hello \nworld. ']
 const m=await harness();await m.translateTexts(texts)
 const services=new URL('./',import.meta.url).pathname
 const python=execFileSync('python3',['-c',`import sys,json;sys.path.insert(0,${JSON.stringify(services)});from book_translations import split_translation_text;print(json.dumps([p for t in json.load(sys.stdin) for p in split_translation_text(t)]))`],{input:JSON.stringify(texts),encoding:'utf8'})
 assert.deepEqual(m.calls.flat(),JSON.parse(python))
})
test('empty paragraph slots survive serialization and source edge-space normalization',()=>{
 const text='Alpha\nBeta\n\nGamma\nDelta'
 const article={text,textTranslate:'\n\n\n丙\n丁',translationLayout:[2,2],translationSourceHash:translationSourceHash(text)}
 assert.deepEqual(readArticleTranslations(article,[2,2]),[['',''],['丙','丁']])
 assert.equal(translationSourceHash('Alpha \nBeta\n\nGamma\nDelta'),article.translationSourceHash)
})
