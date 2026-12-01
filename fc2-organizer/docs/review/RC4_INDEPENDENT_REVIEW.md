# FFCC 1.0.0rc4 独立审查报告（RC4_INDEPENDENT_REVIEW）

* 审查范围：`git diff b1e80b5..b05d227 -- fc2-organizer`（b1e80b5 = rc3 + 文档；b05d227 = rc4 修复提交）
* 合同：FFCC-RC4-LIVE-FIX-20261201，只审第 1–7 项（EL-057 / EL-058 / EL-059 / 来源裁决 / EL-065 / EL-069 / V-SCOPE）
* 审查日期：2026-12-01
* 审查者：独立审查（未参与 rc4 编码）；未修改任何产品代码，未提交、未推送；所有实验文件只写在 `review-scratch\`
* 检出：`C:\Users\ctgVD\.claude\jobs\0ed502ad\tmp\review-b05d227`（detached b05d227）
* 环境：Windows 11，开发 venv CPython 3.14.10，Pillow 12.3.0

## 执行的命令与结果

| # | 命令 / 实验 | 结果 |
|---|---|---|
| 1 | `PYTHONUTF8=1 python -m pytest -p no:cacheprovider -q tests/app_rc4 tests/app_rc3 tests/app_v1 tests/amane_batch/test_amane_batch_scope_gate.py` | **220 passed，2 failed**（见 R4-01） |
| 2 | 同上两个失败用例在 b1e80b5（`git archive` 导出到 scratch）上单独运行 | 2 passed（证明是 rc4 引入的回归） |
| 3 | 全量 `tests/`（部分）+ `tests/amane_batch` 全部 + `amane_compat` locator 重跑 | 1014 passed 后 1 个环境偶发失败（重跑 93 passed）；amane_batch 276 passed；见文末“全量测试” |
| 4 | 试构建：清除 PYTHON* 环境变量后 `python tools/build_v1_release.py --out review-scratch\build --allow-dirty --app-only` | 成功；包 `FFCC-1.0.0rc4-win-x64.zip` SHA-256 `c2ab16b9…a3a5`；commit b05d227，dirty=false；构建内自检 runtime/dependencies/imports/local_http 全 PASS |
| 5 | 解包并检查 `vendor/FFCC_DEPENDENCIES.json`（`exp2.py`） | 9 个分发包：anyio 4.15.1、certifi 2026.11.20、h11 0.16.0、httpcore 1.0.9、httpx 0.27.2、idna 3.20、pillow 12.3.0、sniffio 1.3.1、typing_extensions 4.16.0；294 个文件；`python314._pth` = `Lib / DLLs / ..\vendor / ..\app` |
| 6 | 红孪生（`exp3.py`，在解包副本上用随附运行时执行 `-B -m fc2_organizer_app selfcheck`） | 见下表 |
| 7 | 图片转换边界实验（`exp4.py`、`exp6.py`） | 见 R4-06 / R4-07 / R4-08 |
| 8 | 代理环境下的 local_http（`exp7.py`） | 见 R4-02 |
| 9 | 分段后缀正则实验（`exp1.py`，44 个文件名） | 见 R4-03 |

红孪生结果（实验 6）：

| 孪生 | runtime | dependencies | imports | local_http | 退出码 / 总结论 |
|---|---|---|---|---|---|
| baseline（未改动） | PASS | PASS | PASS（221 模块，允许 9 个可选缺失） | PASS | 0 / 通过 |
| 删 `vendor/typing_extensions.py`（= EL-057 / 门禁 G7） | PASS | **FAIL** | **FAIL** | **FAIL** | 1 / 未通过 |
| 删 typing_extensions 并同时从清单中删除（模拟“闭包计算漏算”） | PASS | PASS | **FAIL** | **FAIL** | 1 / 未通过 |
| 删 anyio 并同时从清单中删除（模拟闭包漏算一个“别处声明为可选”的包） | FAIL（矩阵） | PASS | **PASS（容忍 `httpcore._backends.anyio`）** | FAIL | 1 / 未通过（见 R4-04） |
| 删清单文件 `FFCC_DEPENDENCIES.json` | PASS | SKIP | SKIP | PASS | **0 / 通过**（见 R4-05） |
| 删清单 + 删 typing_extensions | PASS | SKIP | SKIP | FAIL | 1 / 未通过 |
| 删 `PIL/_webp*.pyd` | PASS | FAIL | PASS | FAIL | 1 / 未通过 |

未运行：`selfcheck --network`、`tools/rc4_release_gate.py`（需要真实安装与真实联网、会下载真实来源图片；本次按约束不访问元数据来源、不下载图片）。

## 结论

**PASS WITH FINDINGS**（无 P0 / P1）。

EL-057 的根因修复是实在的：依赖闭包由 `Requires-Dist` + 环境标记自动计算，typing_extensions 已随包，按 RECORD 复制并逐文件哈希；
“删掉 typing_extensions”的红孪生被 dependencies / imports / local_http 三项同时拒绝，即使清单本身漏算（模拟构建器缺陷）也会被
imports 与 local_http 拒绝。核心包 `src/fc2_metadata_core`、`src/fc2_organizer` 零 diff。

但交付前建议至少处理 R4-01（测试套件因 rc4 变红）、R4-02（代理环境下安装自检误判并中止安装）、R4-03（常见日文标题被误判为分段而阻塞）。

## 发现

| ID | 级别 | 位置 | 缺陷 | 具体失败场景 | 证据 | 建议修复 |
|---|---|---|---|---|---|---|
| R4-01 | P2 | `settings.py:65-72`（javdb 默认关闭）× `tests/app_rc3/test_rc3_gui_flows.py:77`、`tests/app_rc3/test_rc3_review_fixes.py:196`、`tests/app_rc3/test_rc3_delta_fixes.py:109` | rc4 把 javdb 改为默认关闭后，三个 rc3 回归用例用“关闭 javdb”来制造“设置已改变”，现在这一步是空操作：两个用例失败，第三个**空转通过**；B01（设置变化使预览失效）、R3-09（设置变化后拒绝重试）、R3D-04（设置变化后字幕重试照常）三条保护在 rc4 上都不再被测试覆盖 | `pytest tests/app_rc3` 2 failed：`test_b01_settings_change_invalidates_the_preview`（`assert not enabled(app, "organize")`）、`test_r3_09_retry_after_a_settings_change_is_refused`（`assert not app.busy`）；`test_r3d_04_subtitle_retry_is_offered_even_after_a_settings_change` 仍 PASS，但设置并未改变，断言不再证明任何东西。产品逻辑本身未见退化，但测试套件为红 | 实验 1：220 passed / 2 failed；实验 2：两个失败用例在 b1e80b5 上 2 passed；三处切换代码相同（`enabled=s.source_id != "javdb"`） | 三个用例改为切换一个仍会改变 `settings_key` 的设置（例如切换 av123 或改 `base_url`），并断言切换前后 `settings_key` 不同，防止再变成空操作 |
| R4-02 | P2 | `selfcheck.py:243-245`（`HttpxTransport(timeout_seconds=10.0)` 访问 `http://127.0.0.1:<port>`）；`packaging/install.ps1:97-100`；`docs/user/USER_GUIDE.zh-CN.md`（“local_http 失败 = 安装包不完整”） | 本机受控 HTTP 测试使用的生产传输 `trust_env=True`，会读取 `HTTP_PROXY` / `ALL_PROXY` 和 Windows 注册表系统代理；httpx 不自动绕过回环地址，也不读 `ProxyOverride`。于是“程序能否联网”的判定掺入了用户代理环境 | 用户设置了到不了本机回环的代理（远程 / 公司代理、拒绝 loopback 目的地的代理）或 SOCKS 代理环境变量：安装时 `selfcheck` 的 local_http FAIL → `install.ps1` 抛出“新版本完整自检失败”并回滚，用户无法安装 rc4；文档又指示“安装包不完整，请重新安装”，误导排查 | 实验 8：`HTTP_PROXY=http://127.0.0.1:9` → local_http FAIL（`HttpConnectionError: All connection attempts failed`），退出码 1；加 `NO_PROXY=127.0.0.1` → PASS；`ALL_PROXY=socks5://…` → FAIL（`ImportError … socksio`） | 回环测试显式绕过代理：`HttpxTransport(..., transport=httpx.AsyncHTTPTransport())`（传入 transport 时 httpx 不再挂载环境代理），仍走生产 `HttpxTransport` 的读取 / 解析逻辑；代理相关问题放到 `network` 项报告（并在 network 中写明检测到的代理设置） |
| R4-03 | P2 | `workflow.py:124-126` `_SEGMENT_AFTER_NUMBER_RE` | 前瞻 `(?![0-9A-Za-z])` 只排除 ASCII 字母数字；番号后以“空格 + 1–2 位数字 + 日文 / 中文”开头的常见标题被判为分段后缀；`2.5次元`、`1.5h` 也被判中 | `FC2-PPV-1234567 18歳の女子大生.mp4` → 后缀 `18`，阻塞不整理；同样被阻塞：`20歳.mp4`、`2人目`、`10代`、`1日目`、`2時間`、`2.5次元`、`1.5h`、`_19さい`、`01 素人`。rc3 会正常整理这些文件，属于常见命名的退化（无数据丢失：源文件保留，需人工改名） | 实验 9（`exp1.py` 输出）；rc4 测试的“常见命名”参数表里没有“数字开头的日文标题” | 前瞻改为 Unicode 感知并排除小数：`(?![^\W_])(?![.,]\d)`，或要求数字后面是结尾 / 分隔符 / 右括号（`(?=$|[\s._\-)\]])` 且其后不是 CJK 字符）；补充 `18歳`、`2人目`、`2.5次元` 等反例测试 |
| R4-04 | P3 | `selfcheck.py:133-137, 170-175`（`_optional_names` / `_sweep`） | 导入扫描的“可选依赖容忍”是所有分发包 `optional` 名单的全局并集，不区分是哪个包声明的，也不排除在别处是**必需**依赖的名字。当前并集含 `anyio`（httpcore 的 `asyncio` extra），而 anyio 是 httpx 的必需依赖 | 若将来构建器闭包漏算 anyio（或类似“A 必需、B 可选”的包），imports 项把 `httpcore._backends.anyio: ModuleNotFoundError anyio` 当作“允许”，imports 仍 PASS；本次只是靠 runtime 矩阵与 local_http 碰巧兜住。导入扫描作为“发现 EL-057 类缺陷”的通用安全网存在缺口 | 实验 6：删 anyio 并从清单删除 → imports PASS，细节含“允许：httpcore._backends.anyio（可选依赖 anyio 未随附）” | 只对声明该 extra 的分发包自己的模块容忍；名字出现在任一分发包 `requires` 或闭包中则不容忍；可选容忍名单改为显式审核过的白名单（olefile、trio、h2、socksio …） |
| R4-05 | P3 | `selfcheck.py:97-100, 140-143, 343` | 依赖清单缺失时 dependencies / imports 判 SKIP，总结论按 `ok is not False` 计为通过。安装包中清单丢失（构建缺陷、文件被删 / 被杀毒隔离）时，安装自检与用户自检都会“通过”，不会做导入扫描 | 删掉安装副本中的 `vendor/FFCC_DEPENDENCIES.json` → `selfcheck` 退出码 0、“自检结论：通过”；`install.ps1` 只看退出码，会接受这个安装。（门禁 G5 要求全部 PASS，能拦住；安装时与用户侧不能） | 实验 6 “删清单文件”行 | 以运行时位置判断是否为安装包（如 `sys.executable` 同级存在 `python314._pth` 或上级有 `VERSION.json`）；安装包中缺清单判 FAIL；或 `install.ps1` 用 `--json` 并要求 dependencies 与 imports 均为 PASS |
| R4-06 | P3 | `imaging.py:133-148, 188-195, 238-264` | 失败原因按 URL 存在进程级字典中，只在同一 URL 之后某次 200 响应被处理时清除；非 200、超时、连接错误等路径不更新记录 | 同一会话（GUI 长时间运行、重试、批量重刮）中，某 URL 第一次返回损坏 WebP，之后再次请求返回 HTTP 404 / 超时：报告“缺口”显示“WebP 图片已损坏或无法解码”，而不是“服务器返回 HTTP 404”，原因错误 | 实验 7（`exp4.py` stale 场景）：第二次 404 后 `failure_note` 仍为 `('corrupt','webp')`，`failure_text` 输出“WebP 图片已损坏或无法解码，未生成文件” | 在 `get()` 开头先清除该 URL 的记录（或用 try/finally 在任何非转换失败路径清除）；更稳妥的做法是按（运行、角色、候选序号）记录而不是全局按 URL |
| R4-07 | P3 | `imaging.py:37-38, 256`；`settings.py` `MAX_IN_FLIGHT_ITEMS = 64` | 像素上限 4000 万相对封面（通常 < 400 万）过宽，且转换并发不受限（`asyncio.to_thread` 默认线程池，条目并发默认 4、最多 64）。一个 150 KB 的 PNG 即可让单次转换峰值占用约 0.5 GB | 异常来源 / 被篡改的图片地址返回 6300×6300 的透明 PNG：单次转换峰值工作集从 35 MiB 升到 528 MiB；默认 4 个条目同时转换约 2 GB，用户把并发调到 64 时更高，可能导致内存不足 | 实验 7（`exp6.py`）：154 175 字节 PNG，转换前峰值 35 MiB，转换后峰值 528 MiB | 像素上限降到约 1600 万；用全局信号量把转换并发限制为 1–2；可对超大图先 `Image.draft` / `reduce` |
| R4-08 | P3 | `imaging.py:113-123` `_flatten` | 16 位灰度 PNG（mode `I;16` / `I`）直接 `convert("RGB")`，Pillow 按截断而不是缩放处理，结果几乎全白，却作为成功写出 | 一张合法的 16 位灰度封面（值 30000 ≈ 46% 灰）转换后像素为 (255,255,255)，报告为成功 | 实验 7：`I;16 mid-grey 30000 -> JPEG pixel (255, 255, 255)` | `I;16` / `I` 先按 1/256 缩放到 `L` 再转 RGB；或对这些模式判 `unsupported` 并如实报告 |
| R4-09 | P3 | `tools/rc4_release_gate.py:113-115` | G2“历史发布目录未被改动”在没有传 `--history` 时 `all([]) == True`，记为 PASS；`rc4_finalize_release.py` 也接受 | 门禁运行者忘记传 `--history` 时，G2 显示 PASS，但实际什么都没核对 | 代码阅读（`history = {}` → `all(...)` 为 True） | 没有 `--history` 时 G2 记 FAIL（或 SKIP，并让收尾工具要求 G1..G8 全部为 PASS 且 id 齐全） |
| R4-10 | P3 | `tools/build_v1_release.py:39-41, 175-180` | “固定已审核版本”只覆盖 `VERIFIED_MATRIX` + typing_extensions + pillow；闭包中的 certifi、idna 没有固定版本，闭包里将来新增的分发包也不会被拒绝 | 在另一台构建机上 certifi / idna 版本不同，构建照样通过，发布物中的版本与审核 / 测试时不一致（本次构建为 certifi 2026.11.20、idna 3.20） | 代码阅读 + 实验 5 的清单 | 把闭包全部成员写入审核版本表；闭包中出现未审核的分发包或缺少审核表中的包都拒绝构建 |

