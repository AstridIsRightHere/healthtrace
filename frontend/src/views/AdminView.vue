<script setup lang="ts">
// FR-018 管理控制台：邀请码（生成/复制/禁用）与 18 项标准指标字典（查看/增删别名）。
// 管理员不可访问任何患者数据（后端白名单 403），本页只调用 /api/v1/admin/**。
import { computed, onMounted, ref } from 'vue'
import { errorMessage } from '../api'
import {
  adminApi,
  type InvitationCreated,
  type InvitationListItem,
  type MetricDefinition,
  type MetricDefinitionDetail,
} from '../api/admin'

type Tab = 'invitations' | 'metrics'
const tab = ref<Tab>('invitations')
const error = ref('')

// ---- 邀请码 ----
const validDays = ref(7)
const creating = ref(false)
const created = ref<InvitationCreated | null>(null)
const copied = ref(false)
const invitations = ref<InvitationListItem[]>([])
const loadingInvitations = ref(false)
const confirmDisableId = ref<number | null>(null)
const disablingId = ref<number | null>(null)

const validDaysInvalid = computed(
  () => !Number.isInteger(validDays.value) || validDays.value < 1 || validDays.value > 365,
)

function formatTime(value: string | null): string {
  if (!value) return '—'
  const d = new Date(value.endsWith('Z') || value.includes('+') ? value : `${value}Z`)
  if (Number.isNaN(d.getTime())) return value
  return d.toLocaleString('zh-CN', { hour12: false })
}

function statusOf(item: InvitationListItem): 'used' | 'expired' | 'active' {
  if (item.used) return 'used'
  const exp = new Date(item.expiresAt.endsWith('Z') ? item.expiresAt : `${item.expiresAt}Z`)
  return exp.getTime() <= Date.now() ? 'expired' : 'active'
}

const STATUS_TEXT = { used: '已使用', expired: '已失效', active: '有效' } as const

async function loadInvitations() {
  loadingInvitations.value = true
  error.value = ''
  try {
    invitations.value = await adminApi.listInvitations()
  } catch (e) {
    error.value = errorMessage(e, '邀请码列表加载失败')
  } finally {
    loadingInvitations.value = false
  }
}

async function createInvitation() {
  if (validDaysInvalid.value || creating.value) return
  creating.value = true
  error.value = ''
  copied.value = false
  try {
    created.value = await adminApi.createInvitation(validDays.value)
    await loadInvitations()
  } catch (e) {
    error.value = errorMessage(e, '生成邀请码失败')
  } finally {
    creating.value = false
  }
}

async function copyToken() {
  if (!created.value) return
  const token = created.value.plainToken
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(token)
    } else {
      throw new Error('clipboard unavailable')
    }
    copied.value = true
  } catch {
    // 剪贴板不可用（非安全上下文、权限被拒、无头浏览器）时退回到选中复制
    const area = document.createElement('textarea')
    area.value = token
    area.setAttribute('readonly', '')
    area.style.position = 'fixed'
    area.style.opacity = '0'
    document.body.appendChild(area)
    area.select()
    let done = false
    try {
      done = document.execCommand('copy')
    } catch {
      done = false
    } finally {
      document.body.removeChild(area)
    }
    copied.value = done
    if (!done) error.value = '复制失败，请手动选中邀请码复制'
  }
}

async function disableInvitation(id: number) {
  disablingId.value = id
  error.value = ''
  try {
    await adminApi.disableInvitation(id)
    confirmDisableId.value = null
    await loadInvitations()
  } catch (e) {
    error.value = errorMessage(e, '禁用邀请码失败')
  } finally {
    disablingId.value = null
  }
}

// ---- 指标字典 ----
const metrics = ref<MetricDefinition[]>([])
const loadingMetrics = ref(false)
const detail = ref<MetricDefinitionDetail | null>(null)
const aliasInput = ref('')
const aliasUnit = ref('')
const aliasNotice = ref('')
const aliasBusy = ref(false)
const confirmAliasId = ref<number | null>(null)

async function loadMetrics() {
  loadingMetrics.value = true
  error.value = ''
  try {
    metrics.value = await adminApi.listMetrics()
  } catch (e) {
    error.value = errorMessage(e, '指标字典加载失败')
  } finally {
    loadingMetrics.value = false
  }
}

async function openMetric(code: string) {
  aliasNotice.value = ''
  confirmAliasId.value = null
  aliasInput.value = ''
  aliasUnit.value = ''
  try {
    detail.value = await adminApi.getMetricDetail(code)
  } catch (e) {
    error.value = errorMessage(e, '指标详情加载失败')
  }
}

