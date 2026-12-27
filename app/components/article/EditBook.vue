<script setup lang="ts">
import type { Dict } from '@/core/types'
import { DictType, getDefaultDict } from '@/core/types'
import { cloneDeep, ensureCustomDictCopy } from '@/core/utils'
import { onMounted, onUnmounted, reactive, ref } from 'vue'
import { prepareBookCover } from '@/core/utils/book-cover'
import { addPrivateBook, savePrivateBookMetadata } from '@/core/utils/private-books'
import { currentAccount } from '@/core/utils/account'
import { withAppBaseURL } from '@/core/utils/base-url'
import { useRuntimeStore } from '@/core/stores/runtime.ts'
import { useBaseStore } from '@/core/stores/base.ts'
import { BaseButton, BaseInput, Form, FormItem, Option, Select, Textarea, Toast } from '@/base'
import { useI18n } from 'vue-i18n'

const props = defineProps<{
  isAdd: boolean
  isBook: boolean
  /** 创建副本时传入的预填数据，含已生成的 id/sourceId 等 */
  initialData?: Partial<Dict>
  submitMode?: 'store' | 'draft'
  fluid?: boolean
}>()
const emit = defineEmits<{
  submit: [dict?: Dict]
  close: []
}>()
const runtimeStore = useRuntimeStore()
const store = useBaseStore()
const DefaultDictForm = {
  id: '',
  name: '',
  description: '',
  category: '',
  tags: [],
  translateLanguage: 'zh-CN',
  language: 'en',
  type: DictType.article,
}
let dictForm: any = $ref(cloneDeep(DefaultDictForm))
const dictFormRef: any = $ref()
let loading = $ref(false)
let preparingCover = $ref(false)
let pendingCover = $ref('')
let coverError = $ref('')
let saveError = $ref('')
const coverInput = ref<HTMLInputElement>()
const owner = currentAccount.value?.id
let coverVersion = 0
onUnmounted(() => {
  coverVersion++
})
function undoCover() {
  pendingCover = ''
  coverError = ''
}
async function chooseCover(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || preparingCover || loading) return
  const version = ++coverVersion
  preparingCover = true
  coverError = ''
  try {
    const result = await prepareBookCover(file)
    if (version === coverVersion) pendingCover = result
  } catch (error) {
    if (version === coverVersion) coverError = error instanceof Error ? error.message : '封面读取失败'
  } finally {
    if (version === coverVersion) preparingCover = false
  }
}

const { t: $t } = useI18n()
const dictRules: any = reactive({
  name: [
    { required: true, message: $t('please_enter_name'), trigger: 'blur' },
    {
      max: props.isBook ? 120 : 20,
      message: props.isBook ? '书名最多120字' : $t('name_max_20_chars'),
      trigger: 'blur',
    },
  ],
})

async function onSubmit() {
  if (loading || preparingCover) return
  let valid = false
  dictFormRef.validate(value => {
    valid = value
  })
  if (!valid) {
    Toast.warning($t('please_fill_complete'))
    return
  }
  loading = true
  saveError = ''
  try {
    let data: Dict = getDefaultDict(dictForm)
    data.type = props.isBook ? DictType.article : DictType.word
    const source = props.isBook ? store.article : store.word
    if (props.isBook && pendingCover) {
      data.cover = pendingCover
      data.coverManual = true
    }
    if (props.submitMode === 'draft') {
      data.id = data.id || props.initialData?.id || 'pending-dict-' + Date.now()
      data.custom = true
      if (source.bookList.find(v => v.name === data.name)) {
        Toast.warning($t('name_already_exists'))
        return
      }
      emit('submit', getDefaultDict(data))
      return
    }
    const originalId = data.id
    if (props.isAdd) {
      data.id = props.initialData?.id || 'custom-dict-' + Date.now()
      data.sourceId = props.initialData?.sourceId ?? ''
      data.custom = true
      if (source.bookList.find(v => v.name === data.name)) {
        Toast.warning($t('name_already_exists'))
        return
      }
    } else if (!props.isBook || !data.custom || data.system) data = ensureCustomDictCopy(data)

    if (props.isBook) {
      if (!owner || owner !== currentAccount.value?.id) throw new Error('登录账号已改变，请重新打开编辑窗口')
      const existing = source.bookList.find(book => String(book.id) === String(data.id) && book.custom && !book.system)
      let saved: Dict
      if (existing && !props.isAdd) {
        saved = await savePrivateBookMetadata(data.id, {
          name: data.name,
          description: data.description,
          ...(pendingCover ? { cover: pendingCover } : {}),
        })
      } else {
        const books = await addPrivateBook(data)
        if (owner !== currentAccount.value?.id) throw new Error('登录账号已改变，请重新打开编辑窗口')
        const selectedId = source.bookList[source.studyIndex]?.id
        source.bookList = [...source.bookList.filter(book => !book.custom || book.system), ...books]
        source.studyIndex = source.bookList.findIndex(book => String(book.id) === String(selectedId))
        saved = books.find(book => String(book.id) === String(data.id))!
        if (!saved) throw new Error('未能确认书籍保存结果，请刷新书架检查')
        if (pendingCover)
          saved = await savePrivateBookMetadata(saved.id, {
            name: saved.name,
            description: saved.description,
            cover: pendingCover,
          })
      }
      if (owner !== currentAccount.value?.id) throw new Error('登录账号已改变，请重新打开编辑窗口')
      const index = source.bookList.findIndex(book => String(book.id) === String(saved.id))
      if (index >= 0) source.bookList[index] = saved
      else source.bookList.push(saved)
      runtimeStore.editDict = saved
      try {
        await store.persistStudySelection()
      } catch {
        Toast.warning('书籍已保存到账号，本机缓存保存失败，请刷新重新加载')
      }
      emit('submit', saved)
      Toast.success(
        pendingCover ? '封面已保存到账号，其他设备登录后可同步查看' : $t(props.isAdd ? 'add_success' : 'edit_success')
      )
      return
    }
    const index = source.bookList.findIndex(book => book.id === originalId)
    if (!props.isAdd && index >= 0) source.bookList[index] = getDefaultDict(data)
    else source.bookList.push(getDefaultDict(data))
    runtimeStore.editDict = data
    emit('submit', data)
    Toast.success($t(props.isAdd ? 'add_success' : 'edit_success'))
  } catch (error) {
    saveError = error instanceof Error ? error.message : '保存失败，请稍后重试'
  } finally {
    loading = false
  }
}

