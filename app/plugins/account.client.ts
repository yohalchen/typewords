import { checkSession, currentAccount, defaultEntryPage } from '@/core/utils/account'
export default defineNuxtPlugin(async () => {
  await checkSession()
  window.addEventListener('pagehide', () => {
    document.documentElement.style.visibility = 'hidden'
  })
  window.addEventListener('pageshow', event => {
    if (event.persisted) location.reload()
  })
  window.addEventListener('storage', async event => {
    if (event.key !== 'typewords-session-change') return
    const user = await checkSession()
    location.replace(user?.email_verified ? defaultEntryPage() : '/account')
  })
  document.addEventListener('visibilitychange', async () => {
    if (document.hidden) return
    const id = currentAccount.value?.id
    const user = await checkSession()
    const path = location.pathname.replace(/\/$/, '') || '/'
    const publicMy = path === '/setting' && new URLSearchParams(location.search).get('index') === '10'
    if (id !== user?.id || (!user?.email_verified && !['/', '/account'].includes(path) && !publicMy))
      location.replace(user?.email_verified ? defaultEntryPage() : '/account')
  })
})
