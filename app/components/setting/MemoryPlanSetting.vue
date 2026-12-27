<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { privateApi, currentAccount } from '@/core/utils/account'
const count = ref(20),
  busy = ref(true),
  message = ref('')
let state: any = null,
  revision: number | null = null
const owner = currentAccount.value?.id
onMounted(async () => {
  try {
    const r = await privateApi('memory')
    state = r.state
    revision = r.revision
    count.value = state?.dailyLimit || 20
  } catch (e) {
    message.value = String(e)
  } finally {
    busy.value = false
  }
})
async function save() {
  if (busy.value) return
  busy.value = true
  message.value = ''
  try {
    if (currentAccount.value?.id !== owner) throw Error('账号已改变，请刷新')
    const n = Number(count.value)
    if (!Number.isInteger(n) || n < 1 || n > 200) throw Error('请输入 1–200 的整数')
    const next = {
      ...(state || { dictionaries: {}, selectedId: '__collected__', sourceChosen: false }),
      dailyLimit: n,
      planConfigured: true,
    }
    const r = await privateApi('memory', 'PUT', { state: next, revision })
    revision = r.revision
    state = next
    message.value = '已保存，下次进入背单词即生效'
  } catch (e) {
    message.value = e instanceof Error ? e.message : '保存失败'
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <section class="memory-plan">
    <h3>背单词计划</h3>
    <label>每日新词数量 <input v-model.number="count" type="number" min="1" max="200" :disabled="busy" /></label
    ><button :disabled="busy" @click="save">保存数量</button>
    <p role="status">{{ message }}</p>
    <small
      >范围 1–200 个；到期复习另计，已学进度保留。认识后按 1、3、7、14、30、60、90 天复习；模糊 10 分钟后、不认识 1
      分钟后重练。</small
    >
  </section>
</template>
<style scoped>
.memory-plan {
  padding: 16px;
  margin: 12px 0;
  border: 1px solid var(--color-item-border);
  border-radius: 10px;
}
input {
  width: 80px;
  margin: 8px;
  padding: 8px;
  font-size: 16px;
  background: var(--color-second);
  color: inherit;
  border: 1px solid #8885;
  border-radius: 6px;
}
button {
  padding: 9px;
  cursor: pointer;
  background: var(--color-second);
  color: inherit;
  border: 1px solid #8885;
  border-radius: 6px;
}
small,
p {
  font-size: 13px;
  opacity: 0.7;
}
</style>
