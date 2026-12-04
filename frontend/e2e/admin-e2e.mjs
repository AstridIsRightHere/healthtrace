#!/usr/bin/env node
/**
 * FR-018 历史入口已安全收敛为显式隔离模式。
 * 原真实脚本缺少可靠 finally 清理，并通过最大 ID/日志末条令牌推断归属，不能继续运行。
 * 本次不迁移全部历史 E2E、不接入 E2E CI，不把 mock 当作真实后端验收。
 *
 * E2E_MODE=mock：执行 ux-e2e.mjs；每个视口使用独立 browser context，
 * 全部 API 均模拟，未知请求阻断；finally 关闭 context/browser，失败照实非零。
 * 本入口不创建数据库账号、不使用或修改现有管理员账号角色。
 * 将来恢复真实模式前必须实现：管理员凭据仅环境变量
 * E2E_ADMIN_EMAIL/E2E_ADMIN_PASSWORD、随机运行标识、精确创建 ID 台账、
 * 成功失败路径均清理自身数据并报告清理失败；不得新增生产清理接口。
 */
if (process.env.E2E_MODE !== 'mock') {
  console.error('拒绝真实服务 E2E：尚未具备经验证的独立测试库和精确清理链路。可用 E2E_MODE=mock 执行隔离 UX 回归。')
  process.exitCode = 2
} else {
  await import('./ux-e2e.mjs')
}
