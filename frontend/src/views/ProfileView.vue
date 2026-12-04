<script setup lang="ts">
import EmailVerificationNotice from '../components/EmailVerificationNotice.vue'
// 我的（一级 Tab）：账号与档案信息，关注指标管理、回收站、账号设置、退出登录入口（从首页迁移）。
import { computed, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { errorMessage } from '../api'
import ManageFollowDialog from '../components/home/ManageFollowDialog.vue'
import { useAuthStore } from '../stores/auth'
import { useFollowStore } from '../stores/follow'
import { useProfileStore } from '../stores/profile'

const auth = useAuthStore()
const profile = useProfileStore()
const follow = useFollowStore()
const router = useRouter()

// FR-018：管理员不访问任何患者数据，“我的”只保留管理控制台、显示设置、隐私说明与退出登录
const isAdmin = computed(() => auth.user?.role === 'ADMIN')

const relationshipText = { SELF: '本人', CHILD: '子女', SPOUSE: '配偶', OTHER: '其他家人' } as const
const profileName = computed(() => {
  const p = profile.profile
  if (!p) return ''
  return p.nickname || (p.relationship === 'SELF' ? '我' : '家人')
})

const managing = ref(false)
const opening = ref(false)
const saving = ref(false)
const saveError = ref('')
const message = ref('')
const toast = ref('')
let toastTimer: ReturnType<typeof setTimeout> | null = null

async function openManage(): Promise<void> {
  const pid = profile.profile?.id
  if (!pid || opening.value) return
  opening.value = true
  message.value = ''
  saveError.value = ''
  try {
    await follow.load(pid)
    managing.value = true
  } catch (error) {
    message.value = errorMessage(error, '关注列表加载失败，请稍后重试')
  } finally {
    opening.value = false
  }
}

async function saveManage(codes: string[]): Promise<void> {
  const pid = profile.profile?.id
  if (!pid) return
  saving.value = true
  saveError.value = ''
  try {
    await follow.save(pid, codes)
    managing.value = false
    if (toastTimer) clearTimeout(toastTimer)
    toast.value = '关注指标已保存'
    toastTimer = setTimeout(() => (toast.value = ''), 3000)
  } catch {
    saveError.value = '保存失败，请重试'
  } finally {
    saving.value = false
  }
}

const loggingOut = ref(false)
async function onLogout(): Promise<void> {
  if (loggingOut.value) return
  loggingOut.value = true
  message.value = ''
  try {
    await auth.logout()
    await router.replace({ name: 'login' })
  } catch (error) {
    message.value = errorMessage(error, '退出请求未成功，请重试')
  } finally {
    loggingOut.value = false
  }
}
</script>

<template>
  <main class="home-page tab-page" data-testid="me-page">
    <header class="tab-header">
      <h1>我的</h1>
    </header>

    <EmailVerificationNotice />

    <section class="home-card me-account" aria-labelledby="me-account-title" data-testid="me-account">
      <h2 id="me-account-title" class="visually-hidden">账号与档案</h2>
      <div class="me-avatar" aria-hidden="true">{{ profileName.slice(0, 1) || '我' }}</div>
      <div class="me-account-text">
        <p class="me-name">{{ isAdmin ? '管理员' : profileName || '未建档' }}</p>
        <p v-if="profile.profile" class="field-hint">
          档案关系：{{ relationshipText[profile.profile.relationship] }}
        </p>
        <p class="field-hint home-account" data-testid="me-email">{{ auth.user?.email }}</p>
      </div>
    </section>

    <p v-if="message" class="notice notice-error" role="alert">{{ message }}</p>

    <section class="home-card me-menu-card" aria-label="功能入口">
      <ul class="me-menu">
        <li v-if="isAdmin">
          <RouterLink class="me-menu-item" :to="{ name: 'admin' }" data-testid="me-admin-link">
            <span class="me-menu-label">管理控制台</span>
            <span class="field-hint">邀请码与指标字典</span>
            <span class="me-menu-arrow" aria-hidden="true">›</span>
          </RouterLink>
        </li>
        <li v-if="!isAdmin">
          <button class="me-menu-item" type="button" :disabled="opening || !profile.profile" data-testid="me-follow-manage" @click="openManage">
            <span class="me-menu-label">关注指标管理</span>
            <span class="field-hint">选择首页展示的指标并排序</span>
            <span class="me-menu-arrow" aria-hidden="true">›</span>
          </button>
        </li>
        <li v-if="!isAdmin">
          <RouterLink class="me-menu-item" :to="{ name: 'recycle-bin' }" data-testid="recycle-link">
            <span class="me-menu-label">回收站</span>
            <span class="field-hint">恢复或彻底删除已移除的报告</span>
            <span class="me-menu-arrow" aria-hidden="true">›</span>
          </RouterLink>
        </li>
        <li>
          <RouterLink class="me-menu-item" :to="{ name: 'display-settings' }" data-testid="display-link">
            <span class="me-menu-label">显示设置</span>
            <span class="field-hint">深色模式与字号大小</span>
            <span class="me-menu-arrow" aria-hidden="true">›</span>
          </RouterLink>
        </li>
        <li v-if="!isAdmin">
          <RouterLink class="me-menu-item" :to="{ name: 'settings' }" data-testid="settings-link">
            <span class="me-menu-label">账号设置</span>
            <span class="field-hint">账号信息与注销</span>
            <span class="me-menu-arrow" aria-hidden="true">›</span>
          </RouterLink>
        </li>
      </ul>
    </section>

    <section class="home-card me-menu-card" aria-label="隐私与授权">
      <ul class="me-menu">
        <li>
          <RouterLink class="me-menu-item" :to="{ name: 'privacy-policy' }" data-testid="privacy-link">
            <span class="me-menu-label">隐私政策</span>
            <span class="field-hint">我们收集什么、如何保护与删除</span>
            <span class="me-menu-arrow" aria-hidden="true">›</span>
          </RouterLink>
        </li>
        <li>
          <RouterLink class="me-menu-item" :to="{ name: 'data-authorization' }" data-testid="authorization-link">
            <span class="me-menu-label">数据授权说明</span>
            <span class="field-hint">识别服务如何处理照片、如何撤回授权</span>
            <span class="me-menu-arrow" aria-hidden="true">›</span>
          </RouterLink>
        </li>
      </ul>
    </section>

    <button class="btn-secondary me-logout" type="button" :disabled="loggingOut" data-testid="logout" @click="onLogout">
      {{ loggingOut ? '退出中…' : '退出登录' }}
    </button>

    <ManageFollowDialog
      v-if="managing"
      :initial-codes="follow.codes"
      :profile-id="profile.profile?.id ?? null"
      :saving="saving"
      :error="saveError"
      @save="saveManage"
      @cancel="managing = false"
    />

    <Transition name="toast">
      <p v-if="toast" class="toast notice-success" role="status" data-testid="me-toast">{{ toast }}</p>
    </Transition>
  </main>
</template>
