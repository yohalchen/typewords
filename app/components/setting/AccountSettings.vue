<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { currentAccount, privateApi, setAccount, sessionChanged } from '@/core/utils/account'
import { logoutAccount } from '@/core/utils/account-actions'
const user = currentAccount
const action = ref<'password' | 'email' | 'sessions' | ''>('')
const password = ref(''), newPassword = ref(''), confirmPassword = ref(''), email = ref(''), code = ref('')
const busy = ref(false), error = ref(''), message = ref(''), countdown = ref(0)
const sessions = ref<number | null>(null)
const heading = computed(() => ({ password: '修改密码', email: '更换邮箱', sessions: '退出其他登录会话', '': '' })[action.value])
let timer: ReturnType<typeof setInterval> | undefined
async function loadProfile() {
  if (!user.value?.email_verified) return
  try { sessions.value = (await privateApi('auth/account')).sessions } catch { /* Account actions remain available. */ }
}
onMounted(() => { loadProfile(); timer = setInterval(() => { if (countdown.value) countdown.value-- }, 1000) })
onUnmounted(() => { clearInterval(timer); clearSecrets() })
function clearSecrets() { password.value = ''; newPassword.value = ''; confirmPassword.value = ''; code.value = '' }
function choose(value: typeof action.value) { clearSecrets(); action.value = value; email.value = ''; error.value = ''; message.value = '' }
async function run(fn: () => Promise<void>) {
  if (busy.value) return
  busy.value = true; error.value = ''; message.value = ''
  try { await fn() } catch (e) { error.value = e instanceof Error ? e.message : '操作失败，请重试' }
  finally { busy.value = false }
}
function sendCode() {
  run(async () => {
    await privateApi('auth/change-email/send-code', 'POST', { currentPassword: password.value, email: email.value })
    countdown.value = 60; code.value = ''; message.value = '验证码已发送至新邮箱，10 分钟内有效。'
  })
}
function submit() {
  run(async () => {
    if (action.value === 'password') {
      if (newPassword.value !== confirmPassword.value) throw new Error('两次新密码不一致')
      await privateApi('auth/change-password', 'POST', { currentPassword: password.value, newPassword: newPassword.value })
      sessionChanged(); message.value = '密码已修改。当前设备保持登录，其他登录会话已退出。'
    } else if (action.value === 'email') {
      const result = await privateApi('auth/change-email', 'POST', { currentPassword: password.value, email: email.value, code: code.value })
      setAccount(result.user); sessionChanged(); message.value = '邮箱已更换，书籍和学习记录已保留。其他设备需使用新邮箱重新登录。'
    } else {
      await privateApi('auth/logout-others', 'POST', { currentPassword: password.value })
      message.value = '其他登录会话已退出，当前设备保持登录。'
    }
    clearSecrets(); action.value = ''; await loadProfile()
  })
}
</script>
<template>
  <section class="my-account">
    <h2>我的</h2>
