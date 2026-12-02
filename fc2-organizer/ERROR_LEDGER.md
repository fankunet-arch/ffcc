# ERROR_LEDGER — FFCC V1.0 错误台账

本台账依据 Owner 合同 `FFCC-FINAL-20261130` 第 9 节及其补充强制条款（错误记录、根因分析与经验沉淀）建立，**开发过程中持续追加，不删除历史条目**。
状态词汇：`OPEN` / `FIXED-UNVERIFIED`（已修复、待独立复核）/ `CLOSED`（修复 + 复测 + 独立复核）/ `ACCEPTED-LIMITATION`（经裁决接受的局限）/ `WONTFIX`。
事实、推断、未知分开标注：**[事实]** 有可复核证据；**[推断]** 基于证据的判断；**[未知]** 尚无证据。

历史 R5 系列审查发现（R5-01..R5-12、R5-R1-01..R5-R5-05、GOV-*）的逐条原文、编号与处置见 `docs/PHASE6_MASTER_PLAN.md` 第 6 节 F-1..F-62 表及 Codex 证据目录
`C:\Claude\Projects\Codex\2026-10-29\p6-c1-design-r5-r5-new\outputs\`（决策报告与 SHA256SUMS）；本台账不重复抄录，只记录其根因层面的总体错误（EL-001）与本轮的处置映射（见 `docs/specifications/PHASE6_C1_DESIGN_R6_REVISION.md` 附录 A）。

---

## 索引

| ID | 类别 | 发现阶段 | 标题 | 状态 |
|---|---|---|---|---|
| EL-001 | 架构及设计 / 流程 / 资源浪费 | A1 恢复 | P6 设计 11 轮 docs-only 不收敛，零生产代码 | CLOSED（Design Accepted Head 2ee59f1 + G0 delta；P6 已实现并经 G1 审核，见 EL-022） |
| EL-002 | 环境 / 依赖 | A1 恢复 | 历史 venv 与证据路径绑定 `C:\Users\Ctg`，在当前机器不可用 | FIXED-UNVERIFIED |
| EL-003 | 测试方法 / 兼容性 | A1 基线回归 | POSIX 绝对路径夹具在 Python ≥ 3.13 / Windows 上失败（9 FAIL + 1 收集错误；原记 10 + 1 为计数错误，G0-13 更正） | FIXED-UNVERIFIED |
| EL-004 | 测试方法 / 环境 | A1 基线回归 | 深层目录测试超过 MAX_PATH（`LongPathsEnabled = 0`） | 测试 FIXED-UNVERIFIED；产品长路径 CLOSED（Phase 7 长路径预检；G2 delta 确认 259 / 260 边界与 UTF-16 计数，G2-08） |
| EL-005 | 测试方法 / 兼容性 | A1 基线回归 | `punycode` 在 `errors="replace"` 下的行为随解释器改变（含一次无效修复尝试） | FIXED-UNVERIFIED |
| EL-006 | 需求理解 / 环境 | A1 恢复 | 解释器矩阵与产品运行时不一致（声明 ≥ 3.11，设计要求 9 个解释器，宿主 Amane 要求 ≥ 3.14） | CLOSED（R6 / R6.1 §8：产品只支持随附 CPython 3.14.10，启动时精确检查；G3 delta 确认） |
| EL-007 | 需求理解 / 功能缺口 | A1 恢复（Phase 7 预研） | 字幕 / 关联文件整理在 Phase 0–5 全部缺失；P4 执行器只接受“全新目标目录 + 单一媒体 + 生成产物” | FIXED（应用层字幕：`companions.py`；不改 CLOSED P4；G2 首轮 / delta 审核，残留见 EL-023 / EL-025 的 G2-07、G2D-05） |
| EL-008 | 外部环境 / 依赖 | D2 预检（诊断运行） | javdb 来源 45/50 被访问控制拦截（`BLOCKED`），较 2026-09-20 的 40/50 成功显著退化 | OPEN（外部阻塞；如实标注） |
| EL-009 | 需求理解（待 Owner 业务裁决） | C 开发自测 | 番号语法不接受空格分隔（`fc2ppv 1000002`），此类文件被安全地判为“未识别”且不移动 | ACCEPTED-LIMITATION（候选 Owner 事项）；Owner 裁决 OD-4 A（2026-12-01）：保持冻结语法 |
| EL-010 | 架构及设计 / 审核发现 | G0 独立复核 | Design-R6 本身的设计错误：C9 被悄悄删除、检查点模型错误、记录谓词被削弱（多接受 303 个组合）、E6 / M6 未逐项对账、V-STATIC 非封闭 | CLOSED（R6.1 + R6.2；G0 delta PASS WITH CONDITIONS） |
| EL-011 | 程序（用户可见诊断）/ 我方修复失败 | C 真实文件测试 | 目标路径超过 260 字符时 P4 以 `library_root_changed` 失败（原因不准确）；我方第一版长度检查漏算 P4 的 45 字符临时文件名 | CLOSED（G2 delta 确认，G2-08） |
| EL-012 | 外部环境 / 产品质量（待 Owner 业务裁决） | D2 图片覆盖诊断 | 当前可用来源没有一个提供 poster：50-ID 中 poster 0、thumb 30、fanart 0、extrafanart 0；P4 冻结为“无跨角色回退” | OPEN（Owner 事项）；Owner 裁决 OD-3 A（2026-12-01）：不允许跨角色替代；缺 poster 仍如实报告 |
| EL-013 | 流程 / 审核授权 | S1 第 0 步 | HG-1 删除历史守卫测试函数被会话安全策略拒绝；改为保守执行（只重绑上界） | ACCEPTED-DEVIATION（OD-7，G1 核对）；Owner 裁决 OD-7 A（2026-12-01）：保留保守方案 |
| EL-014 | 架构及设计（合同内部冲突） | S1 静态门实施 | 原合同 §20.4 要求 `AmaneBatchPreview` 的派生成员，而冻结表 E / [M] 禁止它们 | FIXED-UNVERIFIED（R6.3，G1 核对） |
| EL-015 | 测试方法（我方检查器缺陷） | S1 静态门实施 | 我方 V-STATIC / V-SURFACE 检查器首版有 6 类误报 / 漏报（属性名误禁、拥有者处理体误判 C1、3.14 簿记误为入口、受保护区未取闭包、嵌套类源码规则缺失、多子句处理体定位错误） | FIXED-UNVERIFIED |
| EL-016 | 测试方法（红孪生空跑） | S1 V-FATAL | 红孪生的源码改写被 `__pycache__` 字节码绕过，变异从未生效，红孪生“没有变红” | FIXED-UNVERIFIED |
| EL-017 | 架构及设计（合同内部冲突，真实暴露） | S1 V-CANARY 设计 | C4（凭据校验失败不得把令牌留在本包帧）与 T2 跳板模板冲突：任何经 `__init__` 跳板的普通异常都携带调用方原始令牌 | FIXED-UNVERIFIED（R6.3 §6） |
| EL-018 | 测试方法（审计范围与场景设计） | S1 V-CANARY / V-CANCEL | 审计器首版越界（进入模块全局、调用方帧、静默截断）；deadline 场景被 httpx 每阶段超时（t/4）提前终止，P6 的总 deadline 从未被执行 | FIXED-UNVERIFIED |
| EL-019 | 环境 / 部署（安装脚本） | D3 安装循环首跑 | 从 PowerShell 7 进程启动 Windows PowerShell 5.1 时继承 PSModulePath，`Get-FileHash` 无法加载，全新安装失败 | CLOSED（install.cmd 清除 PSModulePath；G3 独立确认） |
| EL-020 | 测试方法（全局状态污染） | 全量回归 | 本包测试模块名 `amane_batch.*` 触发 CLOSED 架构测试的 `startswith("amane")` 前缀检查（顺序相关，单独运行通过） | FIXED-UNVERIFIED |
| EL-021 | 历史遗留（发现于全量回归） | 全量回归 | 冻结基线 4189b95 本身即失败的 1 个 P5 测试（`TECHNICALLY ACCEPTED`）；GBK 区域设置下部分 CLOSED 测试依赖 UTF-8 模式 | OPEN（不修改 CLOSED 文件；Owner 事项 OD-8）；rc3 F01 已以 test-only 方式修复（3dc3c11 / 90f7392）；Owner 裁决 OD-8 B（2026-12-01）确认 |
| EL-022 | 程序 / 测试方法 / 我方解释错误 | G1 独立审核 | G1 FAIL：清理记录 terminal_status、UTF-16 绕过预扫描、V-FATAL 无法注入 RESUME（交付说明解释错误）、定时器回调强引用任务；修复中又出 3 个错误 | FIXED-UNVERIFIED（G1 delta 进行中） |
| EL-023 | 程序（中断语义）/ 需求面遗漏 | G2 独立审核 | G2 FAIL：中断后核验把未完成报告为完成；取消令牌从未交给 P4；标记已核验无效等 | FIXED（G2 delta：G2-01/03/05/08/09/10 CLOSED；其余见 EL-025） |
| EL-024 | 部署（安装所有权）/ 发布物 | G3 独立审核 | G3 FAIL：安装 / 卸载可删除自定义目录中的用户文件；不可复现构建；许可证缺失等 | FIXED（G3 delta PASS WITH CONDITIONS：G3-01 CLOSED；条件项见 EL-025） |
| EL-025 | 程序（我方修复引入）/ 部署 | G2 / G3 delta | 我方修复引入的新问题：clean_incomplete 按名称删除用户文件（P1）；PARTIAL 时移动字幕阻断续传（P2）；关窗在字幕阶段不等待；卸载遇空临时目录出错 | FIXED-UNVERIFIED（审核者原脚本复跑通过；待第二轮 delta） |
| EL-026 | 审核轮次 | G1 / G2 / G3 delta | 第二轮 delta（G1 delta PASS WITH CONDITIONS；G2 delta2 PASS WITH CONDITIONS；G3 delta2 PASS） | 见正文（rc2 已登记） |
| EL-027 | 工具缺陷 | rc2 发布后核对 | 发布构建器静默遗漏证据目录 | FIXED（rc2）；rc3 F02 加强为“必需证据非空且与仓库字节一致”（EL-050），待 rc3 独立复核 |
| EL-028 | 程序（集成：预览对象生命周期） | RC3 A 复查 | 预览与界面目录 / 配置不绑定：改目录后仍按旧预览整理到旧库；新预览失败后旧预览仍可执行（P1） | FIXED-UNVERIFIED |
| EL-029 | 程序（字幕归属范围） | RC3 A 复查 | 字幕归属只与本批视频竞争，目录中未参与本批的同名视频被忽略（P2） | FIXED-UNVERIFIED |
| EL-030 | 需求理解（标记规则过宽） | RC3 A 复查 | 任意 ≤32 字符中间段被当作语言标记，其它作品的字幕可被移动（P2） | FIXED-UNVERIFIED |
| EL-031 | 程序（文件身份） | RC3 A 复查 | 中断核验只比对大小，同大小替换报告为已完成（P2） | FIXED-UNVERIFIED |
| EL-032 | 程序（会话归属判断） | RC3 A 复查 | 本进程放弃的未完成记录在本次运行中无法核验（与界面提示矛盾）（P2） | FIXED-UNVERIFIED |
| EL-033 | 程序（恢复动作守卫） | RC3 A 复查 | mark_reviewed 可标记另一个运行中窗口可续传的记录（P2） | FIXED-UNVERIFIED |
| EL-034 | 程序（路径别名） | RC3 A 复查 | 清理沿 junction 删除其它位置的本软件临时文件（P2） | FIXED-UNVERIFIED |
| EL-035 | 需求遗漏（多实例） | RC3 A 复查 | 没有多实例互斥（P2） | FIXED-UNVERIFIED |
| EL-036 | 程序（输入校验） | RC3 A 复查 | 形状非法的执行记录使列表 / 核验崩溃（P2） | FIXED-UNVERIFIED |
| EL-037 | 需求遗漏（统计口径） | RC3 A 复查 | 状态不统一；来源提供的图片下载失败仍报成功；缺口不可读（P2） | FIXED-UNVERIFIED |
| EL-038 | 需求遗漏（重试路径） | RC3 A 复查 | 第一轮没有可整理条目时没有重试入口（P2） | FIXED-UNVERIFIED |
| EL-039 | 需求遗漏（规格书 P0） | RC3 A 复查 | 已入库作品批量重刮 / 资料补全不存在（P1） | FIXED-UNVERIFIED（新功能） |
| EL-040 | 需求遗漏 | RC3 A 复查 | GUI 来源管理只有启用 / 停用（P2） | FIXED-UNVERIFIED |
| EL-041 | 程序（线程模型） / 需求遗漏 | RC3 A 复查 | GUI 同步扫描冻结窗口；扫描 / 元数据阶段不能停止（P2） | FIXED-UNVERIFIED |
| EL-042 | 程序（报告） | RC3 A 复查 | 同秒导出覆盖；CSV 公式注入；报告保存失败显示为未预期错误（P3） | FIXED-UNVERIFIED |
| EL-043 | 集成（规模上限） | RC3 G02 | 超过 2000 个媒体文件时预览整批失败（P1） | FIXED-UNVERIFIED |
| EL-044 | 需求理解（番号歧义） | RC3 F03 | 文件名含两个不同番号时按第一个整理（P3） | FIXED-UNVERIFIED |
| EL-045 | 流程（我方） | RC3 基线 | 第一次基线全量回归与我方改动并行，工作区不干净，3 个范围门测试失败；结果作废并在干净分离检出上重跑 | CLOSED（重跑结果 9175 / 41 / 1） |
| EL-046 | 测试方法（我方，红孪生检出） | RC3 红孪生 | 3 个新测试是假绿：M02（目录绑定掩盖丢弃旧预览）、M09（只补缺失时覆盖不可区分）、M11（固定列号落到空列） | FIXED（测试改为针对真实机制；13/13 红孪生有效） |
| EL-047 | 测试设计 / 程序（我方修复中的错误） | RC3 开发自测 | 修复过程中的我方错误：重刮状态判定首稿混乱；来源测试把只提供 thumb 的来源判为“不完整”；两个测试场景设计错误（预建目标目录、未记录提示语）；截图脚本改变 DPI 感知 | FIXED |
| EL-048 | 程序（界面） | RC3 实际截图 | 整理结果表下方仍显示预览阶段的选中详情（P3） | FIXED-UNVERIFIED |
| EL-049 | 环境（复现条件） | RC3 F01 | EL-021② 只在继承 PYTHONIOENCODING=utf-8 且未开 UTF-8 模式时复现 | FIXED（test-only，三种环境均通过） |
| EL-050 | 工具缺陷 | RC3 F02 | 构建器必需证据只检查存在，空目录 / 部分复制不失败（P3） | FIXED-UNVERIFIED |
| EL-051 | 安全改进（非缺陷） | RC3 F04 | Amane token 磁盘明文 → DPAPI 加密 + 迁移；GUI 增加清除 | FIXED-UNVERIFIED（OD-1 / OD-10 不因此改变）；OD-1 / OD-10 由 Owner 另行裁决 A（2026-12-01，内部受控使用范围内接受；风险未消除） |
| EL-052 | 测试方法 / 治理（范围门未随合同更新） | RC3 预审全量回归 | P6 范围门不认识 rc3 合同授权的新增面与 EL-021 test-only 提交，3 个门禁失败 | FIXED（增量复核确认未打开核心包或其它 CLOSED 测试；按复核建议改为（文件，提交）配对授权；扩展本身待 Owner 确认，OD-13）；Owner 裁决 OD-13 A（2026-12-01）：确认，仅限已登记的目录、文件与（文件，提交）配对 |
| EL-053 | 程序 / 集成 / 测试方法（独立审核发现） | RC3 独立审核 | R3-01..R3-13：2 P2（已消费的预览仍可执行；空 extrafanart 目录使条目永不完整）、11 P3；0 P0 / P1 | FIXED（增量复核：11 项关闭、R3-03 / R3-05 部分关闭，残余见 EL-054） |
| EL-054 | 程序 / 治理（增量复核发现） | RC3 增量复核 | R3D-01..R3D-06，均为 P3：恢复动作被锁拒绝后仍可标记已核验；锁不判断父子目录；重开“设置”可重复测试；设置变化挡住字幕重试；输入拒绝文字不准；范围门授权粒度偏宽 | R3D-01/03/04/05/06 FIXED；R3D-02 KNOWN-RESIDUAL（写入用户手册，未作为 ACCEPTED-LIMITATION）；Owner 裁决（2026-12-01）：R3D-02 作为使用限制接受（同一批文件不得由多个实例同时整理 / 重刮；不开发层级锁） |
| EL-055 | 测试方法 / 程序（确认复核发现） | RC3 确认复核 | 539db18 确认复核 PASS；R3D2-01 一个 GUI 用例失败后后续用例可能超时（测试夹具）；R3D2-02 测试进行中重开“设置”无反馈 | FIXED（均为 P3）；Owner 裁决（2026-12-01）：接受修复与证据；修复后**未再次独立复核**（历史事实保留） |
| EL-056 | 测试方法 / 环境（验证工具） | RC3 构建后安装循环 | 安装循环第 1 次 19/20：`tampered-package-rejected` 判失败——安装器确实拒绝（exit 1、原安装不变），但验证工具按 UTF-8 解码 PowerShell 5.1 的输出（实际为代码页 936），找不到“校验失败” | FIXED（验证工具按 UTF-8 → 控制台 / OEM 代码页解码；第 2 次 20/20；安装器未改） |
| EL-057 | 软件缺陷（发布物 / 依赖）**P0** | RC3 真实联网测试 | rc2 / rc3 发布包缺 `typing_extensions`（anyio 4.15.1 在 Python < 3.15 上的必需依赖），安装版任何联网动作都在发出请求前失败：来源测试、获取元数据、图片下载、批量重刮、Amane 模式 | CLOSED（rc4：依赖闭包自动计算 + 依赖清单 / 文件哈希；构建后门禁 G3–G7 与真实联网复测通过；独立审核 PASS WITH FINDINGS，0 P0–P1） |
| EL-058 | 测试方法 / 流程（验证缺口）P1 | RC3 真实联网测试 | 发布物从未做过“安装版 + 真实联网”测试：联网测试都在开发 venv，安装自检只导入 GUI，`runtime_problems()` 只核对版本号，交付截图用脚本化来源 | CLOSED（rc4：`selfcheck`、安装时完整自检、发布门禁 G1–G8 + 反向对照 + 判定分离；rc4 构建后全部 PASS） |
| EL-059 | 外部来源变化 + 软件局限 P2 | RC3 真实联网测试 | fc2db.net 封面改为 WebP / PNG（40 次中 30 次），JPEG-only 图片策略拒收（`content_type_mismatch`）；19 个可整理条目中 12 个只能部分成功 | CLOSED（Owner 合同 rc4 §5：PNG / WebP 本地转换为 JPEG；真实复测 12 项全部 SUCCESS，转换 14 次失败 0） |
| EL-060 | 外部限制 / 一致性 P3 | RC3 真实联网测试 | javdb 按出口 IP 配额返回 403（35 次中 25 次）；标题语言随 javdb 可用性在日文与 av123 英文之间变化 | 外部限制保留；rc4 裁决：javdb 默认关闭、av123 英文标题只作回退（`RC4_SOURCE_DECISION_RECORD.md`） |
| EL-061 | 程序（体验）P3 | RC3 真实联网测试 | 批量重刮的“完整”包含来源从不提供的 poster / fanart：没有条目能完整，每次补缺失都全部联网，不可解决的失败每次重复 | OPEN |
| EL-062 | 程序（体验）P3 | RC3 真实联网测试 | 重试预览没有可整理条目时，主表与“导出结果”只剩重试行，完整结果只在自动报告中 | OPEN |
| EL-063 | 程序 P3 | RC3 真实联网测试 | CLI 遇到未预期异常（`sources --test` 的 ModuleNotFoundError）输出原始 traceback、退出码 1 | OPEN |
| EL-064 | 设计确认（Owner 知悉） | RC3 真实联网测试 | 批量重刮在符合整理布局的用户自有目录中新建 NFO（不覆盖、不删除） | OPEN（Owner 确认） |
| EL-065 | 需求（Owner 业务裁决） | RC3 真实联网测试（补充格式） | `@FC2PPV-<番号>-<数字>` 分段：两段同在时都阻塞；只有一段时按完整作品整理；番号只在目录名时不识别 | CLOSED（Owner 合同 rc4 §7：分段 / 序号后缀阻塞并保留；目录名番号继续安全拒绝；补充样本复测 7/7） |
| EL-066 | 外部环境（来源调查） | 来源专项评估 | 候选来源的外部限制：fc2ppvdb.com 526 停运；fc2ppv-db.com、JAVten Cloudflare 挑战；FC2 官方在本网络重定向登录；fc2cmadb 旧作需登录（伪装 404） | 已登记（外部；不绕过） |
| EL-067 | 数据可信度 / 架构风险 | 来源专项评估 | 全部来源转载同一上游（FC2 Content Market），没有独立核验依据；独立参考 netflav 亦为转载 / 译本 | OPEN（风险说明） |
| EL-068 | 测试方法（测试者错误） | RC3 真实联网测试 / 来源专项评估 | 本轮测试工具 8 个错误（报告结构假定、标题字面比较、地址未编码、搜索页误提取、robots 误判、脚本崩溃、字段名遗漏、番号截断显示），均已更正并复测 | FIXED（结论以复测为准） |
| EL-069 | 发布物管理 P3 | RC3 真实联网测试 | rc3 发布目录中的 `docs.zip`（构建后生成）不在 `SHA256SUMS` 内、无说明 | CLOSED（rc4：发布目录 = 清单，门禁 G1 / 收尾工具强制；rc3 目录按“不改历史发布物”保持原样） |
| EL-070 | 依赖选择（我方错误，构建期发现） | RC4 构建器导入扫描 | 首选 Pillow 13.0.0：其 `PIL._typing` 在 CPython 3.14 上无法导入（依赖 3.15 的延迟导入语义）；运行路径不受影响，但违反“全部子模块可导入”的门禁 | FIXED（改用 Pillow 12.3.0；构建器固定审核版本） |
| EL-071 | 流程（门禁未执行） | RC4 全量回归 | rc3 真实联网测试的文档提交 b1e80b5 新增 `docs/review/METADATA_SOURCE_ASSESSMENT_20261201.md`，不在 V-SCOPE 允许清单内；该提交没有跑全量回归，门禁失败无人发现 | FIXED（rc4 在 V-SCOPE 中逐文件登记该报告） |
| EL-072 | 测试方法（隐含假设） | RC4 全量回归（UTF-8 第 1 次：9349 通过 / 2 失败） | 3 个 rc3 GUI 测试用“停用 javdb”来制造设置变化；javdb 改为默认关闭后该操作不改变任何设置，2 个测试失败（预览未失效属正确行为） | FIXED（测试改为翻转 javdb 的当前状态；产品未改） |
| EL-073 | 工具缺陷（我方，发布收尾） | RC4 发布收尾 | `rc4_finalize_release.py` 首版排除所有名为 SHA256SUMS 的文件，漏掉正式文件 `amane-plugin/SHA256SUMS`；工具的事后核对发现并中止，但此前已复制报告、改写根 SHA256SUMS | FIXED（先核对后写入、失败撤销；发布目录按构建器算法恢复，94 项与 BUILD_INFO 一致；再收尾） |
| EL-074 | 需求 / 设计缺口（我方）**P1** | Owner 用 rc4 整理真实下载目录 | 真实目录中多分段（`-1/-2/-3`、`cd1/cd2`）与同号文件很常见；rc4 一律整组阻塞，Owner 的 10 个文件 0 个成功 | FIXED（rc5：完整分段组整理为 `-cd1..cdN`，不完整写明原因与改名方法） |
| EL-075 | 程序（来源分类）P2 | Owner 真实批次 | fc2db.net 对 Owner 网络返回 Cloudflare 新版验证页（标题 “One moment, please...”），Core 只认识旧标题，被报成“解析失败（网站结构可能已变化）”，不熔断、原因误导 | FIXED（rc5：应用层识别 → 访问受限，不绕过） |
| EL-076 | 测试方法（自检结论过宽）P3 | Owner 自检 | 主要来源受限时 `selfcheck --network` 仍显示“通过” | FIXED（rc5：`[WARN]` + 影响说明） |
| EL-077 | 外部来源 / 覆盖 P2 | Owner 真实批次 | 在 Owner 网络上 fc2db.net 不可用时，只有 fc2db 收录的作品（FC2-4824605）没有任何来源 | FIXED（rc5：新增 ppvdatabank、javarchive 最后兜底；Owner 批次模拟复测 4/5 可整理，剩余 1 部为两份无后缀的同号文件，需人工确认） |
| EL-078 | 程序（我方，独立审核发现）**P1** | RC5 独立审核 | rc5 首版：跨会话补完把第 K 段字幕放成 `-cd1` 字幕（R5-01）；另有 G8 前提失效、第 2..N 段漏查多番号、报告误报已入库段数、括号编号当分段、分段失败后留下有缺口的 cd 序列等 7 项（R5-02..08） | FIXED（`RC5_INDEPENDENT_REVIEW_FINDINGS_CLOSURE.md`；未再次独立复核） |
| EL-079 | 需求 / 设计（Owner 对 rc5 的反馈）P2 | Owner 用 rc5 整理真实批次（10 个文件成功 8 个） | 同号、都没有分段后缀、内容不同的两个文件（FC2-4825061）仍整组阻塞；Owner 确认它们是不同的文件，要求整理时区分为 `<名>-1` / `<名>-2` | FIXED（rc6：内容不同按文件名顺序编号；逐字节相同仍阻塞；有的带后缀有的不带仍阻塞） |
| EL-080 | 需求（Owner 反馈）P2 | 同上 | 目录 / 影片 / NFO 名只有番号，Owner 要求显示 `<番号> <标题>`（标题过长可省略）。CLOSED 的规划与执行校验固定为只含番号的布局 | FIXED（rc6：规划策略 `title_in_names`（默认关闭）+ 执行层布局校验放宽为 `<番号>` 或 `<番号> <标题>`，共 4 个文件；应用层默认开启、按路径长度计算标题预算、已有目录冲突检查、重刮识别新布局；V-SCOPE 逐文件授权） |
| EL-081 | 需求（Owner 反馈）P3 | 同上 | Owner 希望目录里有封面 / 演员图片：来源只提供缩略图，没有 poster；演员照片没有任何来源 | 封面 FIXED（rc6：有 `thumb.jpg` 无 `poster.jpg` 时复制，不覆盖；调整 OD-3 仅限封面文件）；演员图片 ACCEPTED-LIMITATION（来源不提供，如实说明，不编造） |
| EL-082 | 程序（我方）**P1** | Owner 用 rc6 整理真实文件（截图：大量“未识别”） | 文件名 `FC2PPV 4565638.mp4`（番号前缀与数字之间是**空格**）识别不了，而同目录 `FC2PPV-4566647.mp4`（连字符）可以。Phase 1 语法只接受 `-` / `_`；rc3–rc6 的所有样本都用连字符，从未测过空格写法。我最初还猜成“番号只在目录名里”，被 Owner 当场纠正（文件名里已经有番号） | FIXED（rc7：识别前把空格分隔的前缀折叠成连字符形式，`orchestration/recognition.py` 新增授权 1 个文件；Phase 1 语法不改；扫描 / CLI / 多分段 / 重刮用同一函数；含随机性质测试：幂等、不丢原有番号） |
| EL-083 | 程序（我方）**P1** | Owner 的第二张截图 | `FC2-PPV-2385025A.mp4`（数字后紧跟一个字母，A / B 分段标记）识别不了：语法要求数字后不能是字母 / 数字 | FIXED（rc7：同一个折叠函数把紧跟在 5–8 位数字后的**单个** ASCII 字母去掉再识别；两个字母、字母后还有数字 / 字母、数字不足 5 位或超过 8 位仍不识别；同号 A / B 内容不同 → 沿用 rc6 的 `-1` / `-2`，只有一个 A 文件 → 普通单文件整理） |
| EL-084 | 程序（我方）P2 | Owner：“没有下拉框，无法下拉” | 主窗口表格的滚动条 `pack` 在很宽的表格（列总宽约 1250）之后，缩放 / 窗口较小时被挤出窗口；批量重刮窗口的表格根本没有滚动条 | FIXED（rc7：两个表格都用 grid 布局加纵向 + 横向滚动条；有布局测试；目视确认由 Owner 的真实使用完成——本机无法复现其缩放比例） |
| EL-086 | 程序（我方）P1 | Owner 第三批真实文件（131 个，100 阻塞 / 31 失败，0 成功）：`fc3372316.mp4`、`d66e.com@fc4108898.mp4`、`4118714.mp4`、`(FC2)(407820)….mp4` 等未识别 | 识别只认 “FC2…数字”：小写简写 `fc` + 数字（没有 “2”）、只有数字的文件名、FC2 与数字各放一对括号都不认；番号只在文件夹名里的也不认 | FIXED（rc8：识别顺序“文件名里的番号 → 纯数字文件名（6–8 位直接接受）→ 最近两级文件夹名里的番号”；`fc2_path_recognition_text`；Phase 1 语法仍零改动；有性质测试与反例） |
| EL-087 | 程序（我方）P1 | 同批：同号文件被整组阻塞（“其中 1 个文件没有分段后缀（可能是重复下载，或完整版与分段并存）”、“这些分段不在同一个目录中”、“分段不完整 / 从 0 开始”） | rc5 / rc6 的分段规则过严：完整版 + `-1` `-2`、`X` + `-2`、`_sp` 特别篇、各分段在各自文件夹、缺号、从 0 开始都阻塞（共 28 组） | FIXED（rc8：`X` + `-2…-N` 整理为 `-cd1…`；其它不规则的组按 `-1…-N` 编号整理（无后缀的一个在最前，其余按序号再按文件名）；分段可以在不同文件夹；逐字节相同、括号序号、多个番号、超过 20 个仍阻塞；单独一个 `-1` 文件仍阻塞（rc5 裁决，未改）） |
| EL-088 | 过程（我方）P2 | rc7 提交后范围门禁测试变红 | 我在 rc7 构建后才提交的报告（`docs/acceptance/RC7_*.md`）与新工具（`tools/image_pairing`，含中文文件名）不在范围门禁允许清单里，且之后没有再跑回归就推送 | FIXED（rc8：报告移入 `RC7_EVIDENCE/`；`tools/image_pairing` 加入允许清单、启动脚本改英文名；教训见 LESSONS_LEARNED RC8——任何提交后、推送前都要重跑门禁测试） |
| EL-089 | 过程（独立评审）P2 | 评审 R8-01..R8-04：文件夹回退过宽（`ABP-123.mp4`、不合法的 FC2 写法也取文件夹番号）；同号文件按字典序编号（`part10` 在 `part2` 前）；8 位 / 0 开头的纯数字（日期）被当番号；文件夹名里的区间 / 并列取第一个 | 同一批新规则的边界没有测 | FIXED（rc8：文件名有别的作品编号或 FC2 字样时不借文件夹；自然序；纯数字只收 6–7 位、不以 0 开头；文件夹名有第二个番号 / 别的 6–8 位数字则放弃；图片工具同步，并修复跨盘失败误报 / 哈希异常中止 / 进入 junction。未改（已知限制，写入手册）：各分段文件夹里的图片只搬第 1 段那份（R8-05）；样片与正片无法区分） |
| EL-085 | 需求（Owner 反馈）P2 | Owner：“原来里面的图片就忽略不复制了吗？最好也可以处理重命名后归过去” | 源目录里放在影片旁边的图片（封面 / 截图）整理后被丢在原处，只有字幕随影片移动 | FIXED（rc7：图片作为 `kind="image"` 的关联文件，影片完全成功后用同一个不覆盖的搬运原语移动并改名为 `<名>-poster` / `-fanart` / `-thumb` / `-imageK`；归属规则保守——名字里的番号必须与影片一致，无号图片只在“专用目录”（目录里全部视频同一番号且不是源目录本身）里才归属；同样记入执行日志、可核验 / 补完 / 重试） |

---

## EL-001 P6 设计 11 轮 docs-only 不收敛，零生产代码

* **类别**：架构及设计错误；开发 / 审核流程问题；不必要的重复开发及资源浪费。
* **发现阶段**：工作包 A1（恢复现场），2026-11-30。
* **[事实] 现象与证据**：
  * `git log 4189b95..8013e7d`：11 个提交（Design Candidate、R1、R2、R3、R4、R5、R5-R1、R5-R2、R5-R3、R5-R4、R5-R5 WIP），**全部 docs-only**；`src/fc2_amane_batch/` 不存在。
  * 合同 `PHASE6_C1_AMANE_BATCH_INTEGRATION_CONTRACT.md` 增长到 3149 行 / 588 KB；其中 §10.3（取消状态机证明，约 430 行）与 §10.5（致命异常证明，约 420 行）占比最大。
  * R5-R5 Codex 工作目录（`Codex\2026-10-29\p6-c1-design-r5-r5-new`）1076 个文件 / 约 25.4 MB 证据，最终结论 `HOLD — TWO SECURITY BLOCKERS`：M5 的“完整对象图 / 副作用”证明有 247 个调用位置无组合副作用证明、对象图前沿未完成，Designer 明确“无法给出可信工期”；`+2482` 单点 `NOT_VERIFIED`。
  * 历时：2026-10-04（P5-entry）→ 2026-10-07（P5-C2 CLOSED）→ 2026-10-10 … 2026-10-29（R5-R5），之后停滞至 2026-11-30。
* **影响范围**：Phase 6、7、8 全部无法开工；V1.0 业务闭环无法交付。
* **[推断] 根本原因**：
  1. **证明对象错位**：全部门禁（入口清单 `[M]`、k = 1 检查点注入、提交区字节码复核、资源释放）都在**设计原型**上执行，而合同本身规定 S1 必须对真实实现重新验证。设计期证明既不能复用，又必须先“完美”才允许写真实代码——形成“证明一个尚不存在的程序”的循环。
  2. **证明义务无界扩张**（G0-14 更正措辞）：从“凭据不进入日志 / 异常文本 / 输出”逐步扩张为对检查点级致命投递（k = 1 / 2 / 3）、提交区字节码、以及“被测包自身改写 builtins / 外来基类 / 子模块”的**完备证明**要求；后者在 Python 中等价于全程序副作用系统，本质上开放式。（任一字节码模型在原合同中只作为披露项、归 `OUT_OF_THREAT_MODEL`，不是威胁模型本身。）
  3. **审核方式**：每轮独立审核对“门禁工具本身”提出新的反例（N → NX → NY → NZ；MR4；G14 → G15），修复工具后又出现新的工具反例；门禁的门禁形成递归，没有终止准则。
  4. **治理缺少收敛 / 成本准则**：Governance v2 的“四问”只针对拆包，没有“证明成本 vs. 实际风险”“轮次 / 工期上限”的问题；没有任何条款允许以真实实现验证替代原型证明。
* **为什么之前没有发现**：[推断] 每一轮都只评审“本轮差异”；[事实] 2026-10-29 的 R5-R5 Designer 已经停止并上报（`HOLD — TWO SECURITY BLOCKERS`，请求 Governance 裁决），但此后 32 天没有裁决或方向调整（G0-14 更正：原文“没有人做停止判断”与该事实矛盾）；状态文字（`REVIEW CANDIDATE — INDEPENDENT REVIEW FAIL`）在流程上是正常的，掩盖了“零生产代码”这一整体事实。
* **为什么原有测试未能检出**：这是流程与设计层面的错误，不是代码缺陷，没有测试能覆盖。
* **修复尝试**：
  * R5-R1 … R5-R5 均为“定向修补 + 新反例”，**失败**（每轮 FAIL）。[事实] 编号数量其实在减少（R5-R2 11 项 → R5-R3 7 项 → R5-R4 5 项），但每轮都出现**新的反例类别**（N → NX → NY → NZ；MR4；G14 → G15），没有收敛到可实现的终点（G0-14 更正：原文“问题数量不减少”不准确）。
  * R5-R5 Option A（完整对象图双门）：Designer 自评无法收敛，**失败**。
  * R5-R5 Option B（有限 TCB + 静态效果系统）：提出但保真证明未成立，未实施。
  * **本轮（Design-R6）**：依据 Owner 合同 §A3，把证明对象从设计原型改为真实实现：真实实现上的穷举 k = 1 致命注入、真实模块的入口枚举、对本包源码的封闭静态策略、致命后对象作废（OPTION A 的自然推论）；见 `docs/specifications/PHASE6_C1_DESIGN_R6_REVISION.md`。
* **最终修复提交**：待定（Design-R6 提交后填写）。
* **复测结果 / 独立审核结果**：待 G0。
* **其他模块是否存在同类问题**：Phase 4 合同同样庞大（`PHASE4_DIAGNOSTICS_CONTRACT.md` 255 KB、`PHASE4_FINAL_ACCEPTANCE_CONTRACT.md` 171 KB），但 Phase 4 有真实代码与 8000+ 测试，问题表现为成本高而非不收敛。[未知] Phase 4 的文档成本是否同样可以压缩——不在 V1.0 范围内处理。
* **今后如何避免**：见 `LESSONS_LEARNED.md`（交付时）；临时规则：任何设计门禁必须说明“在真实实现上如何验证”；连续两轮 FAIL 且问题数不减少时，必须提出收敛方案而不是继续定向修补。
* **当前状态**：OPEN。

## EL-002 历史 venv 与证据路径绑定 `C:\Users\Ctg`

* **类别**：环境、依赖及兼容性错误。
* **[事实] 现象**：`ffcc-c2-work\venv-v0.15.0\Scripts\python.exe` 报 `did not find executable at 'C:\Users\Ctg\AppData\Local\Programs\Python\Python314\python.exe'`；`hosts.json` 中的 `source_dir` / `venv_python` / `frozen_exe` 均为 `C:\Users\Ctg\...`；`Test-Path C:\Users\Ctg` = `False`。`prepare.log` 还记录了当时 `pip install` 因 `WinError 32`（文件被占用）失败一次。
* **影响**：真实宿主验收环境不可直接复用；P5-C2 证据无法在当前机器原样复现。
* **[推断] 根因**：宿主准备脚本把绝对路径写入状态文件，venv 绑定创建时的解释器绝对路径；项目从旧用户目录迁移后没有重建步骤。
* **为什么之前没有发现**：一直在同一台机器 / 同一用户下运行。
* **修复**：2026-11-30 在 Python 3.14.10 上重建 `ffcc-c2-work\venv2-v0.15.0`、`venv2-v0.18.0`（`pip install -e` 对应 Amane 源码树，均 `pip exit=0`、`import amane, fastapi` 成功）与 `venv-ffcc-dev`（httpx 0.27.2 / httpcore 1.0.9 / pytest 9.2.0）。
* **同类问题**：P6 设计期证据（`C:/Users/Ctg/Documents/Codex/...` 链接）同样绑定旧路径；只作为历史档案保留。
* **避免**：真实宿主测试工具必须以参数接收路径并能从零重建环境；交付包不得写入开发机绝对路径。
* **状态**：FIXED-UNVERIFIED（新宿主环境在 B3 真实验收中使用后复核）。

## EL-003 POSIX 绝对路径夹具在 Python ≥ 3.13 / Windows 上失败

* **类别**：测试方法错误；环境 / 兼容性错误。
* **[事实] 现象**：基线回归（Python 3.14.10、Windows 11、httpx 0.27.2，`pytest --ignore=tests/amane_compat`）：`11 failed, 8387 passed, 41 skipped, 1 error`。其中 9 个失败与 1 个收集错误（初版误记为 10 个失败，经 G0-13 指出后更正：6 + 3 = 9）来自 `tests/unit/discovery/test_discovery_models.py`（6）、`tests/unit/execution/test_execution_seal.py`（3）、`tests/unit/execution/test_execution_manifest.py`（收集错误）：夹具 `"/root/a.mp4"`、`"/x"`、`"/a"`、`"/a/b"` 被生产校验以 `must be an absolute path` 拒绝。原始输出：`C:\Users\ctgVD\.claude\jobs\bd31e21e\tmp\baseline_pytest.txt`（交付时复制入证据目录）。
* **[事实] 根因**：Python 3.13 修改了 Windows `os.path.isabs`：以单个 `/` 开头、无盘符的路径不再视为绝对路径（它们是“当前盘根相对路径”）。生产代码用 `os.path.isabs` 校验，行为随解释器改变。
* **生产影响评估**：[推断] 生产行为在 3.14 上**更安全**（拒绝盘符不确定的路径）；真实路径来自 `discover_media` / 用户选择的 `C:\...` 绝对路径，不受影响。仍需在 Phase 7 真实流程中确认没有任何生产路径构造出 `\x` 形式。
* **为什么之前没有发现**：[推断] 历史测试运行的解释器早于 3.13（P6 设计证据使用 3.11.0–3.14.7 多版本，但 P4 单元测试的运行解释器 [未知]）；仓库没有 CI 矩阵。
* **同类问题**：测试中共有 67 处 POSIX 风格路径字面量、分布于 17 个文件，其中只有上述 4 个文件因经过 `isabs` 校验而失败；其余作为普通字符串或负例使用（已由本次完整回归证明在 3.14 上通过）。
* **修复**：只修改测试夹具——三个文件中精确匹配 `"/root…"` / `"/x"` / `"/a…"` / `"/b"` 的 35 个字符串字面量改为 `_abs("…")`（`os.path.abspath`，POSIX 上为恒等映射，Windows 上补当前盘符）；生产校验不变。依据 Owner 合同 §2.1“历史缺陷的针对性修复”；P6 范围门把这三个文件列为带理由的例外。
* **复测**：五个受影响文件 `184 passed`（Python 3.14.10）。
* **状态**：FIXED-UNVERIFIED（全量回归与 G1 复核后关闭）。

## EL-004 深层目录测试超过 MAX_PATH

* **类别**：测试方法错误；环境错误。
* **[事实] 现象**：`tests/unit/discovery/test_discovery_basic.py::test_deep_recursive_tree` 在建立测试目录（第 22 层 `mkdir`）时 `FileNotFoundError: [WinError 206] 文件名或扩展名太长`；本机 `HKLM\...\FileSystem\LongPathsEnabled = 0`，临时目录前缀 `C:\Users\ctgVD\AppData\Local\Temp\pytest-of-ctgVD\pytest-NN\test_deep_recursive_tree0\` 比旧机器长。
* **[推断] 根因**：测试深度固定为 25 层，没有考虑临时目录前缀长度与长路径策略；失败发生在测试准备阶段，不在扫描器内。
* **产品影响**：真实用户媒体库可能超过 260 字符；这是 Phase 7 文件安全矩阵必须覆盖的真实环境约束（明确失败、不丢文件）。
* **修复**：每层目录名由 `level{n}` 改为 `d{n}`，深度 25 不变（被测性质不变）；`184 passed`。
* **状态**：测试部分 FIXED-UNVERIFIED；产品部分（长路径的明确失败 / 不丢文件）转入 Phase 7 文件安全矩阵，OPEN。

## EL-005 `punycode` 被假设为不可用文本编码

* **类别**：测试方法错误；兼容性错误。
* **[事实] 现象**：`tests/unit/http/test_httpx_transport_decode_c3.py::...[punycode]`：`charset='punycode' produced a response instead of HttpDecodingError`。Python 3.14.10：`codecs.lookup('punycode')._is_text_encoding == True`，`b'abc-'.decode('punycode') == 'abc'`。
* **[事实] 根因（修正后）**：生产传输以 `body.decode(encoding, errors="replace")` 解码（`src/fc2_metadata_core/http/httpx_client.py:70`）。CPython 3.14 的 `punycode` 解码器遵守 `errors="replace"`（`b'\x82\xb1'.decode('punycode', errors='replace') == ''`），旧解释器上同一调用抛 `UnicodeError`。最初的假设“与 `_is_text_encoding` 有关”是**错误的**：按该假设编写的第一版测试修复（只用 strict `decode` 探测）在复测中仍失败，随后改为与生产完全相同的 `errors="replace"` 探测——记录为一次无效修复尝试。
* **为什么之前没有发现**：测试把“某解释器上 punycode 解码失败”的观察当作跨版本事实；其注释已预见“该解释器上可解码”的情况，但没有据此参数化。
* **产品影响**：无——声明 `charset=punycode` 的来源站点会得到替换后的文本，随后解析失败，属于该来源的正常失败路径。
* **修复**：测试以与生产相同的调用在运行时判定该 charset 是否可解码：可解码时断言返回文本**恰好**等于标准库的解码结果，不可解码时仍断言 `HttpDecodingError`（不放宽其它 15 个 charset）；`184 passed`。
* **状态**：FIXED-UNVERIFIED。

## EL-006 解释器矩阵与产品运行时不一致

* **类别**：需求理解错误；环境错误。
* **[事实]**：`pyproject.toml` 声明 `requires-python >= 3.11`；P6 设计要求在 3.11.0 / 3.11.1 / 3.11.2 / 3.11.3 / 3.11.9 / 3.12.10 / 3.13.0 / 3.13.9 / 3.14.7 九个解释器（初版漏列 3.13.0，G0-14 更正）上执行门禁；Amane v0.15.0 / v0.18.0 的 `pyproject.toml` 要求 `>= 3.14`；当前机器只有 CPython 3.14.10。
* **[推断] 根因**：Core wheel（运行在 Amane 内）与组织器应用（独立进程）的运行时没有分别定义；设计把“所有可能的解释器”都当作验收对象。
* **处置**：Design-R6 把 V1.0 组织器应用的**正式支持运行时**定为 CPython 3.14.x / Windows x64（随安装包固定），其它解释器 `UNVERIFIED`；Core wheel 运行在宿主 Amane 内，同样是 3.14。不修改 `pyproject.toml` 的历史声明（兼容矩阵如实标注）。
* **R6.1 §8 更正（G0-10 / G0D-08 同步）**：理由更正为“组织器进程由安装包随附的解释器运行”（不是借用 Amane 的版本要求）；补丁版本固定为 **3.14.10**；`fc2_amane_batch` 在非 3.14 上由运行时守卫拒绝（3.11–3.13 = `UNSUPPORTED`），其它 3.14 补丁版本 = `UNVERIFIED`，升级补丁须重跑 V-FATAL / V-CANCEL / V-RELEASE / V-C9 / V-DEPS；新增局限 L6-39。
* **状态**：CLOSED（设计层；G0 delta PASS WITH CONDITIONS）；实现与验证在 S1 / V-RUNTIME。

## EL-007 字幕 / 关联文件整理缺失

* **类别**：需求理解错误；功能缺口（尚未解决的问题）。
* **[事实]**：`src/` 中对 `subtitle` / `.srt` / `.ass` / `sidecar` 的全文检索为 0 处。P4 执行器（`fc2_organizer.execution`）的唯一产出入口 `execute_filesystem(plan, manifest)` 只执行“创建目标目录 → 移动单一媒体 → 物化 NFO / 图片”；预检把已存在的目标目录判为 `TARGET_DIRECTORY_EXISTS`（`execution/models.py:140`）；`OrganizePlan` 的路径字段固定为目录 / 媒体 / NFO / 三张图 / extrafanart（`planning/models.py:113-154`）。`DiscoveryPolicy` 只收集视频扩展名。
* **要求来源**：Owner 合同 C1（“递归扫描文件与关联字幕”“移动视频及关联字幕”）、C2（“字幕及关联文件正确归属，不串入其他作品”）、F15；Phase 6 Master Plan §1 把 subtitle 明确列入 Phase 7。
* **[推断] 根因**：Phase 4 的范围被定义为“单片整理链”，关联文件被推迟到 Phase 7，但 P4 的数据模型（计划、清单、预检、检查点、诊断）都按“单一媒体”封闭冻结，没有为关联文件预留扩展点。
* **为什么之前没有发现**：P4 / P5 的验收只针对视频本体；没有把 Phase 7 的需求反向检查到 P4 的模型设计上。
* **处置方向（待工作包 C 设计并经 G2 审核）**：不另建执行系统；在“修订 P4 计划 / 执行模型以承载关联文件”和“在 P4 执行成功之后，用同一传输原语（无覆盖发布、跨卷校验后才删源）搬运关联文件”之间择一，记录选择理由与失败语义。
* **[事实] 选择依据**：`fc2_organizer.execution.transfer.transfer_media` 只读取计划的三个属性（`source_path`、`target_directory.absolute_path`、`target_media_path.absolute_path`；`transfer.py:350-352`），身份来自同一个 `_fs.snapshot`；因此关联文件可以走与视频**完全相同**的 U2 代码路径而不修改任何 CLOSED 代码。已实现于 `src/fc2_organizer_app/companions.py`（保守归属：同目录、`<视频主名>.<标记>.<扩展名>`、最长主名唯一才归属；执行前身份复核；目标必须确认不存在）。
* **状态**：OPEN（实现完成，待 Phase 7 真实文件测试与 G2）。

## EL-008 javdb 来源被访问控制拦截

* **类别**：环境、依赖及兼容性错误（外部）。
* **[事实]**：2026-11-30 诊断运行（`tools/run_50id_coverage_gate.py --run-kind diagnostic`，冻结 50-ID 集，代码 `21a088a`）：覆盖 49/50 = 98.0%（阈值 45/50），但 javdb `success 5 / blocked 45`，2026-09-20 主运行为 `success 40 / not_found 10`；av123 44/50、fc2db_net 28/50 与此前基本一致。证据：`docs/acceptance/evidence/PHASE8_50_ID_GATE_DIAGNOSTIC_20261130T181254Z.{json,md}`（原样复制）。
* **[推断] 根因**：javdb 对自动化访问启用了挑战 / 拦截（Core 将其归类为 `BLOCKED`，一次尝试，不重试）。[未知] 是否与 IP / 地区或时间段有关。
* **处置**：不绕过访问控制（Owner 合同 D2）；javdb 在兼容 / 来源矩阵中标为 `BLOCKED`（外部阻塞），其历史结果不冒充当前实测；F04“至少两个替代来源实际可用”当前由 av123 与 fc2db_net 满足；正式 F05 以发布候选上的 primary 运行为准。
* **状态**：OPEN（外部）。

## EL-009 番号语法不接受空格分隔

* **类别**：需求理解（规格边界），不是代码缺陷。
* **[事实]**：编写应用层测试时，文件名 `fc2ppv 1000002 [HD].mkv` 在预览中为 `NUMBER_NOT_RECOGNIZED`。冻结语法（`src/fc2_metadata_core/normalize/fc2_number.py` 文档第 25–30 行）只允许 `FC2` 与 `PPV`、数字之间以 `-` / `_` 连接或直接相连。这是 Phase 1 的设计决定，冻结回归集（F02）以此为准。
* **我方错误**：测试夹具最初假设空格分隔会被识别——**测试作者的需求理解错误**，已改用语法内的脏文件名（`[广告] fc2ppv_1000002 [HD].mkv`）。
* **产品影响**：此类文件在预览中显示“未识别番号”，不会获取元数据，也不会被移动（安全失败，无数据风险）；用户需手工改名。
* **处置**：不擅自放宽 CLOSED 语法（会改变 F02 回归语义与误识别风险）；在用户说明中写明；作为 Owner 业务事项列出（是否接受空格分隔，需附带误识别风险评估与回归集扩充）。
* **状态**：ACCEPTED-LIMITATION（候选 Owner 事项）。

## EL-010 Design-R6 本身的设计错误（G0 FAIL）

* **类别**：架构及设计错误；审核发现（独立审核正确检出）。
* **[事实]**：G0 独立复核（报告 `docs/review/G0_R6_INDEPENDENT_REVIEW.md`）对 R6 @ `88fbe1e` 给出 FAIL：P1 6 项、P2 7 项、P3 2 项。实测证据由复核者在 CPython 3.14.10 上取得：1500 次 `_thread.interrupt_main()` 投递中 CALL 族的投递位置是 CALL 指令本身（`tb_lasti` 指向 CALL），R6 写成“下一条指令”；把 R6 §3.4 的十条规则与原 `record_is_legal` 在 7680 个基础组合上差分，R6 多接受 303 个、22 个字段级反例全部被 R6 接受；R6 §1 写“C9 见 §3.2”而 §3.2 无 C9（悬空引用）；E6 / M6 约 100 项被整体取代而无逐项对账；V-STATIC 可被 `__builtins__` 别名、`__dict__` 写入、`object.__setattr__`、方法调用式变异绕过；以及 EL-003 的计数错误（10 + 1 应为 9 + 1）。
* **[推断] 根因**：① 为了“简化”，把原合同中**本来就可以直接在真实代码上执行**的规则（C9 模板、`record_is_legal` 谓词）连同真正不收敛的原型证明一起取代了——没有逐条区分“不收敛的部分”和“可执行的部分”；② 检查点模型凭对 CPython 源码的记忆写成，没有实测；③ 赶在 G0 之前提交，没有做“原条款 → 新门禁”的逐项对账。
* **为什么之前没有发现**：R6 由同一作者编写、未自行做差分测试；正是 G0 独立复核的作用。
* **修复**：Design-R6.1（`docs/specifications/PHASE6_C1_DESIGN_R6_1_DELTA.md`）逐项处置 G0-01..G0-15：恢复 C9 与入口门、原谓词与 63 行表；检查点模型按实测更正；V-STATIC 封闭化；E6 / M6 / L6 逐项对账。
* **复核结果**：G0 delta（`docs/review/G0_R6_1_DELTA_REVIEW.md`）PASS WITH CONDITIONS：原 6 个 P1 全部 RESOLVED；R6.1 自身新引入 4 个 P2（G0D-01 处理体白名单漏 `LOAD_GLOBAL` / `BUILD_TUPLE`、G0D-02 `sys` 不在 import 白名单、G0D-03 与 `itertools.count` 冲突、G0D-04 R6 / R6.1 规则关系不明）——**修订本身又引入了缺陷**，由 R6.2 勘误修正，G1 核对。
* **同类问题**：本台账自身的计数与措辞已按 G0-13 / G0-14 更正（EL-001、EL-003、EL-006）。
* **今后如何避免**：取代任何既有规则前先回答“它是不收敛的根源，还是可直接执行的规则？”；关于解释器行为的任何断言先实测；修订文档必须附逐项对账表；新写的规则要用“规范模板必须为绿”的孪生检查自身是否可满足（G0D-01 正是规则把规范模板自身判红）。
* **状态**：CLOSED（设计层）。

## EL-011 超长目标路径：P4 失败原因不准确；我方首版检查漏算临时文件

* **类别**：程序代码错误（用户可见诊断）；修复失败及无效尝试。
* **[事实]**：Phase 7 真实文件测试中，目标媒体库路径 238 字符时，P4 执行结果为 `create_directory/library_root_changed`（证据 `p7_evidence.jsonl` 的 `beyond_max_path`）——数据安全（源完好），但原因文本与真实原因（Windows 260 字符限制，`LongPathsEnabled = 0`）不符，违反 Owner 合同 C2“明确失败原因”。
* **修复尝试 1（无效）**：应用层在预览时计算各条目的最长计划路径（媒体 / NFO / 图片 / extrafanart / 字幕），≥ 260 即排除并给出明确原因。复测失败：同批“未超限”的条目以 `PARTIAL` 结束——**原因是漏算了 P4 执行器在目标目录内建立的临时文件 `.fc2tmp-<32 hex>.part`（45 字符）**，其路径比最终文件名更长。
* **修复 2**：长度检查加入 `len(目标目录) + 1 + 45` 与 extrafanart 目录的临时文件长度；测试按真实计划路径精确构造边界（7 位番号恰好 260 被排除、5 位番号同批成功），连续 3 次通过。
* **[推断] 根因**：P4 的路径校验与错误分类没有为 Windows 路径长度设计专门的失败种类；我方首版只考虑“最终文件名”，没有考虑执行器的中间文件。
* **同类问题**：其它中间文件（extrafanart 临时文件）已一并计入；跨卷复制同样在目标目录内建临时文件，已覆盖。
* **状态**：FIXED-UNVERIFIED（待 G2）。

## EL-012 当前来源均不提供 poster

* **类别**：外部环境 / 产品质量（尚未解决的问题）。
* **[事实]**：`tools/diag_image_coverage.py` 在冻结 50-ID 集上的诊断（`docs/acceptance/evidence/PHASE8_IMAGE_COVERAGE_DIAGNOSTIC_20261130.json`）：poster_urls 0/50、thumb_urls 30/50（fc2db_net 28、javdb 5）、fanart 0/50、extrafanart 0/50。P4 图片获取冻结为“每个角色只取对应字段，无跨角色回退”（`src/fc2_organizer/images/acquisition.py:7`）。实时端到端（FC2-4825061）没有获得任何图片（av123 不提供图片、fc2db_net 未命中、javdb 被拦截）。
* **[推断] 根因**：历史上 poster 主要来自 javdb；javdb 现被访问控制拦截（EL-008）；av123 适配器不提取图片。
* **产品影响**：图片的获取 / 保存 / 关联**正确性**不受影响（F12 判定以正确性为准），但大多数影片没有 `poster.jpg`，约 40% 没有任何图片。
* **处置**：不擅自改变 CLOSED 的“无跨角色回退”规则；作为 Owner 业务事项提出（是否在缺 poster 时用 thumb 作为 poster；是否投入新增图片来源）；用户说明与兼容 / 来源矩阵如实写明。
* **状态**：OPEN（Owner 事项）。

## EL-013 HG-1 被保守执行

* **类别**：开发与审核流程问题。
* **[事实]**：原合同 §5.4 的 HG-1（三份独立设计复核已 ACCEPTED）要求删除 `test_working_tree_changes_are_limited_to_the_allow_list_as_well` 函数并移除 reconciliation 的工作树输入分量。删除该函数的编辑被本会话的自动安全策略以 “Undermining Oversight” 拒绝。按要求不绕过，改为只执行“上界重绑为 `1ef23247…`”（提交 `6b24d3c`，两文件各 +2 / −1）；两处工作树断言保留。复测：两个历史范围门在干净工作树上 9 项全部通过。
* **[推断] 原因**：删除守卫测试在没有人工明确授权时属于高风险动作，安全策略按保守方向拦截是合理的。
* **影响**：比原 HG-1 更严格；代价是开发中途工作树不干净时这两个历史测试会红（每次提交后即恢复绿）。
* **处置**：R6.3 §5 记录；Owner 事项 OD-7（是否授权按原 HG-1 删除）。
* **状态**：ACCEPTED-DEVIATION（待 G1 核对 / Owner 可选授权）。

## EL-014 原合同 §20.4 与冻结表 E 的冲突

* **类别**：架构及设计错误（冻结合同内部不一致）。
* **[事实]**：实现 V-SURFACE 时发现，§20.4 要求 `AmaneBatchPreview.latest / retryable_indices / summary` 与校验 `__post_init__`，而表 E（34 项）与 [M] 禁止结果模型定义公共可调用。
* **为什么之前没有发现**：[推断] 设计期的入口门只在设计原型上运行，原型没有实现门面与结果模型（原合同 L6-34：门面 8 个入口“未建模”），所以两条条款从未同时被机检。这正是 EL-001 根因 1（证明对象错位）的又一个实例。
* **处置**：R6.3 §1：表 E 增加 4 项（38），沿用 D-VALIDATE / T2 模板；由静态门机检。
* **状态**：FIXED-UNVERIFIED（G1 核对）。

## EL-015 我方静态检查器首版的缺陷

* **类别**：测试方法错误。
* **[事实]**：首次运行 `tests/amane_batch/test_amane_batch_static.py` 时出现大量违例；逐条诊断后，绝大多数是检查器自身的误报：把 `requests` / `compile` 作为属性名禁止（误伤 `st.requests`、`re.compile`）；拥有者处理体（`_call` / `_aggregate`）被 C1 规则误判；Python 3.14 的 `__annotate_func__`、`EnumType` 簿记、`reprlib` 包装的 `__repr__` 被误当作入口；`httpx.Auth.__module__ == "httpx"` 使基类白名单失效；[B] 受保护区未按原定义取 `CLEANUP_THROW` 闭包。另有一项**漏报**由红孪生检出：源码层没有“嵌套类”规则（只在运行时枚举中有）。
* **修复**：逐项修正为原合同的定义（区分裸名与属性名；拥有者处理体按 R6.1 §1 第 2 条判定；簿记按原 [M] 分类 ③；基类按身份；受保护区取闭包；补充源码层嵌套类规则）。
* **为什么原有测试未能检出**：检查器是新写的；“规范模板必须为绿”的孪生（R6.1 规则 5）与红孪生共同暴露了误报与漏报——这正是 G0D-01 后加入的做法起了作用。
* **状态**：FIXED-UNVERIFIED（151 项 P6 测试通过；G1 核对检查器本身）。

## EL-016 红孪生因字节码缓存空跑

* **类别**：测试方法错误。
* **[事实]**：`tools/run_p6_fatal_gate.py --mutant no-scrub` 首次运行报告 0 违例（红孪生“没有变红”）。原因：自定义加载器只覆盖了 `source_to_code`，而 `SourceFileLoader.get_code` 在 `__pycache__` 有效时直接使用缓存字节码，改写后的源码从未被编译。修复为覆盖 `get_code` 每次从改写后的源码编译后，同一红孪生得到 281（首次出现）/ 896（全量首次出现）个违例（令牌文本、带 Authorization 的 `httpx.Request`、响应体字节均可达）。
* **为什么之前没有发现**：红孪生的意义正是检验门禁会不会变红；“没有变红”本身就是告警，被如实追查而不是忽略。
* **同类问题**：`tests/amane_batch/mutant_run.py` 的取消归属红孪生使用同一加载器，并增加了守卫——改写前后源码相同即以非零退出（证明变异确实生效）。
* **规则**：红孪生必须证明变异已经生效（改写前后不同、在被测进程中确实被编译）。
* **状态**：FIXED-UNVERIFIED。

## EL-017 凭据构造：C4 与 T2 模板冲突

* **类别**：架构及设计错误（冻结合同内部不一致），存在真实暴露。
* **[事实]**：原合同 C4 要求凭据校验失败时本包帧不持有令牌；R6.1 §1 / 原合同 §10.5 要求 `AmaneHostCredential.__init__` 逐字为 T2 跳板（形参 `token`，处理体只处理致命异常）。因此任何从 `_init` 抛出的普通异常经过跳板帧时，该帧的局部 `token`（调用方原始令牌）就在异常的 traceback 里——P2 的 F(a)。这不是 GOV-R5R3-CRED（只针对致命异常的入口窗口），而是普通异常路径。
* **[推断] 为什么之前没有发现**：设计期的凭据原型（`cred_model.py`）与入口模板分别验证，没有用同一个异常图审计器检查“普通异常 × T2 跳板”。
* **修复**：R6.3 §6：凭据构造**不再抛出**——非法令牌被立即丢弃，得到不可用的空凭据；`AmaneHostConfig` 以固定文本拒绝空凭据（`AmaneBatchConfigError`）。V-CANARY 对 6 种非法令牌断言异常图（含本包帧局部）不可达令牌 canary。
* **行为变化**：`AmaneHostCredential(bad)` 不再立即抛异常，非法在构造 `AmaneHostConfig` 时报告（应用层在此之前已有令牌格式校验）。
* **状态**：FIXED-UNVERIFIED（G1 核对）。

## EL-018 审计器范围与 deadline 场景设计错误

* **类别**：测试方法错误。
* **[事实]** ① 第一版审计器沿 `gc.get_referents` 进入帧的 `f_globals`，经模块字典一路到达测试模块自己的 `TOKEN` 常量，所有失败路径都“泄漏”；修正为只遍历 G(E) 后仍有命中，经父指针追踪确认路径是“异常 → traceback → **测试自己的** `go()` 帧 → 故障宿主对象”——调用方帧不在保护面内。最终范围：本包 / 第三方 / 标准库帧的局部，不进入全局、调用方帧与所有权对象；截断显式报告 `AUDIT-INCOMPLETE`（原 V-FATAL 工具内的审计器有 20 万节点静默截断，已改用同一审计器并重跑）。② 取消归属场景使用“停滞”服务端与 0.4 s 请求超时：httpx 每阶段超时为 t/4 = 0.1 s，先于 P6 的总 deadline 触发，P6 的定时器从未被执行——RC10a 绿色用例因此“失败”、`no-uncancel` 红孪生无法区分。改用滴灌响应头（每字节 0.05 s）后，P6 的总 deadline 才真正生效：O1 / O2（RC10a 同轮竞争）/ O3 / 调用方 `asyncio.timeout` 全部为绿，三个归属红孪生全部可区分。
* **为什么之前没有发现**：两处都是在“测试结果与预期不符”时追查根因得到的，而不是放宽断言。
* **规则**：审计器的遍历范围必须逐条对应合同的保护面定义；“超时”类场景必须证明是被测机制（而不是更低层的机制）触发的。
* **状态**：FIXED-UNVERIFIED（245 项 P6 测试通过）。

## EL-019 安装脚本在 PowerShell 7 环境下无法运行

* **类别**：环境 / 部署错误（真实用户路径可复现）。
* **[事实]**：安装循环首跑由 Python（父进程为 PowerShell 7）调用 `powershell.exe`（5.1）执行 install.ps1，报 `Get-FileHash : The term 'Get-FileHash' is not recognized`，全新安装失败（未改动任何东西）。根因：子进程继承了 PowerShell 7 的 `PSModulePath`，5.1 优先找到 7 的 `Microsoft.PowerShell.Utility` 而无法加载。
* **影响**：用户在 PowerShell 7 / Windows Terminal 中运行 `install.cmd` 会以同样方式失败；从资源管理器双击不受影响。
* **修复**：`install.cmd` / `uninstall.cmd` 在调用 PowerShell 前清除 `PSModulePath`（5.1 会重建默认值）；验证工具同样清除并改为经 `install.cmd` 执行全新安装。修复后安装循环 16/16。
* **为什么之前没有发现**：第一次在真实解释器链上运行；这正是“测试真实启动路径”规则要发现的问题。
* **规则**：安装 / 启动脚本必须在“用户实际调用方式”下测试（双击 .cmd → powershell 5.1），而不是只在开发者的 shell 中测试。
* **状态**：FIXED-UNVERIFIED（G3 核对）。

## EL-020 P6 测试包名触发 CLOSED 架构测试的前缀检查

* **类别**：测试方法错误（我方测试包污染全局状态）。
* **[事实]**：全量回归（UTF-8 模式）中 `tests/contract/test_materialization_architecture.py::test_mapping_works_with_transport_nfo_publication_and_amane_blocked` 失败，单独运行 20/20 通过。该测试断言 `sys.modules` 中没有以 `"amane"` 开头的模块，但只清理名为 `amane` / `httpx` / `requests` 的顶层包；本包按冻结合同命名为 `tests/amane_batch`（导入名 `amane_batch.*`），按字母顺序先于 `tests/contract` 运行，于是被前缀误判。
* **修复**：`tests/amane_batch/conftest.py` 的包级 fixture 在本包测试全部结束后把 `amane_batch*` 移出 `sys.modules`。没有修改 CLOSED 测试，也没有放宽其检查（它守护的是生产代码不加载 Amane 宿主包，`fc2_amane_batch` 不以 `amane` 开头）。修复后 `tests/amane_batch + tests/app_v1 + tests/contract` 一起运行 507 passed。
* **为什么之前没有发现**：P6 测试一直按目录单独运行；第一次全量回归才暴露。
* **规则**：新增测试包时必须跑一次全量回归（顺序相关的全局状态问题只会在全量中出现）。
* **状态**：FIXED-UNVERIFIED（G1 核对）。

## EL-021 全量回归发现的历史遗留（不是本合同引入）

* **[事实] ①**：`tests/amane_compat/test_amane_compat_evidence_reconciliation.py::test_r5_handoff_has_no_stale_or_overclaiming_statement[TECHNICALLY ACCEPTED]` 在冻结基线 `4189b95` 上同样失败（`docs/review/P5_C2_HANDOFF.md` 含 `TECHNICALLY ACCEPTED @ 1ef23247…`）。该基线上同文件另 2 个失败已由授权的 HG-1 rebinding（6b24d3c）修复；这一个未在恢复清单中识别（[推断] Phase A 只核对了已知 R5 问题，没有在基线上跑全量）。
* **[事实] ②**：本机区域设置为 GBK；不开 UTF-8 模式时，`tests/amane_adapter/test_amane_missing_core.py` 等 CLOSED 测试以 `text=True` 读取子进程输出而解码失败（基线同样失败，开 `PYTHONUTF8=1` 通过）。产品本身不依赖该变量（D3 安装循环在没有任何 `PYTHON*` 变量的情况下通过）。
* **处置**：两者都位于 CLOSED 文件，按范围规则不修改；正式回归命令记录为 `PYTHONUTF8=1 python -m pytest`，并单独报告非 UTF-8 模式的结果。是否授权修订 P5_C2_HANDOFF / 这些测试由 Owner 决定（OD-8）。
* **教训**：恢复基线时应在基线提交上跑一次全量回归，记录“基线即失败”的清单，避免后来混淆为新回归。
* **状态**：OPEN（ACCEPTED-RESIDUAL 待 Owner）。

## EL-022 G1 独立审核 FAIL（Phase 6）：3 P1 / 3 P2 / 5 P3

* **来源**：`docs/review/G1_P6_INDEPENDENT_REVIEW.md`（审核提交 8bc0137）。
* **G1-01（P1，代码）** 清理记录带入取消前的 `terminal_status="done"`，被原谓词拒绝 → 调用方得到 ContractError、在途泄漏。**根因**：记录字段的语义（“取消后观察到的终态”）没有在唯一构造点统一执行；测试只覆盖了“取消 POST 成功”的变体。**为什么之前没有发现**：没有“实现产生的每种记录都合法”的系统性测试（G1-06）。**修复**：`finish()` 统一重置；4 个变体回归测试（修复前 3 个失败）。
* **G1-02（P2，代码）** UTF-16/32 绕过结构预扫描。**根因**：预扫描与解析作用于不同的“文本解释”。**修复**：严格 UTF-8 先行；回归测试（修复前失败）。
* **G1-03（P1，测试方法）** V-FATAL 工具在 3.14.10 上无法在 RESUME 注入（`sys.monitoring` INSTRUCTION 事件不报告 RESUME），164 个入口检查点全部“未到达”；构造阶段被排除；`pre-call-substitute` 从未运行；交付说明把未到达解释为“场景不经过的路径”——**不准确**（我方解释错误，记为误判）。**状态**：处置中（见下一条更新）。
* **G1-04（P1，代码 + 设计）** deadline 定时器回调在致命处理体之外，强引用任务 → 致命异常逃出事件循环时令牌可达。**修复**：`weakref.ref` + 只在求值栈上解引用（R6.4 §1，白名单变更待签署 OD-9）；`expire_probe.py` 全偏移注入 0/28 违例，红孪生 26/26。**过程中的我方错误**：① 第一版修复把解引用结果存入局部 `target`，仍泄漏（探针检出 13 处）；② 第一版红孪生用 lambda 默认参数持有任务，审计器把函数视为不透明而“没有变红”——红孪生不对应真实缺陷形状；③ `git stash pop` 把文件改为 CRLF，变异文本不匹配，加载器守卫正确拒绝运行（改为规范化换行）。审计器范围澄清：事件循环对象与调度器帧视为调用方所有（R6.4 §1），不把 Task 整体视为所有者。
* **G1-05（P2）** V-FATAL 场景覆盖不足（门面、构造、取消分支、metadata 失败、请求级 deadline、调用方取消）。**G1-06（P3）** 归属变异不完整。**G1-07（P3）** `AmaneBatchPreview` 谓词非全函数 → 已修复 + 测试。**G1-08（P3）** 证据未绑定代码版本。**G1-09（P3）** aggregate 中关闭 client → ContractError、在途泄漏（误用路径）。**G1-10（P3）** R6.3 表 E 变更需签署；节序错。**G1-11（P3）** EL-020 修复依赖执行顺序。
* **教训**：门禁工具自身必须有“每类检查点至少触发一次”的正向对照；“未到达”必须逐点给出机器可验证的原因，不能用一句解释概括。

## EL-023 G2 独立审核 FAIL（Phase 7）：2 P1 / 4 P2 / 6 P3

* **来源**：`docs/review/G2_P7_INDEPENDENT_REVIEW.md`（审核提交 8bc0137）。审核者确认：所有实验中**没有覆盖、没有源文件丢失**；问题集中在“中断”环节。
* **G2-01（P1）** 中断后核验只看视频，把“影片已入库、NFO / 图片 / 字幕未完成”报告为“已完成”。**根因**：日志只记录了视频的源 / 目标，核验的“完成”定义比合同的“状态可核验”窄。**为什么之前没有发现**：我方崩溃测试只断言“源文件完好、目录残留被报告”，没有在“视频已移动、NFO 未写”这一点上崩溃。**修复**：日志 v2 记录计划的附属文件；新增 `COMPLETED_WITH_GAPS`；审核者 E1 原脚本复跑：正确列出 4 个缺失文件与 1 个字幕。
* **G2-02（P1）** 取消令牌从未交给 P4：Ctrl+C / 关窗不能停止整理，关窗后进程在无窗口状态下继续移动文件。**根因**：应用层把 P4 的同步执行放进工作线程，但没有把“调用方的中断”连接到 P4 的取消令牌；线程不随 asyncio 取消而停止。**修复**：执行总是带令牌；CLI 第一次 Ctrl+C 请求停止；GUI“停止”按钮与关窗等待停止；任何到达事件循环的中断先请求停止并等待线程结束再交还。审核者 E3 原脚本复跑：中断时在途 2 个完成、3 个未开始。
* **G2-03（P2）** “标记为已核验”无效（`*.reviewed.json` 仍匹配 `run-*.json`）。**根因**：用文件改名表达状态，而匹配规则未同步。**修复**：状态写入日志本身；只匹配本模块的文件名格式；损坏日志改名 `.unreadable` 保留。
* **G2-04（P2）** P4 PARTIAL 但影片已入库时，字幕留在源处且状态措辞错误。**G2-05（P2）** 合并重试结果时字幕结果叠加。**G2-06（P2）** 跨会话续传无指引。**修复**：`film_in_library`；合并以重试轮为准；`clean_incomplete` 只删除本软件的临时文件与计划附属文件（其它文件一律保留，有测试）；GUI 丢弃可续传结果前确认。
* **G2-07（P3）** 字幕标记段未校验（未修复，记为已知局限：只有刻意构造的文件名会误归属）。**G2-08（P3）** 长路径按码点计数 → 改为 UTF-16。**G2-09（P3）** 字幕单独重试无入口 → CLI / GUI 均已提供。**G2-10（P3）** 报告措辞 → 按源是否仍在给出文本；确认数量不含长路径排除项。**G2-11（P3）** CLI 缺少库/源目录检查、OSError 打印 traceback → 共用 `check_paths`，OSError 给出可读信息。**G2-12（P3）** 网络中断仍为 BLOCKED（未使用 `net use /delete`：会影响他人共享）。
* **教训**：“中断”是一个独立的需求面，必须对“每个可能的中断点 × 每个入口（CLI / GUI / 库）”逐一验证；只验证“进程被杀之后源文件完好”不足以证明“状态可核验”。

## EL-024 G3 独立审核 FAIL（Phase 8）：1 P0（治理）/ 1 P1 / 10 P2 / 4 P3

* **来源**：`docs/review/G3_P8_INDEPENDENT_REVIEW.md`（审核提交 8bc0137）。
* **G3-02（P0，治理）** G1 / G2 未通过、OD-1 / OD-6 未签署 → 不能发布。**处置**：如实保持；不把候选标记为正式发布。
* **G3-01（P1）** 安装 / 卸载会移动或删除自定义 InstallRoot 中不属于本软件的 `current` / `previous`（审核者实测两个 .mp4 被删，卸载仍打印“媒体未改动”）。**根因**：脚本用目录名判断归属，没有所有权证明；我方安装测试只用了全新目录。**修复**：安装目录必须为空 / 不存在 / 含本软件 install.json；`current` / `previous` 必须含本软件 VERSION.json；install.json 在切换后立即写入；卸载只删指向本目录的快捷方式。新增 4 个验证步骤，安装循环 20/20。
* **G3-03（P2）** 同 G2-03。**G3-04（P2）** GBK 管道输出崩溃 → 控制台 `errors=backslashreplace` + 回归测试。**G3-05（P2）** 损坏的 settings.json 使 pythonw 启动静默退出 → 对话框 + 改名保留后以默认配置启动。**G3-06（P2）** 进度显示错误 → 分阶段基线；整理阶段不覆盖状态；CLI 显示进度。**G3-07（P2）** 字幕失败不可重试；用户说明状态名错误 → 入口已提供；用户说明改为与实际状态一一对应的表。**G3-08（P2）** 发布 zip 不可复现（自检写入 .pyc）→ `-B` + 打包排除字节码；两次构建 SHA-256 相同。**G3-09（P2）** 第三方许可证缺失、随附 `_test*.pyd` → 生成 THIRD_PARTY_NOTICES（版本从随附运行时读取）；排除测试模块。**部分处置**：OpenSSL / SQLite / zlib / expat / mpdecimal / zstd / xz 的许可证全文未随包，只给出名称、版本与官方地址（原因：构建环境不联网下载第三方文本；Owner 可决定是否要求全文）。**G3-10（P2）** 兼容矩阵证据与措辞 → 已改（证据路径、primary 50-ID、精确 3.14.10 检查、43 项为两宿主合计）。**G3-11（P2）** 构建器静默跳过缺失文档 → 缺失即失败。**G3-12（P2）** 入口无自动测试 → 新增 CLI 子进程测试（GBK 管道、config、verify、mark-reviewed）与 GUI 损坏配置测试。
* **G3-13（P3）** 部分入口缺口：Amane 地址在 config 时校验（已修）；库/源检查（已修）；GUI 改来源 URL / 清 token、doctor 测来源连通、javdb 默认启用（未改，记为已知局限；清 token 可用 CLI）。**G3-14（P3）** 切换后失败无 install.json（已修）；-NoShortcut 提示（已修）；SHA256SUMS 只证明完整性（安装提示已说明）。**G3-15（P3）** token 明文未说明（用户说明已补）；OD-1 理由措辞错误（已更正）。**G3-16（P3）** 台账部分条目状态过期（见下条更新）。
* **教训**：安装 / 卸载这类“会删除文件”的脚本，测试必须包含“目标位置已有用户文件”的反例；“默认路径下安全”不能代表“任何路径下安全”。

## 状态更新（2026-11-30，G3-16）

* EL-019：G3 已确认修复有效 → **CLOSED**（独立确认）。
* EL-001 / EL-004 / EL-007：状态以本文件各自条目为准；G3 指出的过期描述在 G3 delta 复核时一并核对（不删除原记录）。

## EL-025 我方修复引入的新问题（G2 / G3 delta 发现）

* **G2D-01（P1，我方修复引入）** `clean_incomplete` 按“计划的附属文件名”删除 NFO / 图片。审核者反例：崩溃后另一个刮削器在同名目录放入了文件，6 个用户文件被删。**根因**：我把“日志中记录过的路径”当成了“本软件写过的文件”；在 DIRECTORY_ONLY 状态下本软件根本不可能写过它们——这条规则只会删到别人的文件。**为什么没有发现**：我的测试只构造了“目录里只有本软件文件”的情况，没有构造“同名用户文件”。**修复**：只删除 `.fc2tmp-<32hex>.part`；其余一律保留并在输出中列出；审核者 d_clean.py 原脚本复跑：用户文件全部保留。
* **G2D-02（P2，我方修复引入）** G2-04 的修复让 PARTIAL 条目的字幕进入目标目录，P4 续传以 UNEXPECTED_ENTRY 拒绝。**根因**：没有检查 CLOSED P4 对目标目录的“只允许检查点中的条目”约束。**修复**：只在完全成功后移动字幕；续传成功的那一轮移动；审核者 d_resume_blocked.py 复跑：续传成功、字幕已移动。
* **G2D-03（P2）** 字幕阶段 / 刚开始整理时关窗不等待。**修复**：整理的任何阶段关窗都等待；字幕阶段与执行阶段同样受保护（`_shielded`）；d_gui.py 复跑：窗口关闭后 0 次移动。
* **G2D-04（P3）** 不经 `asyncio.run` 而直接驱动事件循环的库调用方：中断后协程在没有运行中事件循环的情况下被关闭，无法等待工作线程。**处置**：ACCEPTED-LIMITATION（CLI / GUI 不受影响；库调用方须使用 `asyncio.run` / `Runner`，写入说明）。
* **G2D-05（P3）** 核验缺口与 `finish_companions` 的身份比对 → 字幕“源与目标并存”计入未完成；按记录的大小比对，不一致则跳过（d_finish.py 复跑）。extrafanart 仍不在核验范围（P3，记录）。
* **G2D-06（P3）** 无法区分“正在运行”与“已崩溃” → 日志记录所属进程；仍在运行的整理不列为待核验，恢复动作与标记被拒绝。
* **G2-06** 正常结束但留有 PARTIAL 残留的一轮跨会话不可见 → 记为 `finished_incomplete`，核验可见；文案不再承诺跨会话自动续传。
* **G3D-01（P2）** 卸载遇空 `.staging-*` 目录出错且已部分删除 → 只处理名称精确匹配的临时目录，空目录直接删除；安装循环增加该步骤。**G3D-02（P3）** token 文件损坏被当成配置损坏、备份被覆盖 → 区分两者；备份带时间戳。**G3D-03（P3）** 快捷方式归属前缀比较不带分隔符 → 已修；伪造 install.json + VERSION.json 仍可使安装移动用户目录 → ACCEPTED-LIMITATION（需要刻意伪造）。**G3D-04（P3）** 随附 Tcl 构建期文件 → 已排除。**G3D-05（P3）** 字幕重试 / 补完不写执行日志 → 记录为局限（字幕文件小，传输原语本身不覆盖、校验后才删源）。
* **G3-09（P2）** 许可证全文 → 从各项目官方来源取得并随包提供（`packaging/licenses/`，内容已人工核对；mpdecimal 采用 CPython 3.14 `Doc/license.rst` 中的 libmpdec 条款）；Tcl / Tk 的 license.terms 构建时从随附运行时的库 zip 中取出。
* **G3-10（P2）** rc2 安装循环证据在最终构建上重跑并以新文件名提交（rc1 的 16 步证据保留为历史）。
* **教训**：修复“删除 / 移动文件”的代码时，必须先列出“哪些文件可能不是本软件的”，并为每一类写反例测试；修复也需要独立复核——本轮 1 个 P1 与 1 个 P2 是我方修复引入的。

## EL-026 第二轮 delta（G1 delta PASS WITH CONDITIONS；G2 delta2 PASS WITH CONDITIONS；G3 delta2 PASS）

* **G1D-01（P2）** 审计器把事件循环视为调用方所有后，静态门对事件循环 API 没有约束，放进事件循环的东西动态审计看不到。**修复**：静态门 `event_loop_policy`——只允许 `loop.time()` 与恰好一次 `loop.call_at(<deadline>, _expire)`，禁止其它调度 API；`_expire` 只能读 `active` / `fired` / `task_ref`；4 个新红孪生。调度器帧排除收紧为标准库 asyncio 的确切文件 + 限定名。真实残留登记为 **L6-40**（Owner 知情项 OD-10）。
* **G1-05（门面 `async with` 致命退出）** 新增 V-FATAL 场景 S12：进入 `async with` 之后的任何致命异常都必须经 `__aexit__` 关闭门面、原实例传到外层；红孪生 `facade-exit-no-close` 200 次检出。**我方第一次实现的误判**：首跑 5 个“违例”全部是致命异常落在关闭路径本身（`__aexit__` / `_aexit` / `_aclose`），按原合同 RC-R55-04 第 3 条末句属于“关闭本身遇到新 Fatal → 按 F3 传播”，不要求已关闭；这些运行仍检查同一实例 / 不可达 / 无后续 I/O，单独计数 `close_path_fatal_runs`（不是从违例中删除，而是按合同条款分类，并在证据中写明条款）。
* **G1D-02 / 03 / 04 / 05（P3）** 交付说明更正（原 476 点解释错误）；正向对照改为“分母中存在的模式必须触发”；OD-9 措辞更正；`expire_probe` 增加 PY_START 注入 RESUME。
* **G2D2-01（P2）** 只用 PID 判断“仍在运行”，PID 复用会隐藏崩溃。**修复**：同时记录并比对进程创建时间（GetProcessTimes）；无法确认时仍列出记录、但拒绝恢复动作。**G2D2-02（P3）** 会话内的 finished_incomplete 记录可被“补完字幕”误处理而阻断续传 → 本会话的记录只交给会话内重试 / 续传。**G2D2-03（P3）** 令牌建立前的停止请求丢失 → `request_cancel` 先记录请求，`execute` 建立令牌时立即应用。**G2D-04** 的使用约束写入 `OrganizerSession` 文档。CHANGELOG 第 9 行更正。
* **G3D2-01..03（P3）** 最终报告更正；SQLite / libtommath 声明；卸载逐一列出保留的目录。FC2 Organizer 自身的许可证 / 版权声明 → Owner 事项 OD-11。

## 状态更新（最终，2026-11-30）

* G1 delta2 PASS WITH CONDITIONS（无 P0–P2）；其 P3 G1D2-01（事件循环静态规则可绕过：5 种写法）与 G1D2-02（S12 只断言门面标志）已修复：规则与接收者无关、5 个新红孪生，审核者探针全部检出；S12 同时断言 client / httpx 已关闭，新红孪生 200 次检出。
* G2 delta3 PASS WITH CONDITIONS（无 P0–P2）；条件 G2-11 已完成；P3 G2D3-01 / 02 已修复。
* G3 delta2 PASS。
* 最终全量回归（干净工作区，31b89ae）：9175 passed / 41 skipped / 1 failed（EL-021 基线遗留）。上一次运行中另外 2 个失败是“工作区有未提交文件”时的工作区检查，提交后消失——已核对两条断言的输出，仅列出未提交文件。
* EL-022 / EL-023 / EL-024 / EL-025 / EL-026：独立复核确认 → **CLOSED**（各条目中登记为 ACCEPTED-LIMITATION 的子项除外）。

## EL-027 发布构建器静默遗漏证据目录

* **类别**：工具缺陷（我方），发现于最终发布构建后的人工清单核对。
* **[事实]**：第一次完整 rc2 构建（eb45ea3）的 `evidence/` 中没有 primary 50-ID 证据：它在子目录 `PHASE8_RC1_50ID/` 中，构建器的证据 glob 只复制文件、跳过目录，且不报错。G3-11 修复了“缺少文档即失败”，但没有覆盖证据。
* **修复**：344dc2d——证据目录整体随包；必需证据清单缺任何一项即构建失败。删除了有缺陷的构建输出（本软件自己的构建目录）后重建；重建结果 SHA256SUMS 50/50、安装循环 20/20。
* **教训**：发布物的“必需内容”必须由构建器断言，而不是靠人工阅读清单发现；“静默跳过”的分支本身就是缺陷。
* **状态**：FIXED（构建后验证通过；未经独立复核）。


## EL-021 更新（rc3 F01，2026-12-01）

* **[事实] ①**：`test_r5_handoff_has_no_stale_or_overclaiming_statement[TECHNICALLY ACCEPTED]` 的断言写于 R5 对账（P5-C2 验收之前）；
  P5-C2 Final Closure（4189b95）在 Final Reviewed Head 1ef23247 之后把真实状态记为 `TECHNICALLY ACCEPTED @ 1ef23247…`，断言未同步。
  合同授权的 test-only 修复：只豁免“HANDOFF 头部声明 P5-C2 CLOSED 且绑定不可变 Final Reviewed Head”的这一种形式；新增 3 个红孪生
  （未绑定 / 绑定其它提交 / 未声明 CLOSED）证明原断言对其它形式照常失败。HANDOFF 文本不改（保留真实历史验收状态）。修复前 1 failed，修复后通过。
* **[事实] ②**：在干净 rc2 检出上，不开 `PYTHONUTF8`、也不设 `PYTHONIOENCODING` 时全量回归**不复现**（9175 / 41 / 1，唯一失败为①）；
  设 `PYTHONIOENCODING=utf-8`（不开 UTF-8 模式）时复现 1 个失败：`test_amane_missing_core.py::test_core_gate_loads_without_core_and_translates_the_real_failure_of_a_pure_module`
  （`UnicodeDecodeError: 'gbk' codec can't decode byte 0xaa`）。[推断] rc2 时记录的失败出现在继承了该变量的终端中。
  根因：测试辅助函数 `subprocess.run(text=True)` 未指定编码，子进程写什么编码取决于外部环境。test-only 修复：子进程固定写 UTF-8、父进程按 UTF-8 解码；
  断言不变；UTF-8 模式 / `PYTHONIOENCODING=utf-8` / 普通 cp936 三种环境均 22 passed。
