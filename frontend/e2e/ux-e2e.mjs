#!/usr/bin/env node
/** FR-001/FR-018 浏览器交互回归；所有 /api/v1 请求均隔离模拟，不连接业务数据库，不代替后端验收。
 * E2E_BASE、CHROME_PATH、PLAYWRIGHT_MODULE、E2E_SHOT_DIR 由环境提供；截图仅含合成数据。
 */
import { createRequire } from 'node:module'
import { mkdirSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import assert from 'node:assert/strict'
const base = process.env.E2E_BASE || 'http://127.0.0.1:5173'
const shots = process.env.E2E_SHOT_DIR
if (!shots || !process.env.CHROME_PATH) throw Error('必须指定 E2E_SHOT_DIR 与 CHROME_PATH')
const require = createRequire(join(process.env.PLAYWRIGHT_MODULE || process.cwd(), 'noop.js'))
const { chromium } = require('playwright-core')
mkdirSync(shots, { recursive: true })
const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH, headless: true })
const results = []
try {
  for (const width of [390, 1280]) {
    const ctx = await browser.newContext({ viewport: { width, height: 900 }, serviceWorkers: 'block', locale: 'zh-CN' })
    const page = await ctx.newPage()
    let role = 'ADMIN', loggedIn = true, hasProfile = false, resendCount = 0, resendStatus = 202
    let logoutFails = false
    const metrics = Array.from({ length: 18 }, (_, i) => ({ code: `MET${i}`, standardName: `合成指标${i}`, dictionaryId: `MET-${i}`, standardUnit: null, reportType: 'BLOOD_ROUTINE', nationalCode: null, comparabilityNote: null, sortOrder: i }))
    const invitations = [{ id: 900010, code: 'SYNTHETIC-ONLY-INVITATION', expiresAt: '2099-01-01T00:00:00Z', used: false, disabled: false }]
    let aliases = [{ id: 900011, alias: '合成长别名用于窄屏布局检查', source: 'MANUAL' }]
    const errors = []
    page.on('pageerror', (e) => errors.push(String(e)))
    await ctx.route('**/api/v1/**', async (route) => {
      const path = new URL(route.request().url()).pathname.replace('/api/v1', '')
      const method = route.request().method()
      const send = (data, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(data) })
      const user = { id: 900001, email: 'synthetic@example.invalid', emailVerified: role === 'ADMIN', role, status: role === 'ADMIN' ? 'ACTIVE' : 'UNVERIFIED' }
      if (path === '/csrf-token') return send({ headerName: 'X-CSRF-TOKEN', token: 'synthetic-csrf' })
      if (path === '/accounts/me') return loggedIn ? send(user) : send({ code: 'HT-2001' }, 401)
      if (path === '/sessions' && method === 'POST') { loggedIn = true; return send(user) }
      if (path === '/sessions/current') {
        if (logoutFails) return send({ detail: '合成退出失败，请重试' }, 503)
        loggedIn = false; return route.fulfill({ status: 204 })
      }
      if (path === '/admin/invitations') return send(invitations)
      if (path === '/admin/metric-dictionary') return send(metrics)
      if (path.endsWith('/aliases') && method === 'POST') {
        const added = { id: 900012, ...route.request().postDataJSON(), requiredUnit: null }
        aliases.push(added); return send(added, 201)
      }
      if (path.includes('/aliases/') && method === 'DELETE') {
        aliases = aliases.filter((a) => !path.endsWith(String(a.id))); return route.fulfill({ status: 204 })
      }
      if (path.startsWith('/admin/metric-dictionary/')) return send({ ...metrics.find((m) => path.endsWith(m.code)), aliases })
      if (path === '/patient-profiles/current') return send(hasProfile ? { id: 900002, relationship: 'SELF', nickname: '合成档案' } : null)
      if (path === '/email-verifications') {
        resendCount++
        if (resendStatus === 202) return route.fulfill({ status: 202 })
        return route.fulfill({ status: resendStatus, contentType: 'application/json', headers: { 'Retry-After': '120' }, body: JSON.stringify({ detail: '合成重发失败', code: 'SYNTHETIC' }) })
      }
      if (path.includes('followed-metrics') || path.includes('metric-summaries')) return send([])
      if (path.includes('reports') || path.includes('visits')) return send({ items: [], total: 0 })
      errors.push(`未声明的模拟请求：${method} ${path}`)
      return route.abort('blockedbyclient')
    })
    const shot = async (name) => {
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), '横向溢出')
      await page.screenshot({ path: join(shots, `${width}-${name}.png`), fullPage: true })
    }
    try {
      await page.goto(`${base}/admin`)
      await page.getByTestId('admin-logout').waitFor()
      await shot('admin-spacing')
      await page.getByTestId('admin-tab-metrics').click()
      await page.getByTestId('metric-aliases-MET12').click()
      await page.getByTestId('metric-detail').waitFor()
      assert.equal(await page.getByTestId('metric-detail').evaluate((el) => el.parentElement.dataset.testid), undefined)
      assert(await page.getByTestId('metric-detail').evaluate((el) => el.parentElement.textContent.includes('合成指标12')))
      assert.equal(await page.evaluate(() => document.activeElement?.id), 'alias-input')
      await shot('inline-alias')
      await page.fill('#alias-input', '合成新增别名')
      await page.getByTestId('alias-add-btn').click()
      await page.getByTestId('alias-delete-900012').waitFor()
      await shot('alias-added')
      await page.getByTestId('alias-delete-900012').click()
      await page.getByTestId('alias-delete-confirm-900012').click()
      await page.getByTestId('alias-delete-confirm-900012').waitFor({ state: 'detached' })
      await page.getByTestId('metric-close').click()
      assert.equal(await page.evaluate(() => document.activeElement?.dataset.testid), 'metric-aliases-MET12')
      logoutFails = true
      await page.getByTestId('admin-logout').click()
      await page.getByRole('alert').filter({ hasText: '合成退出失败' }).waitFor()
      assert.equal(await page.getByTestId('admin-logout').count(), 1)
      assert.equal(await page.locator('.app-nav a[href="/reports/new"]').count(), 0, '失败后不得切换为普通用户导航')
      await shot('logout-failure')
      logoutFails = false
      await page.getByTestId('admin-logout').click()
      await page.waitForURL('**/login')
      role = 'USER'
      await page.fill('#login-email', 'synthetic@example.invalid')
      await page.fill('#login-password', 'Synthetic-only-password')
      await page.locator('button[type=submit]').click()
      await page.waitForURL('**/profile/new')
      await page.getByTestId('resend-verification').click()
      await page.getByTestId('verification-result').filter({ hasText: '已受理' }).waitFor()
      assert.equal(resendCount, 1)
      await shot('profile-verification')
      hasProfile = true
      await page.goto(base)
      await page.getByTestId('resend-verification').waitFor()
      assert(await page.getByTestId('resend-verification').isDisabled())
      await shot('home-cooldown')
      await page.goto(`${base}/me`)
      assert(await page.getByTestId('resend-verification').isDisabled())
      await shot('me-cooldown')
      await page.goto(`${base}/reports/new`)
      await page.getByTestId('resend-verification').waitFor()
      assert(await page.getByTestId('resend-verification').isDisabled())
      await shot('upload-verification')
      await page.evaluate(() => sessionStorage.clear())
      resendStatus = 503
      await page.reload()
      await page.getByTestId('resend-verification').click()
      await page.getByTestId('verification-result').filter({ hasText: '合成重发失败' }).waitFor()
      assert(!(await page.getByTestId('resend-verification').isDisabled()))
      await shot('resend-failure')
      resendStatus = 429
      await page.getByTestId('resend-verification').click()
      await page.getByTestId('verification-result').filter({ hasText: '过于频繁' }).waitFor()
      assert(await page.getByTestId('resend-verification').isDisabled())
      await shot('resend-rate-limit')
      assert.deepEqual(errors, [])
      results.push({ width, passed: true, resendCount, mode: 'isolated-api-mock' })
    } finally { await ctx.close() }
  }
} finally {
  await browser.close()
  writeFileSync(resolve(shots, 'ux-results.json'), JSON.stringify(results, null, 2))
}
console.log(JSON.stringify(results))
