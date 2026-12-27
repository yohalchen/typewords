<script setup lang="ts">
import { VolumeIcon } from '@/base'
import { usePlayArticleTextAudio } from '@/core/hooks/article'
import type { Article, Sentence } from '@/core/types'
import ClickableEnglishText from '@/components/word/ClickableEnglishText.vue'
const { playArticleTextAudio } = usePlayArticleTextAudio()
defineProps<{ article: Article; showTranslation: boolean; play?: (sentence: Sentence) => void }>()
</script>
<template>
  <article class="bilingual-reader">
    <section v-for="(section, i) in article.sections" :key="`${article.id}-${i}`" class="reading-paragraph">
      <div v-for="(sentence, j) in section" :key="j" class="reading-pair">
        <div class="reading-en">
          <ClickableEnglishText :text="sentence.text" word="" :dictation="false" :high-light="false" />
          <VolumeIcon :simple="true" aria-label="朗读句子" :cb="() => play ? play(sentence) : playArticleTextAudio({ text: sentence.text })" />
        </div>
        <div v-if="showTranslation && sentence.translate" class="reading-zh">{{ sentence.translate }}</div>
      </div>
    </section>
  </article>
</template>
<style scoped>
.bilingual-reader {
  font-size: 20px;
  line-height: 1.7;
  overflow-wrap: anywhere;
}
.reading-paragraph {
  margin: 0 0 24px;
}
.reading-pair {
  margin: 0 0 14px;
}
.reading-en {
  font-family: var(--en-article-family, Georgia, serif);
}
.reading-zh {
  margin-top: 6px;
  font-size: 16px;
  line-height: 1.7;
  color: var(--color-translate-second, #7c828c);
  white-space: pre-wrap;
}
</style>