* **状态**：FIXED（test-only；待 rc3 独立复核）。OD-8 由本合同的授权覆盖（未改 HANDOFF 措辞）。

## EL-027 更新（rc3 F02）

构建器的证据复制抽成 `copy_review_and_evidence()`（返回每个源文件的 SHA-256），`verify_release_extras()` 断言：必需证据存在、证据目录非空、
每个复制的文件在发布物中存在且字节一致；否则构建失败。测试：嵌套目录随包；删除嵌套文件 / 篡改 / 缺必需项 / 必需目录为空 4 个红孪生均使构建失败。

## EL-028 预览与执行不一致（P1）

* **类别**：程序（模块之间的集成：预览对象的生命周期）。**发现**：RC3 工作包 A 代码复查 → 复现测试。
* **[事实] 复现**：① 预览后把“目标媒体库”改为另一个目录（不重新预览），「③」仍可用，执行把文件移入**旧**媒体库（确认框显示的是会话的旧库，
  但界面输入框显示新库）。② 改目录后新一轮预览在来源前置检查失败：`self.round` 仍是旧预览，`self.session` 已换成新库的会话，「③」可用；
  确认框写“移动到 library2”，P4 因预览与编排器的库不一致抛 `OrchestrationInputError` 拒绝执行（没有移动文件），但留下 `started` 的执行日志
  （之后被当作崩溃记录）与“未预期错误”。③ 同目录重新预览失败时，旧预览同样仍可执行（红孪生 M02 揭示）。