## 各合同项结论

### 1. EL-057（P0）依赖闭包 —— 通过

* 检查：`dependency_closure` 从 `RUNTIME_ROOTS=("httpx","pillow")` 出发，按 `Requires-Dist` 递归；环境标记用构建解释器求值（`main()` 强制 3.14.10 = 随附运行时）；`extra` 标记的依赖不随附、记为 optional；版本约束不满足即拒绝构建；按 RECORD 复制（跳过 `..`、`__pycache__`、`.pyc`、RECORD/INSTALLER/REQUESTED/direct_url.json）；清单含每个文件的 SHA-256。
* 实测构建：9 个分发包，typing_extensions 4.16.0 在包内（anyio `typing_extensions>=4.16.0; python_version < "3.15"`）；pillow 12.3.0 无运行时必需依赖；`python314._pth` 只加载随附目录，不依赖开发环境；不需要安装后下载。
* 红孪生：删 typing_extensions → 三项 FAIL；即使清单同时漏记也被 imports 与 local_http 拒绝。
* 残留：R4-10（certifi / idna 未固定版本）。

### 2. EL-058 发布验收机制 —— 基本有效，有缺口

* “GUI 能启动”不再被当作成功：安装脚本在原有导入检查后增加完整自检；构建器在出包前用随附运行时跑完整自检；门禁 G3–G8 用发布包安装后验证，G6 用合成文件做真实整理并解码产出的 JPEG；G7 是 EL-057 的反向对照。
* 实测：EL-057 类缺陷（删 typing_extensions、或清单漏记 typing_extensions）都会被拒绝。
* 判定分离：`local_http`（本机）与 `network`（真实来源）分开；`network` 在“能连上但没有可用数据”与“连不上任何来源”之间区分。缺口：R4-02（代理设置让 local_http 误判，安装被中止，文档误导为“安装包不完整”）；local_http 只测明文 HTTP，TLS 握手层面的程序缺陷会被归为“网络 / 来源问题”（SSL 上下文与 certifi 的加载在 `HttpxTransport` 构造时已被执行，风险较低，记为观察）。
* 其它缺口：R4-04（导入扫描可选容忍过宽）、R4-05（缺清单时自检放行）、R4-09（G2 空跑为 PASS）。
* `rc4_finalize_release.py`：校验门禁全部 PASS、发布包哈希与门禁结果和 BUILD_INFO 一致、发布目录与 SHA256SUMS 完全一致后才增加文件并重写 SHA256SUMS，且核对原有条目哈希不变，逻辑正确。

