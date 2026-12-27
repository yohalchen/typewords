<script setup lang="ts">
import { loadReadingProgress, saveReadingProgress, readingChapterIndex } from '@/core/utils/reading-progress'
import ArticleChapterNavigation from '@/components/article/ArticleChapterNavigation.vue'
import { cancelWordPracticeAudio } from '@/core/hooks/sound'
import BookTranslationProgress from '@/components/article/BookTranslationProgress.vue'
import BilingualReader from '@/components/article/BilingualReader.vue'
import Empty from '@/components/Empty.vue'
import ArticleList from '@/components/list/ArticleList.vue'
import { useBaseStore } from '@/core/stores/base.ts'
import type { Article, Dict, Sentence } from '@/core/types/types.ts'
import { useRuntimeStore } from '@/core/stores/runtime.ts'
import { BackIcon, BaseButton, BaseIcon, Switch, Toast, VolumeIcon } from '@/base'
import { useRoute, useRouter } from 'vue-router'
import EditBook from '@/components/article/EditBook.vue'
import { computed, onMounted, onUnmounted, watch } from 'vue'
import {
  _dateFormat,
  _getDictDataByUrl,
  _nextTick,
  findOfficialSourceDict,
  msToHourMinute,
  resourceWrap,
  total,
} from '@/core/utils'
import { getDefaultArticle, getDefaultDict } from '@/core/types/func.ts'
import ArticleAudio from '@/components/article/ArticleAudio.vue'
import { MessageBox } from '@/core/utils/MessageBox.tsx'
import { useSettingStore } from '@/core/stores/setting.ts'
import { useFetch } from '@vueuse/core'
import { DICT_LIST } from '@/core/config/env.ts'
import { useGetDict } from '@/core/hooks/dict.ts'
import { DictType, PracticeArticleWordType } from '@/core/types/enum.ts'
import { genArticleSectionData, usePlayArticleTextAudio, usePlaySentenceAudio } from '@/core/hooks/article.ts'
import ClickableEnglishText from '@/components/word/ClickableEnglishText.vue'
import ClickableWord from '@/components/word/ClickableWord.vue'
import ArticleTranslationStatus from '@/components/article/ArticleTranslationStatus.vue'
import WordLookupPopover from '@/components/word/WordLookupPopover.vue'
import TypingSentence from '~/components/practice-sentences/TypingSentence.vue'

const { t } = useI18n()

const runtimeStore = useRuntimeStore()
const settingStore = useSettingStore()
const store = useBaseStore()
const router = useRouter()
const route = useRoute()

// useHead({
//   title: `${runtimeStore.editDict.name ?? ''}`,
// })

let mobileReading = $ref(false)
let isEdit = $ref(false)
let isAdd = $ref(false)
let articleRef = $ref<HTMLDivElement>()
let audioRef = $ref<HTMLAudioElement>()

let selectArticle: Article = $ref(getDefaultArticle({ id: -1 }))

function saveTranslation(article: Article) {
  const books = [
    runtimeStore.editDict,
    ...store.article.bookList.filter(b => String(b.id) === String(runtimeStore.editDict.id)),
  ]
  for (const book of books) {
    const target = book.articles.find(a => String(a.id) === String(article.id))
    if (target) {
      target.titleTranslate = article.titleTranslate
      target.textTranslate = article.textTranslate
      target.translationLayout = article.translationLayout
      target.translationSourceHash = article.translationSourceHash
      target.sections = article.sections
    }
  }
  _nextTick(positionTranslations)
}

function handleCheckedChange(val) {
  selectArticle = getDefaultArticle(val.item)
  mobileReading = selectArticle.id !== -1
  if (!selectArticle?.sections?.length) {
    genArticleSectionData(selectArticle)
  }
}

