import { shallowRef, computed } from 'vue'
import { resolveDefaultPage } from './default-page'
import { activateAccount } from './private-storage'
export interface Account {
  id: number
  username: string
  email: string | null
  email_verified: number
  default_page?: string
}
export const currentAccount = shallowRef<Account | null>(null)
export const accountLabel = computed(() => currentAccount.value?.email?.split('@')[0] || '我的')
export const authReady = shallowRef(false)
export function setAccount(user: Account | null) {
  currentAccount.value = user
  activateAccount(user?.email_verified ? user.id : null)
  authReady.value = true
}
export async function privateApi(
  path: string,
  method = 'GET',
  data?: unknown,
  onUploadProgress?: (loaded: number, total: number) => void
) {
  const owner = currentAccount.value?.id
  const response = onUploadProgress
    ? await new Promise<Response>((resolve, reject) => {
        const xhr = new XMLHttpRequest()
        xhr.open(method, '/api/' + path)
        xhr.withCredentials = true
        xhr.timeout = 35000
        xhr.setRequestHeader('Content-Type', 'application/json')
        if (owner) xhr.setRequestHeader('X-TypeWords-User', String(owner))
        xhr.upload.onprogress = event => {
          if (event.lengthComputable) onUploadProgress(event.loaded, event.total)
        }
        xhr.onload = () => {
          if (!xhr.status) return reject(new Error('连接中断，请刷新书架确认保存结果'))
          resolve(
            new Response(xhr.responseText, {
              status: xhr.status,
              headers: { 'content-type': xhr.getResponseHeader('content-type') || '' },
            })
          )
        }
        xhr.onerror = () => reject(new Error('上传连接中断，请刷新书架确认保存结果后再重试'))
        xhr.ontimeout = () => reject(new Error('上传超时，保存结果尚未确认，请刷新书架查看后再决定是否重试'))
        xhr.send(data === undefined ? undefined : JSON.stringify(data))
      })
    : await fetch('/api/' + path, {
        method,
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { 'Content-Type': 'application/json', ...(owner ? { 'X-TypeWords-User': String(owner) } : {}) },
        body: data === undefined ? undefined : JSON.stringify(data),
        signal: AbortSignal.timeout(35000),
      })
  if (response.status === 413) throw new Error('账号书籍数据超过 32 MB 保存上限，请拆分或清理书籍后重试')
  if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('账号服务暂不可用')
  const result = await response.json()
  if (!response.ok) {
    if (response.status === 401 && currentAccount.value) {
      setAccount(null)
      if (location.pathname !== '/account') location.replace('/account')
    }
    throw Object.assign(new Error(result.error || '请求失败'), { status: response.status })
  }
  return result
}
export async function checkSession() {
  try {
    const response = await fetch('/api/auth/me', {
      credentials: 'same-origin',
      cache: 'no-store',
      signal: AbortSignal.timeout(15000),
    })
    if (response.status === 401) {
      setAccount(null)
      return null
    }
    if (!response.ok || !response.headers.get('content-type')?.includes('application/json'))
      throw new Error('无法验证登录状态')
    const user = (await response.json()).user as Account
    setAccount(user)
    return user
  } catch {
    setAccount(null)
    return null
  }
}
export function sessionChanged() {
  localStorage.setItem('typewords-session-change', String(Date.now()) + Math.random())
}
export function defaultEntryPage() { return resolveDefaultPage(currentAccount.value?.default_page) }
export function afterLogin() {
  sessionChanged()
  const next = new URLSearchParams(location.search).get('next')
  location.replace(
    next && next.startsWith('/') && !next.startsWith('//') && !next.includes('\\') && !next.startsWith('/account')
      ? next
      : defaultEntryPage()
  )
}
