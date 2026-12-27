<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { currentAccount, privateApi } from '@/core/utils/account'
type Notice = { id: number; book_id: string; book_name: string; created: number }
const notices = ref<Notice[]>([])
const collapsed = ref(false)
const hasMore = ref(false)
const error = ref('')
const pending = ref<Record<number, boolean>>({})
const acknowledged = new Set<number>()
let mounted = false,
  generation = 0,
  loadingVersion = -1
let timer: ReturnType<typeof setInterval> | undefined
async function refresh() {
  const version = generation,
    owner = currentAccount.value?.id
  if (!mounted || !currentAccount.value?.email_verified || document.hidden || loadingVersion === version) return
  loadingVersion = version
  try {
    const result = await privateApi('translation-notifications')
    if (!mounted || version !== generation || owner !== currentAccount.value?.id) return
    notices.value = (result.notifications || []).filter((n: Notice) => !acknowledged.has(n.id))
    hasMore.value = result.has_more === true
  } catch {
    // Keep unread notices and retry on the next poll; failures never acknowledge an event.
  } finally {
    if (loadingVersion === version) loadingVersion = -1
  }
}
async function acknowledge(notice: Notice) {
  const version = generation,
    owner = currentAccount.value?.id
  if (pending.value[notice.id] || !owner) return
  pending.value[notice.id] = true
  error.value = ''
  try {
    await privateApi('translation-notifications/read', 'POST', { id: notice.id })
    if (!mounted || version !== generation || owner !== currentAccount.value?.id) return
    acknowledged.add(notice.id)
    notices.value = notices.value.filter(n => n.id !== notice.id)
    await refresh()
  } catch {
    if (mounted && version === generation) error.value = '提醒暂未标记已读，请点击“已读”重试。'
  } finally {
    if (version === generation) pending.value[notice.id] = false
  }
}
function visible() {
  if (!document.hidden) void refresh()
}
watch(
  () => currentAccount.value?.id,
  () => {
    generation++
    notices.value = []
    acknowledged.clear()
    pending.value = {}
    collapsed.value = false
    error.value = ''
    void refresh()
  }
)
onMounted(() => {
  mounted = true
  void refresh()
  timer = setInterval(refresh, 10000)
  document.addEventListener('visibilitychange', visible)
  window.addEventListener('online', visible)
})
onUnmounted(() => {
  mounted = false
  generation++
  clearInterval(timer)
  document.removeEventListener('visibilitychange', visible)
  window.removeEventListener('online', visible)
})
</script>
<template>
  <aside v-if="notices.length" class="translation-notices" aria-label="翻译完成提醒" aria-live="polite">
    <header>
      <strong>✓ 翻译已完成 · {{ notices.length }}{{ hasMore ? '+' : '' }}</strong>
      <button type="button" :aria-expanded="!collapsed" @click="collapsed = !collapsed">
        {{ collapsed ? '展开' : '收起' }}
      </button>
    </header>
    <ul v-if="!collapsed">
      <li v-for="notice in notices" :key="notice.id">
        <NuxtLink :to="'/book/' + encodeURIComponent(notice.book_id)" @click="acknowledge(notice)">
          <strong>《{{ notice.book_name }}》</strong>
          <span>中文对照已准备好，点击打开书籍 →</span>
        </NuxtLink>
        <button
          type="button"
          :disabled="pending[notice.id]"
          :aria-label="'将《' + notice.book_name + '》的完成提醒标记已读'"
          @click="acknowledge(notice)"
        >
          已读
        </button>
      </li>
    </ul>
    <p v-if="error" role="alert">{{ error }}</p>
  </aside>
</template>
<style scoped>
.translation-notices {
  position: fixed;
  z-index: 10020;
  right: 16px;
  bottom: max(16px, env(safe-area-inset-bottom));
  width: min(360px, calc(100vw - 32px));
  border: 1px solid var(--color-item-border, #d9dfdf);
  border-radius: 12px;
  box-shadow: 0 5px 24px #0002;
  background: var(--color-second, white);
  color: var(--color-main-text, #303b3b);
  font-size: 14px;
}
header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 9px 12px;
}
header strong {
  color: #32866c;
  font-weight: 600;
}
ul {
  margin: 0;
  padding: 0 12px 8px;
  list-style: none;
  max-height: min(40dvh, 300px);
  overflow-y: auto;
}
li {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 0;
  border-top: 1px solid var(--color-item-border, #eee);
}
a {
  display: block;
  flex: 1;
  min-width: 0;
  color: inherit;
  text-decoration: none;
  overflow-wrap: anywhere;
}
a strong,
a span {
  display: block;
}
a span {
  margin-top: 4px;
  font-size: 12px;
  color: var(--color-link, #32866c);
}
button {
  border: 0;
  border-radius: 6px;
  padding: 8px;
  min-height: 36px;
  flex-shrink: 0;
  background: var(--color-primary, #edf2f1);
  color: inherit;
  font: inherit;
  cursor: pointer;
}
p {
  padding: 0 12px 8px;
  margin: 0;
  font-size: 12px;
}
</style>