### 3. EL-059 JPEG / PNG / WebP —— 通过（有 P3）

* 按文件头识别格式，不看扩展名、不信任声明；JPEG 原样透传（仅更正声明）；PNG / WebP 用 `Image.open(..., formats=[对应格式])` 限定解码器，解码前检查宽高与像素，完整 `load()`，再编码 JPEG；转换在工作线程中；转换结果受 `max_bytes` 约束；失败时返回原字节并清空声明，由 P4 以 `invalid_jpeg` 拒收，不会产生伪成功；非图片声明不转换。
* 实测：截断的 PNG / WebP（有损与无损）、PNG IDAT 单字节翻转 → `corrupt`；动画 WebP / APNG 取第一帧；P/LA/1 模式正常。
* 图片角色替代规则未改（包装只处理单个响应，P4 仍逐角色按候选顺序取图）。Pillow 随包，无付费服务。
* 观察：有损 WebP 数据中间单字节翻转可以“成功”解码出带瑕疵的图（VP8 无校验；与 JPEG 透传性质相同，不记为缺陷）。
* 发现：R4-06（原因记录过期）、R4-07（像素上限与并发）、R4-08（16 位灰度）。

### 4. 来源裁决 —— 通过

* javdb 只在没有保存来源配置时默认关闭（`_default_sources`）；`from_json` 原样读取已保存的 `sources`，不改写文件（有测试）；适配器与人工启用保留。
* `title_priority` 只作为 `field_priority={"title": ...}` 传入，Core 按启用来源裁剪；测试断言 `release` 等其它字段的优先级不变。Amane 模式不受影响（该裁决只作用于内置引擎）。
* 副作用：R4-01（rc3 回归用例因默认值变化失败）。