<p v-if="error" class="error" role="alert">{{ error }}</p><p v-if="message" class="success" role="status">{{ message }}</p>
    <template v-if="!user?.email_verified">
      <p>登录后可同步书籍、学习进度和待背单词。</p>
      <div class="account-links"><NuxtLink class="primary" to="/account?view=profile">{{ user ? '验证邮箱' : '登录' }}</NuxtLink><NuxtLink v-if="!user" to="/account?mode=register">注册账号</NuxtLink><button v-if="user" :disabled="busy" @click="run(logoutAccount)">退出当前账号</button></div>
    </template>
    <template v-else>
      <div class="profile"><strong>{{ user.email }}</strong><span>邮箱已验证 · 书籍与学习记录随账号同步</span><small v-if="sessions !== null">有效登录会话：{{ sessions }}</small></div>
      <div class="actions" v-if="!action">
        <button @click="choose('password')" :disabled="busy">修改密码 <span>›</span></button>
        <button @click="choose('email')" :disabled="busy">更换邮箱 <span>›</span></button>
        <button @click="choose('sessions')" :disabled="busy">退出其他登录会话 <span>›</span></button>
        <NuxtLink to="/articles">我的书籍与学习进度 <span>›</span></NuxtLink>
        <button class="logout" :disabled="busy" @click="run(logoutAccount)">{{ busy ? '正在处理…' : '退出登录' }}</button>
      </div>
      <form v-else @submit.prevent="submit">
        <h3>{{ heading }}</h3>
        <label for="account-current-password">当前密码</label><input id="account-current-password" v-model="password" type="password" autocomplete="current-password" minlength="10" maxlength="128" required :disabled="busy" />
        <template v-if="action === 'password'">
          <label for="account-new-password">新密码</label><input id="account-new-password" v-model="newPassword" type="password" autocomplete="new-password" minlength="10" maxlength="128" placeholder="10 至 128 位" required :disabled="busy" />
          <label for="account-confirm-password">确认新密码</label><input id="account-confirm-password" v-model="confirmPassword" type="password" autocomplete="new-password" minlength="10" maxlength="128" required :disabled="busy" />
        </template>
        <template v-if="action === 'email'">
          <label for="account-new-email">新邮箱</label><input id="account-new-email" v-model.trim="email" type="email" autocomplete="email" maxlength="254" required :disabled="busy" />
          <label for="account-email-code">新邮箱验证码</label><div class="code-row"><input id="account-email-code" v-model.trim="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" minlength="6" maxlength="6" required :disabled="busy" /><button type="button" :disabled="busy || !!countdown || !email || !password" @click="sendCode">{{ countdown ? countdown + ' 秒后重发' : '获取验证码' }}</button></div>
        </template>
        <p class="hint">{{ action === 'sessions' ? '将退出当前设备以外的登录会话。' : '修改成功后，当前设备保持登录，其他设备需要重新登录。书籍和学习记录会保留。' }}</p>
        <div class="form-buttons"><button type="submit" class="primary" :disabled="busy">{{ busy ? '正在处理…' : '确认' + heading }}</button><button type="button" :disabled="busy" @click="choose('')">取消</button></div>
      </form>
    </template>
  </section>
</template>
<style scoped>
.my-account { max-width: 620px; padding: 8px 0 24px; }
h2 { font-size: 24px; margin: 0 0 20px; } h3 { font-size: 18px; margin: 4px 0 8px; }
p { line-height: 1.7; } .profile { display: flex; flex-direction: column; gap: 10px; margin-bottom: 24px; overflow-wrap: anywhere; }
.profile span, small, .hint { font-size: 13px; color: var(--color-sub-text, #737b89); }
.actions { display: flex; flex-direction: column; gap: 10px; }
button, .actions a, .account-links a { font: inherit; border: 1px solid #8884; background: var(--color-second, white); color: inherit; border-radius: 10px; padding: 14px; cursor: pointer; text-decoration: none; }
.actions button, .actions a { display: flex; justify-content: space-between; align-items: center; text-align: left; min-height: 48px; }
.actions span { opacity: .5; } .actions .logout { justify-content: center; color: #d45252; margin-top: 14px; }
form { display: flex; flex-direction: column; gap: 10px; } label { margin-top: 8px; font-size: 14px; }
input { font: inherit; padding: 12px; border-radius: 8px; border: 1px solid #8885; background: var(--color-second, white); color: inherit; width: 100%; box-sizing: border-box; min-width: 0; }
button:disabled { opacity: .5; cursor: wait; } .primary { background: #4257d6 !important; color: white !important; border-color: #4257d6 !important; }
.code-row, .form-buttons, .account-links { display: flex; gap: 10px; } .code-row button { white-space: nowrap; padding: 10px; } .code-row input { flex: 1; }
.error { color: #dc4545; } .success { color: #27865c; }
</style>
