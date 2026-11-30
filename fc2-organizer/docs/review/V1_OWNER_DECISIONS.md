# V1.0 Owner 决策事项（集中提交；Owner 合同 §11）

每项列出问题、证据、可选方案与推荐方案。签署方式：在“Owner 裁决”一栏填写选择与日期（或在任务中回复编号与选择）。未签署的事项不阻断开发；标注“阻断发布”的事项在签署前不得把候选标记为正式 V1.0。

| 编号 | 事项 | 证据 | 可选方案 | 推荐 | 阻断发布 | Owner 裁决 |
|---|---|---|---|---|---|---|
| OD-1 | GOV-R5R3-CRED 窄限定：`AmaneHostCredential.__init__` 入口检查点被致命异常命中时，调用方刚传入的 token 留在 traceback 构造帧中 | 原合同 L1831–1841、L6-31；R6.1 §5；G0 delta：RESOLVED | A 接受为 `ACCEPTED-LIMITATION`（凭据在每个 Amane 会话开始时构造一次（`engines._amane`，每次“获取元数据并预览”一次），窗口只是该构造调用的入口指令；应用不记录带局部变量的 traceback，D-CRED-1..3 有测试；V-FATAL 已动态复现该窗口且仅此一处，见 `P6_C1_V_FATAL_K1.json` 的 known_limitation_hits）；B 否决（P6 保持 BLOCKED，只能发布内置引擎模式） | A | **是** | 待签署 |
| OD-2 | M5 的 Authority 修订（“完整对象图”→“有限 TCB + 封闭静态策略 + 运行时枚举 + 动态覆盖”） | R6 §3.2、R6.1 §4、R6.2 §4；G0 / G0 delta | A 接受独立审核代理的结论；B 另行安排 Reviewer C 复核 | A（如需更高保证可选 B） | 否 | 待签署 |
| OD-3 | 缺 poster 时是否用 thumb 作为 poster（CLOSED P4 当前“无跨角色回退”） | EL-012：poster 0/50、thumb 30/50 | A 保持现状（只写 thumb.jpg）；B 允许回退（需修订 P4-C5 并补测试与复核） | A（V1.0 不改 CLOSED 语义；B 可作为 V1.1） | 否 | 待签署 |
| OD-4 | 是否把空格分隔的番号（`fc2ppv 1000002`）识别为 FC2 | EL-009 | A 保持冻结语法（安全失败，不移动）；B 放宽（需扩充回归集并评估误识别） | A | 否 | 待签署 |
| OD-5 | 新安装的默认元数据模式 | 规格书“宿主采用官方 Amane”；内置模式零配置可用 | A 默认内置引擎，Amane 模式在设置中启用；B 默认 Amane 模式 | A | 否 | 待签署 |
| OD-7 | HG-1 是否按原条款删除历史测试函数（当前为保守执行：只重绑上界、保留工作树断言） | EL-013；R6.3 §5 | A 维持保守执行；B 授权按原 HG-1 删除并由 P6 范围门承接 | A | 否 | 待签署 |
| OD-8 | CLOSED 范围内的两处历史遗留：P5_C2_HANDOFF.md 含 `TECHNICALLY ACCEPTED`，使 1 个 P5 测试在冻结基线即失败；GBK 区域设置下部分 CLOSED 测试需 UTF-8 模式 | EL-021（基线 4189b95 复现） | A 记录为 ACCEPTED-RESIDUAL，正式回归命令使用 `PYTHONUTF8=1`；B 授权一次 docs/test-only 修订（改 HANDOFF 措辞、测试显式指定 UTF-8 解码） | B（不涉及产品代码，消除长期噪声） | 否 | 待签署 |
| OD-6 | 生产试用（F25）：在 Owner 指定环境用真实媒体库做最终验收 | Owner 合同 F25 | — | 由 Owner 安排 | **是** | 待安排 |
| OD-9 | 设计变更签署：R6.3 §1（表 E 34→38 项，原合同 §20.4 与表 E 冲突的处置）与 R6.4 §1（import 白名单在 host_client 增加 `weakref.ref`，修复 G1-04） | G1 报告 G1-10、G1-04；R6.3 / R6.4 | A 签署两项（G1 首轮判定 R6.3 §1 为正当修正；G1 delta 判定 R6.4 的 weakref 修复正当、审计器范围澄清“有条件正当”，条件见 G1D-01 / OD-10）；B 否决并要求另行设计 | A | 是（设计权威变更） | 待签署 |
| OD-10 | 知情 / 接受登记局限 L6-40：致命异常若在事件循环回调中抛出并逃出事件循环（例如第二次 Ctrl+C 恰好落在某个回调里），调用方仍挂起的主任务（及其中在途的、带 Authorization 的请求）可经 asyncio 自身的调度器帧到达。这是 asyncio 的固有行为，不由本包的帧持有；本包对事件循环只做一次无参数的 `call_at`（静态门强制） | G1 delta G1D-01；`tests/amane_batch/expire_probe.py`；R6.4 §1 | A 接受为 ACCEPTED-LIMITATION（应用层：GUI / CLI 不打印也不保存带局部变量的 traceback；进程随后退出）；B 要求另行设计（无已知方案：需要改变调用方的事件循环） | A | 否（知情项；与 OD-1 一并签署） | 待签署 |
| OD-11 | FC2 Organizer 自身的许可证与版权声明（发布包目前只有第三方组件声明） | G3 delta2 G3D2-02 | A 由 Owner 指定许可证 / 版权文本，加入发布包；B 内部使用、不对外分发时不加 | 由 Owner 决定 | 否（对外分发前需要） | 待签署 |