### 5. EL-065 分段 / 序号后缀 —— 保护有效，但误判过宽

* 被判为分段的条目在预览、执行、重试合并、报告、GUI 选择、CLI 计数中都被排除（`excluded_indices` 统一）；源文件与字幕不动（有测试）；同号两段由 P4 的“同批同目标”阻塞，不会互相覆盖。
* 列出的技术性附加信息（`-1080p`、`(720p)`、`[1920x1080]`、`-HD`、`-C`、`.uncensored`、年份、`_60fps`、`4K`）均不误判（实验 9 复核）。
* 发现：R4-03（数字开头的日文 / 中文标题被误判阻塞）。
* 观察（漏判，无数据丢失风险）：全角 `（1）`、`- Copy (2)`、`-A` / `-B`、`第2部`、`前編`、`①` 不被识别为分段；它们按完整作品处理，同批同号由 P4 阻塞，跨批时目标已存在由 P4 既有规则处理（未在本次单独复现）。

### 6. EL-069 发布目录 —— 通过

* 构建器在生成 BUILD_INFO 后对发布目录中全部文件生成 SHA256SUMS（含 BUILD_INFO 本身），工作目录 `_build` 在发布目录之外并在结束时删除。试构建发布目录只有 7 个文件（app-only 模式），全部在 SHA256SUMS 中。
* G1 校验“无清单外文件 / 无缺失 / 哈希一致”；收尾工具要求发布目录先与 SHA256SUMS 完全一致。

