<script setup lang="ts">
import WordSearchPanel from '@/components/word/WordSearchPanel.vue'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useBaseStore } from '@/core/stores/base'
import { privateApi, currentAccount } from '@/core/utils/account'
import { applyCollectedWords } from '@/core/utils/collected-words'
import { DICT_LIST } from '@/core/config/env'
import { _getDictDataByUrl, resourceWrap } from '@/core/utils'
import { VolumeIcon } from '@/base'
import { usePlayArticleTextAudio } from '@/core/hooks/article'
import WordLookupPopover from '@/components/word/WordLookupPopover.vue'
import { lookupWord, closeWordLookup } from '@/core/hooks/useWordLookup'
import { usePlayWordAudio } from '@/core/hooks/sound'
import { useSettingStore } from '@/core/stores/setting'
import type { Word } from '@/core/types'
import {
  buildMemoryQueue,
  resolveMemorySource,
  localDay,
  rateMemoryCard,
  memoryRatingDelay,
  pendingMemoryReviews,
  wordKey,
  type MemoryState,
} from '@/core/utils/memorize'
import { splitEnglishText } from '@/core/utils/wordLookup'
const searchActive = ref(false)
function setSearchActive(value: boolean) { searchActive.value = value; if (value) closeWordLookup() }
const store = useBaseStore()
const owner = currentAccount.value?.id
const settings = useSettingStore()
const playAudio = usePlayWordAudio()
const { playArticleTextAudio } = usePlayArticleTextAudio()
const state = ref<MemoryState>({ dailyLimit: 20, dictionaries: {} })
const revision = ref<number | null>(null)
const catalog = ref<any[]>([])
const selected = ref('')
const limit = ref(20)
const words = ref<Word[]>([])
const collectedWords = ref<Word[]>([])
const COLLECTION = '__collected__'
const exampleIndex = ref(0)
const queue = ref<Word[]>([])
const current = computed(() => queue.value[0])
const revealed = ref(false)
const busy = ref(true)
const started = ref(false)
const saving = ref(false)
const error = ref('')
const examples = ref<Record<string, { c: string; cn: string }[]>>({})
const cards = computed(() => ({
  ...state.value.dictionaries[selected.value]?.cards,
  ...state.value.dictionaries[COLLECTION]?.cards,
}))
const clock = ref(Date.now())
const pending = computed(() =>
  pendingMemoryReviews([...collectedWords.value, ...words.value], cards.value, clock.value)
)
const retryMinutes = computed(() =>
  Math.max(1, Math.ceil(((pending.value.nextRetry || clock.value) - clock.value) / 60000))
)
const nextReviewText = computed(() =>
  pending.value.nextDue
    ? new Date(pending.value.nextDue).toLocaleString('zh-CN', {
        month: 'numeric',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      })
    : ''
)
const todayLearned = computed(
  () => Object.values(cards.value).filter(card => card.firstStudied === localDay(new Date(clock.value))).length
)
const todayReviewed = computed(
  () =>
    Object.values(cards.value).filter(
      card =>
        card.lastStudied === localDay(new Date(clock.value)) && card.firstStudied !== localDay(new Date(clock.value))
    ).length
)
const currentExamples = computed(() =>
  current.value?.sentences?.length
    ? [...current.value.sentences].sort((a, b) => a.c.length - b.c.length).slice(0, 3)
    : [...(examples.value[current.value?.word.toLowerCase() || ''] || [])]
        .sort((a, b) => a.c.length - b.c.length)
        .slice(0, 3)
)
const activeExample = computed(() => currentExamples.value[exampleIndex.value % (currentExamples.value.length || 1)])
watch(
  () => [current.value?.word, activeExample.value?.c],
  () => closeWordLookup()
)
const phonetic = computed(() =>
  settings.soundType === 'uk' ? current.value?.phonetic0 : current.value?.phonetic1 || current.value?.phonetic0
)
let timer: ReturnType<typeof setInterval> | undefined
let mounted = true
async function persist(next: MemoryState) {
  if (!owner || owner !== currentAccount.value?.id) throw new Error('登录账号已改变，请重新打开背单词')
  const result = await privateApi('memory', 'PUT', { state: next, revision: revision.value })
  revision.value = result.revision
  state.value = next
}
async function load() {
  busy.value = true
  error.value = ''
  try {
    const [saved, response] = await Promise.all([privateApi('memory'), fetch(resourceWrap(DICT_LIST.WORD.ALL))])
    if (!mounted || owner !== currentAccount.value?.id) return
    if (!response.ok) throw new Error('词库目录加载失败')
    catalog.value = await response.json()
    collectedWords.value = saved.collectedWords || []
    if (store.load) applyCollectedWords(collectedWords.value)
    state.value = saved.state || { dailyLimit: 20, dictionaries: {} }
    revision.value = saved.revision
    limit.value = state.value.dailyLimit
    selected.value = resolveMemorySource(
      state.value,
      [...catalog.value, ...store.word.bookList].map(d => String(d.id)).concat(COLLECTION)
    )
    busy.value = false
    await start(false)
    void fetch('/list/word-examples.json')
      .then(r => (r.ok ? r.json() : {}))
      .then(data => {
        if (mounted) examples.value = data
      })
      .catch(() => {})
  } catch (e) {
    error.value = e instanceof Error ? e.message : '加载失败'
  } finally {
    busy.value = false
  }
}
const dictionaries = computed(() => {
  const list = [...store.word.bookList.filter(d => !d.system && d.words?.length), ...catalog.value]
  return [
    { id: COLLECTION, name: `收藏待背（${collectedWords.value.length}）` },
    ...new Map(list.map(d => [String(d.id), d])).values(),
  ]
})
async function start(savePlan = true) {
  if (busy.value || saving.value || !selected.value) return
  busy.value = true
  error.value = ''
  try {
    const resource = dictionaries.value.find(d => String(d.id) === selected.value)
    if (!resource) throw new Error('请选择词库')
    const loaded =
      selected.value === COLLECTION
        ? { words: [] }
        : resource.words?.length
          ? resource
          : await _getDictDataByUrl(resource)
    words.value = loaded.words
    if (savePlan)
      await persist({
        ...state.value,
        planConfigured: true,
        sourceChosen: true,
        selectedId: selected.value,
        dailyLimit: Math.min(200, Math.max(1, Math.floor(Number(limit.value) || 20))),
      })
    started.value = true
    refreshQueue()
  } catch (e) {
    error.value = e instanceof Error ? e.message : '开始失败'
  } finally {
    busy.value = false
  }
}
function refreshQueue(keepCurrent = false) {
  clock.value = Date.now()
  const available = [...collectedWords.value, ...words.value]
  const preserve = keepCurrent && current.value && available.some(word => wordKey(word) === wordKey(current.value))
  const next = buildMemoryQueue(
    preserve ? [current.value, ...available] : available,
    cards.value,
    state.value.dailyLimit,
    clock.value
  )
  if (keepCurrent && current.value && next.some(word => wordKey(word) === wordKey(current.value))) {
    const key = wordKey(current.value)
    queue.value = [current.value, ...next.filter(word => wordKey(word) !== key)]
    return
  }
  queue.value = next
  exampleIndex.value = 0
  revealed.value = false
}
watch([() => store.load, () => store.collectWord.words], ([loaded, collection]) => {
  if (!loaded) return
  const changed = collectedWords.value.map(wordKey).join('|') !== collection.map(wordKey).join('|')
  collectedWords.value = collection
  if (started.value && changed && !saving.value) refreshQueue(true)
})
function chooseDictionary() {
  selected.value = ''
  started.value = false
}
function reveal() {
  if (!current.value || revealed.value || saving.value) return
  revealed.value = true
  playAudio(current.value.word)
}
async function rate(rating: 'know' | 'fuzzy' | 'forgot') {
  if (!current.value || !revealed.value || saving.value) return
  saving.value = true
  error.value = ''
  const key = wordKey(current.value)
  try {
    const bucket = collectedWords.value.some(w => wordKey(w) === key) ? COLLECTION : selected.value
    const updated = rateMemoryCard(cards.value[key], rating)
    const dictionaries = {
      ...state.value.dictionaries,
      [bucket]: { cards: { ...state.value.dictionaries[bucket]?.cards, [key]: updated } },
    }
    if (bucket !== selected.value && state.value.dictionaries[selected.value]?.cards[key]) {
      dictionaries[selected.value] = { cards: { ...state.value.dictionaries[selected.value].cards, [key]: updated } }
    }
    await persist({ ...state.value, dictionaries })
    refreshQueue()
  } catch (e) {
    error.value = e instanceof Error ? e.message : '进度保存失败，请重试'
  } finally {
    saving.value = false
  }
}
function onKey(event: KeyboardEvent) {
  const target = event.target as HTMLElement
  if (
    searchActive.value ||
    event.repeat ||
    event.ctrlKey ||
    event.altKey ||
    event.metaKey ||
    target.closest('input, select, textarea, button, a, [contenteditable="true"]') ||
    !started.value
  )
    return
  if (event.code === 'Space') {
    event.preventDefault()
    reveal()
  } else if (revealed.value && ['1', '2', '3'].includes(event.key)) {
    event.preventDefault()
    void rate(({ '1': 'know', '2': 'fuzzy', '3': 'forgot' } as const)[event.key])
  }
}
function resumeReviews() {
  if (mounted && !searchActive.value && started.value && !saving.value && !busy.value) refreshQueue(true)
}
onMounted(() => {
  void load()
  window.addEventListener('keydown', onKey)
  window.addEventListener('focus', resumeReviews)
  document.addEventListener('visibilitychange', resumeReviews)
  timer = setInterval(resumeReviews, 15000)
})
onUnmounted(() => {
  mounted = false
  clearInterval(timer)
  window.removeEventListener('keydown', onKey)
  window.removeEventListener('focus', resumeReviews)
  document.removeEventListener('visibilitychange', resumeReviews)
})
</script>
<template>
  <main class="memory-page" :class="{ 'search-active': searchActive }">
    <WordSearchPanel inline @expanded="setSearchActive" />
    <header class="memory-heading">
      <div>
        <p>每天一点，记得更久</p>
        <h1>背单词</h1>
      </div>
      <button v-if="started" class="settings-button" :disabled="saving" @click="started = false">学习设置</button>
    </header>
    <p v-if="error" class="error" role="alert">{{ error }} <button v-if="!started" @click="load">重新加载</button></p>
    <p v-if="busy && !started" role="status" class="muted">正在载入你的学习计划…</p>
    <section v-else-if="!started" class="memory-settings">
      <h2>选择你的待背词源</h2>
      <p>
        先看单词和例句，回忆释义，再揭晓答案。每天优先复习到期单词。认识后逐步延长复习间隔；模糊或不认识会先进行短期巩固。
      </p>
      <label
        >选择词库<select v-model="selected" :disabled="busy">
          <option disabled value="">请选择词典</option>
          <option v-for="dict in dictionaries" :key="dict.id" :value="String(dict.id)">{{ dict.name }}</option>
        </select></label
      >
      <label>每日新词数量<input v-model.number="limit" type="number" min="1" max="200" :disabled="busy" /></label>
      <div class="limit-presets">
        <button v-for="n in [10, 20, 30, 50]" :key="n" :class="{ active: limit === n }" @click="limit = n">
          {{ n }} 个
        </button>
      </div>
      <small>每日新词上限 200 个；到期复习另计。进度随当前账号保存。</small>
      <button class="start-button" :disabled="busy || !selected" @click="start()">
        {{ busy ? '加载中…' : '开始学习' }}
      </button>
    </section>
    <template v-else-if="started">
      <div class="memory-progress">
        <span>今日新学 {{ todayLearned }} / {{ state.dailyLimit }}</span
        ><span>已复习 {{ todayReviewed }}</span
        ><span>待学习 {{ queue.length }} · 收藏 {{ collectedWords.length }}</span>
      </div>
      <section v-if="current" class="memory-card" @click="reveal">
        <div class="word-head">
          <h2>{{ current.word }}</h2>
          <div class="phonetic">
            <span>{{ settings.soundType === 'uk' ? '英' : '美' }}</span> /{{ phonetic || '—' }}/
            <button type="button" aria-label="播放读音" @click.stop="playAudio(current.word)">♫</button>
          </div>
        </div>
        <div
          v-if="!revealed"
          role="button"
          tabindex="0"
          class="reveal-prompt"
          @click="reveal"
          @keydown.enter.prevent="reveal"
        >
          <strong>请回忆单词的发音和释义</strong><small>点击这里或按空格键，显示译文并播放读音</small>
        </div>
        <div v-else class="word-meaning">
          <p v-for="(meaning, i) in current.trans" :key="i">
            <span>{{ meaning.pos }}</span> {{ meaning.cn }}
          </p>
        </div>
        <div class="examples">
          <h3>
            例句
            <button v-if="currentExamples.length > 1" type="button" class="example-switch" @click.stop="exampleIndex++">
              {{ (exampleIndex % currentExamples.length) + 1 }} / {{ currentExamples.length }} · 换一句
            </button>
          </h3>
          <div v-for="example in activeExample ? [activeExample] : []" :key="example.c" class="example">
            <template v-for="(token, j) in splitEnglishText(example.c)" :key="j">
              <button
                v-if="token.isWord"
                type="button"
                class="example-word"
                :class="{ 'example-target': token.text.toLowerCase() === current.word.toLowerCase() }"
                :aria-label="'查看 ' + token.text + ' 的释义并播放读音'"
                @click.stop="lookupWord($event, token.text, playAudio)"
              >
                {{ token.text }}
              </button>
              <span v-else>{{ token.text }}</span>
            </template>
            <VolumeIcon :simple="true" aria-label="朗读例句" :cb="() => playArticleTextAudio({ text: example.c })" />
            <p v-if="revealed">{{ example.cn }}</p>
          </div>
          <p v-if="!currentExamples.length" class="muted">当前词库暂未提供例句。</p>
        </div>
        <div v-if="revealed" class="rating-buttons">
          <button class="know" :disabled="saving" @click="rate('know')">
            认识
            <small>1 · {{ memoryRatingDelay(cards[wordKey(current)], 'know', clock) }}</small>
          </button>
          <button class="fuzzy" :disabled="saving" @click="rate('fuzzy')">模糊 <small>2 · 10 分钟后</small></button>
          <button class="forgot" :disabled="saving" @click="rate('forgot')">不认识 <small>3 · 1 分钟后</small></button>
        </div>
        <p v-if="saving" class="muted" role="status">正在保存进度…</p>
      </section>
      <section v-else class="memory-settings">
        <template v-if="!words.length && !collectedWords.length">
          <h2>还没有待背单词</h2>
          <p>请选择词典中的词进行学习，或前往“选词”，将感兴趣的词添加到背单词。</p>
          <button class="start-button" @click="chooseDictionary">选择词典</button>
          <NuxtLink class="start-button" to="/word-search">去选词添加单词</NuxtLink>
        </template>
        <template v-else-if="pending.relearning">
          <h2>这一轮练习完成，稍后再巩固</h2>
          <p>
            还有 {{ pending.relearning }} 个模糊或不认识的单词待复测，约
            {{ retryMinutes }} 分钟后继续。到时会自动显示，也可以稍后回来。
          </p>
        </template>
        <template v-else>
          <h2>🎉🎉🎉恭喜 你的任务已完成</h2>
          <p>今日新学与到期复习已完成。认识的单词也会继续安排复习。</p>
          <p v-if="nextReviewText">下次复习：{{ nextReviewText }}，回来后会优先展示。</p>
        </template>
        <button v-if="words.length || collectedWords.length" class="start-button" @click="refreshQueue">
          检查到期复习
        </button>
      </section>
    </template>
    <WordLookupPopover />
  </main>