const currentChapterIndex = computed(() =>
  runtimeStore.editDict.articles.findIndex(a => String(a.id) === String(selectArticle.id))
)
function goAdjacentChapter(delta: number) {
  const index = currentChapterIndex.value + delta
  if (currentChapterIndex.value < 0 || index < 0 || index >= runtimeStore.editDict.articles.length) return
  cancelWordPracticeAudio()
  audioRef?.pause?.()
  handleCheckedChange({ item: runtimeStore.editDict.articles[index] })
}

const showBookDetail = computed(() => {
  return !(isAdd || isEdit)
})

const { loading } = useGetDict()
let restoreVersion = 0
watch(
  [() => loading.value, () => runtimeStore.editDict.id, () => runtimeStore.editDict.articles.length, () => store.load],
  async ([busy, id, length, ready]) => {
    if (!ready || busy || !id || !length || isAdd || isEdit || route.params.id === 'new' || route.query.isAdd) return
    const version = ++restoreVersion
    try {
      // Opening a loaded book counts as selecting it, even without starting typing practice.
      await store.changeBook(runtimeStore.editDict)
      if (version !== restoreVersion) return
      const progress = await loadReadingProgress(String(id))
      if (version !== restoreVersion || selectArticle.id !== -1 || String(runtimeStore.editDict.id) !== String(id))
        return
      const local = store.article.bookList.find(b => String(b.id) === String(id))
      if (!progress && !local?.lastLearnIndex) return
      const index = readingChapterIndex(runtimeStore.editDict.articles, progress, local?.lastLearnIndex)
      if (index >= 0) handleCheckedChange({ item: runtimeStore.editDict.articles[index] })
    } catch {
      Toast.warning('章节进度暂未同步，可继续阅读，稍后重新打开重试')
    }
  },
  { flush: 'post', immediate: true }
)
watch(
  () => selectArticle.id,
  id => {
    const book = runtimeStore.editDict
    const index = book.articles.findIndex(a => String(a.id) === String(id))
    if (index < 0) return
    book.lastLearnIndex = index
    const local = store.article.bookList.find(b => String(b.id) === String(book.id))
    if (local) local.lastLearnIndex = index
    void Promise.all([store.persistStudySelection(), saveReadingProgress(String(book.id), String(id), index)]).catch(
      () => Toast.warning('章节进度保存失败，请检查网络后重试')
    )
  }
)

onMounted(() => {
  // id='new' 或 ?isAdd=true 均为新建场景（兼容从 /book/new 进入）
  if (route.query?.isAdd || route.params?.id === 'new') {
    isAdd = true
    runtimeStore.editDict = getDefaultDict()
  }
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
})

function handleResize() {
  if (displayMode === 'inline') {
    positionTranslations()
  }
}

function formClose() {
  if (isEdit) isEdit = false
  else router.back()
}

function handleSubmit() {
  isEdit = false
  isAdd = false
  if (runtimeStore.editDict.id && String(route.params.id) !== String(runtimeStore.editDict.id)) {
    void router.replace('/book/' + runtimeStore.editDict.id)
  }
}

const { data: book_list } = useFetch(resourceWrap(DICT_LIST.ARTICLE.ALL)).json()

function reset() {
  MessageBox.confirm(
    '继续此操作会重置所有文章，并从官方书籍获取最新文章列表，学习记录不会被重置。确认恢复默认吗？',
    '恢复默认',
    async () => {
      let dict = findOfficialSourceDict(book_list.value ?? [], runtimeStore.editDict) as Dict
      if (dict && dict.id) {
        dict = await _getDictDataByUrl(dict, DictType.article)
        let rIndex = store.article.bookList.findIndex(v => v.id === runtimeStore.editDict.id)
        if (rIndex > -1) {
          let item = store.article.bookList[rIndex]
          item.articles = dict.articles
          item.length = dict.articles.length
          item.url = dict.url
          item.cover = dict.cover
          item.description = dict.description
          item.name = dict.name
          item.category = dict.category
          item.tags = dict.tags
          item.enName = dict.enName
          item.sourceId = String(dict.id)
          if (item.lastLearnIndex >= item.articles.length) {
            item.lastLearnIndex = Math.max(item.articles.length - 1, 0)
          }
          runtimeStore.editDict = item
          Toast.success('恢复成功')
          return
        }
      }
      Toast.error('恢复失败')
    },
    null,
    null,
    { t }
  )
}

