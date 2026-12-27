<script setup lang="ts">
import type { TranslationJob } from '@/core/composables/useBookTranslationJobs'
defineProps<{ job?: TranslationJob | null; busy?: boolean }>()
defineEmits<{ retry: [] }>()
</script>
<template>
  <div class="translation-badge" @click.stop>
    <template v-if="job">
      <strong v-if="job.status === 'completed'" class="done">✓ 中文对照已完成</strong>
      <strong v-else-if="['paused', 'cancelled'].includes(job.status)">翻译已暂停 · {{ job.percent }}%</strong>
      <strong v-else-if="job.status === 'retrying'">翻译暂时失败 · {{ job.percent }}%</strong>
      <strong v-else>后台翻译 {{ job.percent }}%</strong>
      <small>{{ job.completed_chapters }} / {{ job.total_chapters }} 章</small>
      <progress :value="job.percent" max="100" aria-label="书籍翻译进度" />
    </template>
    <button
      v-if="!job || ['paused', 'cancelled', 'retrying'].includes(job.status)"
      :disabled="busy"
      @click.stop="$emit('retry')"
    >
      {{ busy ? '正在提交…' : job ? '继续翻译' : '翻译整本书' }}
    </button>
  </div>
</template>
<style scoped>
.translation-badge {
  margin-top: 8px;
  padding: 8px;
  border-radius: 7px;
  background: var(--color-primary);
  line-height: 1.5;
  font-size: 12px;
  cursor: default;
}
strong,
small {
  display: block;
}
strong {
  font-weight: 500;
}
.done {
  color: #32866c;
}
progress {
  display: block;
  width: 100%;
  height: 6px;
  margin: 5px 0;
  accent-color: #32866c;
}
button {
  padding: 5px 9px;
  min-height: 36px;
  border: 1px solid var(--color-item-border);
  border-radius: 6px;
  background: var(--color-second);
  color: inherit;
  cursor: pointer;
}
</style>