### 7. V-SCOPE —— 通过

* `git diff --stat b1e80b5..b05d227 -- src/fc2_metadata_core src/fc2_organizer src/fc2_amane_batch` 为空：核心包零 diff。
* rc4 新增面只登记 `tests/app_rc4/.+`、`tools/rc4_(release_gate|finalize_release)\.py`、`docs/review/RC4_.+`、`docs/acceptance/evidence/RC4_EVIDENCE/.+` 与一个具体的评估报告文件；新增红孪生用例断言其它 rc4 名称、核心文件仍受限。scope gate 测试全部通过。

## 未能验证的内容

* 未运行 `selfcheck --network` 与 `tools/rc4_release_gate.py`（G3–G8 需要真实安装、真实联网并下载真实来源封面；本次按约束不访问元数据来源、不下载 / 打开成人图片）。因此 G5 / G6 / G8 的实际判定只做了代码审查，G7 的机制用解包副本等价复现。
* 未用注册表系统代理复现 R4-02（避免改动本机系统设置）；用环境变量代理复现，httpx 对两者的处理相同（`urllib.request.getproxies()`）。
* 只测核心包（零 diff）的测试目录没有全部重跑（见下一节）。

## 全量测试

* 全量 `tests/`（`-x`，去掉 R4-01 的 2 个用例）跑到 1015 个用例时停在 `tests/amane_compat/test_amane_compat_locator.py::test_e31_case_matches_the_frozen_expectation[main-j_mixed_submodule_other_archive]`：
  子进程退出码 3221225794（0xC0000142，DLL 初始化失败；当时另一个 pytest 进程在并行运行）。单独重跑该文件 **93 passed**，判为环境偶发，与 rc4 无关（该目录不导入应用层，核心包零 diff）。
* 之后停止全量运行（预计超过 1 小时），改为按影响面补跑：导入应用层的测试只在 `app_v1`、`app_rc3`、`app_rc4` 与 `amane_batch` 的一个文件中；
  `tests/amane_batch` 全部 **276 passed**；`app_*` 见实验 1。其余目录（unit / contract / phase4_acceptance / amane_adapter / amane_compat）只测零 diff 的核心包，未全部重跑。

## 实验脚本

`review-scratch\exp1.py`（依赖元数据 + 分段正则）、`exp2.py`（发布物 / 清单）、`exp3.py`（红孪生）、`exp4.py` / `exp6.py`（图片转换边界与内存）、`exp7.py`（代理）；
输出：`pytest_rc4.txt`、`twins_out.txt`、`build_log.txt`、`pytest_full.txt`。
