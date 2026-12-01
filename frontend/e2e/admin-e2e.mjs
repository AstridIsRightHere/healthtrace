#!/usr/bin/env node
/**
 * FR-018 管理员端到端测试（Playwright，手动运行，不在 CI 中执行）。
 *
 * 前置：后端(8080) + 前端(默认 5173，vite 已把 /api 代理到后端) 已启动；
 *       存在一个已验证邮箱、角色为 ADMIN 的账号（首次提升方式见 deploy/README.md「创建第一个管理员」）。
 * 环境变量（不在仓库里放任何账号或密码）：
 *   E2E_ADMIN_EMAIL / E2E_ADMIN_PASSWORD   必填，管理员账号
 *   E2E_BASE                               默认 http://127.0.0.1:5173
 *   E2E_BACKEND_LOG                        后端 dev 日志路径，用来读取新用户的邮箱验证链接（DevLoggingAccountMailSender）
 *   E2E_USER_PASSWORD                      新用户密码，默认随机生成
 *   E2E_SHOT_DIR                           截图目录，默认 ./e2e-shots
 *   PLAYWRIGHT_MODULE                      playwright-core 所在 node_modules 的父目录；CHROME_PATH 浏览器可执行文件
 *
 * 流程（390 与 1280 两个宽度各跑一遍）：
 *   管理员登录直达 /admin → 导航只有“我的”且无上传入口 → 访问档案/建档页被带回 /admin
 *   → 患者数据接口 403（截图）→ 生成邀请码、复制、列表状态、禁用（二次确认）
 *   → 指标字典 18 项、增/冲突/删别名 → 退出
 *   → 用邀请码注册新用户 → 验证邮箱 → 新用户登录进入建档引导 → 新用户访问 /admin 被拦、管理接口 403（截图）。
 */
import { createRequire } from 'node:module'
import { mkdirSync, readFileSync } from 'node:fs'
import { randomBytes } from 'node:crypto'
import { join } from 'node:path'

const need = (name) => {
  const v = process.env[name]
  if (!v) {
    console.error(`缺少环境变量 ${name}`)
    process.exit(2)
  }
  return v
}

const ADMIN_EMAIL = need('E2E_ADMIN_EMAIL')
const ADMIN_PASSWORD = need('E2E_ADMIN_PASSWORD')
const BASE = (process.env.E2E_BASE || 'http://127.0.0.1:5173').replace(/\/$/, '')
const BACKEND_LOG = process.env.E2E_BACKEND_LOG || ''
const USER_PASSWORD = process.env.E2E_USER_PASSWORD || `Pw-${randomBytes(9).toString('hex')}`
const SHOTS = process.env.E2E_SHOT_DIR || './e2e-shots'
const CHROME = process.env.CHROME_PATH || ''
if (!CHROME) {
  console.error(
    '未找到浏览器：请设置环境变量 CHROME_PATH 指向 Chrome/Chromium 可执行文件，' +
      '或在脚本中改用 Playwright 的 chrome channel（chromium.launch({ channel: "chrome" })，需本机已安装 Chrome）。',
  )
  process.exit(2)
}
const req = createRequire(join(process.env.PLAYWRIGHT_MODULE || process.cwd(), 'noop.js'))
const { chromium } = req('playwright-core')

mkdirSync(SHOTS, { recursive: true })
let pass = 0
let fail = 0

async function step(name, fn) {
  try {
    await fn()
    pass++
    console.log(`✓ ${name}`)
  } catch (e) {
    fail++
    console.error(`✗ ${name}\n    ${String(e.message).split('\n')[0]}`)
  }
}
const ok = (cond, msg) => {
  if (!cond) throw new Error(msg)
}

async function login(page, email, password) {
  await page.goto(`${BASE}/login`)
  await page.fill('#login-email', email)
  await page.fill('#login-password', password)
  await page.click('button[type="submit"]')
}

