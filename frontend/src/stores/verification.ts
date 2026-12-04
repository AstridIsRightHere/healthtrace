import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import axios from 'axios'
import { accountApi } from '../api/account'
import { errorMessage } from '../api'
import { useAuthStore } from './auth'

/** 仅保存交互截止时间，不保存邮箱、密码或令牌；服务端仍是限流的最终裁决者。 */
export const useVerificationStore = defineStore('verification', () => {
  const auth = useAuthStore()
  const pending = ref(false)
  const message = ref('')
  const failed = ref(false)
  const now = ref(Date.now())
  const deadline = ref(0)
  let loadedId: number | null = null
  const key = () => `verification-cooldown:${auth.user?.id}`
  function refresh() {
    if (loadedId !== (auth.user?.id ?? null)) {
      loadedId = auth.user?.id ?? null
      message.value = ''
      deadline.value = 0
      try { deadline.value = Number(sessionStorage.getItem(key())) || 0 } catch { /* 禁用存储时仍共享内存冷却 */ }
    }
    now.value = Date.now()
  }
  function cooldown(seconds: number) {
    deadline.value = Date.now() + seconds * 1000
    try { sessionStorage.setItem(key(), String(deadline.value)) } catch { /* 内存状态仍生效 */ }
    refresh()
  }
  const remaining = computed(() => Math.max(0, Math.ceil((deadline.value - now.value) / 1000)))
  async function resend() {
    refresh()
    if (pending.value || remaining.value || !auth.user || auth.user.emailVerified) return
    const requestAccountId = auth.user.id
    pending.value = true
    message.value = ''
    failed.value = false
    try {
      await accountApi.resendVerification()
      if (auth.user?.id !== requestAccountId) return
      cooldown(60)
      message.value = '验证邮件请求已受理，请检查收件箱和垃圾邮件；请使用最新的验证链接。'
    } catch (error) {
      if (auth.user?.id !== requestAccountId) return
      failed.value = true
      message.value = errorMessage(error, '重发请求失败，请稍后重试')
      if (axios.isAxiosError(error) && error.response?.status === 429) {
        const value = error.response.headers['retry-after']
        const seconds = Number(value)
        const until = typeof value === 'string' ? Date.parse(value) : NaN
        cooldown(Number.isFinite(seconds) && seconds > 0 ? Math.max(60, seconds)
          : Number.isFinite(until) ? Math.max(60, Math.ceil((until - Date.now()) / 1000)) : 60)
        message.value = '请求过于频繁，请等待倒计时结束后重试。'
      }
    } finally { pending.value = false }
  }
  return { pending, message, failed, remaining, refresh, resend }
})