async function addAlias() {
  if (!detail.value || aliasBusy.value) return
  const alias = aliasInput.value.trim()
  if (!alias) {
    aliasNotice.value = '请输入别名'
    return
  }
  aliasBusy.value = true
  aliasNotice.value = ''
  try {
    const unit = aliasUnit.value.trim()
    await adminApi.addAlias(detail.value.code, { alias, requiredUnit: unit || null })
    aliasNotice.value = `已添加别名“${alias}”`
    aliasInput.value = ''
    aliasUnit.value = ''
    detail.value = await adminApi.getMetricDetail(detail.value.code)
  } catch (e) {
    aliasNotice.value = errorMessage(e, '添加别名失败')
  } finally {
    aliasBusy.value = false
  }
}

async function deleteAlias(aliasId: number) {
  if (!detail.value || aliasBusy.value) return
  aliasBusy.value = true
  aliasNotice.value = ''
  try {
    await adminApi.deleteAlias(detail.value.code, aliasId)
    confirmAliasId.value = null
    aliasNotice.value = '别名已删除'
    detail.value = await adminApi.getMetricDetail(detail.value.code)
  } catch (e) {
    aliasNotice.value = errorMessage(e, '删除别名失败')
  } finally {
    aliasBusy.value = false
  }
}

function switchTab(next: Tab) {
  tab.value = next
  error.value = ''
  if (next === 'metrics' && metrics.value.length === 0) void loadMetrics()
}