* **影响**：用户看到的目录与实际操作的目录可能不同（①会实际移动到旧库）。
* **根因**：`on_preview` 在新一轮开始时只清 `self.run` 不清 `self.round`；预览对象不记录它针对的源 / 库 / 配置；目录输入框随时可改。
* **为什么历史测试没发现**：rc2 的 GUI 业务逻辑没有任何自动化测试（只有损坏配置的启动测试）；P4 的“不一致即拒绝”掩盖了②的后果。
* **修复**：`PreviewRound` 记录 `source_dir / library_root / settings_key`；`preview_valid()` 在每次刷新按钮、执行前都核对；目录或配置变化即丢弃预览；
  新一轮开始前 `_discard()`；任务进行中锁定目录输入与“选择…”；确认框同时显示源与库。
* **复测**：`test_b01_*`（4 个）、`test_rc3_gui_flows.py`；红孪生 M01 / M02 有效。

## EL-029 / EL-030 字幕归属（P2）

* **[事实]**：EL-029：同目录 `X.mp4`（本批）+ `X.rmvb`（默认扩展名之外，未扫描）+ `X.srt`：字幕被判给 `X.mp4`；重试子集只含 `abc.mkv` 时，
  原本与 `abc.mp4` 歧义的 `abc.srt` 变成唯一归属。EL-030：`<主名>.Some Other Film.srt` 被当作带语言标记的字幕移动。
