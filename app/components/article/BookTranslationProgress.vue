<script setup lang="ts">
import { ref, watch, onMounted, onUnmounted } from 'vue'
import { currentAccount, privateApi } from '@/core/utils/account'
import { genArticleSectionData } from '@/core/hooks/article'
import { readArticleTranslations, translationSourceHash } from '@/core/utils/article-translations'
import type { Article } from '@/core/types'
const props = defineProps<{ bookId: string | number; article?: Article }>()
const emit = defineEmits<{ updated: [article: Article] }>()
type Job = {
  status: string
  percent: number
  total: number
  completed: number
  total_chapters: number
  completed_chapters: number
  error: string
}
const job = ref<Job | null>(null),
  busy = ref(false),
  error = ref(''),
  loaded = ref(false)
const owner = currentAccount.value?.id
let mounted = false,
  generation = 0,
  lastLoad = 0
let timer: ReturnType<typeof setInterval> | undefined
function applyTranslation(data: any) {
  const article = props.article
  if (!article || !data || String(data.id) !== String(article.id)) return
  let changed = false
  if (data.title === article.title && data.titleTranslate?.trim() && !article.titleTranslate?.trim()) {
    article.titleTranslate = data.titleTranslate
    changed = true
  }
  if (!article.text || !data.textTranslate || data.translationSourceHash !== translationSourceHash(article.text)) {
    if (changed) emit('updated', article)
    return
  }
  if (!article.sections?.length) genArticleSectionData(article)
  const grid = readArticleTranslations(
    { ...article, ...data },
    article.sections.map(row => row.length)
  )
  article.sections.forEach((row, i) =>
    row.forEach((sentence, j) => {
      if (!sentence.translate?.trim() && grid[i]?.[j]?.trim()) {
        sentence.translate = grid[i][j]
        changed = true
      }
    })
  )
  if (changed) {
    article.textTranslate = article.sections.map(row => row.map(s => s.translate || '').join('\n')).join('\n\n')
    article.translationLayout = article.sections.map(row => row.length)
    article.translationSourceHash = translationSourceHash(article.text)
    emit('updated', article)
  }
}
async function load() {
  if (!mounted || busy.value || !String(props.bookId).startsWith('custom-dict-')) return
  const version = generation
  busy.value = true
  try {
    const query = new URLSearchParams({ book: String(props.bookId) })
    if (props.article?.id != null && props.article.id !== -1) query.set('article', String(props.article.id))
    const r = await privateApi('book-translation?' + query)
    if (!mounted || version !== generation || owner !== currentAccount.value?.id) return
    job.value = r.job
    applyTranslation(r.translation)
    loaded.value = true
    error.value = ''
    lastLoad = Date.now()
  } catch (e) {
    if (mounted && version === generation) error.value = e instanceof Error ? e.message : '无法获取后台翻译进度'
  } finally {
    if (version === generation) busy.value = false
  }
}
async function start() {
  if (busy.value) return
  const version = generation
  busy.value = true
  error.value = ''
  try {
    const r = await privateApi('book-translation', 'POST', { book_id: String(props.bookId) })
    if (mounted && version === generation && owner === currentAccount.value?.id) {
      job.value = r.job
      loaded.value = true
      lastLoad = 0
    }
  } catch (e) {
    if (mounted && version === generation) error.value = e instanceof Error ? e.message : '无法启动翻译'
  } finally {
    if (version === generation) busy.value = false
  }
  if (version === generation) await load()
}
function resume() {
  if (!document.hidden) void load()
}
watch(
  () => [props.bookId, props.article?.id],
  () => {
    generation++
    busy.value = false
    lastLoad = 0
    if (mounted) void load()
  }
)
onMounted(() => {
  mounted = true
  void load()
  timer = setInterval(() => {
    if (!document.hidden && (!job.value || job.value.status !== 'completed' || Date.now() - lastLoad > 30000))
      void load()
  }, 4000)
  document.addEventListener('visibilitychange', resume)
})
onUnmounted(() => {
  mounted = false
  generation++
  clearInterval(timer)
  document.removeEventListener('visibilitychange', resume)
})
</script>
<template>
  <section class="book-translation-job" role="status" aria-live="polite">
    <div v-if="job" class="job-summary">
      <strong>{{
        job.status === 'completed'
          ? '全书中文对照已完成'
          : job.status === 'retrying'
            ? '后台翻译等待重试'
            : job.status === 'paused'
              ? '后台翻译暂时暂停'
              : '正在后台翻译整本书'
      }}</strong>
      <span
        >{{ job.percent }}% · {{ job.completed_chapters }} / {{ job.total_chapters }} 章 · {{ job.completed }} /
        {{ job.total }} 处</span
      >
      <progress :value="job.percent" max="100" aria-label="整本书翻译进度" />
      <small v-if="job.status !== 'completed'">关闭页面后仍会继续，已完成的章节可先阅读。</small>
      <button v-if="['paused', 'cancelled'].includes(job.status)" :disabled="busy" @click="start">继续后台翻译</button>
      <small v-if="job.error">{{ job.error }}</small>
    </div>
    <div v-else-if="loaded">
      <span>可在后台生成整本书的中文对照。</span> <button :disabled="busy" @click="start">翻译整本书</button>
    </div>
    <span v-else>正在读取全书翻译进度…</span>
    <small>英文由美国服务器转发至 Google 翻译；译文按账号保存，再次打开直接加载。</small>
    <small v-if="error" class="job-error">{{ error }} <button :disabled="busy" @click="load">刷新进度</button></small>
  </section>
</template>
<style scoped>
.book-translation-job {
  flex-shrink: 0;
  box-sizing: border-box;
  padding: 10px 12px;
  margin: 10px 0 0;
  border-radius: 9px;
  background: var(--color-primary);
  font-size: 13px;
  line-height: 1.6;
  color: var(--color-main-text);
}
.job-summary {
  display: flex;
  align-items: center;
  gap: 6px 12px;
  flex-wrap: wrap;
}
.job-summary strong {
  font-weight: 600;
}
progress {
  height: 7px;
  width: 100%;
  accent-color: #348f80;
}
small {
  display: block;
  font-size: 12px;
  color: var(--color-font-3);
}
.job-summary small {
  width: 100%;
}
button {
  font: inherit;
  padding: 4px 9px;
  border: 1px solid var(--color-item-border);
  border-radius: 6px;
  background: var(--color-second);
  color: inherit;
  cursor: pointer;
}
.job-error {
  color: #c36d52;
}
</style>
