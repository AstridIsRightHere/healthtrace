import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import EmailVerificationNotice from './EmailVerificationNotice.vue'
import { accountApi } from '../api/account'
import { useAuthStore } from '../stores/auth'
import { useVerificationStore } from '../stores/verification'

vi.mock('../api/account', () => ({ accountApi: { resendVerification: vi.fn() } }))
beforeEach(() => {
  setActivePinia(createPinia())
  vi.useFakeTimers()
  vi.resetAllMocks()
  sessionStorage.clear()
  useAuthStore().user = { id: 901, email: 'synthetic@example.invalid', role: 'USER', status: 'UNVERIFIED', emailVerified: false }
})
afterEach(() => vi.useRealTimers())

it('成功后跨组件重挂载仍冷却60秒，不重复请求', async () => {
  vi.mocked(accountApi.resendVerification).mockResolvedValue(undefined)
  const first = mount(EmailVerificationNotice)
  await first.get('button').trigger('click')
  await flushPromises()
  expect(first.text()).toContain('请求已受理')
  first.unmount()
  const second = mount(EmailVerificationNotice)
  expect(second.get('button').text()).toContain('60 秒')
  await second.get('button').trigger('click')
  expect(accountApi.resendVerification).toHaveBeenCalledTimes(1)
  vi.advanceTimersByTime(60_000)
  expect(useVerificationStore().remaining).toBe(0)
  second.unmount()
})

it('在途请求共享防重，失败可恢复且不显示已发送', async () => {
  let reject!: (e: Error) => void
  vi.mocked(accountApi.resendVerification).mockImplementation(() => new Promise((_, r) => { reject = r }))
  const wrapper = mount(EmailVerificationNotice)
  await wrapper.get('button').trigger('click')
  await useVerificationStore().resend()
  expect(accountApi.resendVerification).toHaveBeenCalledTimes(1)
  reject(new Error('synthetic failure'))
  await flushPromises()
  expect(wrapper.get('[role="alert"]').text()).toContain('失败')
  expect(wrapper.text()).not.toContain('请求已受理')
  expect(wrapper.get('button').attributes('disabled')).toBeUndefined()
  wrapper.unmount()
})

it('请求期间切换账号时不把旧账号结果及冷却写入新账号', async () => {
  let finish!: () => void
  vi.mocked(accountApi.resendVerification).mockImplementation(() => new Promise<undefined>((resolve) => { finish = () => resolve(undefined) }))
  const store = useVerificationStore()
  const request = store.resend()
  useAuthStore().user = { id: 902, email: 'other@example.invalid', role: 'USER', status: 'UNVERIFIED', emailVerified: false }
  store.refresh()
  finish()
  await request
  expect(store.remaining).toBe(0)
  expect(store.message).toBe('')
  expect(store.pending).toBe(false)
})

it('遵守429的Retry-After并支持日期格式', async () => {
  vi.mocked(accountApi.resendVerification).mockRejectedValue({ isAxiosError: true, response: { status: 429, headers: { 'retry-after': '120' } } })
  const wrapper = mount(EmailVerificationNotice)
  await wrapper.get('button').trigger('click')
  await flushPromises()
  expect(useVerificationStore().remaining).toBe(120)
  expect(wrapper.get('[role="alert"]').text()).toContain('过于频繁')
  await vi.advanceTimersByTimeAsync(120_000)
  vi.mocked(accountApi.resendVerification).mockRejectedValue({ isAxiosError: true, response: { status: 429, headers: { 'retry-after': new Date(Date.now() + 180_000).toUTCString() } } })
  await wrapper.get('button').trigger('click')
  await flushPromises()
  expect(useVerificationStore().remaining).toBe(180)
  wrapper.unmount()
})

it('已验证用户和管理员不显示入口，冷却按账号隔离', async () => {
  const store = useVerificationStore()
  vi.mocked(accountApi.resendVerification).mockResolvedValue(undefined)
  await store.resend()
  useAuthStore().user = { id: 902, email: 'other@example.invalid', role: 'USER', status: 'UNVERIFIED', emailVerified: false }
  store.refresh()
  expect(store.remaining).toBe(0)
  useAuthStore().user!.emailVerified = true
  const wrapper = mount(EmailVerificationNotice)
  expect(wrapper.find('button').exists()).toBe(false)
  await store.resend()
  expect(accountApi.resendVerification).toHaveBeenCalledTimes(1)
  wrapper.unmount()
})
