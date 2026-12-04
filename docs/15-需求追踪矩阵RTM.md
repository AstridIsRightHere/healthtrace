# 15 需求追踪矩阵 RTM

## 目标

建立需求、设计、验收与证据的逐条追踪关系，防止功能遗漏及把计划误写成验证通过。需求基线为 Vue PWA、Spring Boot、MySQL 的成年本人及授权家属健康档案 MVP。

## 产出

本矩阵覆盖 FR-001 至 FR-018、NFR-001 至 NFR-012，分别绑定主验收 TC-001 至 TC-018、TC-101 至 TC-112。TC-018 已于 2026-12-04 在一次性真实服务环境执行通过，详见 [正式验收记录](36-TC018正式验收记录.md)；其余主验收仍为“未执行”，不能从本次局部验证推定通过。扩展用例使用 TC-2xx，不能替代主验收。

设计链接约定：[06 ER 图与数据库概念设计](06-ER图与数据库概念设计.md)、[07 页面清单与结构图](07-页面清单与结构图.md)、[08 核心接口清单草案](08-核心接口清单草案.md)、[10 风险与合规](10-风险清单与合规注意事项.md)、[20 架构决策记录ADR](20-架构决策记录ADR.md)。文档并行编写期间链接名称需随最终目录核对，链接存在不代表设计已批准。字段定义见[19 数据字典](19-数据字典.md)，需求原始定义见[02 PRD](02-需求文档PRD.md)，Given/When/Then见[03 用户故事](03-用户故事地图与清单.md)，主验收门槛见[09 验收标准](09-验收标准.md)，测试分层见[16 测试策略](16-测试策略.md)。

## 功能需求逐条追踪

