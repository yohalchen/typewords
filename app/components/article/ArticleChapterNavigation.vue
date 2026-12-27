<script setup lang="ts">
defineProps<{ index: number; total: number; previousTitle?: string; nextTitle?: string; busy?: boolean }>()
defineEmits<{ previous: []; next: [] }>()
</script>
<template>
  <nav v-if="index >= 0 && total > 0" class="chapter-navigation" aria-label="章节翻页">
    <p>第 {{ index + 1 }} / {{ total }} 篇<span v-if="index === total - 1"> · 已经是最后一篇</span></p>
    <button type="button" :disabled="busy || index <= 0" @click="$emit('previous')">
      <strong>← 上一篇</strong><span>{{ index > 0 ? previousTitle : '已经是第一篇' }}</span>
    </button>
    <button type="button" :disabled="busy || index >= total - 1" @click="$emit('next')">
      <strong>下一篇 →</strong><span>{{ index < total - 1 ? nextTitle : '已经是最后一篇' }}</span>
    </button>
  </nav>
</template>
<style scoped>
.chapter-navigation {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 12px;
  margin-top: 28px;
  padding: 18px 0 12px;
  border-top: 1px solid var(--color-item-border, #ddd);
}
p {
  grid-column: 1 / -1;
  text-align: center;
  font-size: 13px;
  margin: 0;
  color: var(--color-font-3);
}
button {
  min-width: 0;
  min-height: 66px;
  text-align: left;
  padding: 12px 14px;
  border: 1px solid var(--color-item-border, #ccd6d6);
  border-radius: 10px;
  background: var(--color-primary, #edf2f2);
  color: var(--color-main-text, #303b3b);
  cursor: pointer;
}
button:last-child {
  text-align: right;
}
button:disabled {
  opacity: 0.45;
  cursor: default;
}
strong {
  display: block;
  font-size: 16px;
  font-weight: 500;
}
button span {
  display: block;
  margin-top: 5px;
  font-size: 12px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
</style>
