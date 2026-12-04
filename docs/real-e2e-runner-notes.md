# 一次性真实 E2E runner

此 runner 不读取 `.env`，不使用 Compose，不构建、不安装依赖、不自动启动 Docker、不拉取镜像。只连接自己新建容器的随机回环端口，已有管理员（尤其 13/20）不会成为操作目标。需要已有 Docker、MySQL 镜像、前端 node_modules、后端可执行 jar、Chrome、playwright-core。

```powershell
# 先由操作者设置外部D盘新目录、已构建jar、现有Java/Chrome/Playwright位置。
python -B scripts/real_e2e_integration.py --artifacts $env:HT_E2E_ARTIFACTS --jar $env:HT_E2E_JAR --java $env:HT_E2E_JAVA --node $env:HT_E2E_NODE --chrome $env:CHROME_PATH --playwright-module $env:PLAYWRIGHT_MODULE
# 同一命令加 --inject-browser-failure 可验证建档后的故障清理；必须改用新的产物目录。
# 同一命令加 --tc018 可在浏览器冒烟之后执行 TC-018 正式 HTTP / 持久化验收。
```

`--node` 必须指向真正的 Node 可执行文件而不是 nvm/shim 启动器：浏览器脚本通过 stdin 一次性 run nonce 与直接父 PID 核验，只允许由 runner 直接启动，不能靠手填环境变量直接运行。`--artifacts` 必须是尚不存在、仓库外的绝对 D 盘路径。目录包含隔离 MySQL 数据、存储目录、临时目录、Vite cache、日志、截图、浏览器台账、清理前备份、清理报告、runner 结论。**包含合成账号令牌及随机密钥相关数据；不应提交或作为公开 CI 附件。** 配置密钥及密码仅随机生成后通过子进程环境传递，不输出命令行凭据、不保存 env 文件。浏览器截图/断言不等于邮件真正投递成功；dev mail 本来只日志模拟投递。

## 初始化证据

- 公共配置 `backend/src/main/resources/application.yml` 要求 DB、四组独立 Base64 32 字节密钥、存储根目录、OCR 凭据；runner 使用随机密钥和不可用的合成 OCR 凭据，dev 模式仅记录邮件。
- `backend/src/main/resources/application-dev.yml` 关闭 Secure cookie，仅回环 HTTP；runner 显式 `--server.address=127.0.0.1 --server.port=<random>`，显式 classpath config location，避免工作目录外配置。Vite 使用 D 盘临时 config 导入原始插件配置，`envDir:false` 防止 Vite 读取任何 `.env`，覆盖 proxy 指向专属后端，并覆盖 cacheDir。
- Flyway 创建专属空库；`V1__account_auth.sql` 定义账号 `email_ciphertext`、HMAC `email_index`、`password_hash`、状态及时间字段；`V14__admin_role.sql` 添加 role。
- 不手造可登录账号的 BCrypt。先创建不可登录的 CLOSED 合成 issuer 100（无有效 password hash），两个随机邀请码只以 SHA-256 digest 插入 SQL；调用真实注册 API 获得返回 ID，由 `AccountService.register` 生成邮箱加密/HMAC 与 BCrypt（`AccountService.java:83–106`）。只按该返回 ID 将合成管理员验证并提升 ADMIN，浏览器随后真实登录。所有 ID 均 >100，不碰 13/20/21。
- 浏览器普通 USER 通过 UI 注册，记录响应中的精确 account/profile ID；备用归属以本 run 唯一邀请码 digest+issuer 查询 used_by，而不是 MAX(id)。邮箱为 `user@<32hex-run>.invalid`，日志中唯一收件人是 `u***@<run>.invalid`；提取该收件人的全部验证 token 后 SHA-256，逐条查询 `auth_token` 断言 account_id 与 EMAIL_VERIFICATION。绝不取日志末条令牌。

## TC-018 正式模式

`--tc018` 在原有真实浏览器冒烟成功后运行真实 HTTP 验收；每个患者读取入口先验证所属用户 200 的正向内容，再验证管理员 403 与另一普通用户 404。邀请、别名管理验证同时核对持久化结果，普通用户拒绝后比较完整表状态。发现意外可读内容即终止，不通过更改生产授权来迎合断言。

夹具仅存在于新建隔离库：真实上传合成 PNG 原图/预览、真实手填与确认产生非空趋势；OCR job 和 DRAFT observation 明确是合成 SQL 终态夹具，不能据此声称识别或供应商验收通过。新增邀请响应立即登记精确 ID/digest，注册响应立即登记精确 USER ID，即使后续断言失败也交由 finally 核实归属后清理。

本地针对性测试（先把 `TEMP`、`TMP`、`TMPDIR` 设置为受控 D 盘目录，避免系统默认临时盘）：

```powershell
python -B -m unittest discover -s scripts -p 'test_dev_reset*.py' -v
python -B -m unittest discover -s scripts -p 'test_tc018*.py' -v
```

这些离线测试覆盖状态码/错误内容泄漏即停、证据脱敏、HTTP 会话与 CSRF、台账先写后断言以及 cleanup 故障矩阵，**不替代实际 TC-018**。正式执行结果见 [TC-018 验收记录](36-TC018正式验收记录.md)。

## API 与清理

`GET /api/v1/csrf-token` 返回 headerName/token；写操作携带此 header 与同一 Cookie。`POST /api/v1/accounts` 注册；`POST /api/v1/patient-profiles` 使用 `{relationship:"SELF",nickname:"合成端到端档案",authorizationDeclared:true}`；current 为 `GET /api/v1/patient-profiles/current`。管理员健康数据 API 真后端应返回 403。

finally 先停止自己创建的 Vite 与后端 PID，然后核验本次邀请码 ID+digest+issuer，收集 used_by 精确 ID；移除这两个引导邀请关系及 TC-018 台账中经 ID+digest+issuer 逐条核实的本次邀请关系，再用现有 `scripts/dev_reset.py` 的 synthetic marker + 备份 + apply 清理普通 USER（管理员仍受保护）。这是离线清理，**不调用 FR-017 注销接口，也不新增生产清理接口**。清理后核验账号/token 残留，finally 按 docker run 返回的不可变 64hex ID 销毁自己的容器；不会查找/删除共享容器或共享卷。容器移除意味着停止该隔离数据库服务，**并不擦除数据库内容**：D 盘 mysql bind mount 仍保留合成管理员、审计等记录，备份也可能包含已清理USER数据。它们仍是敏感产物，需要人工确认准确路径后按本地保留政策删除。

浏览器脚本契约：`E2E_MODE=real`、`E2E_SYNTHETIC_RUN`、`E2E_RUN_ID`、`E2E_BASE_URL`、`E2E_API_URL`、`E2E_ADMIN_EMAIL/PASSWORD`、`E2E_USER_EMAIL/PASSWORD`、`E2E_INVITATION_CODE`、`E2E_BACKEND_LOG`、`E2E_RESULT_FILE`、`E2E_ARTIFACTS_DIR`、`E2E_SHOT_DIR`、`CHROME_PATH`、`PLAYWRIGHT_MODULE`。浏览器结果为 `{run,accounts:[],profiles:[],widths:[],passed}`；最终是否成功以 runner-result.json 中 passed 与 cleanup、owned_container_removed 为准，不能只看截图。