- **FR-001 邀请注册验证**：邀请码、邮箱、密码注册，邮箱验证状态持久化。未验证可登录，但不可上传真实病历且不可找回密码。设计：[06](06-ER图与数据库概念设计.md)、[07](07-页面清单与结构图.md)、[19 数据字典](19-数据字典.md)、[10 风险与合规](10-风险清单与合规注意事项.md)。主验收 **TC-001**：验证邀请码有效性、验证状态及真实上传门禁；**未执行**。
- **FR-002 登录恢复**：密码 BCrypt 保存；未验证账号禁用找回，已验证账号恢复受控且不可泄漏账号存在性。设计：[06](06-ER图与数据库概念设计.md)、[07](07-页面清单与结构图.md)、[19 数据字典](19-数据字典.md)、[10 风险与合规](10-风险清单与合规注意事项.md)。主验收 **TC-002**：登录、密码存储及两种验证状态的恢复流程；**未执行**。
- **FR-003 档案授权**：成年本人或成年患者授权的子女、配偶代管，声明与时间戳留证，不强制身份证；MVP 一账号一患者，数据模型支持多档案。设计：[06](06-ER图与数据库概念设计.md)、[08](08-核心接口清单草案.md)、[19 数据字典](19-数据字典.md)、[10 风险与合规](10-风险清单与合规注意事项.md)。主验收 **TC-003**：本人和代管流程、授权留证及患者归属；**未执行**。
- **FR-004 多图历史上传**：一个报告可含多图，允许历史补录，报告日期与上传时间分别记录。设计：[06](06-ER图与数据库概念设计.md)、[07](07-页面清单与结构图.md)、[08](08-核心接口清单草案.md)。主验收 **TC-004**：多页关联、历史日期与访问控制；**未执行**。
- **FR-005 重复提示**：完全相同图片提示可能重复，用户可继续或取消；不同照片与同日结果不自动合并。设计：[06](06-ER图与数据库概念设计.md)、[07](07-页面清单与结构图.md)、[08](08-核心接口清单草案.md)。主验收 **TC-005**：同图、疑似同报告及相似但不同报告；**未执行**。
- **FR-006 OCR 任务草稿手填**：OCR 结果为草稿，拒绝 OCR 可手填，失败进入待处理。设计：[06](06-ER图与数据库概念设计.md)、[07](07-页面清单与结构图.md)、[08](08-核心接口清单草案.md)、[19 数据字典](19-数据字典.md)、[10 风险与合规](10-风险清单与合规注意事项.md)。主验收 **TC-006**：同意、拒绝、失败路径均可继续且无未确认正式结果；**未执行**。
- **FR-007 逐项确认正式保存**：每项确认后方可正式保存并进入图表；原图、OCR 结果保留。设计：[06](06-ER图与数据库概念设计.md)、[07](07-页面清单与结构图.md)、[08](08-核心接口清单草案.md)。主验收 **TC-007**：未确认阻断、确认保存及重复提交一致性；**未执行**。
- **FR-008 指标映射字典**：18 项标准指标与别名映射：WBC、RBC、HGB、PLT、中性粒细胞百分比、淋巴细胞百分比、单核细胞百分比、HCT、MCV；ALT、AST、总胆红素、直接胆红素、总蛋白、白蛋白；肌酐、尿素氮、尿酸。设计：[06](06-ER图与数据库概念设计.md)、[08](08-核心接口清单草案.md)。主验收 **TC-008**：逐项映射、别名及歧义确认；**未执行**。
- **FR-009 搜索临时关注排序**：未知项先搜索，再经确认创建待归并临时指标；同名同单位同档案自动合并；异名同单位同档案强提示含依据、合并前后图预览，用户选择合并或暂不合并且可一键撤销；同名异单位不推荐换算、不自动合并，提示风险并支持查看原始报告/手动分开展示；跨档案永不合并；关注指标可拖动排序。手动合并/分开写 AUDIT_EVENT，MVP含系统归并提示、确认/撤销/分开展示，完整手动归并工具为 v1.1。设计：[06](06-ER图与数据库概念设计.md)、[08](08-核心接口清单草案.md)、[07](07-页面清单与结构图.md)。主验收 **TC-009**：检索、临时创建、归并规则及排序持久化；**未执行**。
- **FR-010 可比图表时间区间**：按单位、方法、标本可比性分组，不换算；真实日期比例；7 天、30 天、1 年、5 年、自选区间；单点空态、缺失不插值，区间与阴阳列表展示。设计：[06](06-ER图与数据库概念设计.md)、[07](07-页面清单与结构图.md)、[08](08-核心接口清单草案.md)。主验收 **TC-010**：上述分组、时间与非数值边界；**未执行**。
- **FR-011 参考范围增减异常**：参考范围跟随每条结果；前值零不算百分比，同日歧义不算增减，不跨不可比分组计算。设计：[06](06-ER图与数据库概念设计.md)、[07](07-页面清单与结构图.md)、[08](08-核心接口清单草案.md)。主验收 **TC-011**：范围变化、前零、同日及异常呈现；**未执行**。
- **FR-012 首页**：昵称、六关注 WBC/HGB/PLT/ALT/AST/肌酐及拖序、待处理、最近 1–3 次就诊、上传入口。设计：[06](06-ER图与数据库概念设计.md)、[07](07-页面清单与结构图.md)。主验收 **TC-012**：初始及有数据首页和排序；**未执行**。
- **FR-013 就诊时间线**：日期、医院、备注及报告关联；就诊数不能按报告数计。设计：[06](06-ER图与数据库概念设计.md)、[08](08-核心接口清单草案.md)。主验收 **TC-013**：一次就诊关联多报告仍计一次及历史排序；**未执行**。
- **FR-014 正式修改审计**：正式值修改留前后值、操作者、时间及关联依据，原图与 OCR 结果可追溯。设计：[06](06-ER图与数据库概念设计.md)、[08](08-核心接口清单草案.md)、[19 数据字典](19-数据字典.md)、[10 风险与合规](10-风险清单与合规注意事项.md)。主验收 **TC-014**：修改后图表更新且原始证据、审计完整；**未执行**。
- **FR-015 待处理恢复**：待确认、失败等任务可发现并恢复，避免重复正式记录。设计：[06](06-ER图与数据库概念设计.md)、[07](07-页面清单与结构图.md)、[08](08-核心接口清单草案.md)。主验收 **TC-015**：中断、失败、重试和重复回调；**未执行**。
- **FR-016 列表移除彻删**：区分列表移除与彻底删除；彻删建议立即禁访问、24 小时内活跃清除、30 天内备份到期，参数待 DEC-002。设计：[06](06-ER图与数据库概念设计.md)、[08](08-核心接口清单草案.md)、[19 数据字典](19-数据字典.md)、[10 风险与合规](10-风险清单与合规注意事项.md)、[20](20-架构决策记录ADR.md)。主验收 **TC-016**：两种操作差异、衍生物与恢复后禁复活；**未执行**。
- **FR-017 注销人工撤回**：注销及人工授权撤回可处理；自助撤回、接管为 v1.1，不作 MVP 完成条件。设计：[06](06-ER图与数据库概念设计.md)、[19 数据字典](19-数据字典.md)、[10 风险与合规](10-风险清单与合规注意事项.md)、[20](20-架构决策记录ADR.md)。主验收 **TC-017**：身份核验、停止访问和处置留证；**未执行**。
- **FR-018 人工管理字典邀请非浏览病历**：管理员可管理字典及邀请，默认不得浏览病历。设计：[06](06-ER图与数据库概念设计.md)、[07](07-页面清单与结构图.md)、[19 数据字典](19-数据字典.md)、[10 风险与合规](10-风险清单与合规注意事项.md)。主验收 **TC-018**：允许管理操作及禁止病历内容访问；**已执行通过（2026-12-04）**：一次性 MySQL 与真实后端、合成既存资源，管理员管理正例、内容读取 403、跨用户 404 及普通用户管理拒绝无副作用；146 个真实 HTTP 步骤、138 项响应断言、30 项数据库断言通过。执行提交、环境、样本、逐类预期/实际、缺陷复验与证据摘要见 [TC-018 正式验收记录](36-TC018正式验收记录.md)。不代表其他主验收或上线门禁通过。

