<script setup lang="ts">
import { computed, ref, watch, onMounted, onUnmounted } from 'vue'
import { useRoute } from 'vue-router'
import { createSearchHistorySync } from '@/core/utils/search-history-sync'
import { privateApi, currentAccount } from '@/core/utils/account'
import { isEnglishSearchTerm } from '@/core/utils/search-history'
import { createDictionarySearch } from '@/core/utils/dictionary-search'
import { accountStorageKey } from '@/core/utils/private-storage'
import { collectForMemory } from '@/core/utils/collected-words'
import { useBaseStore } from '@/core/stores/base'
import { splitEnglishText } from '@/core/utils/wordLookup'
import { usePlayWordAudio } from '@/core/hooks/sound'
import { usePlayArticleTextAudio } from '@/core/hooks/article'
import { VolumeIcon } from '@/base'
import type { Word } from '@/core/types'
const props = withDefaults(defineProps<{ inline?: boolean }>(), { inline: false })
const emit = defineEmits<{ expanded: [value: boolean] }>()
const expanded = ref(!props.inline)
const viewportHeight = ref(0)
function resizeSearchViewport() { viewportHeight.value = window.visualViewport ? window.visualViewport.height + window.visualViewport.offsetTop : window.innerHeight }
function expandSearch() {
  if (!props.inline || expanded.value) return
  expanded.value = true
  emit('expanded', true)
  void historySync.sync(true)
}
function closeSearch() {
  if (!props.inline) return
  generation++; clearTimeout(timer)
  selected.value = null; query.value = ''; error.value = ''; busy.value = false
  expanded.value = false
  emit('expanded', false)
  queryInput.value?.blur()
}
const queryInput = ref<HTMLInputElement>()
const isChineseQuery = (value: string) => /[\u3400-\u4dbf\u4e00-\u9fff]/.test(value)
const chineseQuery = computed(() => isChineseQuery(query.value))
const store = useBaseStore()
const playWord = usePlayWordAudio()
const { playArticleTextAudio } = usePlayArticleTextAudio()
const query = ref(''),
  error = ref(''),
  busy = ref(false),
  saving = ref(false),
  detailBusy = ref(false),
  detailError = ref('')
const detailTranslations = ref<Record<string, string>>({})
const results = ref<Word[]>([]),
  selected = ref<Word | null>(null),
  history = ref<string[]>([])
const examples = ref<Record<string, { c: string; cn: string }[]>>({})
const rich = ref<Record<string, Word>>({})
let timer: ReturnType<typeof setTimeout>,
  generation = 0,
  alive = true
const detail = computed(() =>
  selected.value ? { ...selected.value, ...rich.value[selected.value.word.toLowerCase()] } : null
)
const sentences = computed(() =>
  [
    ...new Map(
      [...(detail.value?.sentences || []), ...(examples.value[detail.value?.word.toLowerCase() || ''] || [])].map(s => [
        s.c,
        s,
      ])
    ).values(),
  ]
    .sort((a, b) => a.c.length - b.c.length)
    .slice(0, 3)
)
const etymology = computed(() =>
  (detail.value?.etymology || []).filter(
    item => item.t?.toLowerCase().split(/[:：]/)[0].trim() === detail.value?.word.toLowerCase()
  )
)
const addingWords = ref(new Set<string>())
const collectedWords = computed(() => new Set(store.collectWord.words.map(w => w.word.trim().toLowerCase())))
function isAdded(word: Word) {
  return collectedWords.value.has(word.word.trim().toLowerCase())
}
async function addResult(word: Word) {
  const key = word.word.trim().toLowerCase()
  if (isAdded(word) || addingWords.value.has(key)) return
  addingWords.value = new Set([...addingWords.value, key])
  try {
    await collectForMemory({ ...word, ...rich.value[key] })
    rememberSearch(word.word)
  } finally {
    const next = new Set(addingWords.value)
    next.delete(key)
    addingWords.value = next
  }
}
const collected = computed(() =>
  store.collectWord.words.some(w => w.word.toLowerCase() === detail.value?.word.toLowerCase())
)
const searchWords = createDictionarySearch(async text => {
  const result = await privateApi('dictionary/search?' + new URLSearchParams({ q: text }))
  return result.words
})
const historySyncError = ref('')
const historyOwner = currentAccount.value?.id
const historyKey = accountStorageKey('word-search-history')
const historyMetaKey = accountStorageKey('word-search-history-sync-v1')
let localHistory: unknown = [], localMeta = {}
try {
  localHistory = JSON.parse(localStorage.getItem(historyKey) || '[]')
  localMeta = JSON.parse(localStorage.getItem(historyMetaKey) || '{}') || {}
} catch {}
const historySync = createSearchHistorySync({
  active: () => alive && !!historyOwner && currentAccount.value?.id === historyOwner,
  initial: localHistory,
  meta: localMeta,
  request: async (method, data) => {
    const response = await privateApi('search-history', method, data)
    if (alive && currentAccount.value?.id === historyOwner) {
      for (const word of response.entries || []) {
        const key = word.word.toLowerCase()
        rich.value[key] ||= word
      }
    }
    return response
  },
  publish: words => { history.value = words },
  persist: (words, meta) => {
    localStorage.setItem(historyKey, JSON.stringify(words))
    localStorage.setItem(historyMetaKey, JSON.stringify(meta))
  },
  error: message => { historySyncError.value = message },
})
function rememberSearch(value: string) { historySync.record(value) }
function refreshHistory() { if (!document.hidden && expanded.value) void historySync.sync(true) }
function historySummary(word: string) { return rich.value[word]?.trans?.slice(0, 2).map(t => `${t.pos} ${t.cn}`.trim()).join('；') || '点击查看释义与读音' }
function historyWord(word: string): Word { return rich.value[word] || { word, trans: [] } as unknown as Word }

