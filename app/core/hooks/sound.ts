import { onMounted, watchEffect } from 'vue'
import { useSettingStore } from '../stores/setting'
import { ref } from 'vue'

import { ENV, SoundFileOptions } from '../config/env'
import { Toast } from '@/base'
import { currentAccount } from '@/core/utils/account'

/**
 * 获取当前浏览器的 OS+浏览器 组合 key，用于 ttsVoiceMap 的索引
 * 返回如 "mac+chrome" / "windows+edge" / "ios+safari" 等固定组合
 */
export function getBrowserKey(): string {
  if (typeof navigator === 'undefined') return 'unknown+unknown'
  const ua = navigator.userAgent

  let os = 'unknown'
  if (/iPad|iPhone|iPod/.test(ua)) {
    os = 'ios'
  } else if (/Android/.test(ua)) {
    os = 'android'
  } else if (/Macintosh|Mac OS X/.test(ua)) {
    os = 'mac'
  } else if (/Windows/.test(ua)) {
    os = 'windows'
  } else if (/Linux/.test(ua)) {
    os = 'linux'
  }

  let browser = 'unknown'
  if (/Edg\//.test(ua)) {
    browser = 'edge'
  } else if (/OPR\/|Opera/.test(ua)) {
    browser = 'opera'
  } else if (/Chrome\//.test(ua)) {
    browser = 'chrome'
  } else if (/Firefox\//.test(ua)) {
    browser = 'firefox'
  } else if (/Safari\//.test(ua)) {
    browser = 'safari'
  }

  return `${os}+${browser}`
}

export function useSound(audioSrcList?: string[], audioFileLength?: number) {
  let audioList = ref<HTMLAudioElement[]>([])
  let audioLength = ref(1)
  let index = ref(0)

  onMounted(() => {
    if (audioSrcList) setAudio(audioSrcList, audioFileLength)
  })

  //这里同一个音频弄好几份是为了快速打字是，可同时发音
  function setAudio(audioSrcList2: string[], audioFileLength2?: number) {
    //@ts-ignore
    if (import.meta.server) return
    if (audioFileLength2) audioLength.value = audioFileLength2
    audioList.value = []
    for (let i = 0; i < audioLength.value; i++) {
      audioSrcList2.map(src => audioList.value.push(new Audio(ENV.RESOURCE_URL + src)))
    }
    index.value = 0
  }

  function play(volume: number = 100) {
    index.value++
    if (audioList.value.length > 1 && audioList.value.length !== audioLength.value) {
      let htmlAudioElement = audioList.value[index.value % audioList.value.length]
      if (htmlAudioElement) {
        htmlAudioElement.volume = volume / 100
        void htmlAudioElement.play().catch(() => {})
      }
    } else {
      let htmlAudioElement1 = audioList.value[index.value % audioLength.value]
      if (htmlAudioElement1) {
        htmlAudioElement1.volume = volume / 100
        void htmlAudioElement1.play().catch(() => {})
      }
    }
  }

  return { play, setAudio }
}

let keyboardPlayFn: ((volume: number) => void) | null = null
export function usePlayKeyboardAudio() {
  const settingStore = useSettingStore()

  if (!keyboardPlayFn) {
    const { play, setAudio } = useSound()

    watchEffect(() => {
      if (!settingStore.keyboardSound) return
      if (!SoundFileOptions.find(v => v.label === settingStore.keyboardSoundFile)) {
        settingStore.keyboardSoundFile = '机械键盘2'
      }
      let urlList = getAudioFileUrl(settingStore.keyboardSoundFile)
      setAudio(urlList, urlList.length === 1 ? 4 : 1)
    })

    keyboardPlayFn = play
  }

  function playAudio() {
    if (settingStore.keyboardSound) {
      keyboardPlayFn!(settingStore.keyboardSoundVolume)
    }
  }

  return playAudio
}