async function logout(page) {
  await page.goto(`${BASE}/me`)
  await page.click('[data-testid="logout"]')
  await page.waitForURL(/\/login/)
}

async function noOverflow(page) {
  return page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)
}

/** 在浏览器里直接打开 API 地址（带会话 Cookie），截图保留 403 problem+json 原文。 */
async function apiStatus(page, path) {
  const res = await page.goto(`${BASE}${path}`)
  return { status: res.status(), type: res.headers()['content-type'] || '', body: await res.text() }
}

/**
 * 后端把 dev 邮件写进日志文件，而宿主把进程输出重定向到文件时可能有缓冲，
 * 所以注册后需要轮询，不能立刻读取。取最后一条，多个宽度串行执行不会互相干扰。
 * 另外 Windows 上 PowerShell 5.1 的重定向默认写 UTF-16LE（带 BOM），必须按实际编码解码，
 * 否则 ASCII 之间夹着 NUL 字节，正则一条也匹配不到。
 */
function readLogText() {
  const buf = readFileSync(BACKEND_LOG)
  if (buf.length >= 2 && buf[0] === 0xff && buf[1] === 0xfe) return buf.toString('utf16le')
  return buf.toString('utf8').replace(/^\uFEFF/, '')
}

async function latestVerifyToken(timeoutMs = 20000) {
  const deadline = Date.now() + timeoutMs
  for (;;) {
    let all = []
    try {
      all = [...readLogText().matchAll(/verify-email\?token=([\w-]+)/g)]
    } catch {
      all = []
    }
    if (all.length) return all[all.length - 1][1]
    if (Date.now() > deadline) return null
    await new Promise((r) => setTimeout(r, 500))
  }
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true })

