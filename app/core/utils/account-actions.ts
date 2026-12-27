import { privateApi, currentAccount, setAccount, sessionChanged } from './account'
import { useBaseStore, useSettingStore, useRuntimeStore } from '@/core/stores'
import { savePrivateBooks, pauseBooksSync } from './private-books'
export async function logoutAccount() {
  const store = useBaseStore()
  if (store.load && currentAccount.value?.email_verified) {
    try { await savePrivateBooks(store.article.bookList) } catch { /* Local account-scoped data is retained. */ }
  }
  pauseBooksSync(true)
  try { await privateApi('auth/logout', 'POST', {}) }
  catch (error) { pauseBooksSync(false); throw error }
  setAccount(null)
  store.$reset(); useSettingStore().$reset(); useRuntimeStore().$reset()
  sessionChanged()
  location.replace('/account')
}
