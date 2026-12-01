# FFCC 1.0.0rc4 来源使用裁决记录

* 依据：Owner 合同 **FFCC-RC4-LIVE-FIX-20261201** §6（来源管理裁决）；背景证据：`RC3_LIVE_NETWORK_TEST_REPORT_20261201.md`、
  `METADATA_SOURCE_ASSESSMENT_20261201.md`（rc3 真实联网生产测试与来源专项评估，2026-12-01）。
* 记录日期：2026-12-01。本记录只登记 Owner 的裁决及其在 rc4 中的实现方式，不新增裁决。

## 1. 裁决与实现

| 来源 | Owner 裁决 | rc4 实现 | 位置 |
|---|---|---|---|
| `fc2db_net` | 默认启用，保持主要来源地位 | 默认启用；默认来源顺序第一（标题、演员、片商、标签、图片的首选来源） | `settings._default_sources`；Core `DEFAULT_SOURCE_ORDER`（未改动） |
| `av123` | 默认启用，作为补充来源；标题优先保留可靠的原始标题，英文标题仅作补充或缺失时的回退；不得影响其它字段的正常聚合 | 默认启用；**只对 `title` 字段**设置优先级：无论来源顺序如何，`av123` 排在最后（其它已启用来源都没有标题时才使用其英文标题）；其它字段（日期、时长、标签、外部编号……）仍按来源顺序聚合 | `settings.title_priority` + `engines._builtin`（`AggregationConfig.create(field_priority={"title": ...})`，Core 公开配置能力，Core 零 diff） |
| `javdb` | 默认关闭；保留适配器及人工启用能力；现有用户配置不得被静默覆盖；保留限流、熔断及失败隔离 | 只改变“没有保存过来源设置”时的默认值（`enabled=False`）；已保存的 `settings.json`（包括 `javdb` 为启用）原样读取，读取不改写文件；设置界面 / `ffcc-cli.cmd config --enable javdb` 仍可启用；适配器、资源控制与熔断代码未改动 | `settings.DEFAULT_DISABLED_SOURCES`；`packaging/config-template/settings.example.json` |
| 其它候选来源（fc2cmadb、JavArchive、FC2PPV-DB、JAVten、PPVDataBank、FC2 官方等） | 暂不新增；不继续重复的访问限制测试；保留评估报告供未来研究；不绕过访问控制；不复制未经许可证审查的第三方代码 | 未新增适配器；rc4 期间未对候选来源发出任何请求；`METADATA_SOURCE_ASSESSMENT_20261201.md` 随发布物保留 | — |

## 1a. rc5 变更（2026-12-01，Owner 真实批次反馈后指示“必须让刮削器可以执行任务”）

| 来源 | rc5 处理 | 依据 |
|---|---|---|
| `fc2db_net` | 不变（默认启用、主要来源）。对部分网络返回 Cloudflare 验证页“One moment, please...”时判为**访问受限**（不绕过），不再误报为解析失败 | Owner 网络实测：每次返回验证页；A 机同时段多数请求返回正常页面 |
| `ppvdatabank`（新增，默认启用） | 卖家日文原文、发售日、时长、卖家、缩略图；标题优先级第二 | 无登录、无验证页；robots `User-agent: *` Allow，Content-Signal `search=yes, use=reference, ai-train=no`；Owner 批次 5 部中收录 3 部 |
| `javarchive`（新增，默认启用，**最后兜底**） | 只在其它全部已启用来源都没有结果时查询；只取番号与标题；不取图片、不跟随下载 / 广告链接 | rc3 评估中唯一补到现有来源缺失作品的候选；Owner 批次中 FC2-4824605 在 fc2db 之外只有它收录。性质为转载站（Owner 可在设置中停用） |
| 其它候选 | 不采用：fc2cmadb（登录墙）、fc2ppv-db / JAVten（Cloudflare 挑战）、FC2 官方（A 机重定向到错误页）、需借用浏览器 Cookie 或伪装浏览器的方案（属于绕过） | 合同 §6“不得绕过访问控制” |

## 2. 影响与验证

* 测试：`tests/app_rc4/test_rc4_segments_sources.py`（默认值、人工启用、旧配置不被改写、标题优先级只影响标题、其它字段顺序不变）。
* 真实联网复测（构建后，安装版）：默认来源 = `fc2db_net` + `av123`；结果见 `RC4_LIVE_PRODUCTION_TEST_REPORT.md`。
* 已知影响：`fc2db_net` 没有收录、只有 `av123` 收录的作品，标题将是 `av123` 的英文标题（例：FC2-1097500、FC2-3078940）。
  这是裁决允许的“缺失时的回退”；用户可手动启用 `javdb`（在其可访问时取得日文标题）。
* 安装版来源测试使用固定番号 FC2-1042815（`av123` 未收录，显示“可访问，但没有该测试作品”，属正常）。