## 非功能需求逐条追踪

- **NFR-001 权限隔离**：患者、报告、原图、OCR、任务、图表均按归属校验；管理员默认无内容权限。设计：[07](07-页面清单与结构图.md)、[08](08-核心接口清单草案.md)、[19 数据字典](19-数据字典.md)、[10 风险与合规](10-风险清单与合规注意事项.md)。主验收 **TC-101**：跨账号与管理员越权、对象链接访问；**未执行**。
- **NFR-002 隐私同意供应商**：真实数据前完成境内 OCR 合同、不训练与留存审查及必要同意。设计：[19 数据字典](19-数据字典.md)、[10 风险与合规](10-风险清单与合规注意事项.md)、[20](20-架构决策记录ADR.md)。主验收 **TC-102**：供应商证据及拒绝 OCR 路径；**未执行**。
- **NFR-003 加密密钥**：传输、备份及敏感存储保护，密钥独立、最小权限且可恢复；密码 BCrypt。设计：[07](07-页面清单与结构图.md)、[19 数据字典](19-数据字典.md)、[10 风险与合规](10-风险清单与合规注意事项.md)、[20](20-架构决策记录ADR.md)。主验收 **TC-103**：加密与密钥访问、轮换及恢复证据；**未执行**。
- **NFR-004 可靠任务**：OCR 与保存幂等、有界重试、可观测失败和恢复。设计：[07](07-页面清单与结构图.md)、[08](08-核心接口清单草案.md)。主验收 **TC-104**：中断、超时、重复请求与重试一致性；**未执行**。
- **NFR-005 性能容量**：以 2–3 位家人规模和合成数据建立容量及响应基线；DEC-009 已确认阈值为首屏≤2s（4G中端手机）、API平均≤500ms（家庭网络单用户）、OCR草稿≤30s（正常网络单页图片）、单指标100点图表≤1s、100条记录列表≤1s。设计：[07](07-页面清单与结构图.md)、[20](20-架构决策记录ADR.md)。主验收 **TC-105**：按上述条件记录环境、样本、测量方法和实际结果；**未执行**。准确率、低置信阈值及样本方法仍待细化，不能从性能阈值推定。
- **NFR-006 移动易用**：MVP按DEC-018达到WCAG 2.2 AA：文本对比≥4.5:1、项目触控目标≥44×44 CSS px、支持200%缩放、焦点可见、避免冗余输入、帮助一致；深色跟随系统且可覆盖浅/深系统，字号14/16默认/20/24px，状态不以颜色单独表达，图转结构化表格且日期/数值/单位/参考范围可读，客观自动文字不作医学判断，表单错误用aria-live，VoiceOver/TalkBack完成上传-确认-趋势。弱网错误可恢复，不在离线缓存泄漏病历。v1.1补充分步/TTS/可选WebSpeech/导出PDFCSV就医摘要/照顾者引导/可选WebAuthn，v2候选声音化、多语言/方言。设计：[06](06-ER图与数据库概念设计.md)、[07](07-页面清单与结构图.md)、[19 数据字典](19-数据字典.md)、[10 风险与合规](10-风险清单与合规注意事项.md)。主验收 **TC-106**：按上述基线真机验收；**未执行**。
- **NFR-007 备份恢复**：建议 RPO 24 小时、RTO 8 小时，每日加密一致快照及境内异地 30 天滚动，待 DEC-003。设计：[07](07-页面清单与结构图.md)、[08](08-核心接口清单草案.md)、[20](20-架构决策记录ADR.md)。主验收 **TC-107**：隔离恢复、删除账本重放和计时；**未执行**。
- **NFR-008 可维护流程**：简单单体、受控变更与回退、可执行人工流程，不引入微服务、Kubernetes 和复杂监控。设计：[07](07-页面清单与结构图.md)、[20](20-架构决策记录ADR.md)。主验收 **TC-108**：交接、发布与回退演练；**未执行**。
- **NFR-009 成本**：年度总预算目标不超过 500 元，每周 8–12 小时、3–5 个月估计，不以降 P0 换成本。设计：[07](07-页面清单与结构图.md)、[20](20-架构决策记录ADR.md)。主验收 **TC-109**：报价与用量估算完整且门禁合规；**未执行**。
- **NFR-010 日志审计**：有可追踪操作及任务审计，运维日志不记录病历正文、密码或密钥。设计：[07](07-页面清单与结构图.md)、[08](08-核心接口清单草案.md)、[19 数据字典](19-数据字典.md)、[10 风险与合规](10-风险清单与合规注意事项.md)。主验收 **TC-110**：审计完整性及日志敏感信息检查；**未执行**。
- **NFR-011 删除生命周期**：覆盖数据库、对象、OCR 衍生物、缓存、备份与供应商副本，恢复先重放最小删除账本。设计：[08](08-核心接口清单草案.md)、[19 数据字典](19-数据字典.md)、[10 风险与合规](10-风险清单与合规注意事项.md)、[20](20-架构决策记录ADR.md)。主验收 **TC-111**：全链路删除、超时告警和恢复禁复活；**未执行**。
- **NFR-012 法律评估**：真实数据前核实敏感个人信息处理、授权、供应商和备案适用义务，不能以免责声明替代。设计：[19 数据字典](19-数据字典.md)、[10 风险与合规](10-风险清单与合规注意事项.md)、[20](20-架构决策记录ADR.md)。主验收 **TC-112**：法律评估与上线门禁证据；**未执行**。