const currentPractice = $computed(() => {
  if (runtimeStore.editDict.statistics?.length) {
    return runtimeStore.editDict.statistics.filter(v => v.title === selectArticle.title)
  }
  return []
})

const totalSpend = $computed(() => {
  if (runtimeStore.editDict.statistics?.length) {
    return msToHourMinute(total(runtimeStore.editDict.statistics, 'spend'))
  }
  return 0
})

function next() {
  if (!settingStore.articleAutoPlayNext) return
  startPlay = true
  let index = runtimeStore.editDict.articles.findIndex(v => v.id === selectArticle.id)
  if (index > -1) {
    //如果是最后一个
    if (index === runtimeStore.editDict.articles.length - 1) index = -1
    selectArticle = runtimeStore.editDict.articles[index + 1]
  }
}

const list = $computed(() => {
  return [
    getDefaultArticle({
      title: '介绍',
      id: -1,
    }),
  ].concat(runtimeStore.editDict.articles)
})

let showTranslate = $ref(true)
let startPlay = $ref(false)
let displayMode = $ref<'card' | 'inline' | 'line'>('inline')
let articleWrapperRef = $ref<HTMLElement>()

const handleVolumeUpdate = (volume: number) => {
  settingStore.articleSoundVolume = volume
}

const handleSpeedUpdate = (speed: number) => {
  settingStore.articleSoundSpeed = speed
}

const { playArticleTextAudio } = usePlayArticleTextAudio()

function playArticleTitleAudio() {
  playArticleTextAudio({ text: selectArticle.title }, audioRef)
}

function playArticleQuestionAudio() {
  if (!selectArticle?.question?.text) return
  playArticleTextAudio(
    {
      text: selectArticle.question.text,
      start: selectArticle.question.start,
      end: selectArticle.question.end,
    },
    audioRef
  )
}

function playArticleQuoteAudio() {
  if (!selectArticle?.quote?.text) return
  playArticleTextAudio(
    {
      text: selectArticle.quote.text,
      start: selectArticle.quote.start,
      end: selectArticle.quote.end,
    },
    audioRef
  )
}

// 计算段落数量
const paragraphCount = $computed(() => {
  if (!selectArticle.text) return 0
  return selectArticle.text.split('\n\n').filter(p => p.trim()).length
})

// 判断是否应该在段落下显示译文（card 模式且段落数 > 1）
const shouldShowInlineTranslation = $computed(() => {
  return displayMode === 'card' && paragraphCount > 1
})

// 定位翻译到原文下方
function positionTranslations() {
  if (loading.value || selectArticle.id === -1) return
  _nextTick(() => {
    if (!articleWrapperRef) return
    const articleRect = articleWrapperRef.getBoundingClientRect()
    selectArticle.textTranslate.split('\n\n').forEach((paragraph, paraIndex) => {
      paragraph.split('\n').forEach((sentence, sentIndex) => {
        const location = `${paraIndex}-${sentIndex}`
        const sentenceClassName = `.word-${location}-0`
        const sentenceEl = articleWrapperRef?.querySelector(sentenceClassName)
        const translateClassName = `.translate-${location}`
        const translateEl = articleWrapperRef?.querySelector(translateClassName) as HTMLDivElement

        if (sentenceEl && translateEl && sentence) {
          const sentenceRect = sentenceEl.getBoundingClientRect()
          translateEl.style.opacity = '1'
          translateEl.style.top = sentenceRect.top - articleRect.top + 24 + 'px'
          const spaceEl = translateEl.firstElementChild as HTMLElement
          if (spaceEl) {
            spaceEl.style.width = sentenceRect.left - articleRect.left + 'px'
          }
        }
      })
    })
  })
}