onMounted(() => {
  if (props.initialData) {
    // 创建副本模式：用传入的初始数据填充表单
    dictForm = cloneDeep({ ...cloneDeep(DefaultDictForm), ...props.initialData })
  } else if (!props.isAdd) {
    dictForm = cloneDeep(runtimeStore.editDict)
  }
})
</script>

<template>
  <div class="edit-book-form" :class="fluid ? 'w-full mt-4' : 'w-120 mt-4'">
    <Form ref="dictFormRef" :rules="dictRules" :model="dictForm" label-width="8rem">
      <FormItem :label="$t('name')" prop="name">
        <BaseInput v-model="dictForm.name" />
      </FormItem>
      <FormItem v-if="isBook" label="书籍封面">
        <div class="cover-editor">
          <img
            v-if="pendingCover || dictForm.cover"
            :src="pendingCover || withAppBaseURL(dictForm.cover)"
            alt="书籍封面预览"
            class="cover-preview"
          />
          <div v-else class="cover-placeholder">暂无封面</div>
          <input
            ref="coverInput"
            class="cover-file-input"
            type="file"
            accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp"
            :disabled="loading || preparingCover"
            @change="chooseCover"
          />
          <button type="button" class="cover-upload" :disabled="loading || preparingCover" @click="coverInput?.click()">
            {{ preparingCover ? '正在处理图片…' : pendingCover || dictForm.cover ? '更换封面' : '上传封面' }}
          </button>
          <button
            v-if="pendingCover"
            type="button"
            class="cover-undo"
            :disabled="loading || preparingCover"
            @click="undoCover"
          >
            撤销本次选择
          </button>
          <small>支持 JPG、PNG、WebP，最大 10 MB。点击确定后保存到账号，手动封面优先保留。</small>
          <p v-if="pendingCover" class="cover-pending" role="status">已选择新封面，尚未保存</p>
          <p v-if="coverError" class="edit-error" role="alert">{{ coverError }}</p>
        </div>
      </FormItem>
      <FormItem :label="$t('description')">
        <Textarea v-model="dictForm.description" autosize></Textarea>
      </FormItem>
      <FormItem :label="$t('source_language')" v-if="false">
        <Select v-model="dictForm.language" :placeholder="$t('please_select')">
          <Option :label="$t('english')" value="en" />
          <Option :label="$t('german')" value="de" />
          <Option :label="$t('japanese')" value="ja" />
          <Option :label="$t('code')" value="code" />
        </Select>
      </FormItem>
      <FormItem :label="$t('target_language')" v-if="false">
        <Select v-model="dictForm.translateLanguage" :placeholder="$t('please_select')">
          <Option :label="$t('chinese')" value="zh-CN" />
          <Option :label="$t('english')" value="en" />
          <Option :label="$t('german')" value="de" />
          <Option :label="$t('japanese')" value="ja" />
        </Select>
      </FormItem>
      <p v-if="saveError" class="edit-error" role="alert">{{ saveError }}</p>
      <div class="center">
        <base-button type="info" :disabled="loading || preparingCover" @click="emit('close')">{{
          $t('close')
        }}</base-button>
        <base-button type="primary" :loading="loading" :disabled="preparingCover" @click="onSubmit">{{
          $t('confirm')
        }}</base-button>
      </div>
    </Form>
  </div>
</template>

<style scoped lang="scss">
.edit-book-form {
  max-width: 100%;
  box-sizing: border-box;
}
.cover-editor {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
  min-width: 0;
}
.cover-preview,
.cover-placeholder {
  width: 116px;
  height: 170px;
  border: 1px solid var(--color-item-border);
  border-radius: 8px;
  object-fit: contain;
  background: var(--color-primary);
}
.cover-placeholder {
  display: grid;
  place-items: center;
  font-size: 13px;
}
.cover-file-input {
  display: none;
}
.cover-upload,
.cover-undo {
  min-height: 40px;
  padding: 8px 12px;
  border: 1px solid var(--color-item-border);
  border-radius: 8px;
  background: var(--color-primary);
  color: inherit;
  cursor: pointer;
}
small {
  font-size: 12px;
  line-height: 1.6;
  color: var(--color-font-3);
}
.cover-pending {
  font-size: 12px;
  margin: 0;
}
.edit-error {
  color: #b44d3e;
  font-size: 13px;
  line-height: 1.6;
}
</style>