## 字段、接口与页面补充追踪

以下关联补充到上方同号需求，合起来构成完整设计映射；不替代主验收，所有TC仍未执行。

| 需求 | 直接设计关联 | 核对要点 |
| --- | --- | --- |
| FR-004 | [19 数据字典：PHOTO](19-数据字典.md) | report_id、page_order、object_key将多张原图绑定到同一报告 |
| FR-005 | [19 数据字典：PHOTO.content_digest](19-数据字典.md) | 相同图片摘要支持重复提示；不自动合并 |
| FR-010 | [19 数据字典：OBSERVATION](19-数据字典.md) | examination_date、unit_text、specimen_text、method_text、result_kind支撑可比组与真实时间轴 |
| FR-011 | [19 数据字典：OBSERVATION参考范围](19-数据字典.md) | 实际字段为reference_text、reference_low、reference_high与abnormal_flag；没有名为reference的单一字段，不另造字段 |
| FR-015 | [19 数据字典：REPORT.processing_status](19-数据字典.md) | 区分上传、识别、待确认、已确认、失败，配合OCR_JOB重试状态 |
| FR-009 | [08 核心接口清单：followed-metrics](08-核心接口清单草案.md) | GET/POST /api/v1/patient-profiles/{profileId}/followed-metrics：整表替换保存关注列表与顺序；新档案默认关注 WBC、HGB、PLT、ALT、AST、CREA；GET /api/v1/metric-definitions 供“管理关注”选择 |
| FR-012 | [08 核心接口清单：metric-summaries](08-核心接口清单草案.md) | 不建 /home 聚合接口（2026-10-29 评审决定）；首页由 followed-metrics、metric-summaries（一次请求取全部关注卡）、reports?status=DRAFT&limit=3、visits?limit=3 组成 |
| FR-013 | [07 页面清单：PG-011/PG-012](07-页面清单与结构图.md) | 就诊时间线、就诊编辑/详情；检查日与就诊日分别展示 |
| FR-013 | [08 核心接口清单：timeline、reports/{id}/visits](08-核心接口清单草案.md) | 时间线 Tab 合并就诊与未关联就诊的报告按年分组；报告详情展示关联就诊 |
| FR-004 | [19 数据字典：REPORT.report_kind/conclusion_text](19-数据字典.md) | V11 新增报告种类（检验/影像/其他）与结论文本；影像/其他报告经 POST /reports/{id}/completion 直接归档，不走 OCR；档案 Tab 按种类筛选 |
| FR-004 | [08 核心接口清单：PATCH /reports/{id}](08-核心接口清单草案.md) | 报告详情页「编辑信息」修改标题/检查日期（2026-11-05）；审计 REPORT_METADATA_UPDATE；正式指标检查日同步 |
| FR-004 | [19 数据字典：PHOTO.original_filename](19-数据字典.md) | V12 记录清洗后的原始文件名；档案列表 PDF 显示占位图标与文件名；上传页支持拖拽（前端 MIME/大小预检，后端魔数校验不变） |
| FR-013 | [07 页面清单：PG-011](07-页面清单与结构图.md) | 关联报告时检查日早于就诊 30 天以上或晚 90 天以上给出非阻断提醒 |

