# FC2 Organizer V1.0 兼容矩阵

状态定义（合同 D4）：**SUPPORTED** 已获得充分验证；**UNVERIFIED** 尚未验证；**UNSUPPORTED** 明确不支持；**BLOCKED** 存在当前无法消除的验证阻塞。
未经验证的组合一律不列为 SUPPORTED。日期：2026-11-30；rc3 更新：2026-12-01（见第 5 节）。

## 1. 软件运行环境

| 项 | 状态 | 依据 |
|---|---|---|
| Windows 11 Pro x64（10.0.26300） | SUPPORTED | 真实安装 / 升级 / 卸载循环（Windows PowerShell 5.1；`docs/acceptance/evidence/PHASE8_INSTALL_CYCLE_RC2_20261130.jsonl`（rc2，20/20，提交 a527ae5；rc1 的 16 步证据保留为历史））；Phase 7 文件安全证据；GUI 启动 / 退出 |
| Windows 10 x64 | UNVERIFIED | 没有验证环境 |
| Windows ARM64 / 32 位 | UNSUPPORTED | 部署包只含 x64 运行时 |
| macOS / Linux | UNSUPPORTED（部署包）| 只提供 Windows 部署包；源码形态未验证 |
| 随附运行时 CPython 3.14.10 | SUPPORTED | 唯一受支持的运行时；启动时精确检查 3.14.10，不一致拒绝运行（`runtime_check.py`） |
| 其他 Python 版本（含 3.14 其他补丁版本） | UNSUPPORTED | 启动检查拒绝；P6 的致命异常 / 取消结论只对已验证版本成立（L6-39） |
| 依赖 httpx 0.27.2 / httpcore 1.0.9 / anyio 4.15.1 / h11 0.16.0 / sniffio 1.3.1 | SUPPORTED（固定） | 启动时逐个核对，不一致拒绝运行 |
| 依赖闭包（rc4）：上列 + certifi / idna / typing_extensions 4.16.0 / Pillow 12.3.0 | SUPPORTED（固定） | 构建时按 Requires-Dist 计算；安装与 `selfcheck` 按 `vendor/FFCC_DEPENDENCIES.json` 核对版本与每个文件的 SHA-256 |

## 2. 文件系统

| 项 | 状态 | 依据 |
|---|---|---|
| 本地 NTFS，同盘整理 | SUPPORTED | 真实文件系统测试 |
| 跨盘整理（复制 → 校验 → 删源） | SUPPORTED | 本机回环 SMB 共享（真实 EXDEV）|
| 网络共享（真实 NAS / 远程 SMB） | UNVERIFIED | 只验证了本机回环共享 |
| 磁盘空间不足 / 网络目录中断（真实触发） | BLOCKED | 需要管理员创建小卷 / 停止共享；执行器行为由 P4 errno 注入测试覆盖 |
| `LongPathsEnabled = 0` | SUPPORTED | 超长条目被排除并说明原因 |
| `LongPathsEnabled = 1` | UNVERIFIED | 未在开启长路径的系统上验证 |
| FAT32 / exFAT 目标 | UNVERIFIED | — |

## 3. Amane（可选的元数据宿主）

| 坐标 | Amane | 形态 | 来源插件（P5） | 批量集成（P6） |
|---|---|---|---|---|
| SC-01 | v0.15.0 | 官方 Windows x64 冻结桌面版 | SUPPORTED（19/19） | UNVERIFIED |
| SC-02 | v0.18.0 | 官方 Windows x64 冻结桌面版 | SUPPORTED（19/19） | UNVERIFIED |
| SC-03 | v0.15.0 | 源码宿主，Windows x64 | SUPPORTED（19/19） | SUPPORTED（V-HOST：两宿主合计 43 项全部通过，见 `P6_C1_HOST_MATRIX.json`） |
| SC-04 | v0.18.0 | 源码宿主，Windows x64 | SUPPORTED（19/19） | SUPPORTED（同上） |
| SC-05 | main | 源码 | IDENTICAL_TO_STABLE（= v0.18.0） | — |
| SC-06 | v0.16.1 / v0.17.0 | 源码 | UNVERIFIED | UNVERIFIED |
| SC-07..09 | v0.15.0 / v0.18.0 | macOS 桌面 / Linux 源码 / Docker | UNVERIFIED | UNVERIFIED |
| 其他版本 | — | — | UNVERIFIED | UNVERIFIED |

Amane 模式的已知前提：Amane 中 FC2 内容路由只配置 `ffcc.fc2-metadata` 一个来源（L6-01）；非本机地址只支持 https（L6-02）。

