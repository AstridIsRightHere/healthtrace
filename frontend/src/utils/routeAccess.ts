import type { RouteRecordName } from 'vue-router'
import type { AccountRole } from '../api/account'

/** 路由守卫判定所需的最小路由信息（便于脱离 vue-router 做单元测试） */
export interface RouteAccessTarget {
  name?: RouteRecordName | null
  meta?: {
    public?: boolean
    guestOnly?: boolean
    requireAdmin?: boolean
  }
}

/**
 * 判定结果：
 * - null：不由本函数处理，继续走常规流程（普通用户的建档引导等）；
 * - true：放行；
 * - { name }：重定向到命名路由。
 */
export type RouteAccessDecision = null | true | { name: 'admin' | 'home' }

/** 管理员除公开页外只允许访问的路由名（后端对其余 /api/v1/** 一律 403） */
export const ADMIN_ALLOWED_ROUTES: ReadonlySet<string> = new Set(['admin', 'me', 'display-settings'])

/**
 * FR-018 管理员路由规则：
 * - 管理员：跳过档案加载与建档引导；只能访问 ADMIN_ALLOWED_ROUTES 与公开页，
 *   其余页面一律重定向到 { name: 'admin' }；已登录访问 guestOnly（登录/注册）页同样回到管理控制台；
 * - 普通用户访问 requireAdmin 页面：重定向到首页，其余返回 null 走常规流程；
 * - 角色未知（未登录）：返回 null。
 */
export function adminRouteDecision(
  role: AccountRole | null | undefined,
  to: RouteAccessTarget,
): RouteAccessDecision {
  const meta = to.meta ?? {}

  if (role === 'ADMIN') {
    if (meta.guestOnly) return { name: 'admin' }
    if (meta.public) return true
    if (typeof to.name === 'string' && ADMIN_ALLOWED_ROUTES.has(to.name)) return true
    return { name: 'admin' }
  }

  if (meta.requireAdmin) return { name: 'home' }
  return null
}