* **根因**：竞争者集合取自“本批条目”而不是“目录中的视频”；中间段只限长度。
* **修复**：竞争者 = 目录中全部常见视频扩展名的文件 + 本批视频；最长主名不唯一 ⇒ 歧义；最长者不在本批 ⇒ 不归属并报告原因；
  标记白名单（语言代码、forced / sdh 等、两位数字、常见中文标记，最多 4 段）；以批内视频主名开头但不能归属的字幕列入预览“未归属”并给出原因。
* **复测**：`test_b02_*`；红孪生 M03 / M04。既有 `test_ambiguous_and_prefix_subtitles_are_attributed_conservatively` 等仍通过。

## EL-031..EL-036 中断恢复与身份（P2）

* **EL-031**：执行日志 schema 5 记录 `source_identity`（dev / ino / size / mtime_ns）、`target_real`、字幕 `identity`，结束时记录目标媒体 `target_identity`；
  核验时目标大小一致但身份不同 ⇒ `TARGET_REPLACED`（不做任何处理）；同卷改名时用源身份核对；没有可比对身份（旧日志 / 跨盘中断）⇒ 照旧按大小，
  并在指引中注明“只能按大小核对”。清理与补字幕用身份核对源文件。复测 `test_b03_same_size_replacement_*`；红孪生 M05。
