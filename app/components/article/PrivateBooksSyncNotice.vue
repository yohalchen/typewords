<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { privateBooksSyncNotice, savePrivateBooks, applyPrivateBooksSave } from '@/core/utils/private-books'
import { useBaseStore } from '@/core/stores/base'
const store = useBaseStore()
const busy = ref(false)
async function retry() {
  if (busy.value) return
  busy.value = true
  try {
    applyPrivateBooksSave(store.article, await savePrivateBooks(store.article.bookList, undefined, true))
  } catch {
    /* Keep the error and retry control visible. */
  } finally {
    busy.value = false
  }
}
function dismiss() {
  privateBooksSyncNotice.value = { state: 'idle', message: '' }
}
function online() {
  if (privateBooksSyncNotice.value.state === 'error') void retry()
}
onMounted(() => window.addEventListener('online', online))
onUnmounted(() => window.removeEventListener('online', online))
</script>
<template>
  <aside
    v-if="privateBooksSyncNotice.state !== 'idle'"
    class="book-sync-notice"
    :class="privateBooksSyncNotice.state"
    aria-label="书籍同步状态"
    role="status"
  >
    <span>{{ privateBooksSyncNotice.message }}</span>
    <button v-if="privateBooksSyncNotice.state === 'error'" type="button" :disabled="busy" @click="retry">
      {{ busy ? '正在同步…' : '重试同步' }}
    </button>
    <button v-if="privateBooksSyncNotice.state === 'info'" type="button" @click="dismiss">知道了</button>
  </aside>
</template>
<style scoped>
.book-sync-notice {
  position: fixed;
  bottom: 18px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 1100;
  display: flex;
  align-items: center;
  gap: 12px;
  width: max-content;
  max-width: calc(100vw - 32px);
  box-sizing: border-box;
  padding: 12px 16px;
  border: 1px solid #7db4a9;
  border-radius: 12px;
  background: var(--color-second);
  color: var(--color-main-text);
  box-shadow: 0 4px 24px #0002;
  font-size: 14px;
}
.book-sync-notice.error {
  border-color: #d58b70;
}
button {
  flex-shrink: 0;
  min-height: 40px;
  border: 1px solid currentColor;
  border-radius: 8px;
  padding: 6px 10px;
  background: transparent;
  color: inherit;
  cursor: pointer;
}
</style>
