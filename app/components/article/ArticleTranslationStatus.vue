<script setup lang="ts">
import { ref, watch, onUnmounted } from 'vue'
import type { Article } from '@/core/types'
import { genArticleSectionData } from '@/core/hooks/article'
import { translationSourceHash } from '@/core/utils/article-translations'
import { translateTexts } from '@/core/utils/translate-text'
const props = defineProps<{ article: Article; automatic?: boolean }>()
const emit = defineEmits<{ updated: [article: Article] }>()
const busy = ref(false)
const error = ref('')
const progress = ref('')
let controller: AbortController | undefined
let generation = 0
function missing() {
  return props.article?.sections?.flat().some(s => !s.translate?.trim() && /[a-z]/i.test(s.text))
}
async function translate() {
  if (busy.value || !props.article?.text || props.article.id === -1) return
  const article = props.article
  const version = ++generation
  controller = new AbortController()
  const signal = controller.signal
  if (!article.sections?.length) genArticleSectionData(article)
  const sentences = article.sections.flat().filter(s => !s.translate?.trim() && /[a-z]/i.test(s.text))
  if (!sentences.length) return
  busy.value = true
  error.value = ''
  try {
    // Commit completed batches so retry resumes rather than discarding useful work.
    for (let i = 0; i < sentences.length; i += 6) {
      const batch = sentences.slice(i, i + 6)
      progress.value = `${i} / ${sentences.length}`
      await translateTexts(
        batch.map(s => s.text),
        undefined,
        signal,
        (translations, completed) => {
          if (signal.aborted || version !== generation) return
          let changed = false
          batch.forEach((sentence, index) => {
            if (completed[index] && translations[index] && sentence.translate !== translations[index]) {
              sentence.translate = translations[index]
              changed = true
            }
          })
          if (!changed) return
          article.textTranslate = article.sections
            .map(section => section.map(s => s.translate || '').join('\n'))
            .join('\n\n')
          article.translationLayout = article.sections.map(section => section.length)
          article.translationSourceHash = translationSourceHash(article.text)
          emit('updated', article)
        }
      )
    }
    progress.value = ''
  } catch (e) {
    if (!signal.aborted && version === generation) error.value = e instanceof Error ? e.message : '翻译失败，请重试'
  } finally {
    if (version === generation) busy.value = false
  }
}
watch(
  () => props.article,
  article => {
    controller?.abort()
    generation++
    busy.value = false
    error.value = ''
    progress.value = ''
    if (article?.text && !article.sections?.length) genArticleSectionData(article)
    if (props.automatic && missing()) void translate()
  },
  { immediate: true }
)
onUnmounted(() => {
  controller?.abort()
  generation++
})
</script>
<template>
  <div v-if="article?.text && (automatic || missing() || busy || error)" class="translation-status" role="status">
    <span v-if="busy">正在生成中文对照 {{ progress }}…</span>
    <template v-else>
      <span>{{ error || (missing() ? '本章节尚有英文未翻译' : '本章节中文对照已保留，再次打开会直接加载') }}</span>
      <button v-if="missing() || error" type="button" @click="translate">
        {{ error ? '重试翻译' : '生成中文对照' }}
      </button>
    </template>
    <small>机器翻译 · 由美国服务器转发至 Google，用户无需直连 Google；已完成译文按账号保留</small>
  </div>
</template>
<style scoped>
.translation-status {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  margin: 12px 0;
  border-radius: 10px;
  background: var(--color-primary);
  font-size: 14px;
}
small {
  width: 100%;
  color: var(--color-font-3);
  font-size: 12px;
}
button {
  cursor: pointer;
  color: #5573cf;
  border: 0;
  background: transparent;
}
</style>