* **EL-032**：本进程只有仍登记为“可续传”（`_ACTIVE`）的记录才算本会话；会话放弃（重新扫描 / 预览）时 `OrganizerSession.abandon()` 释放；
  无结果的完成记录自动释放。复测 `test_b03_a_journal_of_this_process_*`。
* **EL-033**：`mark_reviewed` 对 `run_is_active()` 为真的记录返回 False 不标记；GUI / CLI 显示未标记原因。红孪生 M07。
* **EL-034**：清理前要求目标目录是普通目录（非重解析点）且 `realpath` 等于日志记录的实际位置；只删除普通文件形式的本软件临时文件。红孪生 M06。
* **EL-035**：`locks.py`：每个目录一个锁文件（用户临时目录下，按规范化路径哈希命名），`msvcrt.locking` 非阻塞字节锁，进程退出由系统释放；
  整理、字幕重试、批量重刮写入加锁；只读操作不加锁。红孪生 M08。
* **EL-036**：`load_run` 严格校验形状（对象、条目字段类型），不符 ⇒ `JournalFormatError(ValueError)`，列表中显示为“无法读取”，标记时改名保留。
* **为什么历史测试没发现**：rc2 的测试都在“本软件自己写出的正常日志”上运行；没有替换文件、junction、并发实例、损坏形状的场景。