const searchRoute = useRoute()
function clearSearch() {
  query.value = ''
  queryInput.value?.focus()
}
async function repeatSearch(word: string) {
  if (!isEnglishSearchTerm(word)) return
  const key = word.toLowerCase()
  const cached = rich.value[key] || results.value.find(item => item.word.toLowerCase() === key)
  query.value = ''
  clearTimeout(timer)
  if (cached) {
    results.value = [cached]
    open(cached)
    return
  }
  const version = ++generation
  selected.value = null
  busy.value = true
  error.value = ''
  playWord(word, false)
  try {
    const result = await privateApi('dictionary/lookup?' + new URLSearchParams({ word }))
    if (!alive || version !== generation) return
    if (result.success && result.data) {
      results.value = [result.data]
      open(result.data, false)
    } else {
      const words = await searchWords(word)
      if (alive && version === generation) {
        results.value = words
        error.value = '原查询没有精确词条，请从相近词中选择。'
      }
    }
  } catch (e) {
    if (alive && version === generation) error.value = e instanceof Error ? e.message : '无法打开历史词条'
  } finally {
    if (alive && version === generation) busy.value = false
  }
}
function backToResults() {
  generation++
  selected.value = null
  detailBusy.value = false
}
async function search(recordHistory = true) {
  clearTimeout(timer)
  const version = ++generation,
    text = query.value.trim()
  selected.value = null
  error.value = ''
  if (!text) {
    results.value = []
    busy.value = false
    return
  }
  busy.value = true
  try {
    const words = await searchWords(text)
    if (alive && version === generation) {
      results.value = words
      if (recordHistory && words.length) rememberSearch(text)
    }
  } catch (e) {
    if (alive && version === generation) error.value = e instanceof Error ? e.message : '搜索失败'
  } finally {
    if (alive && version === generation) busy.value = false
  }
}
watch(
  query,
  () => {
    generation++
    clearTimeout(timer)
    selected.value = null
    error.value = ''
    if (!query.value.trim()) {
      results.value = []
      busy.value = false
      return
    }
    timer = setTimeout(() => void search(false), 300)
  },
  { flush: 'sync' }
)
function open(word: Word, autoplay = true) {
  const version = ++generation
  clearTimeout(timer)
  busy.value = false
  selected.value = word
  error.value = ''
  if (autoplay) playWord(word.word)
  void loadDetails(word, version)
  rememberSearch(word.word)
}
async function add() {
  if (!detail.value || saving.value) return
  saving.value = true
  try {
    await collectForMemory(detail.value)
  } finally {
    saving.value = false
  }
}
onMounted(() => {
  if (expanded.value) void historySync.sync()
  resizeSearchViewport()
  window.visualViewport?.addEventListener('resize', resizeSearchViewport)
  window.visualViewport?.addEventListener('scroll', resizeSearchViewport)
  window.addEventListener('resize', resizeSearchViewport)
  document.addEventListener('visibilitychange', refreshHistory)
  window.addEventListener('focus', refreshHistory)
  const initial = props.inline ? undefined : searchRoute.query.q
  if (typeof initial === 'string' && initial.trim() && initial.length <= 40) {
    query.value = initial.trim()
    void search()
  }
})
async function loadDetails(word: Word, version = generation, force = false) {
  const key = word.word.toLowerCase()
  detailBusy.value = true
  detailError.value = ''
  const current = () => alive && version === generation && selected.value?.word.toLowerCase() === key
  try {
    let data = !force && rich.value[key]?.detailStatus === 'ready' ? rich.value[key] : null
    if (!data) {
      const response = await privateApi('dictionary/detail?' + new URLSearchParams({ word: word.word }))
      if (!current()) return
      if (!response.success || !response.data) throw new Error('扩展资料暂不可用，可重试')
      data = response.data as Word
      rich.value[key] = data
    }
    if (!current()) return
    detailBusy.value = false
    detailError.value = data.detailWarning || ''
    let translationSize = 0
    const texts = [
      ...new Set(
        [...(data.sentences || []).filter(s => !s.cn).map(s => s.c), ...(data.etymology || []).map(e => e.d)].filter(
          text => text && text.length <= 1000
        )
      ),
    ]
      .filter(text => !detailTranslations.value[text])
      .slice(0, 6)
      .filter(text => {
        if (translationSize + text.length > 2700) return false
        translationSize += text.length
        return true
      })
    if (texts.length) {
      const translated = await privateApi('translate', 'POST', { texts })
      if (!current()) return
      texts.forEach((text, index) => {
        if (translated.translations?.[index]) detailTranslations.value[text] = translated.translations[index]
      })
      examples.value[key] = (data.sentences || []).map(s => ({ ...s, cn: s.cn || detailTranslations.value[s.c] || '' }))
      if (translated.translations?.some(t => !t)) detailError.value ||= '部分中文对照暂未加载，点击重试可继续。'
    } else
      examples.value[key] = (data.sentences || []).map(s => ({ ...s, cn: s.cn || detailTranslations.value[s.c] || '' }))
  } catch (e) {
    if (current()) detailError.value = e instanceof Error ? e.message : '资料暂未加载，请重试'
  } finally {
    if (current()) detailBusy.value = false
  }
}
onUnmounted(() => {
  historySync.dispose()
  if (props.inline && expanded.value) emit('expanded', false)
  window.visualViewport?.removeEventListener('resize', resizeSearchViewport)
  window.visualViewport?.removeEventListener('scroll', resizeSearchViewport)
  window.removeEventListener('resize', resizeSearchViewport)
  document.removeEventListener('visibilitychange', refreshHistory)
  window.removeEventListener('focus', refreshHistory)
  alive = false
  generation++
  clearTimeout(timer)
})
</script>
<template>
  <section class="search-page" :class="{ 'search-inline': inline, 'search-expanded': inline && expanded }" :style="viewportHeight ? { '--search-viewport-height': viewportHeight + 'px' } : undefined" @keydown.esc.prevent.stop="closeSearch">
    <div class="search-toolbar">
      <form role="search" @submit.prevent="search()">
        <IconFluentSearch24Regular class="search-symbol" />
        <div class="search-input-wrap">
          <input ref="queryInput" v-model="query" :aria-label="inline ? '选词' : '搜索单词'" :placeholder="inline && !expanded ? '选词' : '中文或英文'" autocomplete="off" autocapitalize="none" spellcheck="false" maxlength="40" enterkeyhint="search" :aria-expanded="inline ? expanded : undefined" @focus="expandSearch" />
          <button v-if="query" type="button" class="clear-search" aria-label="清空搜索" @click="clearSearch">×</button>
        </div>
        <button type="submit" class="search-submit" aria-label="搜索单词" :disabled="!query.trim()">搜索</button>
      </form>
      <button v-if="inline && expanded" type="button" class="cancel-search" @click="closeSearch">取消</button>
      <NuxtLink v-else-if="!inline" to="/memorize" class="cancel-search">取消</NuxtLink>
    </div>
    <div v-if="expanded" class="search-body" tabindex="0" aria-label="选词内容">
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="busy" role="status">正在查找…</p>
    <p v-if="!detail && historySyncError" class="muted" role="status">{{ historySyncError }} <button type="button" @click="historySync.sync(true)">重试同步</button></p>
    <section v-if="!detail && !query.trim() && history.length" class="recent-searches" aria-label="最近查询">
      <h3>最近查询 <span>{{ history.length }} / 30</span></h3>
      <div class="history-items">
        <div v-for="word in history" :key="word" class="history-row">
          <span class="history-status" :class="{ known: isAdded(historyWord(word)) }" aria-hidden="true">{{ isAdded(historyWord(word)) ? '✓' : '○' }}</span>
          <button type="button" class="history" @click="repeatSearch(word)"><strong>{{ word }}</strong><span>{{ historySummary(word) }}</span></button>
          <button type="button" class="result-add" :disabled="!rich[word] || isAdded(historyWord(word)) || addingWords.has(word)" :aria-label="isAdded(historyWord(word)) ? word + ' 已加入背单词' : '添加 ' + word + ' 到背单词'" @click="addResult(historyWord(word))">{{ isAdded(historyWord(word)) ? '✓' : addingWords.has(word) ? '…' : '＋' }}</button>
        </div>
      </div>
    </section>
    <p v-if="!detail && !query.trim() && !history.length" class="muted empty-history">暂无最近查询，输入中文或英文开始选词。</p>
    <template v-if="detail">
      <button class="back" @click="backToResults">‹ 返回结果</button>
      <section class="detail">
        <h2>
          {{ detail.word }} <VolumeIcon :simple="true" aria-label="播放单词读音" :cb="() => playWord(detail!.word)" />
        </h2>
        <p class="phonetic">
          <template v-if="detail.phonetic0 && detail.phonetic1 && detail.phonetic0 !== detail.phonetic1"
            ><span>英 /{{ detail.phonetic0 }}/</span><br /><span>美 /{{ detail.phonetic1 }}/</span></template
          >
          <span v-else-if="detail.phonetic1 || detail.phonetic0"
            >音标 /{{ detail.phonetic1 || detail.phonetic0 }}/</span
          >
          <span v-else>{{ detailBusy ? '正在补充音标…' : '资料源暂未提供音标' }}</span>
        </p>
        <p v-for="(t, i) in detail.trans" :key="i">
          <small>{{ t.pos }}</small> {{ t.cn }}
        </p>
        <button class="add" :disabled="saving || collected" @click="add">
          {{ collected ? '已加入背单词' : saving ? '正在保存…' : '＋ 加入背单词' }}
        </button>
      </section>
      <p v-if="detailBusy" class="muted" role="status">正在补充音标、例句和词源…</p>
      <p v-if="detailError" class="detail-warning" role="status">
        {{ detailError }}
        <button type="button" :disabled="detailBusy" @click="loadDetails(selected!, generation, true)">重试资料</button>
      </p>
      <section class="detail">
        <h3>例句</h3>
        <p v-if="sentences.length" class="muted example-hint">点击例句中的单词听读音，小喇叭朗读整句。</p>
        <div v-for="s in sentences" :key="s.c" class="example">
          <span class="example-text"
            ><template v-for="(token, index) in splitEnglishText(s.c)" :key="index"
              ><button
                v-if="token.isWord"
                type="button"
                class="example-word"
                :aria-label="'播放 ' + token.text + ' 的读音'"
                @click.stop="playWord(token.text)"
              >
                {{ token.text }}</button
              ><span v-else>{{ token.text }}</span></template
            ></span
          >
          <VolumeIcon :simple="true" aria-label="朗读例句" :cb="() => playArticleTextAudio({ text: s.c })" />
          <p>{{ s.cn }}</p>
        </div>
        <p v-if="!sentences.length && !detailBusy" class="muted">资料源暂未提供此词的例句。</p>
      </section>
      <section class="detail">
        <h3>构词助记 · 词源</h3>
        <div v-for="(item, i) in detail.mnemonics || []" :key="'memory-' + i">
          <strong>{{ item.t }}</strong>
          <p class="etymology">{{ item.d }}</p>
        </div>
        <div v-for="(item, i) in etymology" :key="i">
          <strong>{{ item.t }}</strong>
          <p class="etymology">{{ item.d }}</p>
          <p v-if="detailTranslations[item.d]" class="muted">{{ detailTranslations[item.d] }}</p>
        </div>
        <p v-if="!etymology.length && !detail.mnemonics?.length && !detailBusy" class="muted">
          资料源暂未提供可靠的构词与词源资料。
        </p>
      </section>
      <p v-if="detail.detailSources?.length" class="detail-attribution">
        <template v-for="source in detail.detailSources" :key="source.url"
          >资料：<a :href="source.url" target="_blank" rel="noopener noreferrer">{{ source.name }}</a> ·
          <a :href="source.licenseUrl" target="_blank" rel="noopener noreferrer">{{ source.license }}</a></template
        >
        <span v-if="sentences.some(s => detailTranslations[s.c]) || etymology.some(e => detailTranslations[e.d])">
          · 中文对照为机器翻译</span
        >
      </p>
    </template>
    <template v-else>
      <p v-if="query && !busy && results.length" class="muted">{{ chineseQuery ? '以下为中文释义匹配的英文词，优先显示贴切、常用的词。' : '选择你想查的词；拼写不一致时，下方为相近词建议。' }}</p>
      <div v-for="word in results" :key="word.word" class="result-row">
        <button type="button" class="result" @click="open(word)">
          <strong>{{ word.word }}</strong
          ><span>{{ word.trans.map(t => t.pos + ' ' + t.cn).join('；') }}</span>
        </button>
        <button
          type="button"
          class="result-add"
          :class="{ added: isAdded(word) }"
          :disabled="isAdded(word) || addingWords.has(word.word.trim().toLowerCase())"
          :aria-label="isAdded(word) ? word.word + ' 已加入背单词' : '添加 ' + word.word + ' 到背单词'"
          @click.stop="addResult(word)"
        >
          {{ isAdded(word) ? '✓' : addingWords.has(word.word.trim().toLowerCase()) ? '…' : '＋' }}
        </button>
      </div>
      <p v-if="query && !busy && !results.length && !error" class="muted">
        {{ chineseQuery ? '没有找到对应英文词，请缩短中文或换一个近义词，如“笔记本电脑”改为“电脑”。' : '没有找到匹配单词，请减少几个字母或检查拼写。' }}
      </p>
    </template>
    </div>
  </section>
