import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from 'typescript'
const source=readFileSync(new URL('../app/core/hooks/sound.ts',import.meta.url),'utf8')
let moduleId=0
function compile(code){return 'data:text/javascript;base64,'+Buffer.from(ts.transpileModule(code,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ESNext}}).outputText).toString('base64')}
async function harness(voices=[]){
 const played=[],spoken=[],audios=[]
 globalThis.Audio=class {constructor(){audios.push(this)}pause(){}load(){}removeAttribute(){this.src=''}play(){played.push(this.src);this.onplaying?.();return Promise.resolve()}}
 globalThis.speechSynthesis={cancel(){},resume(){},getVoices:()=>voices,speak:m=>spoken.push(m)}
 globalThis.SpeechSynthesisUtterance=class{constructor(text){this.text=text}}
 const prefix=`export const notices=[];export const settings={wordSoundSpeed:1,wordSoundVolume:100,ttsVoiceMap:[],soundType:'us'};const useSettingStore=()=>settings;const currentAccount={value:{id:1}};const Toast={warning:m=>notices.push(m),success(){},closeAll(){}};const setTimeout=()=>0;const clearTimeout=()=>{};`
 const m=await import(compile(prefix+source.replace(/^import .*\n/gm,'')+`\n// harness ${moduleId++}`))
 return {m,played,spoken,audios}
}
test('all generated words and sentences use the authenticated audio route with matching accent',async()=>{
 const {m,played}=await harness()
 m.settings.soundType='uk'
 m.usePlayWordAudio()('My',false)
 assert.equal(new URL('https://test'+played[0]).pathname,'/api/speech')
 assert.equal(new URL('https://test'+played[0]).searchParams.get('accent'),'uk')
 const text='Why, you may wonder, should spiders be our friends?'
 m.usePlayTextAudio()(text)
 assert.equal(new URL('https://test'+played[1]).searchParams.get('text'),text)
 assert.equal(new URL('https://test'+played[1]).searchParams.get('accent'),'uk')
 assert.ok(!played.some(url=>url.includes('youdao')||url.includes('google')))
})
test('fallback chooses a local English voice and never a remote saved voice',async()=>{
 const local={name:'Local English',lang:'en-US',localService:true}
 const remote={name:'Cloud English',lang:'en-US',localService:false}
 const {m,spoken}=await harness([remote,local])
 m.settings.ttsVoiceMap=[{key:'unknown+unknown',voice:remote.name}]
 const speak=m.useTTsPlayAudio();assert.equal(speak('Hello world.'),true)
 assert.equal(spoken.length,1);assert.equal(spoken[0].voice,local)
})
test('empty or remote-only voices produce a useful message instead of silently using remote speech',async()=>{
 for(const voices of [[],[{name:'Cloud',lang:'en-US',localService:false}]]){
  const {m,spoken}=await harness(voices)
  assert.equal(m.useTTsPlayAudio()('Hello'),false)
  assert.equal(spoken.length,0)
  assert.match(m.notices.at(-1),/离线语音/)
 }
})
test('audio errors fall back once, and switching words cancels stale callbacks',async()=>{
 const {m,spoken,audios}=await harness([{name:'Local',lang:'en-US',localService:true}])
 let ended=0,started=0
 const play=m.usePlayTextAudio()
 play('First',{onEnd:()=>ended++,onPlay:()=>started++})
 const failure=audios[0].onerror,oldEnd=audios[0].onended
 failure();failure()
 assert.equal(spoken.length,1)
 assert.equal(started,1)
 const localEnd=spoken[0].onend
 play('Second')
 oldEnd();localEnd()
 assert.equal(ended,0)
 assert.equal(audios.length,1,'reuse the media element for mobile browser activation')
})
test('book sentence speakers synthesize full spaced text and reject empty recording positions',async()=>{
 const articleSource=readFileSync(new URL('../app/core/hooks/article.ts',import.meta.url),'utf8')
 const code=articleSource.slice(articleSource.indexOf('export function usePlaySentenceAudio()'))
 const spokenSource=readFileSync(new URL('../app/core/utils/spoken-article-text.ts',import.meta.url),'utf8').replace(/^export /gm,'')
 const m=await import(compile(`export const spoken=[];const usePlayTextAudio=()=>((text,options)=>spoken.push({text,options}));const useSettingStore=()=>({articleSoundSpeed:1,articleSoundVolume:80});const setTimeout=()=>0;const clearTimeout=()=>{};${spokenSource}\n${code}`))
 const text='My father always said the way to learn the job you want is to spend every second watching someone do it.'
 let recordings=0
 const ref={src:'https://example.test/',pause(){},play(){recordings++},playbackRate:1,played:true}
 m.usePlaySentenceAudio().playSentenceAudio({text,audioPosition:[0,0]},ref)
 assert.equal(recordings,0);assert.equal(m.spoken[0].text,text)
 m.usePlaySentenceAudio().playSentenceAudio({text,audioPosition:[1,2]},ref)
 assert.equal(recordings,1);assert.equal(ref.currentTime,1)
 const line="GRANDMOTHER:Read Jimmy's card to me please, Penny."
 const sentence={text:line}
 m.usePlaySentenceAudio().playSentenceAudio(sentence)
 assert.equal(m.spoken.at(-1).text,"Read Jimmy's card to me please, Penny.")
 m.usePlayArticleTextAudio().playArticleTextAudio({text:line})
 assert.equal(m.spoken.at(-1).text,"Read Jimmy's card to me please, Penny.")
 assert.equal(sentence.text,line,'displayed and saved article text remains unchanged')

})