## 4. 元数据来源（内置模式；冻结 50-ID 回归集正式 primary 运行，2026-11-30T19:41Z，代码提交 8bc0137）

证据：`docs/acceptance/evidence/PHASE8_RC1_50ID/PHASE3_50_ID_GATE_PRIMARY_20261130T194156Z.json`（工作区干净、集合文件未改动；一次 primary）。
rc2 的元数据引擎（Core，CLOSED）与 8bc0137 相同，零 diff。

| 来源 | 状态 | 实测（50 个 ID 中最终状态为 success 的个数） |
|---|---|---|
| `av123` | SUPPORTED（可用） | 44（not_found 6） |
| `fc2db_net` | SUPPORTED（可用） | 28（not_found 22） |
| `javdb` | BLOCKED | 5（blocked 45：站点访问控制；不绕过）。默认仍启用（失败不影响其它来源），可在设置中停用 |
| 多来源合计 | 49/50（98%）≥ 90% | 同上证据；未覆盖：FC2-4493606（三个来源均无结果） |
| 封面大图（poster） | 0/50 | 当前可用来源不提供；缩略图 30/50（是否以缩略图代替封面：Owner 决定 OD-3） |

## 5. rc3 更新（2026-12-01，1.0.0rc3）

| 项 | 状态 | 依据 |
|---|---|---|
| Windows 11 Pro x64 安装 / 升级（rc2 → rc3）/ 卸载 | SUPPORTED（20/20） | `RC3_EVIDENCE/RC3_INSTALL_CYCLE.jsonl`：真实 rc2 发布物安装 → 篡改拒绝 → 失败恢复 → 升级到 rc3（配置与媒体哈希不变）→ 卸载；Windows PowerShell 5.1.26100；第 1 次 19/20 为验证工具解码问题（EL-056） |
| 大目录（> 2000 个媒体文件） | SUPPORTED（分批） | 合成 5000 个文件分 5 批完成（`RC3_SCALE_BENCH.jsonl`）；rc2 对同一目录整批失败 |
| 已入库媒体库的批量重刮（仅补缺失 / 候选稿） | SUPPORTED（合成媒体库） | `tests/app_rc3/test_rc3_rescrape.py`；真实媒体库：UNVERIFIED（F25） |
| 多实例（同一目录同时两个窗口 / 命令） | SUPPORTED（互斥） | 操作系统字节锁；第二个写入者被拒绝并说明原因 |
| Amane token 磁盘保存 | Windows：DPAPI（当前用户）；其它系统：明文 | 旧明文自动迁移；配置目录复制到其它账户 / 电脑后需重新保存 |
| 高 DPI 显示 | SUPPORTED（系统缩放） | 应用为 DPI 不感知（与 rc2 相同），由 Windows 缩放；本机 200% 实测截图见交付目录 |
| 真实来源（一次性低频探测，2026-12-01 00:41） | 观察值 | fc2db_net 可正常访问；javdb 可正常访问（与 2026-11-30 的 45/50 BLOCKED 不同：外部状态变化）；av123 可访问但无该测试作品 |
| 冻结 50-ID 回归集 | 沿用 rc2（98%） | rc3 未修改来源 / 解析 / 聚合代码（Core 零 diff），按合同 D03 不要求重跑；98% 是 rc2 的历史真实基线 |
| 磁盘写满 / 网络中断真实触发、无 Python 的全新虚拟机、Windows 10 | BLOCKED / UNVERIFIED（不变） | 本机无管理员权限，无其它系统环境 |

## 6. rc4 更新（2026-12-01，1.0.0rc4）

| 项 | 状态 | 依据 |
|---|---|---|
| rc2 / rc3 安装版联网 | **不可用**（EL-057） | 发布包缺 typing_extensions；rc4 修复 |
| rc4 安装版联网（安装包自带运行时，隔离开发环境） | 见 `RC4_INSTALL_VERIFICATION_REPORT.md` / `RC4_LIVE_PRODUCTION_TEST_REPORT.md` | 构建后用实际发布包执行（发布门禁 G1–G8 + 真实联网生产复测） |
| 图片格式 | JPEG / PNG / WebP SUPPORTED；GIF / AVIF / 其它 UNSUPPORTED（明确报告） | `tests/app_rc4/test_rc4_imaging.py`（合成图片）+ 真实联网复测 |
| 来源默认值 | fc2db_net 启用（主要）、av123 启用（补充，英文标题仅作回退）、javdb 关闭 | Owner 合同 FFCC-RC4-LIVE-FIX-20261201 §6；`RC4_SOURCE_DECISION_RECORD.md` |
| 分段 / 序号后缀文件 | BLOCKED（安全保护，不整理） | 合同 §7；多分段整理 UNSUPPORTED |
