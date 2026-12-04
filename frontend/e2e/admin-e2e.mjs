#!/usr/bin/env node
/**
 * FR-018 历史入口已安全收敛为显式隔离模式。
 * 原真实脚本缺少可靠 finally 清理，并通过最大 ID/日志末条令牌推断归属，不能继续运行。
 * 本次不迁移全部历史 E2E、不接入 E2E CI，不把 mock 当作真实后端验收。
 *
 * E2E_MODE=mock：执行 ux-e2e.mjs；每个视口使用独立 browser context，
 * 全部 API 均模拟，未知请求阻断；finally 关闭 context/browser，失败照实非零。
 * 真实模式不能从本入口启动；仅独立集成运行器可通过管道握手启动 real-e2e.mjs。
 * 管理员凭据仅 E2E_ADMIN_EMAIL/E2E_ADMIN_PASSWORD；浏览器仅创建普通用户。
 * 运行器持有精确ID台账，在成功/失败finally停止服务并清理本次数据；
 * 不使用或修改现有管理员，不新增生产清理接口。
 */
if (process.env.E2E_MODE !== 'mock') {
  console.error('必须显式选择 E2E_MODE=mock；真实模式请使用独立 real_e2e_integration.py 运行器准备环境，禁止直连共享服务。')
  process.exitCode = 2
} else {
  await import('./ux-e2e.mjs')
}