let playBeep = null
export function usePlayBeep() {
  const settingStore = useSettingStore()
  if (!playBeep) {
    const { play } = useSound([`/sound/beep.wav`], 1)
    playBeep = play
  }

  function playAudio() {
    if (settingStore.effectSound) {
      playBeep(settingStore.effectSoundVolume)
    }
  }

  return playAudio
}

export function usePlayCorrect() {
  const settingStore = useSettingStore()
  const { play } = useSound([`/sound/correct.wav`], 1)

  function playAudio() {
    if (settingStore.effectSound) {
      play(settingStore.effectSoundVolume)
    }
  }

  return playAudio
}

const activeWordPlayCountMap = new Map<string, number>()
let resetWordPlayCountTimer = -1

export function resetActiveWordPlayCount(word: string) {
  if (!word) return
  activeWordPlayCountMap.delete(word.trim().toLowerCase())
}

let ttsPlaybackGeneration = 0

export function cancelWordPracticeAudio() {
  ttsPlaybackGeneration++
  sentenceGeneration++
  clearTimeout(sentenceWaitTimer)
  if (typeof speechSynthesis !== 'undefined') speechSynthesis.cancel()
  if (sentenceAudio) {
    sentenceAudio.onended = null
    sentenceAudio.onerror = null
    sentenceAudio.onplaying = null
    sentenceAudio.pause()
  }
}

export function usePlayWordAudio() {
  const settingStore = useSettingStore()
  const playText = usePlayTextAudio()
  return (word: string, handle = true, onEnd?: () => void, onPlay?: () => void) => {
    if (!word.trim()) return
    let playbackRate = settingStore.wordSoundSpeed
    if (handle) {
      const key = word.trim().toLowerCase()
      const count = activeWordPlayCountMap.get(key) ?? 0
      if (count % 3 !== 0) {
        playbackRate *= 0.75
        Toast.success('0.75倍速播放')
      } else Toast.closeAll()
      activeWordPlayCountMap.set(key, count + 1)
      clearTimeout(resetWordPlayCountTimer)
      resetWordPlayCountTimer = setTimeout(() => activeWordPlayCountMap.set(key, 0), 5000)
    }
    playText(word, {
      rate: playbackRate,
      volume: settingStore.wordSoundVolume / 100,
      lang: settingStore.soundType === 'uk' ? 'en-GB' : 'en-US',
      onEnd,
      onPlay,
    })
  }
}

export interface TTsPlayOptions {
  rate?: number
  volume?: number
  pitch?: number
  lang?: string
  onEnd?: () => void
  onPlay?: () => void
}

export function useTTsPlayAudio() {
  const settingStore = useSettingStore()
  if (typeof speechSynthesis !== 'undefined') speechSynthesis.getVoices()
  return (text: string, options: TTsPlayOptions = {}) => {
    if (!text || typeof speechSynthesis === 'undefined') {
      Toast.warning('此设备不支持本地朗读，请稍后重试云端语音')
      options.onEnd?.()
      return false
    }
    const local = speechSynthesis.getVoices().filter(v => v.localService === true && /^en[-_]/i.test(v.lang))
    const lang = options.lang || (settingStore.soundType === 'uk' ? 'en-GB' : 'en-US')
    const saved = settingStore.ttsVoiceMap?.find(v => v.key === getBrowserKey())?.voice
    const voice =
      local.find(v => v.name === saved) || local.find(v => v.lang.toLowerCase() === lang.toLowerCase()) || local[0]
    if (!voice) {
      Toast.warning('云端语音暂不可用，请在手机系统中安装英语离线语音后重试')
      options.onEnd?.()
      return false
    }
    const generation = ++ttsPlaybackGeneration
    speechSynthesis.cancel()
    speechSynthesis.resume?.()
    const msg = new SpeechSynthesisUtterance(text)
    msg.voice = voice
    msg.lang = voice.lang
    msg.rate = options.rate ?? settingStore.wordSoundSpeed
    msg.volume = options.volume ?? settingStore.wordSoundVolume / 100
    msg.pitch = options.pitch ?? 1
    msg.onstart = () => {
      if (generation === ttsPlaybackGeneration) options.onPlay?.()
    }
    msg.onend = () => {
      if (generation === ttsPlaybackGeneration) options.onEnd?.()
    }
    msg.onerror = () => {
      if (generation !== ttsPlaybackGeneration) return
      Toast.warning('本地朗读未能启动，请再次点击小喇叭使用设备朗读')
      options.onEnd?.()
    }
    // Only an explicitly local voice is allowed; never silently send fallback text to another vendor.
    speechSynthesis.speak(msg)
    return true
  }
}