onMounted(loadInvitations)
</script>
<template>
  <main class="tab-page admin-page" data-testid="admin-page">
    <header class="tab-header">
      <h1>管理控制台</h1>
      <p class="field-hint">管理员只能管理邀请码与指标字典，不能查看任何患者健康数据。</p>
    </header>

    <div class="admin-tabs" role="tablist" aria-label="管理功能">
      <button
        type="button" role="tab" class="admin-tab" :class="{ 'is-active': tab === 'invitations' }"
        :aria-selected="tab === 'invitations'" data-testid="admin-tab-invitations" @click="switchTab('invitations')"
      >邀请码</button>
      <button
        type="button" role="tab" class="admin-tab" :class="{ 'is-active': tab === 'metrics' }"
        :aria-selected="tab === 'metrics'" data-testid="admin-tab-metrics" @click="switchTab('metrics')"
      >指标字典</button>
    </div>

    <p v-if="error" class="notice notice-error" role="alert" data-testid="admin-error">{{ error }}</p>

    <template v-if="tab === 'invitations'">
      <section class="home-card admin-card">
        <h2>生成邀请码</h2>
        <form class="admin-create" @submit.prevent="createInvitation">
          <div class="field">
            <label for="invitation-valid-days">有效天数（1～365）</label>
            <input
              id="invitation-valid-days" v-model.number="validDays" type="number" min="1" max="365" step="1"
              inputmode="numeric" :aria-invalid="validDaysInvalid" data-testid="invitation-valid-days"
            />
            <span v-if="validDaysInvalid" class="field-error">有效天数需为 1～365 的整数</span>
          </div>
          <button type="submit" class="btn-primary" :disabled="validDaysInvalid || creating" data-testid="invitation-create-btn">
            {{ creating ? '生成中…' : '生成邀请码' }}
          </button>
        </form>
        <div v-if="created" class="admin-created" data-testid="invitation-created">
          <p class="field-hint">邀请码只显示这一次，请立即复制并交给受邀人。有效期至 {{ formatTime(created.expiresAt) }}。</p>
          <code class="admin-token" data-testid="invitation-token">{{ created.plainToken }}</code>
          <button type="button" class="btn-secondary" data-testid="invitation-copy-btn" @click="copyToken">
            {{ copied ? '已复制' : '复制邀请码' }}
          </button>
        </div>
      </section>

      <section class="home-card admin-card">
        <div class="admin-card-head">
          <h2>邀请码列表</h2>
          <button type="button" class="btn-secondary" :disabled="loadingInvitations" data-testid="invitation-refresh-btn" @click="loadInvitations">刷新</button>
        </div>
        <p v-if="loadingInvitations && invitations.length === 0" class="field-hint">加载中…</p>
        <p v-else-if="invitations.length === 0" class="field-hint">还没有邀请码。</p>
        <ul v-else class="admin-list" data-testid="invitation-table">
          <li v-for="item in invitations" :key="item.id" class="admin-row" :data-testid="`invitation-row-${item.id}`">
            <div class="admin-row-main">
              <span class="admin-row-title">#{{ item.id }}</span>
              <span class="admin-status" :class="`is-${statusOf(item)}`" :data-testid="`invitation-status-${item.id}`">{{ STATUS_TEXT[statusOf(item)] }}</span>
            </div>
            <p class="field-hint">创建 {{ formatTime(item.createdAt) }} · 到期 {{ formatTime(item.expiresAt) }}<template v-if="item.used"> · 使用 {{ formatTime(item.usedAt) }}</template></p>
            <div v-if="statusOf(item) === 'active'" class="admin-row-actions">
              <template v-if="confirmDisableId === item.id">
                <span class="field-hint">禁用后该邀请码立即失效。</span>
                <button type="button" class="btn-secondary" :data-testid="`invitation-disable-cancel-${item.id}`" @click="confirmDisableId = null">保留</button>
                <button type="button" class="btn-danger-outline" :disabled="disablingId === item.id" :data-testid="`invitation-disable-confirm-${item.id}`" @click="disableInvitation(item.id)">确认禁用</button>
              </template>
              <button v-else type="button" class="btn-danger-outline" :data-testid="`invitation-disable-${item.id}`" @click="confirmDisableId = item.id">禁用</button>
            </div>
          </li>
        </ul>
      </section>
    </template>

    <template v-else>
      <section class="home-card admin-card">
        <div class="admin-card-head">
          <h2>标准指标（{{ metrics.length }} 项）</h2>
          <button type="button" class="btn-secondary" :disabled="loadingMetrics" data-testid="metrics-refresh-btn" @click="loadMetrics">刷新</button>
        </div>
        <p v-if="loadingMetrics && metrics.length === 0" class="field-hint">加载中…</p>
        <ul v-else class="admin-list" data-testid="metrics-table">
          <li v-for="m in metrics" :key="m.code" class="admin-row">
            <button type="button" class="admin-metric-btn" :class="{ 'is-active': detail?.code === m.code }" :data-testid="`metric-aliases-${m.code}`" @click="openMetric(m.code)">
              <span class="admin-row-title">{{ m.standardName }}</span>
              <span class="field-hint">{{ m.code }} · {{ m.standardUnit || '无单位' }} · {{ m.reportType }}</span>
            </button>
          </li>
        </ul>
      </section>

      <section v-if="detail" class="home-card admin-card" data-testid="metric-detail">
        <h2>{{ detail.standardName }}（{{ detail.code }}）的别名</h2>
        <p v-if="detail.comparabilityNote" class="field-hint">{{ detail.comparabilityNote }}</p>
        <ul class="admin-list">
          <li v-for="a in detail.aliases" :key="a.id" class="admin-row" :data-testid="`alias-item-${a.id}`">
            <div class="admin-row-main">
              <span class="admin-row-title">{{ a.alias }}</span>
              <span v-if="a.requiredUnit" class="field-hint">限单位 {{ a.requiredUnit }}</span>
            </div>
            <div class="admin-row-actions">
              <template v-if="confirmAliasId === a.id">
                <button type="button" class="btn-secondary" :data-testid="`alias-delete-cancel-${a.id}`" @click="confirmAliasId = null">保留</button>
                <button type="button" class="btn-danger-outline" :disabled="aliasBusy" :data-testid="`alias-delete-confirm-${a.id}`" @click="deleteAlias(a.id)">确认删除</button>
              </template>
              <button v-else type="button" class="btn-danger-outline" :data-testid="`alias-delete-${a.id}`" @click="confirmAliasId = a.id">删除</button>
            </div>
          </li>
        </ul>
        <form class="admin-alias-form" @submit.prevent="addAlias">
          <div class="field">
            <label for="alias-input">新别名</label>
            <input id="alias-input" v-model="aliasInput" maxlength="160" autocomplete="off" data-testid="alias-input" />
          </div>
          <div class="field">
            <label for="alias-unit-input">限定单位（可选）</label>
            <input id="alias-unit-input" v-model="aliasUnit" maxlength="20" autocomplete="off" data-testid="alias-unit-input" />
          </div>
          <button type="submit" class="btn-primary" :disabled="aliasBusy" data-testid="alias-add-btn">添加别名</button>
        </form>
        <p v-if="aliasNotice" class="notice" role="status" data-testid="alias-notice">{{ aliasNotice }}</p>
      </section>
    </template>
  </main>
</template>
