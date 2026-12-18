# 2026-12-17 UI 便捷性重设计与 PWA 规划

> **任务**
> - 标识：ux-pwa-redesign
> - 状态：已交付

## 背景

用户原话：「我想重设计一下 UI，目前风格还可以，就是对于用户来说可能没那么便捷，你有方案吗？还有，我其实有打算构建安卓 app，但这个 UI 显然过于复杂，我在考虑 Chrome 网页版添加应用和打包 app 的方案」。

讨论后补充：「手机应该是这些，但要让 AI 变得更醒目，我不知道如何实现 AI 助手和目前 UI 的平衡。然后支持类似长期登录，验证周期长一些，电脑也是如此，cookie 的方式，APK 先不做，PWA 吧。以及作业帮目前也不太好用，我希望重设计一下，直接识别到题目后自动 AI 提取，而不是用户手动操作，用户选择完对应的版本然后确认录入即可」。

本任务由 Claude Code 在完整模式工作区完成，只写计划，不改业务代码。基线 `abb2157`（v2.19.0），开工时工作树干净。新建计划 `AI/plans/ux-pwa-redesign/`。

## 行为变化

无。只新增计划文档，不改代码、测试和配置。

## 影响文件

- 新增 `AI/plans/ux-pwa-redesign/plan.md`：总纲，包括原话清单、现状核对、AI 平衡设计、导航与手机外壳、关键契约、分期、总验收和默认项。
- 新增 `AI/plans/ux-pwa-redesign/exec-2026-12-17-p1-login-pwa.md`：长期登录与 PWA 执行说明。
- 新增 `AI/plans/ux-pwa-redesign/exec-2026-12-17-p2-zuoyebang-auto.md`：作业帮自动识别执行说明。
- 新增 `AI/plans/ux-pwa-redesign/progress.md`：进度。
- 修改 `AI/plans/README.md`：「现有计划」表登记本计划。
- 新增本日志。

## 已执行验证

- 读代码核对规划前提：
  - `omrs/security.py`：会话存内存，绝对上限 12 小时，闲置默认 30 分钟；
  - `omrs/http/auth.py`：Cookie 属性；
  - `omrs/zuoyebang/jobs.py`：作业并发上限 2，有去重键；
  - `assets/app/features/assistant/references.js`、`omrs/agent/runtime.py::post_message`：消息不带页面上下文；
  - `omrs_dashboard.html`：17 个导航入口，无 manifest；
  - 全仓未发现 Service Worker。
- `python3 tests/check_docs.py --diff HEAD`：第一次退出码 1，原因是日志索引未同步；运行 `--write-log-index` 后重跑，「检查 189 个文档，0 处问题，0 条提醒」，退出码 0。

## 未执行验证

- 未起隔离实例、未截图实测现有页面的点击路径；计划中的点击次数来自文档与代码阅读，属于推断。
- 计划描述的行为尚未实现，没有功能验证。
- 未提交：用户未要求提交，改动留在工作区。