</template>
<style scoped>
.search-page { box-sizing: border-box; max-width: 800px; height: var(--search-viewport-height, 100dvh); margin: auto; padding: 24px 20px; display: flex; flex-direction: column; min-width: 0; min-height: 0; overflow: hidden; color: var(--color-main-text); }
.search-toolbar { display: flex; align-items: center; gap: 12px; flex-shrink: 0; padding-bottom: 14px; }
.search-toolbar form { margin: 0; min-width: 0; flex: 1; align-items: center; border-radius: 12px; background: var(--color-second); padding-left: 12px; }
.search-symbol { flex-shrink: 0; font-size: 22px; opacity: .55; }
.search-toolbar input { border: 0; background: transparent; padding: 12px 38px 12px 2px; height: 46px; }
.search-toolbar .search-submit { flex-shrink: 0; border: 0; background: transparent; padding: 10px; font-size: 14px; }
.search-toolbar .cancel-search { border: 0; padding: 8px 0; background: transparent; color: #348f80; font-size: 16px; white-space: nowrap; }
.search-body { flex: 1; min-height: 0; overflow-y: auto; overflow-x: hidden; overscroll-behavior: contain; -webkit-overflow-scrolling: touch; padding-bottom: calc(24px + env(safe-area-inset-bottom)); outline: none; }
.search-inline:not(.search-expanded) { width: 100%; max-width: none; height: 46px; flex-shrink: 0; padding: 0; margin: 0 0 12px; overflow: visible; }
.search-inline:not(.search-expanded) .search-toolbar { padding: 0; }
.search-inline:not(.search-expanded) .search-submit { display: none; }
.search-inline.search-expanded { position: fixed; z-index: 900; top: 0; left: var(--aside-width, 72px); right: 0; max-width: none; background: var(--color-primary); padding: 20px max(20px, calc((100vw - var(--aside-width, 72px) - 760px) / 2)); }
a {
  color: inherit;
  text-decoration: none;
}
form {
  display: flex;
  gap: 8px;
  margin: 12px 0 20px;
}
.search-input-wrap {
  position: relative;
  display: flex;
  flex: 1;
  min-width: 0;
}
.search-input-wrap input {
  width: 100%;
  box-sizing: border-box;
  padding-right: 48px;
}
button.clear-search {
  position: absolute;
  right: 4px;
  top: 50%;
  transform: translateY(-50%);
  width: 40px;
  height: 40px;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: transparent;
  font-size: 25px;
  line-height: 1;
  opacity: 0.65;
}
.clear-search:hover,
.clear-search:focus-visible {
  background: var(--color-fourth);
  opacity: 1;
}
.recent-searches h3 { display: flex; justify-content: space-between; font-size: 14px; font-weight: 500; margin: 4px 0 12px; opacity: .65; }
.recent-searches h3 span { font-size: 12px; }
.history-items { display: flex; flex-direction: column; background: var(--color-second); border-radius: 12px; overflow: hidden; }
.history-row { display: flex; gap: 12px; align-items: center; padding: 14px 12px; border-bottom: 1px solid var(--color-item-border); }
.history-row:last-child { border-bottom: 0; }
.history-status { flex-shrink: 0; color: #68b4a8; font-size: 25px; width: 26px; text-align: center; }
.history-status.known { color: #8b9995; }
.history-row .history { flex: 1; min-width: 0; max-width: none; padding: 0; border: 0; background: transparent; text-align: left; white-space: normal; }
.history strong { display: block; font-size: 20px; font-weight: 500; overflow-wrap: anywhere; line-height: 1.35; }
.history span { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; font-size: 13px; opacity: .6; line-height: 1.5; margin-top: 5px; }
.history-row .result-add { width: 36px; height: 36px; font-size: 22px; border-radius: 6px; }
.empty-history { padding: 24px 0; text-align: center; }
input {
  flex: 1;
  min-width: 0;
  padding: 14px;
  border: 1px solid var(--color-item-border);
  border-radius: 12px;
  background: var(--color-second);
  color: inherit;
  font-size: 16px;
}
button {
  font: inherit;
  color: inherit;
  cursor: pointer;
  border: 1px solid var(--color-item-border);
  background: var(--color-second);
  border-radius: 9px;
  padding: 10px 14px;
}
button:disabled {
  opacity: 0.6;
}
.result-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 8px 0;
  padding-right: 12px;
  background: var(--color-second);
  border: 1px solid var(--color-item-border);
  border-radius: 10px;
}
.result {
  flex: 1;
  min-width: 0;
  display: block;
  text-align: left;
  margin: 0;
  padding: 16px;
  border: 0;
  background: transparent;
}
.result-add {
  flex-shrink: 0;
  width: 44px;
  height: 44px;
  padding: 0;
  font-size: 26px;
  line-height: 1;
  color: #348f80;
  border-color: #348f8066;
}
.result-add.added {
  font-size: 22px;
  background: #99c7bb25;
}
.result strong {
  overflow-wrap: anywhere;
  display: block;
  font-size: 21px;
}
.result span {
  display: block;
  margin-top: 8px;
  opacity: 0.65;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 14px;
}
.detail {
  padding: 18px;
  margin: 12px 0;
  border-radius: 12px;
  background: var(--color-second);
  line-height: 1.7;
}
.detail-attribution {
  font-size: 12px;
  line-height: 1.6;
  opacity: 0.7;
}
.detail-attribution a {
  text-decoration: underline;
}
.detail-warning {
  font-size: 13px;
  line-height: 1.6;
}
.detail h2 {
  overflow-wrap: anywhere;
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 0;
  font-size: 30px;
}
.phonetic,
.muted,
small {
  opacity: 0.65;
}
.add {
  width: 100%;
  background: #99c7bb;
  margin-top: 12px;
  color: #173d36;
}
.example {
  margin: 16px 0;
}
.example-text {
  white-space: pre-wrap;
}
.example-word {
  display: inline;
  border: 0;
  border-radius: 3px;
  padding: 3px 0;
  background: transparent;
  color: inherit;
  line-height: inherit;
  touch-action: manipulation;
}
.example-word:hover,
.example-word:focus-visible {
  background: #99c7bb40;
  color: #348f80;
}
.example-hint {
  font-size: 12px;
}
.example p {
  font-size: 14px;
  opacity: 0.7;
  margin-top: 5px;
}
.etymology {
  white-space: pre-wrap;
  font-size: 15px;
}
.back {
  border: 0;
  background: transparent;
  padding-left: 0;
}
@media (max-width: 768px) {
  .search-page {
    height: calc(var(--search-viewport-height, 100dvh) - var(--mobile-nav-height, 72px));
    padding: 10px 12px 0;
  }
  .search-inline.search-expanded { top: var(--mobile-nav-height, 72px); left: 0; padding: 10px 12px 0; }
  .search-inline:not(.search-expanded) { height: 46px; padding: 0; }
  .search-toolbar { gap: 10px; }
  .history-row { padding: 12px 10px; gap: 10px; }
  .detail {
    padding: 16px;
  }
  h3 {
    font-size: 17px;
  }
}
</style>
