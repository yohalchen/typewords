<script setup lang="ts">
import { ref, onMounted, onUnmounted, computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import { BasePage } from '@/base'
import { currentAccount, privateApi, afterLogin, checkSession, sessionChanged } from '@/core/utils/account'
import { logoutAccount } from '@/core/utils/account-actions'
import { quietTranslateRegistration } from '@/core/utils/quiettranslate-registration'
import AccountSettings from '@/components/setting/AccountSettings.vue'
const user = currentAccount
const email = ref('')
const legacy = ref(false)
const password = ref('')
const confirmPassword = ref('')
const code = ref('')
const dailyLimit = ref(20)
const route = useRoute()
const mode = ref<'login' | 'register'>(route.query.mode === 'register' ? 'register' : 'login')
watch(() => route.query.mode, value => { mode.value = value === 'register' ? 'register' : 'login' })
const busy = ref(false)
const sending = ref(false)
const error = ref('')
const message = ref('')
const countdown = ref(0)
const binding = computed(() => !!user.value && !user.value.email_verified)
const desktopRequest = computed(() => quietTranslateRegistration(route.query))
const desktopLink = ref('')
const desktopLinkExpires = ref(0)
watch(desktopRequest, () => { desktopLink.value = ''; desktopLinkExpires.value = 0 })
let timer: ReturnType<typeof setInterval> | undefined
onMounted(() => { timer = setInterval(() => { if (countdown.value > 0) countdown.value-- }, 1000) })
onUnmounted(() => clearInterval(timer))
async function run(fn: () => Promise<void>) {
  if (busy.value) return
  busy.value = true; error.value = ''; message.value = ''
  try { await fn() }
  catch (e) { error.value = e instanceof Error ? e.message : '操作失败' }
  finally { busy.value = false }
}
async function sendCode() {
  if (sending.value || countdown.value || busy.value) return
  sending.value = true; error.value = ''; message.value = ''
  try {
    await privateApi('auth/send-code', 'POST', { email: email.value.trim().toLowerCase(), purpose: 'verify' })
    countdown.value = 60
    code.value = ''
    message.value = `验证码已发送至 ${email.value.trim()}。注册与邮箱绑定通用，请使用最新一封邮件中的验证码，10 分钟内有效。`
  } catch (e) { error.value = e instanceof Error ? e.message : '验证码发送失败' }
  finally { sending.value = false }
}
function auth() {
  run(async () => {
    const creating = mode.value === 'register'
    if (creating && password.value !== confirmPassword.value) throw new Error('两次密码不一致')
    const path = binding.value ? 'auth/bind-email' : 'auth/' + mode.value
    await privateApi(path, 'POST', { email: email.value, password: password.value, code: code.value, dailyLimit: dailyLimit.value })
    password.value = ''; confirmPassword.value = ''; code.value = ''
    const account = await checkSession()
    if (desktopRequest.value) {
      if (!account?.email_verified) {
        error.value = '暂时无法确认网页登录状态，请刷新此页面再试。'
        return
      }
      sessionChanged()
      message.value = '邮箱已验证，可以返回简译。'
      try { await prepareDesktopLink(true) }
      catch { error.value = '网页已登录。请点击「返回简译」重试。' }
      return
    }
    afterLogin()
  })
}
async function prepareDesktopLink(openAutomatically: boolean) {
  const request = desktopRequest.value
  if (!request || !user.value?.email_verified) return
  const result = await privateApi('quiettranslate/authorize', 'POST', { challenge: request.challenge })
  if (desktopRequest.value?.state !== request.state) return
  if (typeof result.code !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(result.code))
    throw new Error('简译登录服务暂不可用')
  desktopLink.value = 'quiettranslate://auth?' + new URLSearchParams({ code: result.code, state: request.state })
  desktopLinkExpires.value = Date.now() + (Number(result.expiresIn) || 120) * 1000
  if (openAutomatically) window.location.assign(desktopLink.value)
}
function returnToDesktop(event: MouseEvent) {
  if (desktopLink.value && Date.now() < desktopLinkExpires.value) return
  event.preventDefault()
  run(() => prepareDesktopLink(true))
}
function logout() { run(logoutAccount) }
useSeoMeta({ title: '邮箱登录与注册 · Type Words', robots: 'noindex, nofollow' })
</script>
<template>
  <BasePage>
    <section class="card account-card">
      <div class="eyebrow">TYPE WORDS · 私人学习空间</div>
      <h1>{{ binding ? '验证邮箱，完成账号升级' : user ? '我的' : '登录你的私人书架' }}</h1>
      <p>登录后才能使用本站。上传的 TXT / EPUB 仅归当前账号所有，其他用户无法查看。</p>
      <p v-if="busy" role="status">正在处理…</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="message" class="success" role="status">{{ message }}</p>
      <p v-if="desktopRequest && !user?.email_verified" class="hint">验证邮箱后会返回简译，并使用这个 TypeWords 账号登录。</p>
      <div v-if="desktopRequest && user?.email_verified" class="desktop-handoff">
        <p>使用 {{ user.email }} 登录简译。</p>
        <a v-if="desktopLink" class="enter primary" :href="desktopLink" @click="returnToDesktop">返回简译</a>
        <button v-else class="primary" :disabled="busy" @click="returnToDesktop">返回简译</button>
        <p class="hint">浏览器可能会询问是否打开简译。</p>
      </div>
      <template v-if="!user || binding">
        <div v-if="!binding" class="tabs"><button :aria-pressed="mode === 'login'" :disabled="busy" @click="mode = 'login'; error = ''; legacy = false">邮箱登录</button><button :aria-pressed="mode === 'register'" :disabled="busy" @click="mode = 'register'; error = ''; legacy = false">邮箱注册</button></div>
        <p v-if="binding" class="hint">旧账号需要先验证邮箱，原账号中的书籍会保留。</p>
        <form @submit.prevent="auth">
          <label for="email">{{ legacy && mode === 'login' ? '旧用户名' : '邮箱地址' }}</label>
          <input id="email" v-model="email" :type="legacy && mode === 'login' ? 'text' : 'email'" :autocomplete="legacy ? 'username' : 'email'" required maxlength="254" :placeholder="legacy ? '请输入原用户名' : 'name@example.com'" :disabled="busy" />
          <template v-if="mode === 'register' || binding">
            <label for="email-code">邮箱验证码</label>
            <div class="code-row"><input id="email-code" v-model.trim="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" required minlength="6" maxlength="6" placeholder="6 位验证码" :disabled="busy" /><button type="button" :disabled="busy || sending || !!countdown || !email.trim()" @click="sendCode">{{ sending ? '正在发送…' : countdown ? countdown + ' 秒后重发' : '获取验证码' }}</button></div>
          </template>
          <template v-if="!binding">
            <label for="password">密码</label><input id="password" v-model="password" type="password" :autocomplete="mode === 'register' ? 'new-password' : 'current-password'" required minlength="10" maxlength="128" placeholder="至少 10 位" :disabled="busy" />
            <template v-if="mode === 'register'"><label for="confirm-password">确认密码</label><input id="confirm-password" v-model="confirmPassword" type="password" autocomplete="new-password" required minlength="10" maxlength="128" :disabled="busy" /></template>
          </template>
          <template v-if="mode === 'register' && !binding">
            <label for="daily-limit">每天想背多少个新词？</label>
            <input id="daily-limit" v-model.number="dailyLimit" type="number" min="1" max="200" required :disabled="busy" />
            <small>只需设置一次，以后可在“背单词 → 学习设置”调整。</small>
          </template>
          <p class="hint">{{ mode === 'register' || binding ? '必须完成邮箱验证码验证才能使用账号。注册与邮箱绑定使用同一种验证码，请使用最新邮件，且仅可使用一次。' : '使用已验证的邮箱和密码登录。账号独立于 TypeWords 官网。' }}</p>
          <button class="primary" type="submit" :disabled="busy || sending">{{ binding ? '验证并进入书架' : mode === 'register' ? '验证邮箱并注册' : '登录' }}</button>
          <button v-if="mode === 'login' && !binding" type="button" class="legacy" @click="legacy = !legacy; email = ''">{{ legacy ? '返回邮箱登录' : '旧用户名账号验证邮箱' }}</button>
          <button v-if="binding" type="button" @click="logout">退出当前账号</button>
        </form>
      </template>
      <AccountSettings v-else />
    </section>
  </BasePage>
</template>
<style scoped>
.account-card { max-width: 740px; margin: 30px auto; padding: 32px; }
.eyebrow { font-size: 12px; letter-spacing: 2px; color: #6876d7; }
h1 { font-size: clamp(24px, 4vw, 32px); margin: 16px 0; } h2 { font-size: 20px; }
p { line-height: 1.8; opacity: .8; } .hint { font-size: 13px; }
form { display: flex; flex-direction: column; max-width: 440px; gap: 10px; }
label { margin-top: 8px; }
input, button { font: inherit; padding: 10px 14px; border: 1px solid #8885; border-radius: 8px; background: var(--color-second, white); color: inherit; }
input { width: 100%; box-sizing: border-box; min-width: 0; } button { cursor: pointer; } button:disabled { opacity: .5; cursor: wait; }
.primary { color: white; background: #4257d6; border-color: #4257d6; }
.tabs, .user { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; margin: 20px 0; }
.tabs [aria-pressed=true] { border-color: #4257d6; color: #6876d7; }
.user { justify-content: space-between; } .verified { color: #27865c; font-size: 13px; }
.backup-card { border: 1px solid #8883; border-radius: 12px; padding: 20px; margin: 20px 0; }
.enter { display: inline-block; padding: 12px 20px; border-radius: 8px; text-decoration: none; }
.desktop-handoff { margin: 16px 0; }
.error { color: #e44; opacity: 1; } .success { color: #27865c; opacity: 1; }
.code-row { display: flex; gap: 10px; } .code-row button { white-space: nowrap; }
.legacy { background: transparent; font-size: 12px; border: 0; opacity: .65; }
@media(max-width:600px) { .account-card { padding: 20px; margin-top: 10px; } }
</style>