export function usePlayAudio(url: string) {
  void new Audio(url).play().catch(() => {})
}

export function getAudioFileUrl(name: string) {
  if (name === '机械键盘') {
    return [
      `/sound/key-sounds/jixie/机械0.mp3`,
      `/sound/key-sounds/jixie/机械1.mp3`,
      `/sound/key-sounds/jixie/机械2.mp3`,
      `/sound/key-sounds/jixie/机械3.mp3`,
    ]
  } else {
    return [`/sound/key-sounds/${name}.mp3`]
  }
}

let sentenceAudio: HTMLAudioElement | null = null
let sentenceGeneration = 0
let localFallbackUntil = 0
let sentenceWaitTimer: ReturnType<typeof setTimeout> | undefined
export function usePlayTextAudio() {
  const settings = useSettingStore()
  const fallback = useTTsPlayAudio()
  return (text: string, options: TTsPlayOptions = {}) => {
    if (!text.trim()) return
    cancelWordPracticeAudio()
    const generation = ++sentenceGeneration
    const owner = currentAccount.value?.id
    const lang = options.lang || (settings.soundType === 'uk' ? 'en-GB' : 'en-US')
    const accent = lang === 'en-GB' ? 'uk' : 'us'
    let failed = false
    let started = false
    const notifyPlay = () => {
      if (!started && generation === sentenceGeneration && owner === currentAccount.value?.id) {
        started = true
        options.onPlay?.()
      }
    }
    const onEnd = () => {
      if (generation === sentenceGeneration && owner === currentAccount.value?.id) options.onEnd?.()
    }
    const onFailure = () => {
      if (failed || generation !== sentenceGeneration || owner !== currentAccount.value?.id) return
      failed = true
      localFallbackUntil = Date.now() + 30000
      clearTimeout(sentenceWaitTimer)
      if (sentenceAudio) {
        sentenceAudio.onerror = null
        sentenceAudio.onended = null
        sentenceAudio.onplaying = null
      }
      sentenceAudio?.pause()
      sentenceAudio?.removeAttribute('src')
      sentenceAudio?.load()
      fallback(text, { ...options, lang, onEnd, onPlay: notifyPlay })
    }
    if (Date.now() < localFallbackUntil) {
      fallback(text, { ...options, lang, onEnd, onPlay: notifyPlay })
      return
    }
    if (typeof Audio === 'undefined') {
      onFailure()
      return
    }
    if (!sentenceAudio) sentenceAudio = new Audio()
    const audio = sentenceAudio
    audio.src = `/api/speech?text=${encodeURIComponent(text)}&accent=${accent}&owner=${owner || 0}`
    audio.volume = Math.min(1, Math.max(0, options.volume ?? 1))
    audio.playbackRate = options.rate || 1
    audio.onerror = onFailure
    audio.onplaying = () => {
      localFallbackUntil = 0
      clearTimeout(sentenceWaitTimer)
      notifyPlay()
    }
    audio.onended = () => {
      clearTimeout(sentenceWaitTimer)
      onEnd()
    }
    sentenceWaitTimer = setTimeout(onFailure, 10000)
    // Keep play() in the tap handler to preserve mobile browser user activation.
    void audio.play().catch(onFailure)
  }
}
