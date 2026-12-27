<script setup lang="ts">
import { APP_NAME, GITHUB } from '@/core/config/env.ts'
</script>

<template>
  <h1>{{ APP_NAME }}</h1>
  <div class="w-full max-w-120 about-info">
    <p class="text-xl">
      {{ $t('about_thanks') }}
    </p>
    <p>
      {{ $t('github_address') }}<a :href="GITHUB" target="_blank" rel="noopener noreferrer">{{ GITHUB }}</a>
    </p>
    <p class="text-sm">Yohal 定制版 · 基于 zyronon/TypeWords，采用 GPL-3.0 开源协议。</p>
    <div class="flex flex-col gap-2 mt-20 feedback-links">
      <div class="">常见问题： <RouterLink to="/help">常见问题解答</RouterLink></div>
      <div>反馈：<a :href="GITHUB + '/issues'" target="_blank" rel="noopener">GitHub Issues</a></div>

    </div>
  </div>
</template>

<style scoped lang="scss">
.feedback-qr {
  display: block;
  width: min(100%, 280px);
  height: auto;
  align-self: center;
  margin-top: 8px;
}
.about-info a { overflow-wrap: anywhere; }
@media (max-width: 768px) {
  .about-info > p { font-size: 16px; line-height: 1.65; }
  .feedback-links { margin-top: 24px; }
}
</style>