## EL-037 统计口径（P2）

* **[事实]**：影片移动成功但来源提供的 poster 下载失败时，结果为“成功”；缺口只以 `poster_absent,image_candidate_failures` 原始值出现；
  GUI / CLI / CSV / JSON 各自拼状态文字，执行日志只有 P4 计数。
* **修复**：`ReportRow.status_code` + `gaps`：SUCCESS / PARTIAL / FAILED / CANCELLED / BLOCKED / NOT_STARTED（预览 READY / BLOCKED / FAILED）；
  图片：来源未提供 = 缺口说明（不算失败），来源提供但下载失败 = PARTIAL；字幕未完成 = PARTIAL；日志摘要写入同源的 `status_counts`。
* **复测**：`test_rc3_status.py`（5 个）；红孪生 M13。

## EL-038 失败重试入口（P2）

* **修复**：预览阶段用空选择执行（不改动文件、不写日志）取得结果 → `preview_retry`：只重新获取元数据失败 / 重新检查阻塞的条目，
  已就绪条目保留已准备的材料（DEFERRED）；重试轮作为新预览显示，确认后执行并与基准结果合并。CLI 同样提供。
* **复测**：`test_b05_*`（GUI 2 个、CLI 1 个）。

## EL-039 批量重刮（P1，新功能）

* `rescrape.py`：只读扫描（布局 `<番号>\<番号>.<ext>`，识别缺失、无法识别、不在布局、同号）；处理复用 Phase 3 BatchScheduler 与 P4 规划 /
  发布 / NFO / 图片 / 产物清单，只用 `materialize_artifact`（O_EXCL + 不可替换发布）创建缺失文件；refresh 只写 `.nfo.ffcc-candidate[-N]`；
  已有（即使为空）的 extrafanart 目录不写入；已完整条目不联网；每 20 个条目一个小批，停止在小批之间生效；写入期间持有媒体库锁。
* **复测**：`test_rc3_rescrape.py`（11 个）、CLI 1 个、GUI 1 个；红孪生 M09 / M10。
* **未做（独立安全边界，未授权）**：覆盖已有 NFO / 图片。

## EL-040 / EL-041 / EL-042 来源管理、后台扫描、报告

* EL-040：设置中可改地址（经原有 `validate_base_url`）、恢复默认、单来源 / 全部测试（只启用被测来源，用现有引擎与熔断），60 秒最短间隔，
  结果持久化在 `source_tests.json`；CLI `ffcc sources [--test]`。
* EL-041：扫描在工作线程；所有阶段的“停止”：扫描 / 元数据 / 预览立即停止，整理当前条目完成后停止；整理进度 = 已移出源位置的文件数（只读 lstat）。
* EL-042：报告文件名唯一（同秒加序号，JSON 独占创建）；CSV 以 `= + - @` 制表符 / 回车开头的单元格前加单引号；自动报告保存失败时明确提示。红孪生 M11。

## EL-043 超过 2000 个文件整批失败（P1）

* **[事实]**：2001 个合成文件 → `OrchestrationResourceLimitError: batch resource limit reached: batch_item_limit (MAX_BATCH_ITEMS=2000)`。
* **根因**：P4 冻结的单批上限；应用层把整个扫描结果一次交给预览。**为什么历史测试没发现**：规模测试最大 500 项。
* **修复**：`preview_batch_size`（默认 1000，1..2000）分批；GUI 询问“预览下一批 / 从头重新预览”，已预览的源文件不进入后续批次；CLI 逐批处理；
  P4 资源上限错误转为可读提示（建议调小批大小）。**复测**：`test_rc3_windows.py`（2050 个文件 3 批全部整理；失败的前一批不阻塞后续）。

## EL-044 文件名含多个不同番号（P3）

* 冻结的 Phase 1 语法“取第一个匹配”不变；应用层把含两个以上不同番号的条目排除出执行（BLOCKED，说明原因）。红孪生 M12。

## EL-045 我方流程错误：在不干净的工作区上跑基线

* **[事实]**：第一次全量回归在后台运行期间，我方新建 `tests/app_rc3/` 并修改 `companions.py`；3 个“工作区改动限于 allow-list”的范围门测试失败，
  结果 9172 passed / 4 failed，不能作为基线。改为在 `f4b1524` 的干净分离检出上重跑：9175 / 41 / 1。
* **教训**：合同 11.2“测试运行期间禁止修改工作区”对基线同样适用；基线一律在独立检出上跑。

## EL-046 我方测试方法错误：3 个假绿（红孪生检出）

* M02：第一个 B01 探针同时改了目录，目录绑定使“新一轮前丢弃旧预览”即使被删除也不变红 → 新增同目录重新预览失败的测试。
* M09：只补“扫描时缺失”的文件时，用覆盖写入替换不可替换写入不会改变结果 → 新增“扫描之后出现同名文件”的测试。
* M11：CSV 测试按固定列号取标题；新增两列后断言落到空列，永远通过 → 按表头定位，并先断言内容存在。
* **教训**：每个安全门禁都要有“正确实现绿 / 植错实现红”的对照；测试数量与通过率不能说明门禁有效。

## EL-047 我方修复过程中的其它错误

* 重刮 `_apply` 的状态判定首稿含无意义分支（`if True else`、两个分支同值）——自查重写，规则改为：写入了 = SUCCESS / PARTIAL；没写入且有失败 = FAILED；
  来源没提供 / 文件已出现 = NOT_STARTED；图片获取异常单独标记为下载失败而不是“来源未提供”。
* 来源测试把“只有 thumb”判为“不完整”——而当前真实来源都只提供 thumb；改为 poster / thumb / fanart 任一即可。
* 测试场景设计错误：为制造字幕失败预先建立目标目录，导致 P4 正确地拒绝整条（FAILED）；CLI 测试未记录提示语。均为测试问题，产品行为正确。
* 截图脚本调用 `SetThreadDpiAwarenessContext` 使 Tk 按 200% 绘制，表格列被截断——与安装后的实际显示（DPI 不感知，由系统缩放）不同；去掉后重截。

## EL-048 结果表下的详情过期（P3）

真实窗口截图发现：整理结束后，下方详情仍是预览阶段选中行的内容（“可整理（READY）”）。`_fill()` 清空详情。

