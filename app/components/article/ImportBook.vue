<script setup lang="ts">
import { ref, shallowRef, computed } from 'vue'
import { useRouter } from 'vue-router'
import { useBaseStore } from '@/core/stores/base'
import { useRuntimeStore } from '@/core/stores/runtime'
import { getDefaultArticle, getDefaultDict } from '@/core/types/func'
import type { Dict } from '@/core/types'
import { DictType } from '@/core/types/enum'
import { importBook, type ImportedBook, type BookSource, type ImportProgress } from '@/core/utils/book-import'
import { Toast } from '@/base'
import { addPrivateBook } from '@/core/utils/private-books'
import { nanoid } from 'nanoid'
import { set } from '@/core/utils/private-storage'
import { SAVE_DICT_KEY } from '@/core/config/env'
const store = useBaseStore()
const runtime = useRuntimeStore()
const router = useRouter()
const input = ref<HTMLInputElement>()
const directoryInput = ref<HTMLInputElement>()
const selected = shallowRef<BookSource>()
const book = shallowRef<ImportedBook>()
const name = ref('')
const encoding = ref('utf-8')
const busy = ref(false)
const error = ref('')
const opened = ref(false)
const previewIndex = ref(0)
const progress = ref<ImportProgress>({ percent: 0, message: '' })
let pendingDict: Dict | undefined
const chars = computed(() => book.value?.chapters.reduce((n, c) => n + c.text.length, 0) || 0)
const selectedName = computed(() => {
  const source = selected.value
  return Array.isArray(source) ? source[0]?.webkitRelativePath.split('/')[0] || 'EPUB 文件夹' : source?.name || ''
})
const selectedSize = computed(() => {
  const source = selected.value
  const bytes = Array.isArray(source) ? source.reduce((n, f) => n + f.size, 0) : source?.size || 0
  return (bytes / 1024 / 1024).toFixed(2) + ' MB' + (Array.isArray(source) ? ` · ${source.length} 个文件` : '')
})
const isTxt = computed(() => !Array.isArray(selected.value) && /\.txt$/i.test(selectedName.value))
const repaint = () => new Promise<void>(resolve => setTimeout(resolve, 0))
function chooseFile(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]
  if (file) void parse(file)
}
function chooseFolder(event: Event) {
  const files = Array.from((event.target as HTMLInputElement).files || [])
  if (files.length) void parse(files)
}
async function parse(source?: BookSource) {
  if (!source || busy.value) return
  selected.value = source
  book.value = undefined
  pendingDict = undefined
  error.value = ''
  busy.value = true
  opened.value = true
  progress.value = { percent: 0, message: '已选择文件，正在准备读取…' }
  await repaint()
  try {
    book.value = await importBook(source, encoding.value, next => {
      progress.value = next
    })
    name.value = book.value.name.slice(0, 120)
    previewIndex.value = 0
  } catch (e) {
    error.value = e instanceof Error ? e.message : '导入失败，请检查书籍文件'
  } finally {
    busy.value = false
    if (input.value) input.value.value = ''
    if (directoryInput.value) directoryInput.value.value = ''
  }
}
async function save() {
  if (busy.value || !book.value || !name.value.trim() || !store.load) return
  busy.value = true
  error.value = ''
  progress.value = { percent: 0, message: '正在准备练习章节…' }
  await repaint()
  try {
    if (!pendingDict) {
      const articles = []
      const segmenter = new Intl.Segmenter('en', { granularity: 'sentence' })
      for (let i = 0; i < book.value.chapters.length; i++) {
        const chapter = book.value.chapters[i]
        const text = chapter.text
          .split(/\n\s*\n/)
          .map(p =>
            Array.from(segmenter.segment(p), s => s.segment.trim())
              .filter(Boolean)
              .join('\n')
          )
          .join('\n\n')
        articles.push(getDefaultArticle({ title: chapter.title, text }))
        if (i % 8 === 0) {
          progress.value = {
            percent: Math.round((20 * (i + 1)) / book.value.chapters.length),
            message: `正在整理章节 ${i + 1} / ${book.value.chapters.length}…`,
          }
          await repaint()
        }
      }
      pendingDict = getDefaultDict({
        id: 'custom-dict-' + nanoid(),
        name: name.value.trim(),
        custom: true,
        type: DictType.article,
        language: 'en',
        translateLanguage: 'zh-CN',
        description: `导入自 ${selectedName.value}`,
        cover: book.value.cover || '',
        author: book.value.author || '',
        isbn: book.value.isbn || '',
        articles,
        length: articles.length,
      })
    }
    // Keep the same ID on an explicit retry after an ambiguous network failure.
    pendingDict.name = name.value.trim()
    progress.value = { percent: 25, message: '正在连接当前账号的私人书架…' }
    const accountBooks = await addPrivateBook(pendingDict, (loaded, total) => {
      const percent = Math.round((100 * loaded) / total)
      progress.value = {
        percent: 30 + Math.round(percent * 0.6),
        message: percent < 100 ? `正在上传到我的账号：${percent}%` : '上传已完成，正在等待服务器确认保存…',
      }
    })
    progress.value = { percent: 95, message: '服务器已确认保存，正在更新本机书架…' }
    store.article.bookList = [...store.article.bookList.filter(b => !b.custom || b.system), ...accountBooks]
    runtime.editDict = accountBooks.find(b => String(b.id) === String(pendingDict!.id)) || pendingDict
    try {
      await set(
        SAVE_DICT_KEY.key,
        JSON.stringify({ version: SAVE_DICT_KEY.version, val: store.$state, updated_at: new Date().toISOString() })
      )
    } catch {
      error.value = '书籍已保存到账号，但本机缓存空间不足。请刷新书架从账号重新加载。'
      return
    }
    progress.value = { percent: 100, message: '导入成功，书籍已保存到当前账号' }
    const id = pendingDict.id
    opened.value = false
    book.value = undefined
    selected.value = undefined
    pendingDict = undefined
    Toast.success('书籍已保存，封面会自动补全，整本书已加入后台翻译队列')
    await router.push('/book/' + id)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '账号书籍保存失败，请重试'
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <div class="book-import">
    <input ref="input" type="file" accept=".txt,.epub,application/epub+zip,text/plain" hidden @change="chooseFile" />
    <input ref="directoryInput" type="file" webkitdirectory multiple hidden @change="chooseFolder" />
    <div class="import-actions">
      <button class="import-trigger" @click="input?.click()" :disabled="!store.load">
        ↑ 上传书籍 <small>TXT / EPUB</small></button
      ><button class="folder-trigger" @click="directoryInput?.click()" :disabled="!store.load">EPUB 文件夹</button>
    </div>
    <Teleport to="body">
      <div
        v-if="opened"
        class="import-overlay"
        @click.self="!busy && (opened = false)"
        @keydown.esc="!busy && (opened = false)"
      >
        <section class="import-panel" role="dialog" aria-modal="true" aria-labelledby="import-title">
          <header>
            <h2 id="import-title">导入书籍</h2>
            <button aria-label="关闭" :disabled="busy" @click="opened = false">×</button>
          </header>
          <p>
            支持 TXT、EPUB 文件及 EPUB 文件夹，总大小最大 20
            MB。正文仅保存到当前登录账号。上传后，美国服务器会转发英文至
            Google，后台自动翻译整本书并保存；关闭页面也会继续。优先提取书内封面，没有封面时仅使用书名、作者或 ISBN
            查询公开书目并保存匹配封面。
          </p>
          <div v-if="selected" class="selected-file">
            <strong>已选择：{{ selectedName }}</strong
            ><span>{{ selectedSize }}</span>
          </div>
          <div v-if="busy || book" class="import-progress" aria-live="polite">
            <div class="progress-caption">
              <span role="status">{{ progress.message }}</span
              ><span>{{ progress.percent }}%</span>
            </div>
            <progress :value="progress.percent" max="100" aria-label="书籍导入进度" />
          </div>
          <div v-if="isTxt" class="encoding">
            <label
              >文字编码
              <select v-model="encoding" :disabled="busy" @change="parse(selected)">
                <option value="utf-8">UTF-8</option>
                <option value="gb18030">GB18030 / GBK</option>
                <option value="utf-16le">UTF-16 LE</option>
                <option value="utf-16be">UTF-16 BE</option>
              </select></label
            >
          </div>
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <template v-if="book">
            <label class="name">书名<input v-model="name" maxlength="120" :disabled="busy" /></label>
            <p>{{ book.chapters.length }} 个练习章节 · {{ chars.toLocaleString() }} 字符</p>
            <label
              >章节预览
              <select v-model="previewIndex" :disabled="busy">
                <option v-for="(c, i) in book.chapters" :key="i" :value="i">{{ i + 1 }}. {{ c.title }}</option>
              </select></label
            >
            <pre>{{ book.chapters[previewIndex]?.text.slice(0, 1800) }}</pre>
          </template>
          <p class="folder-help">
            如果 Finder 中的 .epub 实际是文件夹，请点“选择 EPUB 文件夹”，不要选择其中的 content.opf、mimetype
            等单个文件。
          </p>
          <footer>
            <div class="import-actions">
              <button :disabled="busy" @click="input?.click()">重新选择文件</button
              ><button :disabled="busy" @click="directoryInput?.click()">选择 EPUB 文件夹</button>
            </div>
            <button class="confirm" :disabled="busy || !book || !name.trim() || !store.load" @click="save">
              {{ busy ? '正在处理…' : '确认导入' }}
            </button>
          </footer>
        </section>
      </div>
    </Teleport>
  </div>
</template>
<style scoped>
button,
select,
input {
  font: inherit;
}
button {
  cursor: pointer;
  border: 1px solid var(--color-line, #ddd);
  border-radius: 8px;
  padding: 8px 14px;
  background: var(--color-second, white);
  color: inherit;
}
button:disabled {
  opacity: 0.5;
  cursor: wait;
}
.import-trigger,
.confirm {
  background: #4257d6;
  color: white;
  border: 0;
}
small {
  opacity: 0.8;
  margin-left: 6px;
}
.import-overlay {
  position: fixed;
  inset: 0;
  background: #0007;
  display: grid;
  place-items: center;
  padding: 20px;
  z-index: 2000;
  color: var(--color-main-text, #222);
}
.import-panel {
  width: min(680px, 100%);
  max-height: 85vh;
  overflow: auto;
  background: var(--color-second, white);
  border-radius: 18px;
  padding: 24px;
  box-sizing: border-box;
  box-shadow: 0 24px 100px #0003;
}
header,
footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
h2 {
  margin: 0;
  font-size: 22px;
}
p {
  font-size: 14px;
  line-height: 1.7;
  opacity: 0.8;
}
label {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 12px 0;
}
select,
input {
  min-width: 0;
  padding: 8px;
  border: 1px solid #9997;
  border-radius: 6px;
  background: transparent;
  color: inherit;
}
select,
.name input {
  flex: 1;
  max-width: 100%;
}
select option {
  color: #222;
  background: white;
}
pre {
  white-space: pre-wrap;
  max-height: 240px;
  overflow: auto;
  padding: 16px;
  background: #8881;
  border-radius: 8px;
  line-height: 1.8;
  font: inherit;
}
.import-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.selected-file {
  padding: 12px;
  background: #8881;
  border-radius: 8px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  overflow-wrap: anywhere;
  font-size: 13px;
}
.selected-file span,
.folder-help {
  font-size: 12px;
  opacity: 0.7;
}
.import-progress {
  margin: 16px 0;
}
.progress-caption {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  font-size: 13px;
  margin-bottom: 8px;
}
progress {
  width: 100%;
  height: 10px;
  accent-color: #4257d6;
}
footer {
  flex-wrap: wrap;
}
.error {
  color: #e44;
  opacity: 1;
}
</style>