// 监听显示模式和文章变化，重新定位翻译
watch([() => displayMode, () => selectArticle.id, () => showTranslate], () => {
  if (displayMode !== 'card') {
    positionTranslations()
  }
})

watch(
  () => selectArticle.id,
  () => {
    _nextTick(() => {
      articleRef?.scrollTo(0, 0)
    })
  }
)

const { playSentenceAudio } = usePlaySentenceAudio()

function play(sentence: Sentence, onEnd: () => void) {
  playSentenceAudio(sentence, audioRef, onEnd)
}
</script>

<template>
  <div class="center h-screen book-page" :class="{ 'reading-open': mobileReading }">
    <div
      class="bg-second w-full 3xl:w-7/10 2xl:w-8/10 xl:w-full 2xl:card 2xl:h-[97vh] h-full p-3 box-border overflow-hidden mb-0"
    >
      <div class="flex box-border flex-col h-full" v-if="showBookDetail" v-loading="loading">
        <div class="dict-header flex justify-between items-center relative">
          <div class="flex gap-space">
            <BackIcon class="dict-back z-2" />
            <div class="dict-title text-2xl text-align-center">{{ runtimeStore.editDict.name }}</div>
          </div>
          <div class="dict-actions flex">
            <button v-if="mobileReading" type="button" class="mobile-chapters" @click="mobileReading = false">
              目录
            </button>
            <button v-if="mobileReading" type="button" class="mobile-chapters" @click="showTranslate = !showTranslate">
              {{ showTranslate ? '隐藏译文' : '显示译文' }}
            </button>
            <BaseButton v-if="runtimeStore.editDict.custom && runtimeStore.editDict.url" type="info" @click="reset">
              {{ $t('restore_default') }}
            </BaseButton>
            <BaseButton
              v-if="runtimeStore.editDict.custom"
              :loading="loading"
              type="info"
              @click="isEdit = true"
              >{{ $t('edit') }}</BaseButton
            >
          </div>
        </div>
        <BookTranslationProgress
          v-if="runtimeStore.editDict.custom && runtimeStore.editDict.id"
          :book-id="runtimeStore.editDict.id"
          :article="selectArticle"
          @updated="saveTranslation"
        />
        <div class="flex flex-1 overflow-hidden mt-3 book-columns">
          <div class="3xl:w-80 2xl:w-60 xl:w-55 lg:w-50 flex chapter-list">
            <ArticleList
              :show-desc="true"
              v-if="list.length"
              @click="handleCheckedChange"
              :list="list"
              :active-id="selectArticle.id"
            >
            </ArticleList>
            <Empty v-else />
          </div>
          <div class="flex-1 shrink-0 pl-4 flex flex-col overflow-hidden chapter-reading">
            <template v-if="selectArticle.id">
              <template v-if="selectArticle.id === -1">
                <div class="flex gap-4 mt-2">
                  <img
                    :src="runtimeStore.editDict?.cover"
                    class="w-30 rounded-md"
                    v-if="runtimeStore.editDict?.cover"
                    alt=""
                  />
                  <div class="text-lg">{{ runtimeStore.editDict.description }}</div>
                </div>
                <div class="text-base mt-10" v-if="totalSpend">{{ $t('total_study_time') }}：{{ totalSpend }}</div>
              </template>
              <template v-else>
                <div ref="articleRef" class="flex-1 overflow-auto pb-30">
                  <ArticleTranslationStatus
                    v-if="!runtimeStore.editDict.custom"
                    :article="selectArticle"
                    :automatic="!!runtimeStore.editDict.custom"
                    @updated="saveTranslation"
                  />
                  <div>
                    <div class="flex justify-between items-center relative">
                      <span>
                        <span class="inline-flex items-center gap-1">
                          <ClickableEnglishText
                            class="text-3xl"
                            :text="selectArticle.title"
                            word=""
                            :dictation="false"
                            :high-light="false"
                          />
                          <VolumeIcon :simple="true" :title="$t('play')" :cb="playArticleTitleAudio" />
                        </span>
                        <span class="ml-6 text-2xl" v-if="showTranslate">{{ selectArticle.titleTranslate }}</span>
                      </span>
                    </div>

                    <div class="mt-2 text-2xl" v-if="selectArticle?.question?.text">
                      <div class="inline-flex items-center gap-1 flex-wrap">
                        <span>Question:</span>
                        <ClickableEnglishText
                          :text="selectArticle?.question?.text"
                          word=""
                          :dictation="false"
                          :high-light="false"
                        />
                        <VolumeIcon :simple="true" :title="$t('play')" :cb="playArticleQuestionAudio" />
                      </div>
                      <div
                        class="text-xl color-translate-second"
                        v-if="showTranslate && (displayMode !== 'card' || shouldShowInlineTranslation)"
                      >
                        {{ $t('question') }}: {{ selectArticle?.question?.translate }}
                      </div>
                    </div>
                  </div>

                  <BilingualReader
                    class="mobile-reading mt-5"
                    :play="sentence => playArticleTextAudio({ text: sentence.text }, audioRef)"
                    :article="selectArticle"
                    :show-translation="showTranslate"
                  />
                  <div
                    class="article-content desktop-reading mt-6"
                    :class="[showTranslate && displayMode !== 'card' && 'tall']"
                    ref="articleWrapperRef"
                  >
                    <article>
                      <div class="mb-10" v-for="(sections, i) in selectArticle.sections">
                        <TypingSentenceItem
                          :class="displayMode === 'line' && 'block'"
                          v-for="(sentence, j) in sections"
                          :key="`${selectArticle.id}-${i}-${j}`"
                          :index="`${i}-${j}`"
                          :sentence="sentence"
                          :active="false"
                          :play="play"
                          :show-play-button="true"
                        />

                        <!-- 当 card 模式且段落数 > 1 时，在每个段落下显示对应译文 -->
                        <div
                          v-if="shouldShowInlineTranslation && showTranslate && selectArticle.textTranslate"
                          class="trans-row text-xl color-translate-second mt-2 mb-10"
                        >
                          <div v-if="selectArticle.textTranslate.split('\n\n')[i]">
                            {{ selectArticle.textTranslate.split('\n\n')[i] }}
                          </div>
                        </div>
                      </div>

                      <div class="text-right italic">
                        <div
                          class="inline-flex items-center gap-1 justify-end flex-wrap"
                          v-if="selectArticle?.quote?.text"
                        >
                          <ClickableEnglishText
                            class="text-2xl"
                            :text="selectArticle.quote.text"
                            word=""
                            :dictation="false"
                            :high-light="false"
                          />
                          <VolumeIcon :simple="true" :title="$t('play')" :cb="playArticleQuoteAudio" />
                        </div>
                        <div
                          class="trans-row text-xl color-translate-second"
                          v-if="
                            selectArticle?.quote?.translate &&
                            showTranslate &&
                            (displayMode !== 'card' || shouldShowInlineTranslation)
                          "
                        >
                          {{ selectArticle?.quote?.translate }}
                        </div>
                      </div>
                    </article>

                    <template v-if="showTranslate && selectArticle.textTranslate">
                      <div class="translate color-translate-second" v-if="displayMode !== 'card'">
                        <div
                          class="break-words w-full section"
                          v-for="(t, i) in selectArticle.textTranslate.split('\n\n')"
                        >
                          <div v-for="(w, j) in t.split('\n')" :class="`row translate-${i}-${j}`" :key="`${i}-${j}`">
                            <span class="space"></span>
                            <span>{{ w }}</span>
                          </div>
                        </div>
                      </div>
                      <template v-else>
                        <!-- 当段落数 <= 1 时，保持原样在文章末尾显示译文 -->
                        <template v-if="!shouldShowInlineTranslation">
                          <div class="line my-10"></div>
                          <div class="text-xl line-height-normal space-y-5">
                            <div class="mt-2" v-if="selectArticle?.question?.translate">
                              问题: {{ selectArticle?.question?.translate }}
                            </div>
                            <div class="trans-row" v-for="t in selectArticle.textTranslate.split('\n\n')">{{ t }}</div>
                            <div class="trans-row text-right italic">{{ selectArticle?.quote?.translate }}</div>
                          </div>
                        </template>
                      </template>
                    </template>
                  </div>
                  <template v-if="currentPractice.length">
                    <div class="line my-10"></div>
                    <div class="font-family text-base pr-2">
                      <div class="text-2xl font-bold">{{ $t('study_record') }}</div>
                      <div class="mt-1 mb-3">
                        {{ $t('total_study_time') }}：{{ msToHourMinute(total(currentPractice, 'spend')) }}
                      </div>
                      <div
                        class="item border border-item border-solid mt-2 p-2 bg-[var(--bg-history)] rounded-md flex justify-between"
                        v-for="i in currentPractice"
                      >
                        <span class="color-gray">{{ _dateFormat(i.startDate) }}</span>
                        <span>{{ msToHourMinute(i.spend) }}</span>
                      </div>
                    </div>
                  </template>
                  <ArticleChapterNavigation
                    :index="currentChapterIndex"
                    :total="runtimeStore.editDict.articles.length"
                    :previous-title="runtimeStore.editDict.articles[currentChapterIndex - 1]?.title"
                    :next-title="runtimeStore.editDict.articles[currentChapterIndex + 1]?.title"
                    @previous="goAdjacentChapter(-1)"
                    @next="goAdjacentChapter(1)"
                  />
                </div>
                <div
                  v-if="selectArticle.audioUnavailable"
                  class="mt-4 p-3 rounded-lg bg-[var(--bg-history)] text-sm flex items-center gap-3"
                >
                  <span>本课原音频在源站暂不可用，可使用系统朗读。</span>
                  <BaseButton @click="playArticleTextAudio({ text: selectArticle.text })">系统朗读</BaseButton>
                </div>
                <div
                  v-if="selectArticle.audioSrc || selectArticle.audioFileId"
                  class="border-t-1 border-t-gray-300 border-solid border-0 center gap-2 pt-4"
                >
                  <ArticleAudio
                    ref="audioRef"
                    :article="selectArticle"
                    @update-speed="handleSpeedUpdate"
                    @update-volume="handleVolumeUpdate"
                    :autoplay="settingStore.articleAutoPlayNext && startPlay"
                    @ended="next"
                  />
                  <div class="flex items-center gap-2">
                    <span>{{ $t('play_next_after_end') }}</span>
                    <Switch v-model="settingStore.articleAutoPlayNext" />
                    <BaseIcon :title="$t('toggle_translation')" @click="showTranslate = !showTranslate">
                      <IconPhTranslate v-if="showTranslate" />
                      <IconFluentTranslateOff16Regular v-else />
                    </BaseIcon>
                    <BaseIcon
                      :title="$t('line_by_line')"
                      :active="displayMode === 'inline'"
                      @click="displayMode = 'inline'"
                    >
                      <IconFluentTextPositionThrough20Regular />
                    </BaseIcon>
                    <BaseIcon :title="$t('single_line')" :active="displayMode === 'line'" @click="displayMode = 'line'">
                      <IconFluentTextAlignLeft16Regular />
                    </BaseIcon>
                    <BaseIcon :title="$t('comparison')" :active="displayMode === 'card'" @click="displayMode = 'card'">
                      <IconFluentAlignSpaceFitVertical20Regular />
                    </BaseIcon>
                  </div>
                </div>
              </template>
            </template>
            <Empty v-else />
          </div>
        </div>
      </div>
      <div class="h-full overflow-y-auto pb-4 box-border" v-else>
        <div class="dict-header flex justify-between items-center relative">
          <BackIcon class="dict-back z-2" @click="formClose" />
          <div class="dict-title absolute text-2xl text-align-center w-full">
            {{ isAdd ? $t('create_book') : $t('edit_book') }}
          </div>
        </div>
        <div class="center">
          <EditBook
            :is-add="isAdd"
            :is-book="true"
            @close="formClose"
            @submit="handleSubmit"
          />
        </div>
      </div>
    </div>
  </div>
  <WordLookupPopover />
