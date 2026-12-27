import { syncCollectedWords } from '../utils/collected-words'
import { initialDictionaryPlan, DEFAULT_WORD_DICTIONARY_ID } from '../utils/default-dictionary'
import { DICT_LIST } from '../config/env'
import { _getDictDataByUrl, resourceWrap } from '../utils'
import { getDefaultDict } from '../types/func'
import { currentAccount } from '../utils/account'
import { loadPrivateBooks, savePrivateBooks, applyPrivateBooksSave, booksSyncPaused } from '../utils/private-books'
import { Toast } from '@/base'
import { APP_VERSION } from '../config/env'
import { debounce } from '../utils'
import type { BaseState, SettingState } from '../stores'
import { useBaseStore, useRuntimeStore, useSettingStore } from '../stores'
import { Supabase } from '../utils/supabase'
import { ensureHashGuardBeforeInit, useDataSyncPersistence } from './useDataSyncPersistence'
import { SyncDataType } from '../types'
import type { SubscriptionCallbackMutation } from 'pinia'
import { onUnmounted } from 'vue'

let unsub = null
let unsub2 = null

export function useInit() {
  const store = useBaseStore()
  const settingStore = useSettingStore()
  const runtimeStore = useRuntimeStore()
  const dataSync = useDataSyncPersistence()
  let initializing = false // 标记是否正在初始化
  let focus = true
  let fetching = false
  let fetching2 = false
  let restoreFetching = false

  const onvisibilitychange = async () => {
    focus = !document.hidden
    if (focus) {
      try {
        //当激活时，要先获取数据，以保证本地是最新的，以免本地老数据上传到后端覆盖新数据
        if (restoreFetching) return
        restoreFetching = true
        await dataSync.syncData(
          { [SyncDataType.dict]: null, [SyncDataType.setting]: null },
          //只拉不推送
          { pushWhenLocalNewer: false }
        )
        if (!booksSyncPaused) applyPrivateBooksSave(store.article, await savePrivateBooks(store.article.bookList, undefined, true))
      } catch {
        // Local changes stay persisted; the sync notice offers retry when back online.
      } finally {
        restoreFetching = false
      }
    }
  }

  onUnmounted(() => {
    document.removeEventListener('visibilitychange', onvisibilitychange)
  })

  //init 有可能重复执行，因为从老网站导了数据之后需要 init
  async function init() {
    if (initializing || !currentAccount.value?.email_verified) return
    initializing = true
    const initializingAccount = currentAccount.value.id
    console.time('init')

    //先清理副作用，避免重复监听
    unsub?.()
    unsub2?.()
    document.removeEventListener('visibilitychange', onvisibilitychange)

    await ensureHashGuardBeforeInit()
    // await userStore.init()
    let dictData = await store.init()
    let settingData = await settingStore.init()
    if (dictData && settingData) {
      await dataSync.syncData({
        [SyncDataType.dict]: dictData,
        [SyncDataType.setting]: settingData,
      })
    }
    try {
      const books = await loadPrivateBooks()
      const selected = store.sbook.id
      store.article.bookList = [...store.article.bookList.filter(b => !b.custom || b.system), ...books]
      store.article.studyIndex = store.article.bookList.findIndex(b => b.id === selected)
    } catch {
      // Fail closed: do not display cached private books until account storage is authenticated.
      store.article.bookList = store.article.bookList.filter(b => !b.custom || b.system)
      store.article.studyIndex = -1
      Toast.error('无法加载账号书籍，请刷新重试')
    }
    // Select a starter only when this account has no valid learning selection.
    // Persist before exposing the page so an immediate reload cannot lose it.
    const plan = initialDictionaryPlan(store.word)
    if (plan.kind !== 'keep') {
      try {
        const response = await fetch(resourceWrap(DICT_LIST.WORD.ALL))
        if (!response.ok) throw new Error('无法读取默认词库目录')
        const catalog = await response.json()
        const resource = catalog.find(item => String(item.id) === String(DEFAULT_WORD_DICTIONARY_ID))
        if (!resource) throw new Error('未找到 ECDICT 高频 3000')
        const previous = plan.kind === 'reuse' ? store.word.bookList[plan.index] : undefined
        const loaded = await _getDictDataByUrl(resource)
        const dictionary = getDefaultDict({ ...resource, ...previous, id: resource.id, enName: resource.enName,
          words: loaded.words, length: loaded.words.length, custom: false, system: false })
        if (plan.kind === 'reuse') {
          store.word.bookList[plan.index] = dictionary
          store.word.studyIndex = plan.index
        } else {
          store.word.bookList.push(dictionary)
          store.word.studyIndex = store.word.bookList.length - 1
        }
        if (currentAccount.value?.id !== initializingAccount) throw new Error('登录账号已改变，请重新加载')
        await store.persistStudySelection()
      } catch (error) {
        Toast.error(error instanceof Error ? error.message : '默认词库加载失败，请重试')
      }
    }
    if (currentAccount.value?.id !== initializingAccount) { initializing = false; return }
    try { await syncCollectedWords() } catch { Toast.error('收藏待背同步失败，请刷新重试') }
    settingStore.load = true
    store.load = true
    console.timeEnd('init')
    initializing = false // 初始化完成，允许保存数据

    //等数据全部准备好，再开启监听，避免循环保存-同步
    document.addEventListener('visibilitychange', onvisibilitychange)
    //用 $subscribe 替代 watch
    unsub = store.$subscribe(
      debounce(async (mutation, data: BaseState) => {
        if (fetching || !focus || runtimeStore.globalLoading || restoreFetching) return
        if (data._ignoreWatch) {
          data._ignoreWatch = false
          return
        }
        if (mutation.type === 'direct' && mutation.events?.key === '_ignoreWatch') {
          return
        }

        fetching = true
        try {
          await dataSync.saveDictState(data)
          if (!booksSyncPaused) {
            try { applyPrivateBooksSave(store.article, await savePrivateBooks(data.article.bookList)) }
            catch { /* A global sync notice exposes retry; local changes remain persisted. */ }
          }
        } finally {
          fetching = false
        }
      }, 1000)
    )

    unsub2 = settingStore.$subscribe(
      debounce(async (mutation: SubscriptionCallbackMutation<SettingState>, data: SettingState) => {
        if (fetching2 || !focus || runtimeStore.globalLoading || restoreFetching) return

        if (data._ignoreWatch) {
          data._ignoreWatch = false
          return
        }
        if (mutation.type === 'direct' && mutation.events?.key === '_ignoreWatch') {
          return
        }
        fetching2 = true
        try {
          await dataSync.saveLocalAndSync(SyncDataType.setting, data)
        } finally {
          fetching2 = false
        }
      }, 1000)
    )

    runtimeStore.isNew = APP_VERSION.version > Number(settingStore.webAppVersion)
    // runtimeStore.isNew = true
    runtimeStore.isError = Supabase.getStatus().status === 'error'
    window.umami?.track('host', { host: window.location.host })
  }

  return init
}
