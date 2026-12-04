# 一次性合成测试库重置（不属于 FR-017）

此工具仅接受固定白名单库 **healthtrace_dev_reset_test**，不是注销实现，不调用应用接口，不修改生产 DDL，不删除加密文件，也不读取 `.env`。额外硬保护账号 21，禁止接入共享库。仅接受显式数字账号集合，不支持“所有用户”或按邮箱发现目标。目标已不存在时安全空操作，以支持重复执行。

## 依赖与隔离前提

- 已有 Python 3 标准库；已有 MySQL 8 `mysql`、`mysqldump` 客户端（支持显式绝对路径），或通过 `--docker-container` 使用**本机独立测试容器**内已有客户端。不安装依赖、不新增缓存。
- 仅从当前进程显式环境变量读取配置：`HT_DEV_RESET_DATABASE=healthtrace_dev_reset_test`、`HT_DEV_RESET_HOST=127.0.0.1`（或 `::1`）、`HT_DEV_RESET_PORT`、`HT_DEV_RESET_USER=root`、`MYSQL_PWD`。容器模式下主机/端口是容器内回环地址，不是宿主映射端口。关闭客户端默认配置文件，不通过命令参数或输出暴露密码。
- 信息架构元数据受权限过滤，无法看到外库入站 FK 的应用账号不能证明不存在跨库级联。工具因此强制 `CURRENT_USER()` 为独立服务器 root 且 `SHOW GRANTS` 含全局 SELECT、REFERENCES、TRIGGER（或全局 ALL PRIVILEGES），拒绝其他身份。**仅可在无共享数据的专用测试 MySQL 实例运行，绝不为共享实例提供 root 权限来绕过此限制。** 同时拒绝所有跨库出站/入站 FK、触发器、未知表、非 InnoDB 表或视图以及与 V1–V14 不符的 FK 结构。
- 停止一次性数据库所有并发写入。工具在单个 SERIALIZABLE 事务锁定参与行与范围，但不能保证外部备份与后续其他写入一致。备份、重置、验证期间均须离线。重置不关闭 FK、不使用 TRUNCATE、不重置自增、不执行 DDL。

## 安全契约

- 默认 `START TRANSACTION READ ONLY`，最后 ROLLBACK。仅显式 `-Apply` / `--apply` 执行 DML；apply 必须提供与合成夹具表匹配的 32 位运行标识，且先成功写出新全库备份。夹具标记仅由独立集成运行器在自建空库创建。
- `--accounts` 必填；`--keep` 增加保护，ADMIN 与 13/20/21 永远保护。受保护账号出现在目标中时整体拒绝，不静默缩小目标。绝不扩大目标或修改保留集合。
- 共享档案（包括历史撤回授权）、保留记录引用待删记录、待删记录引用保留业务对象、跨保护集合邀请码均整体拒绝。共享的不可变指标字典引用除外。临时指标的无 FK 来源观测引用也检查边界。
- 原图/预览对象键收集失败、无效对象键或提交前候选输出写入失败均禁止 apply。仅输出候选孤儿对象键，排除保留照片仍引用的键；候选不是删除指令。不调用任何文件删除或对象存储 API。
- observation 仅对待删行非空 `supersedes_id` 置空以断自引用，状态与退休记录保持原样，不必转 `DELETING`。先删除观测再删 revision；report_revision 没有反向环。
- 不修改 `audit_event`、`deletion_ledger`、`storage_purge_task`、指标字典、Flyway 历史。不输出邮箱、报告正文、加密载荷或凭据。
- `--output` 和 `--backup` 必须是显式绝对路径、仓库外、非 C 盘、不同且尚不存在，父目录须已存在。备份只含**合成数据**，仍应受控保存，不发布、不恢复到共享库。
- COMMIT 前失败断开连接回滚；COMMIT 通信失败报 **COMMIT OUTCOME UNKNOWN**，不能假称已回滚；提交后输出失败明确报 **COMMITTED / NOT rolled back**。预提交 `dryrun` 状态产物只是计划，不能证明之后未提交，输出失败后须结合错误状态与数据库验证。

## 离线单测

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
python -B -m unittest discover -s scripts -p test_dev_reset.py -v
```

## 真实 MySQL 集成复现

先获得操作人授权使用 Docker；要求 Docker 已运行且已有 `mysql:8.4` 镜像。运行器不启动 Docker、不拉取镜像、不安装依赖。使用者先把 `HT_TEST_ARTIFACTS` 设置为**D 盘仓库外尚不存在的专用目录绝对路径**，不可使用共享服务数据目录。

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
# HT_TEST_ARTIFACTS 由操作人显式设置为本次独立目录，不加载环境文件。
python -B scripts/dev_reset_integration.py --artifacts $env:HT_TEST_ARTIFACTS
```

运行器创建随机 `ht-dev-reset-...` 容器，不发布宿主端口，MySQL 数据绑定至该专用产物目录；对新建空库应用真实 V1–V14 迁移并写入合成夹具；apply 前全库备份；finally 仅删除自身 docker run 返回的精确容器 ID。D 盘数据/备份/证据保留供核查。Docker 本身磁盘位置须预先由操作人核实或明确授权例外，脚本不更改其位置。

真实测试包含全部参与业务表、合法 SUPERSEDED→FORMAL revision 链、默认 dryrun 整库 dump hash 相等、保护账号/keep 拒绝、历史共享档案与保护邀请码拒绝、外库入站级联拒绝且两库行不变、对象键失败禁止 apply、首条 DML 后真实 SQL 异常回滚、提交后输出失败明确告警且提交保留、备份后 apply、重复零行、审计/账本/outbox 不变及加密替身文件 hash 不变。绝不访问共享库或账号 21。

手工操作仅限同样可证明隔离的合成夹具，先显式设置上述进程环境和仓库外产物路径：

```powershell
python -B scripts/dev_reset.py --accounts 30 --output $env:HT_RESET_OUTPUT --docker-container <本次独立容器名>
# 确认隔离与备份要求后，才添加以下参数：
# -Apply --synthetic-run <夹具运行标识> --backup $env:HT_RESET_BACKUP
```

集成运行器自行管理容器及清理，建议优先用它复现；不能为满足库名白名单而复用应用/共享容器。
