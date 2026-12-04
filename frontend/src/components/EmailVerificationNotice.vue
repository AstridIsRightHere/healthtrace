<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { useAuthStore } from '../stores/auth'
import { useVerificationStore } from '../stores/verification'

const auth = useAuthStore()
const verification = useVerificationStore()
let timer: ReturnType<typeof setInterval> | undefined
onMounted(() => {
  verification.refresh()
  timer = setInterval(verification.refresh, 1000)
})
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <section v-if="auth.user && !auth.user.emailVerified && auth.user.role !== 'ADMIN'" class="notice" aria-label="邮箱验证引导" data-testid="verification-notice">
    <p>邮箱尚未验证。你可以先登录、建立档案；上传检查报告前，请打开验证邮件中的链接完成验证。</p>
    <button class="btn-secondary" type="button" :disabled="verification.pending || verification.remaining > 0" data-testid="resend-verification" @click="verification.resend">
      {{ verification.pending ? '正在请求…' : verification.remaining > 0 ? `${verification.remaining} 秒后可重发` : '重新发送验证邮件' }}
    </button>
    <p v-if="verification.message" :role="verification.failed ? 'alert' : 'status'" data-testid="verification-result">{{ verification.message }}</p>
  </section>
</template>