## EL-049 见 EL-021 更新②。

## EL-050 见 EL-027 更新。

## EL-051 Amane token 磁盘保护（改进）

* Windows：`ffcc-dpapi-v1:` + DPAPI（CurrentUser，本软件熵）；旧明文第一次读取时迁移；解密失败给出“请重新保存”；GUI 增加“清除已保存的 token”。
* **只保护磁盘文件**：运行时凭据窗口（OD-1 / L6-31）与事件循环调度器帧（OD-10 / L6-40）不因此改变，仍为待 Owner 签署事项。


## EL-052 P6 范围门未随 rc3 合同更新

* **[事实]**：在干净提交 90f7392 上的预审全量回归：9240 passed / 41 skipped / 3 failed，失败全部是 `tests/amane_batch/test_amane_batch_scope_gate.py`
  （“自 P6 冻结基线以来的改动都在允许清单内”“CLOSED 范围零 diff”“CLOSED 测试只在授权提交中改动”）。原因：rc3 新增 `tests/app_rc3/`、`tools/rc3_*`、
  `docs/review/RC3_*`、`evidence/RC3_EVIDENCE/`，以及 EL-021 的两个 test-only 提交（3dc3c11、90f7392）改动了 CLOSED 测试。核心包（Core / P4 / adapters / pyproject）零 diff，未触发。
* **为什么之前没发现**：开发期只跑应用层测试；独立审核按约定不跑全量回归。**正是“定版前在干净提交上跑全量”的价值。**
* **处置**：只登记 rc3 合同授权的新增面（精确路径模式）与两个精确提交 / 文件；核心零 diff 规则不变；新增 `test_el052_rc3_extension_does_not_open_closed_scopes`
  （核心文件、其它 CLOSED 测试、其它工具与证据仍被拒绝）。属于治理变更，提交独立增量复核。

## EL-053 独立审核发现（RC3_INDEPENDENT_REVIEW.md，审核对象 929a713：PASS WITH CONDITIONS）

| 发现 | 级别 | 处置 | 复测 |
|---|---|---|---|
| R3-01 预览阶段重试失败 / 停止后留下已被消费的预览，「整理」可点 → 未预期错误 + started 日志 | P2 | PreviewRound.consumed；执行 / 空选择执行拒绝已消费的轮次（不写日志）；P4 拒绝时日志以 aborted_before_start 结束；GUI 回到空选择得到的结果，可再次重试 | `test_r3_01_*` ×2；红孪生 M14；审核者探针 2 个现失败（缺陷消失） |
| R3-02 P4 建立的空 extrafanart 目录被判为缺失：永不完整、反复联网、原因文字错误 | P2 | 目录存在（即使为空）即视为已有（本功能从不向已有目录写入） | `test_r3_02_*`；M15；探针 2 个 |
| R3-03 锁按路径字符串：junction 别名、子目录、不同 TEMP 互不排斥 | P3 | 锁键用 realpath；锁目录固定为 %LOCALAPPDATA%\FFCC-locks；处理媒体库子目录的重刮锁整个媒体库。**残余**：锁原语不做父子目录包含判断（调用点已缓解） | `test_r3_03_*`；探针 l3 / l4 |
| R3-04 补完字幕 / 清理不加锁 | P3 | `_locked()` 持有记录中的媒体库锁 | `test_r3_04_*`；M22；探针 l5 |
| R3-05 一个损坏的记录中止全部恢复动作，随后标记已核验会把未处理的记录也标记 | P3 | 逐个可读记录执行；失败者不标记；损坏者照旧改名保留 | `test_r3_05_*`；探针 m1 |
| R3-06 来源测试进行中可重复发请求；关闭对话框后结果不记录 | P3 | 进行中集合；结果经主窗口回调记录 | `test_r3_06_*`；探针 m2 |
| R3-07 预览报告不统计 READY | P3 | 加入 READY | `test_r3_07_08_*`；探针 m3 |
| R3-08 未归属 / 歧义字幕只在预览中报告 | P3 | 作为结果行的资料缺口（状态不变） | 同上；探针 m4 |
| R3-09 设置改变后重试仍用旧设置；重试预览阶段改目录丢弃之前的结果 | P3 | 拒绝并提示重新预览；改目录时回到之前的结果 | `test_r3_09_*` ×2；探针 m5 |
| R3-10 “白名单”实为任意 2–3 个字母（`.cut.` `.bak.`） | P3 | 主语言须为 ISO 639-1 或列出的常见三字母代码 | `test_r3_10_*`；M23；探针 test_edges |
| R3-11 6 个机制没有测试守护（植错后全绿） | P3（测试有效性） | 为每个机制补测试与红孪生 M16–M21 | 红孪生 23/23 有效 |
| R3-12 重刮窗口扫描后改目录仍处理旧目录 | P3 | 要求重新扫描；确认框显示目录 | `test_r3_12_*` |
| R3-13 CLI 后续批次取消返回 0，丢失之前的失败码 | P3 | 保留失败码 2 | `test_r3_13_*` |

* **为什么我方测试没发现**：[事实] R3-01 / R3-09 是“重试 × 失败 / 停止 × 设置变化”的组合路径，我方测试只覆盖了各自的单独路径；R3-02 的前提（P4 总会建立空 extrafanart 目录）
  我方测试夹具里的影片都带 extrafanart，从未出现空目录；R3-11 再次说明：我方第一轮红孪生只覆盖了我方认为“关键”的门禁，没有覆盖每个新增的判断分支。
* **教训**：组合路径（重试 / 停止 / 失败 / 配置变化两两组合）应作为 GUI 状态机测试的标准清单；测试夹具要包含“最小”数据（没有任何图片的影片），
  而不只是“完整”数据。

## EL-054 增量复核发现（RC3_INDEPENDENT_REVIEW_DELTA.md，审核对象 b3671d0：PASS WITH CONDITIONS）

* **[事实]**：复核确认 R3-01..R3-13 中 11 项关闭、R3-03 / R3-05 部分关闭；修复没有引入 P0 / P1 / P2，文件安全无退化；上一轮 13 个缺陷探针全部失败（缺陷消失）、
  10 个安全确认探针仍通过；开发者红孪生 23/23 有效，审核者上一轮 12 个红孪生 11 个变红（X10 为纵深防御，正常布局触发不到）。新发现 6 个，均为 P3：

| 发现 | 处置 | 复测 |
|---|---|---|
| R3D-01（R3-05 残余）补完字幕 / 清理因“另一进程正在写入媒体库”被拒绝时以文字返回，GUI / CLI 随后仍把该记录标为已核验，以后不再提示 | `journal.BUSY_TEXT` + `refused_busy()`；GUI 把被拒绝的记录计入“未处理”，CLI 在恢复动作被拒绝时不执行 `--mark-reviewed` 并说明原因 | `test_r3d_01_gui_*`、`test_r3d_01_cli_*`（锁释放后再次核验可补完并标记）；红孪生 M24 / M25 |
| R3D-02（R3-03 残余）锁原语不判断父子目录：重刮扫描媒体库的**上级**目录，或配置的媒体库与 `organize --library` 不同，与整理不互斥 | **未修复**：调用点已对“媒体库子目录”加整库锁；上级目录 / 不同路径的组合写入用户手册“多实例”说明（不要同时对同一批文件运行两个整理 / 重刮）。审核者推断冲突窗口很窄且所有写入均不覆盖。状态 KNOWN-RESIDUAL，**不是** ACCEPTED-LIMITATION（未经 Owner 接受） | 手册；EL-054 |
| R3D-03（R3-06 残余）测试进行中关闭“设置”再打开，可对同一来源再发一次请求（“进行中”集合属于对话框实例） | 集合移到主窗口 `app.source_testing` | `test_r3d_03_*`；M26 |
| R3D-04（R3-09 残余）设置变化后，与设置无关、不联网的“字幕重试”也被拒绝 | 字幕重试分支移到设置检查之前（影片重试仍检查设置） | `test_r3d_04_*`；M27 |
| R3D-05 P4 的 `OrchestrationInputError` 也显示为“这一轮预览已经执行过” | `_refusal_text()`：已消费 → 原文字；输入拒绝 → “执行器拒绝了这一轮预览……没有改动任何文件” | `test_r3d_05_*`；M28 |
| R3D-06（治理，EL-052）授权粒度为“提交对全部受保护测试有效”；门禁文件在自己放行的目录中，同一提交内放宽 | 改为（文件，提交）配对授权 `AUTHORIZED_TEST_CHANGES`；新增红孪生测试 `test_r3d_06_*`（3dc3c11 不能顺带改其它 CLOSED 测试）；M29。**第 2 点（门禁自我放宽、合同授权无法由审核者独立核实）无法由开发者自证，列为 OD-13 待 Owner 确认** | `test_r3d_06_*`；M29 |

* **为什么我方测试没发现 R3D-01**：[事实] R3-05 修复只把“抛异常”当作失败；`_locked()` 是 R3-04 修复同一轮新加的、用返回值报告拒绝——两个修复各自有测试，
  组合（锁拒绝 × 标记已核验）没有。与 EL-053 的教训相同：修复之间也会形成新的组合路径。
* **教训**：同一函数的“失败”应只有一种表示（异常或带标记的返回值），调用方据此判断；新增一种失败表示时，检查所有把“未失败”当作“已完成”的调用方。

## EL-055 确认复核发现（RC3_INDEPENDENT_REVIEW_DELTA2.md，审核对象 539db18：PASS）

* **[事实]**：复核确认 R3D-01 / 03 / 04 / 05 / 06 关闭、未引入 P0–P2；R3D-04 的分支重排没有让影片重试绕过设置检查（审核者另植 3 个反向变异，均被现有测试抓到）；
  R3D-06 的（文件，提交）配对表与 8 个已关闭测试文件的 git 历史逐一一致；R3D-02 的文档状态为“已知残余”。新发现 2 个 P3：

| 发现 | 处置 | 复测 |
|---|---|---|
| R3D2-01（测试夹具）一个 GUI 用例失败后，其回溯保留的已销毁 Tk 对象可能在下一个用例的工作线程中被回收而卡住该线程，后续 GUI 用例 30 秒超时 | `_gui_support.make_app` 开始时在主线程 `gc.collect()`。[推断] 生产环境根窗口始终存在，不受影响 | 审核者：加入后连续 8 次稳定 |
| R3D2-02（R3D-03 残余）测试进行中关闭再打开“设置”：不重复请求，但新对话框一直显示“尚未测试”，结果要再开一次才显示 | 新对话框对进行中的来源显示“测试中……”；结果写到最近打开的对话框（`app.settings_dialog`） | `test_r3d2_02_*`；红孪生 M30 / M31 |

* **为什么我方没发现 R3D2-02**：R3D-03 的测试只断言“请求只发一次”，没有断言用户看到的反馈。修复“不重复”时只看了副作用，没有看界面状态。

## EL-056 安装循环验证工具按 UTF-8 解码 PowerShell 5.1 输出（RC3 构建后）

* **[事实]**：rc3 发布物（`e423c96`，包 `05abe7ed…`）的第 1 次安装循环 19/20，`tampered-package-rejected` 失败，记录为 `exit 1, label 1.0.0rc2`——
  安装器拒绝了被篡改的包、原安装（rc2）不变，但工具在输出中找不到“校验失败”。按 GBK 解码同一输出得到可读中文；本机 `chcp` = 936。
  安装器 `install.ps1` 与 rc2 逐字节相同；rc2 的同一步骤当时通过。
* **[推断]**：rc2 构建时的父进程控制台代码页不同（PowerShell 5.1 向管道输出用控制台 / OEM 代码页）；本次作为后台作业运行，没有 UTF-8 控制台。
  用户双击 `install.cmd` 时输出直接写入控制台，不受影响。
* **[事实]**：另一个干扰因素：从 PowerShell 7 进程直接启动 `powershell.exe` 时继承的 `PSModulePath` 会使 5.1 找不到 `Get-FileHash`；
  验证工具的 `env()` 与 `install.cmd` 都已清除该变量，所以安装循环不受影响（只影响我方手工探针）。
* **处置**：`tools/verify_v1_install.py` 新增 `decode()`：先 UTF-8 严格解码，失败再按控制台 / OEM 代码页解码。安装器与发布包未改动，不需要重新构建。
  第 1 次结果保留为 `RC3_INSTALL_CYCLE_RUN1_HARNESS_DECODE_FAIL.jsonl`；第 2 次（全新工作目录）20/20。
* **教训**：验证工具对子进程输出的解码不能依赖父进程的代码页；对“文字包含某消息”的断言，同时记录退出码与状态，失败时能区分“产品错”和“工具读错”。

## 收尾登记（FFCC-RC3-CLOSURE-20261201，2026-12-01）

* **[事实]** Owner 接受 1.0.0rc3 技术交付；状态 READY-FOR-OWNER-VALIDATION / DEVELOPMENT-FROZEN；F25 PENDING；未授权正式 V1.0 Release 与 rc4。
* **[事实]** 本次只修改决策、状态与交接文档（`RC3_OWNER_CLOSURE_20261201.md`、`V1_OWNER_DECISIONS.md`、本台账、`LESSONS_LEARNED.md`、F25 清单）；代码与 rc2 / rc3 发布物未改动（只读核对：rc3 `SHA256SUMS` 87/87，rc2 全部 52 个文件指纹一致）。
* EL-001..EL-056 全部保留；上表状态栏只追加 Owner 裁决，不改写历史结论。未登记新的错误编号。
* 仍然开放、未因本裁决改变的事项：EL-008（javdb 外部访问控制，外部因素）；F05 / 原合同中未执行的测试（NOT_RUN / BLOCKED / UNVERIFIED，见 `RC3_OWNER_CLOSURE_20261201.md` §3.3）；F25。
* 历史行中早期的“FIXED-UNVERIFIED / 待复核”字样（如 EL-022、EL-025、EL-027）是当时的状态；其后续结论见各自正文与后续审核报告，本次不改写。


## RC3 真实联网生产测试登记（FFCC-RC3-LIVE-20261201，2026-12-01）

