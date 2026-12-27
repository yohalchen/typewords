import { ref, onMounted, onUnmounted, watch } from 'vue'
import { privateApi, currentAccount } from '@/core/utils/account'
import { applyBookCoverViews } from '@/core/utils/book-cover-sync'
export type TranslationJob = { status: string; percent: number; completed_chapters: number; total_chapters: number }
export function useBookTranslationJobs(
  books: () => { id: string | number; name: string; cover?: string; coverSource?: string }[]
) {
  const jobs = ref<Record<string, TranslationJob | null>>({})
  const pending = ref<Record<string, boolean>>({})
  const error = ref('')
  const owner = currentAccount.value?.id
  let mounted = false,
    loading = false
  let timer: ReturnType<typeof setInterval>
  async function refresh() {
    if (!mounted || loading || !owner || owner !== currentAccount.value?.id || document.hidden) return
    loading = true
    try {
      const result = await privateApi('book-translations')
      if (!mounted || owner !== currentAccount.value?.id) return
      jobs.value = result.jobs || {}
      applyBookCoverViews(books(), result.covers)
      error.value = ''
    } catch (e) {
      if (mounted) error.value = e instanceof Error ? e.message : '无法获取翻译进度'
    } finally {
      loading = false
    }
  }
  async function retry(id: string | number) {
    if (pending.value[String(id)] || owner !== currentAccount.value?.id) return
    pending.value[String(id)] = true
    try {
      await privateApi('book-translation', 'POST', { book_id: String(id) })
      await refresh()
    } catch (e) {
      if (mounted) error.value = e instanceof Error ? e.message : '无法继续翻译'
    } finally {
      pending.value[String(id)] = false
    }
  }
  function visible() {
    if (!document.hidden) void refresh()
  }
  watch(
    () =>
      books()
        .map(b => String(b.id))
        .join('|'),
    () => void refresh()
  )
  onMounted(() => {
    mounted = true
    void refresh()
    timer = setInterval(refresh, 5000)
    document.addEventListener('visibilitychange', visible)
  })
  onUnmounted(() => {
    mounted = false
    clearInterval(timer)
    document.removeEventListener('visibilitychange', visible)
  })
  return { jobs, pending, error, retry, refresh }
}
