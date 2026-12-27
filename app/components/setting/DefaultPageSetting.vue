<script setup lang="ts">
import { ref, watch } from 'vue'
import { currentAccount, defaultEntryPage, privateApi, setAccount } from '@/core/utils/account'
import { defaultPageOptions } from '@/core/utils/default-page'
import SettingItem from './SettingItem.vue'
const selected = ref(defaultEntryPage()), busy = ref(false), message = ref(''), error = ref('')
watch(() => currentAccount.value?.default_page, () => { if (!busy.value) selected.value = defaultEntryPage() })
async function save() {
  if (busy.value || !currentAccount.value?.email_verified) return
  const owner = currentAccount.value.id
  busy.value = true; message.value = ''; error.value = ''
  try {
    const result = await privateApi('preferences', 'PUT', { defaultPage: selected.value })
    if (currentAccount.value?.id !== owner) return
    setAccount({ ...currentAccount.value, default_page: result.defaultPage })
    message.value = '已保存，下次打开网站时生效；其他设备登录同一账号后也会同步。'
  } catch (e) {
    selected.value = defaultEntryPage()
    error.value = e instanceof Error ? e.message : '保存失败，请重试'
  } finally { busy.value = false }
}
</script>
<template>
  <SettingItem title="默认打开页面" desc="登录后或从网站首页进入时，自动打开你选择的页面；手动点击导航或打开具体链接时不受影响。">
    <label class="default-page-control"><span class="sr-only">默认打开页面</span><select v-model="selected" aria-label="默认打开页面" :disabled="busy" @change="save"><option v-for="option in defaultPageOptions" :key="option.value" :value="option.value">{{ option.label }}</option></select></label>
  </SettingItem>
  <p v-if="busy" role="status">正在保存…</p><p v-if="message" class="saved" role="status">{{ message }}</p><p v-if="error" class="error" role="alert">{{ error }}</p>
</template>
<style scoped>
select { font: inherit; color: inherit; background: var(--color-second, white); border: 1px solid #8885; border-radius: 8px; padding: 10px 14px; min-width: 150px; }
p { font-size: 13px; line-height: 1.6; } .saved { color: #27865c; } .error { color: #d44; }
</style>
