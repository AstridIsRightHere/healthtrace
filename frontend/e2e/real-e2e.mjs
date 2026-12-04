#!/usr/bin/env node
/** 仅由 scripts/real_e2e_integration.py 启动，真实API，不模拟响应。凭据只取环境变量。 */
import { createRequire } from 'node:module'
import { mkdirSync, writeFileSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import assert from 'node:assert/strict'
const env = process.env
for (const key of ['E2E_BASE_URL', 'E2E_API_URL', 'E2E_ADMIN_EMAIL', 'E2E_ADMIN_PASSWORD', 'E2E_USER_EMAIL', 'E2E_USER_PASSWORD', 'E2E_INVITATION_CODE', 'E2E_RESULT_FILE', 'E2E_SHOT_DIR', 'CHROME_PATH', 'E2E_SYNTHETIC_RUN']) {
  if (!env[key]) throw Error(`缺少 ${key}，拒绝创建数据`)
}
assert.match(env.E2E_SYNTHETIC_RUN, /^[a-f0-9]{32}$/)
assert.equal(Number(env.E2E_RUNNER_PID), process.ppid, '必须由独立运行器直接启动')
assert.equal(readFileSync(0, 'utf8'), env.E2E_SYNTHETIC_RUN, '缺少运行器管道握手，拒绝创建数据')
for (const key of ['E2E_BASE_URL', 'E2E_API_URL']) assert(['127.0.0.1', '[::1]', 'localhost'].includes(new URL(env[key]).hostname), '仅限隔离本机服务')
const require = createRequire(join(env.PLAYWRIGHT_MODULE || process.cwd(), 'noop.js'))
const { chromium } = require('playwright-core')
const ledger = { run: env.E2E_SYNTHETIC_RUN, accounts: [], profiles: [], widths: [], passed: false }
const save = () => writeFileSync(env.E2E_RESULT_FILE, JSON.stringify(ledger, null, 2), { encoding: 'utf8' })
mkdirSync(env.E2E_SHOT_DIR, { recursive: true })
save()
const browser = await chromium.launch({ executablePath: env.CHROME_PATH, headless: true, args: ['--no-proxy-server'] })
try {
  // 精确记录创建响应，而不是最大ID或末条日志；即使后续断言失败也保留台账供runner清理。
  for (const width of [390, 1280]) {
    const context = await browser.newContext({ viewport: { width, height: 900 }, serviceWorkers: 'block', locale: 'zh-CN' })
    try {
      const allowedOrigins = new Set([new URL(env.E2E_BASE_URL).origin, new URL(env.E2E_API_URL).origin])
      await context.route('**/*', route => allowedOrigins.has(new URL(route.request().url()).origin)
        ? route.continue() : route.abort('blockedbyclient'))
      const page = await context.newPage()
      const shot = async name => {
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), '横向溢出')
        await page.screenshot({ path: join(env.E2E_SHOT_DIR, `${width}-real-${name}.png`), fullPage: true })
      }
      const login = async (email, password) => {
        await page.goto(`${env.E2E_BASE_URL}/login`)
        await page.fill('#login-email', email)
        await page.fill('#login-password', password)
        await page.locator('button[type=submit]').click()
      }
      await login(env.E2E_ADMIN_EMAIL, env.E2E_ADMIN_PASSWORD)
      await page.getByTestId('admin-logout').waitFor()
      await shot('admin')
      // 管理员健康数据门禁是真实后端响应，不用mock替代。
      const forbidden = await context.request.get(`${env.E2E_API_URL}/api/v1/patient-profiles/current`)
      assert.equal(forbidden.status(), 403)
      await page.getByTestId('admin-tab-metrics').click()
      const metric = page.locator('[data-testid^="metric-aliases-"]').first()
      await metric.click()
      await page.getByTestId('metric-detail').waitFor()
      assert.equal(await page.evaluate(() => document.activeElement?.id), 'alias-input')
      await shot('inline-alias')
      await page.getByTestId('metric-close').click()
      await page.getByTestId('admin-logout').click()
      await page.waitForURL('**/login')
      if (width === 390) {
        await page.goto(`${env.E2E_BASE_URL}/register`)
        await page.fill('#register-code', env.E2E_INVITATION_CODE)
        await page.fill('#register-email', env.E2E_USER_EMAIL)
        await page.fill('#register-password', env.E2E_USER_PASSWORD)
        const created = page.waitForResponse(r => new URL(r.url()).pathname === '/api/v1/accounts' && r.request().method() === 'POST')
        await page.locator('button[type=submit]').click()
        const response = await created
        assert.equal(response.status(), 201)
        const account = await response.json()
        assert.equal(account.role, 'USER')
        ledger.accounts.push(account.id); save()
        await page.getByRole('heading', { name: '注册成功' }).waitFor()
        await shot('registered')
      }
      await login(env.E2E_USER_EMAIL, env.E2E_USER_PASSWORD)
      if (width === 390) {
        await page.waitForURL('**/profile/new')
        const resend = page.waitForResponse(r => new URL(r.url()).pathname === '/api/v1/email-verifications' && r.request().method() === 'POST')
        await page.getByTestId('resend-verification').click()
        assert.equal((await resend).status(), 202)
        await page.getByTestId('verification-result').filter({ hasText: '已受理' }).waitFor()
        await shot('resend')
        await page.locator('input[value=SELF]').check()
        await page.fill('#profile-nickname', '合成端到端档案')
        await page.locator('input[type=checkbox]').check()
        const createdProfile = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname === '/api/v1/patient-profiles')
        await page.getByRole('button', { name: '建立档案', exact: true }).click()
        const response = await createdProfile
        assert.equal(response.status(), 201)
        const profile = await response.json()
        ledger.profiles.push(profile.id); save()
        if (env.E2E_INJECT_FAILURE === 'after-profile') throw Error('合成故障注入：建档后中断，用于验证finally清理')
      }
      await page.waitForURL(env.E2E_BASE_URL + '/')
      await page.getByTestId('resend-verification').waitFor()
      await shot('home')
      await page.goto(`${env.E2E_BASE_URL}/reports/new`)
      await page.getByTestId('resend-verification').waitFor()
      assert.equal(await page.locator('input[type=file]').count(), 0)
      await shot('upload-gate')
      ledger.widths.push(width); save()
    } finally { await context.close() }
  }
  ledger.passed = true; save()
} catch {
  // Playwright 的原始异常可能包含 fill(密码/邀请码) 的调用日志，不输出 message/stack。
  console.error('真实浏览器回归失败；精确创建台账已保留，运行器将执行finally清理。')
  process.exitCode = 2
} finally { await browser.close(); save() }
if (ledger.passed) console.log('真实浏览器回归通过：390/1280；创建ID台账已保存，不输出凭据。')