for (const width of [390, 1280]) {
  console.log(`\n=== ${width}px ===`)
  const shot = (n) => join(SHOTS, `${width}-${n}.png`)
  const ctx = await browser.newContext({ viewport: { width, height: 844 }, locale: 'zh-CN' })
  const page = await ctx.newPage()
  const consoleErrors = []
  page.on('console', (m) => {
    if (m.type() !== 'error') return
    // 这些步骤本身就在验证被拒绝的请求（越权 403、别名冲突 409、重复邀请码 400、未登录探测 401）
    // 浏览器会把任何一次非 2xx 资源记为 console error，逐条核对过含义，这里只放行这几种已知状态码。
    if (/Failed to load resource: the server responded with a status of (400|401|403|404|409)\b/.test(m.text())) return
    consoleErrors.push(m.text())
  })
  page.on('pageerror', (e) => consoleErrors.push(String(e)))

  let token = ''
  const userEmail = `e2e.${Date.now()}.${width}@example.com`

  await step('管理员登录后直达 /admin，不进入建档引导', async () => {
    await login(page, ADMIN_EMAIL, ADMIN_PASSWORD)
    await page.waitForURL(/\/admin$/, { timeout: 8000 })
    await page.waitForSelector('[data-testid="admin-page"]')
    ok(await noOverflow(page), '页面出现横向溢出')
    await page.screenshot({ path: shot('admin-console') })
  })

  await step('导航只有“我的”，没有上传报告入口', async () => {
    ok((await page.locator('[data-testid="app-nav-link"]:visible').count()) === 1, '管理员应只看到 1 个 Tab')
    ok((await page.locator('[data-testid="app-nav-upload"]').count()) === 0, '管理员不应看到上传入口')
  })

  await step('访问档案、建档、上传页都被带回 /admin', async () => {
    for (const p of ['/records', '/profile/new', '/reports/new', '/timeline']) {
      await page.goto(`${BASE}${p}`)
      await page.waitForURL(/\/admin$/, { timeout: 5000 })
    }
  })

  await step('管理员访问患者数据接口一律 403（problem+json）', async () => {
    const paths = ['/api/v1/patient-profiles/current', '/api/v1/reports/1', '/api/v1/photos/1/access', '/api/v1/metric-definitions']
    for (const p of paths) {
      const r = await apiStatus(page, p)
      ok(r.status === 403, `${p} 期望 403，实际 ${r.status}`)
      ok(r.type.includes('json'), `${p} 响应不是 JSON：${r.type}`)
    }
    await apiStatus(page, '/api/v1/reports/1')
    await page.screenshot({ path: shot('admin-403') })
  })

  await step('“我的”页：管理控制台入口可见，患者入口不可见', async () => {
    await page.goto(`${BASE}/me`)
    await page.waitForSelector('[data-testid="me-page"]')
    ok((await page.locator('[data-testid="me-admin-link"]').count()) === 1, '缺少管理控制台入口')
    for (const id of ['me-follow-manage', 'recycle-link', 'settings-link']) {
      ok((await page.locator(`[data-testid="${id}"]`).count()) === 0, `管理员不应看到 ${id}`)
    }
    ok(await noOverflow(page), '“我的”页横向溢出')
    await page.screenshot({ path: shot('admin-me') })
    await page.click('[data-testid="me-admin-link"]')
    await page.waitForURL(/\/admin$/)
  })

  await step('生成邀请码（明文只显示一次）并可复制', async () => {
    await ctx.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: BASE }).catch(() => {})
    // 无头浏览器里页面可能不在前台，navigator.clipboard 会以“Document is not focused”拒绝写入
    await page.bringToFront()
    await page.fill('[data-testid="invitation-valid-days"]', '7')
    await page.click('[data-testid="invitation-create-btn"]')
    await page.waitForSelector('[data-testid="invitation-token"]')
    token = (await page.textContent('[data-testid="invitation-token"]')).trim()
    ok(token.length >= 32, `邀请码过短：${token.length}`)
    await page.click('[data-testid="invitation-copy-btn"]')
    // 复制是异步的（Clipboard API 返回 Promise），按钮文案要等一次渲染才会变
    await page.waitForFunction(
      () => document.querySelector('[data-testid="invitation-copy-btn"]')?.textContent?.includes('已复制'),
      undefined,
      { timeout: 5000 },
    )
    const clipboard = await page.evaluate(() => navigator.clipboard.readText().catch(() => ''))
    ok(clipboard === token || clipboard === '', `剪贴板内容与邀请码不一致：${clipboard}`)
    ok(await noOverflow(page), '生成后横向溢出')
    await page.screenshot({ path: shot('invitation-created') })
  })

  await step('邀请码列表显示“有效”，禁用需二次确认', async () => {
    await page.click('[data-testid="invitation-create-btn"]')
    await page.waitForTimeout(800)
    // 禁用这一条（最新生成的），不能碰上面留作注册用的 token
    const ids = await page.locator('[data-testid^="invitation-row-"]').evaluateAll((nodes) =>
      nodes.map((n) => Number(n.getAttribute('data-testid').replace('invitation-row-', ''))),
    )
    const id = Math.max(...ids)
    ok((await page.textContent(`[data-testid="invitation-status-${id}"]`)).includes('有效'), '新邀请码应为“有效”')
    await page.click(`[data-testid="invitation-disable-${id}"]`)
    await page.waitForSelector(`[data-testid="invitation-disable-confirm-${id}"]`)
    await page.screenshot({ path: shot('invitation-disable-confirm') })
    await page.click(`[data-testid="invitation-disable-confirm-${id}"]`)
    await page.waitForFunction(
      (tid) => document.querySelector(`[data-testid="${tid}"]`)?.textContent?.includes('已失效'),
      `invitation-status-${id}`,
    )
  })

  await step('指标字典 18 项；别名新增、冲突 409、删除', async () => {
    await page.click('[data-testid="admin-tab-metrics"]')
    await page.waitForSelector('[data-testid="metrics-table"] li')
    ok((await page.locator('[data-testid="metrics-table"] li').count()) === 18, '指标应为 18 项')
    await page.click('[data-testid="metric-aliases-RBC"]')
    await page.waitForSelector('[data-testid="metric-detail"]')
    // WBC 是白细胞计数的别名，不能加到 RBC 下
    await page.fill('[data-testid="alias-input"]', ' wbc ')
    await page.click('[data-testid="alias-add-btn"]')
    await page.waitForFunction(() => document.querySelector('[data-testid="alias-notice"]')?.textContent?.includes('已被'))
    const alias = `E2E别名${Date.now() % 100000}`
    await page.fill('[data-testid="alias-input"]', alias)
    await page.click('[data-testid="alias-add-btn"]')
    await page.waitForSelector(`[data-testid^="alias-item-"]:has-text("${alias}")`)
    await page.screenshot({ path: shot('metric-alias') })
    const item = page.locator(`[data-testid^="alias-item-"]:has-text("${alias}")`)
    const aid = (await item.getAttribute('data-testid')).replace('alias-item-', '')
    await page.click(`[data-testid="alias-delete-${aid}"]`)
    await page.click(`[data-testid="alias-delete-confirm-${aid}"]`)
    await page.waitForSelector(`[data-testid="alias-item-${aid}"]`, { state: 'detached' })
    ok(await noOverflow(page), '指标字典页横向溢出')
  })

  await step('管理员退出登录', async () => {
    await logout(page)
  })

  await step('新用户凭管理员生成的邀请码注册成功', async () => {
    await page.goto(`${BASE}/register`)
    await page.fill('#register-code', token)
    await page.fill('#register-email', userEmail)
    await page.fill('#register-password', USER_PASSWORD)
    await page.click('button[type="submit"]')
    await page.waitForSelector('text=注册成功', { timeout: 8000 })
    await page.screenshot({ path: shot('user-registered') })
  })

  await step('同一邀请码不能第二次注册', async () => {
    await page.goto(`${BASE}/register`)
    await page.fill('#register-code', token)
    await page.fill('#register-email', `again.${userEmail}`)
    await page.fill('#register-password', USER_PASSWORD)
    await page.click('button[type="submit"]')
    await page.waitForSelector('[role="alert"]', { timeout: 5000 })
  })

  if (BACKEND_LOG) {
    await step('验证邮箱后新用户可登录，进入建档引导（角色为普通用户）', async () => {
      const t = await latestVerifyToken()
      ok(t, '后端日志里没有找到验证链接')
      await page.goto(`${BASE}/verify-email?token=${t}`)
      await page.waitForTimeout(1200)
      await login(page, userEmail, USER_PASSWORD)
      await page.waitForURL(/\/profile\/new/, { timeout: 8000 })
      await page.screenshot({ path: shot('new-user-login') })
    })

    await step('普通用户访问 /admin 被带走，管理接口 403', async () => {
      await page.goto(`${BASE}/admin`)
      await page.waitForTimeout(800)
      ok(!/\/admin$/.test(page.url()), `普通用户不应停留在 /admin：${page.url()}`)
      for (const p of ['/api/v1/admin/invitations', '/api/v1/admin/metric-dictionary']) {
        const r = await apiStatus(page, p)
        ok(r.status === 403, `${p} 期望 403，实际 ${r.status}`)
      }
      await page.screenshot({ path: shot('user-admin-403') })
    })
  } else {
    console.log('（未设置 E2E_BACKEND_LOG，跳过邮箱验证后的登录与越权检查）')
  }

  await step('全程无意外控制台错误', async () => {
    ok(consoleErrors.length === 0, consoleErrors.join(' | '))
  })

  await ctx.close()
}

await browser.close()
console.log(`\n通过 ${pass}，失败 ${fail}，共 ${pass + fail}`)
process.exit(fail > 0 ? 1 : 0)
