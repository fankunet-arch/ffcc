"""FC2 Organizer V1.0 应用层：把 CLOSED 的 Phase 0–5 组件与 Phase 6 Amane 批量引擎组装成可直接使用的软件。

本包只做组装与用户交互：扫描（P4 discovery）→ 预览（P4 BatchOrchestrator + 元数据引擎）→ 确认 → 执行（P4 安全执行器）
→ 关联文件（字幕，复用 P4 传输原语）→ 结果核验、失败重试与报告。它不包含第二套元数据引擎、调度器或文件执行器。

依赖方向：``fc2_organizer_app → fc2_amane_batch / fc2_organizer → fc2_metadata_core``；CLOSED 包不 import 本包。
"""

__version__ = "1.0.0rc12"

__all__ = ["__version__"]
