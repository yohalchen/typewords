<script setup lang="ts">
import { Close, VolumeIcon } from '@/base'
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useSettingStore } from '@/core/stores/setting.ts'
import { usePlayWordAudio } from '@/core/hooks/sound.ts'
import { closeWordLookup, retryWordLookup, wordLookupState } from '@/core/hooks/useWordLookup.ts'
import { collectForMemory } from '@/core/utils/collected-words'
import { useBaseStore } from '@/core/stores/base'
import { getDefaultWord } from '@/core/types/func.ts'
import TranslationList from './TranslationList.vue'

const { t: $t } = useI18n()
const settingStore = useSettingStore()
const playWordAudio = usePlayWordAudio()
const popover = ref<HTMLElement | null>(null)
const store = useBaseStore()
const adding = ref(false)
const collected = computed(
  () =>
    !!collectTarget.value &&
    store.collectWord.words.some(
      word => word.word.trim().toLowerCase() === collectTarget.value!.word.trim().toLowerCase()
    )
)
const phonetic = computed(() =>
  settingStore.soundType === 'uk'
    ? wordLookupState.data?.phonetic0 || wordLookupState.data?.phonetic1
    : wordLookupState.data?.phonetic1 || wordLookupState.data?.phonetic0
)
const dictionaryUrl = computed(
  () => `https://dict.youdao.com/result?word=${encodeURIComponent(wordLookupState.queryWord)}&lang=en`
)
const style = computed(() => ({ left: `${wordLookupState.x}px`, top: `${wordLookupState.y}px` }))

const collectTarget = computed(() => {
  if (wordLookupState.data) return wordLookupState.data
  if (wordLookupState.queryWord) return getDefaultWord({ word: wordLookupState.queryWord })
  return null
})

async function openCollect(e: MouseEvent) {
  e.stopPropagation()
  const target = collectTarget.value
  if (!target || adding.value || collected.value) return
  adding.value = true
  try {
    await collectForMemory(target)
  } finally {
    adding.value = false
  }
}

function onDocumentClick(e: MouseEvent) {
  const popover = document.querySelector('.word-lookup-popover')
  if (popover && !popover.contains(e.target as Node)) {
    closeWordLookup()
  }
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    closeWordLookup()
  }
}

function updatePopoverPosition() {
  if (!wordLookupState.visible || !popover.value) return
  const el = popover.value
  const rect = el.getBoundingClientRect()
  const padding = 8
  const left = Math.max(padding, Math.min(wordLookupState.x - rect.width / 2, window.innerWidth - rect.width - padding))
  let top = wordLookupState.y
  if (top + rect.height > window.innerHeight - padding) {
    top = wordLookupState.y - rect.height - 16
  }
  top = Math.max(padding, Math.min(top, window.innerHeight - rect.height - padding))
  el.style.left = `${left}px`
  el.style.top = `${top}px`
}

onMounted(() => {
  document.addEventListener('click', onDocumentClick)
  document.addEventListener('keydown', onKeydown)
  window.addEventListener('resize', updatePopoverPosition)
})

onUnmounted(() => {
  closeWordLookup()
  document.removeEventListener('click', onDocumentClick)
  document.removeEventListener('keydown', onKeydown)
  window.removeEventListener('resize', updatePopoverPosition)
})

watch(
  () => [
    wordLookupState.visible,
    wordLookupState.x,
    wordLookupState.y,
    wordLookupState.loading,
    wordLookupState.notFound,
    wordLookupState.error,
  ],
  () => {
    if (!wordLookupState.visible) return
    nextTick(updatePopoverPosition)
  }
)
</script>

<template>
  <Teleport to="body">
    <Transition name="fade">
      <div v-if="wordLookupState.visible" ref="popover" class="word-lookup-popover" :style="style" @click.stop>
        <Close class="close-btn" :title="$t('close')" @click="closeWordLookup" />

        <template v-if="wordLookupState.loading">
          <div class="text-sm color-gray py-2 pr-5">查询中...</div>
        </template>
        <template v-else-if="wordLookupState.error || wordLookupState.notFound">
          <div class="flex items-center gap-2 pr-5">
            <strong>{{ wordLookupState.queryWord }}</strong>
            <VolumeIcon :simple="true" :cb="() => playWordAudio(wordLookupState.queryWord)" />
          </div>
          <p class="text-sm color-gray">{{ wordLookupState.error || '词典暂无此词的释义，可收藏后补充。' }}</p>
          <button v-if="wordLookupState.error" type="button" class="text-link text-sm mr-3" @click="retryWordLookup">
            重试
          </button>
          <a :href="dictionaryUrl" target="_blank" rel="noopener noreferrer" class="text-link text-sm">到有道查看</a>
        </template>
        <template v-else-if="wordLookupState.data">
          <p
            v-if="wordLookupState.queryWord.toLowerCase() !== wordLookupState.data.word.toLowerCase()"
            class="text-xs color-gray mt-0 pr-7"
          >
            {{ wordLookupState.queryWord }} · 按基础词查询
          </p>
          <div class="flex items-center gap-1 flex-wrap pr-7">
            <span class="text-lg font-medium">{{ wordLookupState.data.word }}</span>
            <span v-if="phonetic" class="text-sm color-gray">/{{ phonetic }}/</span>
            <VolumeIcon :cb="() => playWordAudio(wordLookupState.data!.word)" />
          </div>
          <TranslationList
            v-if="wordLookupState.data.trans?.length"
            class="mt-2"
            :word="wordLookupState.data"
            :show-full="true"
            :pos-space="false"
          />
          <a
            v-if="wordLookupState.data.source === 'ECDICT 1.0.28'"
            class="block mt-3 text-xs color-gray"
            href="/licenses/ECDICT-1.0.28-LICENSE.txt"
            target="_blank"
            rel="noopener"
            >词典数据：ECDICT 1.0.28 · MIT 许可</a
          >
        </template>
        <button
          v-if="!wordLookupState.loading && collectTarget"
          type="button"
          class="lookup-add"
          :disabled="adding || collected"
          @click.stop="openCollect"
        >
          {{ collected ? '✓ 已加入待背' : adding ? '正在添加…' : '＋ 加入待背单词' }}
        </button>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped lang="scss">
.word-lookup-popover {
  position: fixed;
  z-index: 10000;
  box-sizing: border-box;
  width: max-content;
  max-width: min(22rem, calc(100vw - 16px));
  min-width: min(15rem, calc(100vw - 16px));
  max-height: calc(100dvh - 16px);
  overflow: auto;
  background: var(--color-tooltip-bg);
  border: 1px solid var(--color-item-border);
  border-radius: 0.5rem;
  padding: 0.75rem 1rem;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12);
  pointer-events: auto;
}

.lookup-add {
  display: block;
  margin-top: 10px;
  padding: 7px 10px;
  border: 1px solid #99c7bb;
  border-radius: 7px;
  background: #99c7bb26;
  color: inherit;
  font-size: 13px;
  cursor: pointer;
  &:disabled {
    opacity: 0.65;
    cursor: default;
  }
}
.close-btn {
  position: absolute;
  top: 1.1rem;
  right: 1rem;
  z-index: 1;
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.15s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