</template>
<style scoped lang="scss">
.memory-page.search-active > :not(.search-page) { visibility: hidden; pointer-events: none; }
.memory-page {
  box-sizing: border-box;
  max-width: 900px;
  margin: auto;
  padding: 60px 28px 40px;
  color: var(--color-main-text);
}
.memory-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 30px;
  h1 {
    font-size: 30px;
    margin: 5px 0;
  }
  p {
    color: var(--color-font-3);
    font-size: 13px;
    margin: 0;
  }
}
button {
  cursor: pointer;
  font: inherit;
}
button:disabled {
  opacity: 0.5;
  cursor: wait;
}
.settings-button {
  border: 1px solid var(--color-item-border);
  border-radius: 10px;
  padding: 9px 14px;
  background: var(--color-second);
  color: inherit;
}
.memory-settings {
  padding: 32px;
  border-radius: 18px;
  background: var(--color-second);
  h2 {
    margin-top: 0;
  }
  p,
  small {
    color: var(--color-font-3);
    line-height: 1.7;
  }
  label {
    display: flex;
    flex-direction: column;
    gap: 9px;
    margin: 25px 0 16px;
    font-size: 14px;
  }
  select,
  input {
    padding: 12px;
    border: 1px solid var(--color-item-border);
    border-radius: 9px;
    background: var(--color-primary);
    color: inherit;
    font: inherit;
  }
}
.limit-presets {
  display: flex;
  gap: 10px;
  margin-bottom: 20px;
  button {
    padding: 8px 16px;
    border: 1px solid var(--color-item-border);
    background: transparent;
    border-radius: 8px;
    color: inherit;
  }
  .active {
    background: #7db6b7;
    color: #102e30;
  }
}
.start-button {
  box-sizing: border-box;
  text-align: center;
  text-decoration: none;
  display: block;
  width: 100%;
  padding: 14px;
  margin-top: 25px;
  border: 0;
  border-radius: 10px;
  background: #7db6b7;
  color: #102e30;
  font-weight: 600;
}
.memory-progress {
  display: flex;
  gap: 22px;
  flex-wrap: wrap;
  font-size: 13px;
  margin: 0 0 18px;
  color: var(--color-font-3);
}
.memory-card {
  overflow: hidden;
  border-radius: 18px;
  background: var(--color-second);
  box-shadow: 0 8px 40px #00000005;
}
.word-head {
  padding: 35px 20px;
  text-align: center;
  background: linear-gradient(120deg, #75b2b9, #a6c8be);
  color: #153a3c;
  h2 {
    font-size: clamp(38px, 6vw, 64px);
    font-weight: 500;
    margin: 0 0 15px;
  }
}
.phonetic {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  font-size: 20px;
  span {
    background: #153a3c10;
    border-radius: 6px;
    font-size: 13px;
    padding: 4px 8px;
  }
  button {
    border: 0;
    background: transparent;
    color: inherit;
    font-size: 23px;
  }
}
.reveal-prompt {
  margin: 24px;
  padding: 26px 12px;
  border-radius: 12px;
  background: var(--color-primary);
  text-align: center;
  cursor: pointer;
  strong {
    display: block;
    font-size: 20px;
    font-weight: 500;
  }
  small {
    display: block;
    margin-top: 12px;
    color: var(--color-font-3);
    font-size: 13px;
  }
}
.word-meaning {
  padding: 12px 28px;
  background: #89bdbc20;
  p {
    font-size: 20px;
    line-height: 1.7;
  }
  span {
    font-size: 14px;
    color: var(--color-font-3);
  }
}
.examples {
  padding: 10px 28px 24px;
  h3 {
    font-size: 14px;
    color: var(--color-font-3);
    font-weight: 400;
    border-bottom: 1px solid var(--color-item-border);
    padding-bottom: 14px;
  }
}
.example {
  font-size: 21px;
  line-height: 1.7;
  margin: 22px 0;
  p {
    font-size: 17px;
    color: var(--color-font-3);
    margin: 8px 0;
  }
}
.example-word {
  display: inline;
  border: 0;
  border-radius: 3px;
  padding: 3px 0;
  background: transparent;
  color: inherit;
  font-size: inherit;
  line-height: inherit;
  touch-action: manipulation;
  &:hover,
  &:focus-visible {
    background: #99c7bb40;
  }
}
.example-target {
  color: #d27759;
}
.rating-buttons {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  padding: 8px 24px 24px;
  button {
    border: 0;
    border-radius: 10px;
    padding: 15px 8px;
    color: #173338;
    font-size: 19px;
  }
  small {
    display: block;
    font-size: 12px;
    margin-top: 7px;
  }
  .know {
    background: #9acbbb;
  }
  .fuzzy {
    background: #f0ce80;
  }
  .forgot {
    background: #eaa88c;
  }
}
.muted {
  font-size: 13px;
  color: var(--color-font-3);
  text-align: center;
}
.error {
  padding: 12px;
  background: #ee8a8a22;
  border-radius: 8px;
  color: #cb5353;
}
.example-switch {
  float: right;
  font-size: 12px;
  padding: 2px 0;
  color: inherit;
  background: transparent;
  border: 0;
}
@media (max-width: 768px) {
  .memory-page {
    height: calc(100dvh - var(--mobile-nav-height, 72px));
    padding: 10px 12px calc(10px + env(safe-area-inset-bottom));
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }
  .memory-heading {
    flex-shrink: 0;
    margin-bottom: 8px;
    h1 {
      font-size: 22px;
      margin: 0;
    }
    p {
      display: none;
    }
  }
  .settings-button {
    padding: 7px 10px;
    font-size: 12px;
    min-height: 36px;
  }
  .memory-progress {
    font-size: 11px;
    gap: 10px;
    margin-bottom: 8px;
    flex-shrink: 0;
  }
  .memory-card {
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
    border-radius: 14px;
  }
  .word-head {
    padding: 14px 12px;
    flex-shrink: 0;
    h2 {
      font-size: 36px;
      line-height: 1.2;
      margin: 0 0 8px;
      overflow-wrap: anywhere;
    }
  }
  .phonetic {
    font-size: 16px;
    gap: 8px;
    button {
      min-width: 36px;
      min-height: 32px;
    }
  }
  .reveal-prompt {
    margin: 12px;
    padding: 16px 10px;
    flex-shrink: 0;
    strong {
      font-size: 16px;
    }
    small {
      font-size: 11px;
      margin-top: 8px;
    }
  }
  .word-meaning {
    padding: 8px 16px;
    max-height: 24%;
    overflow: auto;
    flex-shrink: 0;
    p {
      font-size: 16px;
      line-height: 1.5;
      margin: 4px 0;
    }
  }
  .memory-settings {
    padding: 20px;
    overflow: auto;
    h2 {
      font-size: 20px;
    }
    label {
      margin: 16px 0 10px;
    }
  }
  .examples {
    padding: 0 16px 8px;
    flex: 1;
    min-height: 0;
    overflow: auto;
    h3 {
      font-size: 12px;
      margin: 10px 0;
      padding-bottom: 8px;
    }
  }
  .example {
    font-size: 17px;
    line-height: 1.55;
    margin: 10px 0;
    p {
      font-size: 14px;
      line-height: 1.5;
      margin: 7px 0;
    }
  }
  .rating-buttons {
    flex-shrink: 0;
    gap: 8px;
    padding: 8px 12px 12px;
    button {
      font-size: 16px;
      padding: 10px 5px;
      min-height: 54px;
    }
    small {
      font-size: 11px;
      margin-top: 5px;
    }
  }
  .error {
    flex-shrink: 0;
    font-size: 12px;
    margin: 4px 0;
  }
  .muted {
    margin: 6px;
    font-size: 11px;
  }
}
</style>