## 实现与自动化测试追踪（2026-10-29 建立，2026-11-12 更新）

本节记录已合入代码和自动化测试，只作开发证据，**不替代主验收**，上方 TC 状态不变。接口字段以运行时 Swagger/OpenAPI（dev 环境 `/swagger-ui/index.html`）为准。

| 需求 | 实现位置 | 自动化测试 | 说明 |
| --- | --- | --- | --- |
| FR-009 关注排序与临时指标（部分） | V8 `followed_metric`、V13 `temp_metric`；`indicator/api/FollowController`、临时指标接口 `temporary-metrics`；前端 `stores/follow.ts`、`components/home/ManageFollowDialog.vue`（含临时指标取消关注/删除）、`components/review/TempMetricPanel.vue` | FollowWebTest、FollowServiceTest、MysqlIntegrationTest、FollowedMetrics.test.ts、tempMetric.test.ts、后端临时指标测试（见 PR）、E2E mvp-experience-e2e | 标准指标与本档临时指标关注、整表保存顺序、默认 6 项；核对页设为临时指标并关注，同名同单位自动归并；异名同单位强提示、手动合并/分开与撤销未实现 |
| FR-012 首页 | `metric-summaries` 批量接口；`components/home/*` 分别加载 | TrendWebTest、TrendServiceTest、FollowedMetrics.test.ts | 关注卡单次批量请求（每次固定 2 条 SQL）；加载失败显示“加载失败，请点击重试”，不再吞错 |
| NFR-001 权限隔离 | 各 Service 按账号校验档案归属，越权统一 404 HT-3001 | 各 *WebTest / *ServiceTest 越权用例 | 跨账号访问返回与不存在一致 |
| NFR-005 性能 | 趋势查询 from/to 下界在 SQL 过滤；`/metrics` 用 GROUP BY 计数；报告与就诊列表 `limit` + `total` | MysqlIntegrationTest、ListPagingIntegrationTest（Testcontainers MySQL 8.4） | 首页 API 请求数从每卡一次趋势请求降为固定 6 个；尚无 DEC-009 阈值实测记录 |
| NFR-008 可维护 | 错误响应采用 RFC 9457 ProblemDetail（`application/problem+json`，扩展字段 code/traceId/fieldErrors/retryable）；Swagger 仅 dev 开启；大 Service 按职责拆分 | 全量后端测试 + 前端 lint/Vitest/build（CI） | 仍为单体，未引入新基础设施 |
| NFR-010 日志审计 | `TraceIdFilter` 写 MDC 并返回 `X-Trace-Id`，错误体 traceId 与日志一致；报告修改写 audit_event | GlobalExceptionHandler / TraceIdFilter 相关测试、ReportRevisionService 测试 | 日志只记 traceId 与异常类别，不记录病历正文 |
| FR-001/002 账号 | `account` 模块；V1 account/invitation/auth_token；`SmtpAccountMailSender`（dev 写日志） | AccountSecurityWebTest、AccountServiceTest、AccountMailSenderSelectionTest | 邀请注册、邮箱验证、登录锁定、密码找回已实现；真实邮件供应商未定（DEC-006） |
| FR-003 档案授权 | `profile` 模块；V2 patient_profile/profile_access | ProfileWebTest、ProfileServiceTest | 一账号一患者、授权声明；人工撤回授权渠道未实现 |
| FR-004～008 上传/OCR/确认/字典 | `report` 模块；V3～V5、V11、V12；`BaiduOcrServiceImpl`、`OcrJobProcessor` | ReviewWebTest、BaiduMedicalReportParserTest、OcrJobProcessorTest、MysqlIntegrationTest | 多图/PDF、重复提示、OCR 草稿与手填、逐项确认、18 项字典已实现 |
| FR-010/011 趋势与对比 | `indicator/api/TrendController`、`ReportComparisonController`；前端 TrendView、ReportCompareView | TrendWebTest、TrendServiceTest、trendOption/reportCompare 单测 | 可比组、五档区间、参考范围、前零规则已实现；DEC-009 性能未实测 |
| FR-013 就诊时间线 | `visit` 模块；V6 visit/visit_report；前端 VisitView、TimelineView | VisitWebTest、VisitServiceTest、visit.test.ts | 就诊 CRUD、报告双向关联、30/90 天跨度提醒 |
| FR-014 修改留痕 | V7 report_revision/audit_event、V10 observation_revision；`ReportRevisionController` | ObservationRevisionIntegrationTest、ReportRevisionService 测试 | 正式值修改留前后值与历史；报告元数据修改只记审计动作，无前后值 |
| FR-015 待处理 | 首页 PendingReportList；OCR 任务有界重试 | OcrJobProcessor 测试 | 待确认/失败报告可继续或重新识别 |
| FR-016 列表移除/彻删 | V9 deletion_ledger/storage_purge_task；`ReportListRemovalController`、`ReportDeletionController`；RecycleBinView | ReportPurgeIntegrationTest、ReportRecycleBinIntegrationTest | 回收站与彻底删除已实现；备份与供应商副本清除未实现 |
| FR-017 注销 | `AccountClosureController`；SettingsView 注销区；DataAuthorizationView 撤回说明 | AccountClosureWebTest、AccountClosureServiceTest、AccountClosureIntegrationTest | 注销已实现；撤回方式已在“数据授权说明”页写明，人工撤回渠道待 DEC-016 |
| FR-018 管理员 | V14 account.role；`account/api/admin`（InvitationAdminController、MetricDictionaryAdminController）；`SecurityConfig` 白名单式隔离；`AdminBootstrap`；前端 AdminView、`utils/routeAccess.ts` | AdminWebTest（46 例：普通用户访问 7 个管理端点 403、管理员访问 23 个患者端点 403、validDays 边界、禁用 404/409、别名冲突 409）、AdminServiceTest、AdminIntegrationTest（邀请码→注册为 USER→禁用/重复使用）、routeAccess.test.ts、E2E frontend/e2e/admin-e2e.mjs（390/1280 各 14 项） | 2026-12-01 实现：邀请码生成/列表/禁用、18 项字典只读、别名增删；管理员对患者数据一律 403（白名单，新增接口默认拒绝）；首个管理员由 `HT_BOOTSTRAP_ADMIN_EMAIL` 启动时幂等提升 |
| NFR-006 主题与字号（部分） | `utils/appearance.ts`（html `data-theme` / `data-font-size`，localStorage `ht.theme`、`ht.fontSize`）；`DisplaySettingsView`；style.css 全站 rem 与深色变量 | appearance.test.ts、E2E mvp-experience-e2e（390/1280） | 跟随系统/浅色/深色与 14/16/20/24 px 已实现；VoiceOver/TalkBack 真机测试未做 |
| PWA（技术基线） | vite-plugin-pwa（generateSW，`registerType: prompt`）；`utils/pwa.ts`、`utils/installPrompt.ts`、`PwaPrompt.vue` | installPrompt.test.ts、构建产物 sw.js 检查、E2E manifest 检查 | 只预缓存静态资源；`/api/` 排除于导航回退且无运行时缓存，医疗数据不进缓存 |
| NFR-003 文件加密 | `common/security/FileCipher`（AES-256-GCM 分段流式，AAD 绑定对象路径）、`storage/LocalStorageService` 写前加密/读时解密、启动时遗留明文就地加密 | FileCipherTest、LocalStorageServiceTest、各 Testcontainers 集成测试、E2E 检查落盘为 HTE1 密文且原图可解密 | 密钥 `HT_STORAGE_ENCRYPTION_KEY`；暂不支持轮换 |
| FR-003 中文/Emoji 昵称 | `GlobalExceptionHandler` 区分非 UTF-8 请求体；utf8mb4 全链路 | ProfileWebTest（Emoji 与 GBK 请求体）、MysqlIntegrationTest 中文 Emoji 往返、E2E 浏览器建档 | 2026-11-13 排查：400 由 Windows curl 以 GBK 发送请求体造成，应用本身正确 |
| 部署（docs/17） | `deploy/`：docker-compose.prod.yml、backend/frontend Dockerfile、nginx.conf、deploy.sh、backup.sh | compose config、镜像构建、`nginx -t`、本机全栈冒烟 15 项与浏览器 E2E | 未在真实服务器演练 |
| PG-013 隐私与 OCR 说明 | `PrivacyPolicyView`（/privacy）、`DataAuthorizationView`（/data-authorization），我的页入口 | E2E mvp-experience-e2e | 文本为开发阶段草稿，上线前需合规审阅（docs/10） |

## 状态与变更规则

“未执行”表示只有计划，没有运行证据。后续执行记录须包含用例编号、需求版本、环境、合成样本说明、预期与实际、执行时间、执行者及证据链接；失败须关联缺陷和复验，禁止因文档齐全直接标记通过。DEC 待确认时只能验证草案行为，不能宣称参数已被批准。

## 来源引用与局限

来源为本轮用户提供的需求基线及上述设计文档计划，运维与恢复落地见 [17-部署与运维方案](17-部署与运维方案.md)、[18-备份与恢复方案](18-备份与恢复方案.md)。没有运行产品、测试报告或法律审查结论，设计链接和边界将在文档集整合时复核。

## 下一步

核对设计文件名与章节，按测试策略生成合成数据验收记录，先评审 P0 用例与 DEC 决策，再执行测试并逐条回填证据。

## 待确认事项

- DEC-002 删除时限；DEC-003 备份参数；DEC-004 预算及报价。
- DEC-005 OCR 供应商；DEC-006 邮件服务；DEC-007 上线备案适用性与门禁负责人。
- 性能容量阈值、测试设备、合成样本规模及批准后的基线版本。
- 06、07、08、19、20 文档最终文件名与链接可达性。