</template>

<style scoped lang="scss">
.mobile-reading,
.mobile-chapters {
  display: none;
}
.chapter-reading {
  min-width: 0;
}
@media (max-width: 768px) {
  .book-page {
    height: calc(100dvh - var(--mobile-nav-height, 72px));
    align-items: stretch;
  }
  .book-page > div {
    padding: 12px;
  }
  .book-columns {
    min-height: 0;
  }
  .chapter-list {
    width: 100%;
    min-width: 0;
  }
  .chapter-reading {
    display: none;
    padding-left: 0;
    flex-shrink: 1;
  }
  .reading-open .chapter-list {
    display: none;
  }
  .reading-open .chapter-reading {
    display: flex;
  }
  .mobile-reading {
    display: block;
  }
  .desktop-reading {
    display: none;
  }
  .mobile-chapters {
    display: inline-flex;
    align-items: center;
    padding: 7px 9px;
    min-height: 36px;
    border: 1px solid var(--color-item-border);
    border-radius: 7px;
    background: transparent;
    color: inherit;
    white-space: nowrap;
  }
  .dict-header {
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
  }
  .dict-header > .flex {
    min-width: 0;
    gap: 8px;
  }
  .dict-title {
    font-size: 19px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .dict-actions {
    flex-wrap: wrap;
    gap: 6px;
  }
  .chapter-reading > .border-t-1 {
    flex-wrap: wrap;
    padding-top: 8px;
    gap: 8px;
  }
  .chapter-reading > .border-t-1 > .flex {
    flex-wrap: wrap;
    font-size: 12px;
  }

  .chapter-reading :deep(.text-3xl) {
    font-size: 23px;
  }
  .chapter-reading :deep(.text-2xl) {
    font-size: 19px;
  }
}

.dict-detail-card {
  height: calc(100vh - 3rem);
}

.dict-header {
  gap: 0.5rem;
}

.dict-actions {
  flex-wrap: wrap;
}

// 打字式显示模式样式（复用 TypingArticle 的样式）
$translate-lh: 3.2;
$article-lh: 2.4;

.article-content {
  position: relative;
  font-size: 1.6rem;
  line-height: 1;

  &.tall {
    line-height: $article-lh;
    color: var(--color-article);
  }

  .article-row {
    word-break: keep-all;
    word-wrap: break-word;
    white-space: pre-wrap;
  }

  .trans-row {
    @apply cn-article-family font-bold;
  }

  article {
    @apply en-article-family;
  }

  .translate {
    @apply absolute top-0 left-0 h-full w-full text-xl pointer-events-none font-bold cn-article-family;
    line-height: $translate-lh;
    letter-spacing: 0.2rem;

    .row {
      @apply absolute left-0 w-full opacity-0 transition-all duration-300;
    }
  }
}

.space {
  @apply inline-block w-2 transition-all duration-300;
}

.sentence-translate-mobile {
  display: none;
  margin-top: 0.4rem;
  font-size: 0.9rem;
  line-height: 1.4;
  color: var(--color-font-3);
  font-family: var(--zh-article-family);
  word-break: break-word;
}

.tall {
  :deep(.sentence-item) {
    line-height: 2;
  }
}
</style>
