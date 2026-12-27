import { authReady, currentAccount, checkSession, defaultEntryPage } from '@/core/utils/account'
import { quietTranslateRegistration } from '@/core/utils/quiettranslate-registration'
export default defineNuxtRouteMiddleware(async to => {
  if (import.meta.server) return
  const path = to.path.replace(/\/$/, '') || '/'
  if (path === '/' || path === '/account') {
    if (!authReady.value) await checkSession()
    if (path === '/account' && quietTranslateRegistration(to.query)) return
    if (currentAccount.value?.email_verified && (path === '/' ? to.query.view !== 'home' : to.query.view !== 'profile'))
      return navigateTo(defaultEntryPage(), { replace: true })
    return
  }
  const previous = currentAccount.value?.id
  await checkSession()
  if (previous && previous !== currentAccount.value?.id) {
    location.replace(currentAccount.value?.email_verified ? defaultEntryPage() : '/account')
    return abortNavigation()
  }
  if (path === '/setting' && to.query.index === '10') return
  if (!currentAccount.value?.email_verified) {
    return navigateTo({ path: '/account', query: { next: to.fullPath } }, { replace: true })
  }
})
