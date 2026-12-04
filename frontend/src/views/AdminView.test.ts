import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import AdminView from './AdminView.vue'
import { adminApi } from '../api/admin'
import { useAuthStore } from '../stores/auth'
import { accountApi } from '../api/account'
vi.mock('../api/account', () => ({ accountApi: { logout: vi.fn() } }))

vi.mock('../api/admin', () => ({ adminApi: {
  listInvitations: vi.fn(), listMetrics: vi.fn(), getMetricDetail: vi.fn(),
  createInvitation: vi.fn(), disableInvitation: vi.fn(), addAlias: vi.fn(), deleteAlias: vi.fn(),
} }))

beforeEach(() => {
  setActivePinia(createPinia())
  vi.resetAllMocks()
  vi.mocked(adminApi.listInvitations).mockResolvedValue([])
  vi.mocked(adminApi.listMetrics).mockResolvedValue([
    { nationalCode: null, comparabilityNote: null, code: 'WBC', standardName: '白细胞计数', standardUnit: null, reportType: 'BLOOD_ROUTINE', dictionaryId: 'MET-001', sortOrder: 1 },
  ])
  vi.mocked(adminApi.getMetricDetail).mockResolvedValue({
    nationalCode: null, comparabilityNote: null, code: 'WBC', standardName: '白细胞计数', standardUnit: null, reportType: 'BLOOD_ROUTINE', dictionaryId: 'MET-001', sortOrder: 1,
    aliases: [],
  })
})

async function setup() {
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/', component: AdminView }, { path: '/login', name: 'login', component: { template: '<div />' } },
  ] })
  await router.push('/')
  const wrapper = mount(AdminView, { attachTo: document.body, global: { plugins: [router] } })
  await flushPromises()
  return { wrapper, router }
}

it('退出请求防重，成功后进入登录页', async () => {
  let finish!: () => void
  const logout = vi.mocked(accountApi.logout).mockImplementation(() => new Promise<undefined>((r) => { finish = () => r(undefined) }))
  const { wrapper, router } = await setup()
  await wrapper.get('[data-testid="admin-logout"]').trigger('click')
  await wrapper.get('[data-testid="admin-logout"]').trigger('click')
  await wrapper.get('[data-testid="invitation-create-btn"]').trigger('submit')
  expect(adminApi.createInvitation).not.toHaveBeenCalled()
  expect(logout).toHaveBeenCalledTimes(1)
  expect(wrapper.get('[data-testid="admin-logout"]').attributes('disabled')).toBeDefined()
  finish()
  await flushPromises()
  expect(router.currentRoute.value.name).toBe('login')
  wrapper.unmount()
})

it('退出失败显示提示并允许重试', async () => {
  useAuthStore().user = { id: 9001, email: 'admin@example.invalid', role: 'ADMIN', emailVerified: true, status: 'ACTIVE' }
  vi.mocked(accountApi.logout).mockRejectedValue(new Error('network'))
  const { wrapper, router } = await setup()
  await wrapper.get('[data-testid="admin-logout"]').trigger('click')
  await flushPromises()
  expect(wrapper.get('[role="alert"]').text()).toContain('退出请求未成功')
  expect(router.currentRoute.value.path).toBe('/')
  expect(useAuthStore().user?.role).toBe('ADMIN')
  expect(wrapper.get('[data-testid="admin-logout"]').attributes('disabled')).toBeUndefined()
  wrapper.unmount()
})

it('别名编辑在所选行内展开，聚焦输入并在关闭后归还焦点', async () => {
  const { wrapper } = await setup()
  await wrapper.get('[data-testid="admin-tab-metrics"]').trigger('click')
  await flushPromises()
  const button = wrapper.get('[data-testid="metric-aliases-WBC"]')
  await button.trigger('click')
  await flushPromises()
  const panel = wrapper.get('[data-testid="metric-detail"]')
  expect(panel.element.parentElement).toBe(button.element.parentElement)
  expect(panel.text()).toContain('白细胞计数（WBC）的别名')
  expect(document.activeElement?.id).toBe('alias-input')
  await wrapper.get('[data-testid="metric-close"]').trigger('click')
  expect(wrapper.find('[data-testid="metric-detail"]').exists()).toBe(false)
  expect(document.activeElement).toBe(button.element)
  wrapper.unmount()
})
