import { describe, expect, it } from 'vitest'
import { adminRouteDecision, type RouteAccessTarget } from './routeAccess'

const routes = {
  home: { name: 'home', meta: {} },
  admin: { name: 'admin', meta: { requireAdmin: true } },
  me: { name: 'me', meta: {} },
  display: { name: 'display-settings', meta: {} },
  settings: { name: 'settings', meta: {} },
  profileCreate: { name: 'profile-create', meta: {} },
  reportUpload: { name: 'report-upload', meta: {} },
  login: { name: 'login', meta: { public: true, guestOnly: true } },
  privacy: { name: 'privacy-policy', meta: { public: true } },
} satisfies Record<string, RouteAccessTarget>

describe('adminRouteDecision：管理员', () => {
  it('访问首页重定向到管理控制台', () => {
    expect(adminRouteDecision('ADMIN', routes.home)).toEqual({ name: 'admin' })
  })

  it('可访问管理控制台', () => {
    expect(adminRouteDecision('ADMIN', routes.admin)).toBe(true)
  })

  it('可访问“我的”与显示设置', () => {
    expect(adminRouteDecision('ADMIN', routes.me)).toBe(true)
    expect(adminRouteDecision('ADMIN', routes.display)).toBe(true)
  })

  it('建档、上传、账号设置等患者数据页重定向到管理控制台', () => {
    expect(adminRouteDecision('ADMIN', routes.profileCreate)).toEqual({ name: 'admin' })
    expect(adminRouteDecision('ADMIN', routes.reportUpload)).toEqual({ name: 'admin' })
    expect(adminRouteDecision('ADMIN', routes.settings)).toEqual({ name: 'admin' })
  })

  it('已登录访问 guestOnly 登录页回到管理控制台', () => {
    expect(adminRouteDecision('ADMIN', routes.login)).toEqual({ name: 'admin' })
  })

  it('公开页放行', () => {
    expect(adminRouteDecision('ADMIN', routes.privacy)).toBe(true)
  })

  it('无名称的非公开路由重定向到管理控制台', () => {
    expect(adminRouteDecision('ADMIN', { name: undefined, meta: {} })).toEqual({ name: 'admin' })
  })
})

describe('adminRouteDecision：普通用户 / 未登录', () => {
  it('普通用户访问管理页回到首页', () => {
    expect(adminRouteDecision('USER', routes.admin)).toEqual({ name: 'home' })
  })

  it('普通用户访问首页走常规流程', () => {
    expect(adminRouteDecision('USER', routes.home)).toBeNull()
  })

  it('普通用户访问 guestOnly / 公开页交给常规流程', () => {
    expect(adminRouteDecision('USER', routes.login)).toBeNull()
    expect(adminRouteDecision('USER', routes.privacy)).toBeNull()
  })

  it('未登录时非管理页走常规流程', () => {
    expect(adminRouteDecision(undefined, routes.home)).toBeNull()
    expect(adminRouteDecision(null, routes.login)).toBeNull()
  })
})