范围：任务卡 FFCC-RC3-LIVE-20261201 及其两张补充卡（来源可用性专项、候选来源研究）。报告：`docs/review/RC3_LIVE_NETWORK_TEST_REPORT_20261201.md`、
`docs/review/METADATA_SOURCE_ASSESSMENT_20261201.md`；原始证据：`C:\Claude\Projects\UserProjects\ffcc-live-test-20261201\evidence\`。本轮未授权修改生产代码，以下条目全部只登记、不修复。

## EL-057 rc2 / rc3 发布包缺少 `typing_extensions`，安装版所有联网功能失败（P0）

* **[事实]** 安装 rc3 正式包后，GUI“测试全部已启用来源”三个来源均显示“测试未能完成（ModuleNotFoundError）”；“获取元数据并预览”0.63 秒结束、30 个样本 0 个取得元数据；
  每个请求约 43 毫秒内失败于 `ModuleNotFoundError: No module named 'typing_extensions'`，**没有一个请求到达网站**（`gui_main\90_http_requests.json`）。
  批量重刮两种模式同样失败；命令行 `ffcc-cli.cmd sources --test fc2db_net` 退出码 1 并输出 traceback（不经任何测试驱动，`cli_repro\`）。
* **[事实]** 包内 `vendor\anyio-4.15.1.dist-info\METADATA` 声明 `Requires-Dist: typing_extensions>=4.16.0; python_version < "3.15"`；随附运行时为 3.14.10；
  `vendor\` 中没有 `typing_extensions`。rc2 包（`0285a244…`）与 rc3 包（`05abe7ed…`）相同。
* **[事实]** 构建脚本 `tools/build_v1_release.py` 的 `VENDOR` 只来自手写的 `VERIFIED_MATRIX`（httpx、httpcore、anyio、h11、sniffio）+ certifi + idna，不计算依赖闭包。
  开发 venv 中有 `typing_extensions 4.16.0`，所以全部回归测试通过。anyio 在第一次网络操作时才延迟导入它，安装自检（导入 GUI 模块）与 `runtime_problems()`（核对版本号）都不会触发。
* **[事实]** 诊断副本（rc3 安装目录 + 只新增 `typing_extensions.py` 4.16.0 及 dist-info，其它文件逐字节不变）上，同一流程元数据获取率 19/20，来源测试正常。
* **影响**：rc3 包的核心功能（获取元数据、图片、批量重刮、Amane 模式）全部不可用；失败是安全的（源文件 0 改动）。
* **建议修复**（待授权）：构建时按 `importlib.metadata` 的 `Requires-Dist`（含环境标记，以随附解释器求值）计算依赖闭包并全部打包；安装自检增加
  `import anyio._backends._asyncio` 与一次离线 `httpx.AsyncClient`（MockTransport）往返；发布门禁见 EL-058。

## EL-058 发布物从未做过“安装版 + 真实联网”测试（P1，流程）

* **[事实]** V1 / rc2 / rc3 的联网测试（50-ID 门、来源探测）都在开发 venv 执行；安装循环只验证安装 / 升级 / 回滚 / 卸载与 GUI 能导入；rc3 交付截图使用脚本化来源（`tools/rc3_gui_screenshots.py` 明确“不联网”）。
* **[推断]** 只要有一次“安装后点一次测试来源”的冒烟，EL-057 在 rc2 时就会被发现。
* **建议**：每个候选包的发布证据必须包含：安装版 `ffcc-cli.cmd sources --test`（三个来源）+ 1 个番号的 `preview`，以及 GUI 中同样两步的截图；失败即不出包。

## EL-059 fc2db.net 图片改为 WebP / PNG，被 JPEG-only 策略拒收（P2）

* **[事实]** 诊断运行中 img.fc2db.net 的 40 次图片响应：WebP 26、PNG 4、JPEG 10（`91_image_requests.json`）；WebP / PNG 全部以 `content_type_mismatch` 被拒，
  javdb 一张以 `invalid_jpeg` 被拒；19 个可整理条目中 12 个因此“部分成功（thumb 下载失败）”，批量“补缺失”对这些条目每次都以“失败”结束。
* **[推断]** 这是来源侧的格式变化（2026-11-30 的 50-ID 诊断中 thumb 仍可写入），会持续存在。
* **建议**（Owner 裁决）：接受 PNG / WebP 并按实际格式保存，或在本地转换为 JPEG；保持现状则 L12 长期为 PARTIAL。

## EL-060 javdb 按出口 IP 配额返回 403；标题语言随之变化（P3，外部）

* **[事实]** 诊断主流程中 javdb 前 5 次成功，第 6 次起 403；重刮期间 8/8 为 403；专项探测 8/8 + 稳定性系列 5/6 为 403、最后 1 次成功。合计 35 次中 25 次 403。
  引擎熔断后主流程只对 20 个有效样本中的 6 个发出 javdb 请求（行为正确，没有反复请求）。
* **[事实]** FC2-3078940（fc2db_net 没有）整理时标题取自 javdb（日文）；重刮时 javdb 403，标题取自 av123 的 `/en/` 页面（英文），候选稿显示标题变化。
* **[推断]** 与 EL-008 同源；peach 项目亦记录 javdb 的 403 是按出口 IP 计的配额，不是机器人判定。
* **建议**：av123 英文标题降为最后兜底；javdb 默认停用（来源报告 §5）。

## EL-061 批量重刮的“完整”定义包含来源从不提供的文件（P3）

* **[事实]** 扫描 20 部已入库影片：“已完整 0；缺附属文件 20”——当前来源都不提供 poster / fanart，所以任何条目都不可能完整；每次“补缺失”都对全部条目联网；
  12 个条目因 EL-059 每次“失败”，6 个“未开始（来源没有提供所缺的资料）”。
* **建议**：完整性只按来源曾经提供过的角色计算，或记住“来源没有”的结论，避免重复联网与重复失败。

## EL-062 重试预览为空时，主表与导出只剩重试行（P3）

* **[事实]** 诊断运行整理后点“重试失败项”：4 个失败条目重新获取后仍无可整理条目；此时主表只显示这 4 行，“导出结果”也只导出 4 行；完整 30 行结果只在 `reports\result-*.json`。
* **建议**：重试预览没有可整理条目时恢复显示合并结果（R3-09 已对“预览失效”做过类似处理）。

## EL-063 CLI 遇到未预期异常时输出原始 traceback（P3）

* **[事实]** `ffcc-cli.cmd sources --test fc2db_net` 在 EL-057 条件下输出完整 Python traceback、退出码 1；GUI 对同一错误显示“测试未能完成（ModuleNotFoundError）”。
* **建议**：CLI 顶层捕获未预期异常，只显示类型与处理建议（与 GUI 一致），完整信息写日志。

## EL-064 批量重刮会在符合布局的用户自有目录中新建 NFO（Owner 知悉）

* **[事实]** 媒体库中预置的用户目录 `FC2-4174411\FC2-4174411.mp4`（整理时因“目标已存在”被正确阻塞）在批量“补缺失”中被视为已入库影片，新建了 `FC2-4174411.nfo`；
  用户的视频与笔记逐字节不变。符合“只创建缺失文件、不覆盖”的设计。
* **待 Owner 确认**：是否接受重刮写入非本软件整理的目录。

## EL-065 分段文件与“番号只在目录名中”（Owner 业务裁决）

* **[事实]**（Owner 追加格式 `<目录>\FC2PPV-<番号> <名字>\<杂信息>@FC2PPV-<番号>-<数字>.mp4`，7/7 符合预期）：单个分段文件被识别并按完整作品整理（`-1` / `-3` 后缀不进入目标名）；
  同一作品 `-1`、`-2` 同时存在时两者都“同号”阻塞；文件名没有番号、番号只在目录名时“未识别”。
* **影响**：用户只下载了第 1 段时会被当作完整作品入库，之后的第 2 段会因“目标已存在”阻塞。
* **待 Owner 裁决**：是否支持多分段（例如 `FC2-x-cd1` 命名）与“从上级目录名取番号”，可与 OD-4 一并处理。

## EL-066 候选来源的外部限制（外部，已登记、不绕过）

* **[事实]** fc2ppvdb.com 旧站 HTTP 526（源站停运，已迁往 fc2cmadb.com）；fc2ppv-db.com、JAVten 首页与查询均为 Cloudflare 挑战（403）；FC2 官方商品页在本网络重定向到 `fc2.com/ja/login.php`；
  fc2cmadb 匿名只对新作返回 200，旧作 404（参考插件记载为登录墙伪装）；PPVDataBank 覆盖 3/6；参考探测中 fc2cm.com 搜索无结果、fc2ppvdb.com 526；netflav 搜索为模糊匹配（只采用代码完全一致的记录）。
* 按任务卡要求：遇到登录墙 / 挑战页即停止，不使用浏览器、Cookie 或代理。

## EL-067 没有独立核验依据；单一上游（风险说明）

* **[事实]** fc2db_net、fc2cmadb、PPVDataBank、JavArchive 的标题与软件结果逐字相同（卖家原文）；av123、netflav 给出译本。唯一权威来源 FC2 官方商品页本环境不可达。
* **结论**：多个网站一致不能作为准确性证明；本轮“准确率”的含义是“与独立转载记录指向同一作品、番号与日期一致”。

## EL-068 本轮测试者错误（已更正）

1. 评分脚本假定结果报告 JSON 为 `rows`，实际为 `items`——报错后更正（未影响数据）。
2. 用字面相似度比较标题，把 netflav 的中文译名误判为不一致（12 条）——改为人工逐条语义核对（`41_title_semantic_review.json`），结论：全部为同一作品。
3. 来源探测未对 JavArchive 含非 ASCII 标题的文章地址编码，6 次请求未发出（`UnicodeEncodeError`）——更正后复测 7/7。
4. 未跟进详情页时从 JavArchive 搜索页提取，搜索页回显查询，使不存在的 FC2-9999991 看似“命中”——更正为只从详情页提取。
5. robots 判断把任意 User-agent 组的 `Disallow: /` 当作全站禁止，得出 6 个站点“禁止抓取”的错误结论——更正为只解析 `User-agent: *` 组，结论：没有站点对 `*` 全站禁止。
6. 后续探测脚本在 fc2cmadb 结构分析一步崩溃（把 `<script data-page="app">` 的属性当作 JSON），结果文件未写出——robots 与 JavArchive 结果由控制台原样重建并注明，fc2cmadb 单独重测 1 次。
7. 现有来源字段清单使用了不存在的字段名（发行日实际字段名不同），专项探测未统计日期——日期改以 GUI 运行生成的 NFO `premiered` 为准。
8. 字段汇总把番号截断为 10 个字符显示（如 `FC2-501268`），仅影响显示；番号核对单独计算、结果正确。

* **教训**：见 `LESSONS_LEARNED.md` 同名章节。

## EL-069 rc3 发布目录中有未登记的 `docs.zip`（P3）

* **[事实]** `ffcc-release\1.0.0rc3\FFCC-V1.0-Release\docs.zip`（501081 字节，2026-12-01 02:57，晚于构建 01:51）是 `docs\` 的压缩包，不在 `SHA256SUMS`（87 项）内，任何文档未提及。安装器不读取它，不影响安装。
* **建议**：记录其来源或移出发布目录，保持“发布目录 = 清单”。本轮未改动发布目录。


## RC4 真实生产缺陷专项整改登记（FFCC-RC4-LIVE-FIX-20261201，2026-12-01）

范围：Owner 合同 FFCC-RC4-LIVE-FIX-20261201（撤销 rc3 现场试用批准，状态 PARTIAL / RELEASE-BLOCKED，局部解除冻结，只授权合同列明的整改）。
提交：b05d227（整改）→ 1ef6587（独立审核修复，构建提交）→ 本登记所在的文档提交。EL-001..EL-069 全部保留；上方索引表的状态栏只追加 rc4 结论。

### EL-057 / EL-058 / EL-059 / EL-065 / EL-069 的处置与证据

* **EL-057**：`tools/build_v1_release.py` 从根依赖（`RUNTIME_ROOTS = httpx, pillow`）按 `Requires-Dist` + 环境标记（以构建解释器 = 随附运行时求值，
  排除 extra）计算闭包，按 RECORD 复制每个分发包的全部文件，写入 `vendor/FFCC_DEPENDENCIES.json`（版本、依赖、每个文件 SHA-256）；
  闭包成员必须全部在审核清单中（R4-10）。rc4 包：9 个分发包 / 294 个文件，含 typing_extensions 4.16.0。
* **EL-058**：`selfcheck`（runtime / dependencies / imports / local_http / network）；构建器出包前、`install.ps1` 安装时执行；
  构建后 `tools/rc4_release_gate.py` G1–G8 全部 PASS（`RC4_INSTALL_VERIFICATION_REPORT.md`），G7 证明缺 typing_extensions 的包被拒绝，
  G8 证明“来源不可达”与“程序不能联网”分别判定。
* **EL-059**：应用层 `imaging.ConvertingImageClient`（按字节识别格式；PNG / WebP 用 Pillow 12.3.0 解码后转 JPEG；损坏 / 超限 / 不支持明确报告）；
  P4 图片阶段（CLOSED）未改动，仍对转换结果做 JPEG 结构校验。真实复测：WebP 12、PNG 2 转换成功、JPEG 4 原样，失败 0；rc3 的 12 项部分成功全部变为成功。
* **EL-065**：番号后带分段 / 序号后缀的文件阻塞、源文件与字幕保留并提示人工处理（`workflow.segment_suffix`）；补充命名样本 7/7。
* **EL-069**：rc4 发布目录 = SHA256SUMS（G1，94 项；收尾后另含 `post-build/` 报告，仍全部在 SHA256SUMS 中）；额外的文档压缩包只放在 `1.0.0rc4\handoff\`。
  rc3 目录中的 `docs.zip` 不动（不得修改历史已验证发布目录）。

### EL-070 首选 Pillow 13.0.0，其 `PIL._typing` 在 CPython 3.14 上无法导入（我方选择错误，构建期发现）

* **[事实]** 第一次试构建的随附运行时自检 `imports` FAIL：`PIL._typing: ImportError: cannot import name '_IntegralLike' from 'numbers'`；
  开发 venv 中同样失败。该模块用 `__lazy_modules__`（3.15 的延迟导入语义）；Pillow 的其它模块只在 `TYPE_CHECKING` 下导入它，运行路径不受影响。
* **处置**：改用 Pillow 12.3.0（cp314 wheel；全部子模块可导入，只缺声明为 extra 的 olefile）；构建器固定审核版本。
* **教训**：“最新版”不等于“已在目标运行时验证”；全量导入扫描当场发现了它——这正是 EL-057 缺少的那类检查。

### EL-071 rc3 联网测试的文档提交没有跑 V-SCOPE 门（流程）

* **[事实]** b1e80b5 新增 `docs/review/METADATA_SOURCE_ASSESSMENT_20261201.md`，不在 V-SCOPE 允许清单中；rc4 第一次运行时
  `test_every_change_since_the_frozen_base_is_on_the_p6_allow_list` 与 `test_closed_scopes_have_zero_diff` 失败。
* **处置**：在 V-SCOPE 中按文件名逐个登记该报告（不放宽通配）。**教训**：文档提交同样要跑门禁。

### EL-072 rc3 测试隐含“javdb 默认启用”（测试方法）

* **[事实]** 全量回归 UTF-8 第 1 次：9349 通过 / 41 跳过 / 2 失败（`test_b01_settings_change_invalidates_the_preview`、
  `test_r3_09_retry_after_a_settings_change_is_refused`）；第 3 个同类测试（R3D-04）通过但已不再验证任何东西（独立审核 R4-01）。
* **处置**：三个测试改为翻转 javdb 的当前状态；产品未改。

### 独立审核（RC4_INDEPENDENT_REVIEW.md）

* 范围 b1e80b5..b05d227；结论 PASS WITH FINDINGS（0 P0 / P1；P2：R4-01..03；P3：R4-04..10）。全部 10 项已在 1ef6587 修复，处置见
  `RC4_INDEPENDENT_REVIEW_FINDINGS_CLOSURE.md`。按合同只做一次针对性审核，修复**未再次独立复核**（以测试、全量回归与构建后门禁 / 复测为依据）。

### 我方本轮的失败尝试（如实记录）

1. Pillow 13.0.0（EL-070）。
2. 构建器首版在自检失败时按 UTF-8 解码子进程输出（实际为代码页 936），失败信息乱码（与 EL-056 同类）——改为读取子进程写出的 UTF-8 JSON。
3. 门禁工具首版 `Gate.record` 参数名冲突（`ok`）导致崩溃；G6 首版要求“每个样本都有图片”，把“来源未提供”误判为失败——已改为
   “写出的每张图片都是可解码 JPEG 且至少一张”。两者都发生在对试验包的演练中，未影响正式结果。
4. rc4 测试中两个夹具错误（16 位灰度夹具用 `paste` 写入得到 12336 而不是 30000；假依赖清单的根依赖名不一致），测试先失败后更正；产品代码无误。
5. 命令行来源测试的证据第一次按控制台编码捕获成乱码，改为按字节捕获、UTF-8 / OEM 代码页解码（与 EL-056 相同的处理）。
6. **EL-073**：发布收尾工具首版把子目录中的 `amane-plugin/SHA256SUMS` 当作根清单排除，而且在写入根 SHA256SUMS 之后才核对，留下了半成品。
   处置：删除 `post-build/`，按构建器相同算法重写根 SHA256SUMS（94 项，与 BUILD_INFO.json 全部一致；BUILD_INFO 未被改动）；工具改为
   “先计算核对、再写入，失败撤销”，新增 `tests/app_rc4/test_rc4_finalize_release.py`；然后重新收尾。部署包与安装脚本始终未改动。

### 全量回归（构建提交 1ef6587）

* UTF-8 模式：9368 通过 / 41 跳过 / 0 失败（577 秒）；普通模式（GBK 区域设置）：9368 通过 / 41 跳过 / 0 失败（585 秒）。
  输出：`docs/acceptance/evidence/RC4_EVIDENCE/RC4_REGRESSION_*_1ef6587.txt`。


## RC6 整改登记（Owner 对 rc5 的反馈，2026-12-02）

Owner 的 rc5 真实批次：多分段整理成功（2/2、2/2、3/3），FC2-4824605 成功；剩 FC2-4825061 两个文件仍阻塞。Owner 提出三点：
① 这两个内容不同的文件按 `-1` / `-2` 区分整理；② 目录与文件名显示 `<番号> <标题>`；③ 目录中最好有封面 / 演员图片（EL-079 / EL-080 / EL-081）。

### 实现要点与过程中发现的问题（如实记录）

* 首版把标题放进规划后，**执行层的计划校验拒绝了带标题的计划**（`_check_layout` 固定为 `库根\<番号>`）：预览显示“执行前检查被拒绝”。
  原先估计只改规划即可，错了；只放宽这一条规则（目录名必须是 `<番号>` 或 `<番号> <标题>`，单一路径分量，影片 / NFO 名随之）。已有的 2155 个 CLOSED 测试全部通过。
* 改默认布局后，**24 个既有用例**因默认变了而失败（它们断言旧布局）：这些用例通过夹具明确使用旧布局（`name_with_title=False`），新布局另有 `tests/app_rc6`。
  两个用例的预期随 Owner 的新规则改变（同号无后缀、内容不同 → 整理为 `-1` / `-2`；批量重刮在整理时已复制出 poster.jpg）。
* 一个放错位置的提前 `continue`（没有字幕 / 分段的条目跳过了封面复制）在测试之前就被我自己发现并修正。
* 媒体库里已有旧布局目录时，带标题布局会产生第二个目录——由“已有目录”检查挡住（按番号扫描媒体库根目录，只列目录名）。
