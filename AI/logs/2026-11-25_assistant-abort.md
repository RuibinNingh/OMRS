# 2026-11-25 修复助手等待模型响应时的停止

> **任务**
> - 标识：assistant-abort
> - 状态：已交付

## 背景

用户报告「点了停止似乎不会立即停止?」，随后要求「规划解决」和「Please implement the plan.」。生产回执显示首次停止请求发出后约 117.4 秒才结束，期间没有写入。Codex 完整模式从 `55afe35`（v2.12.0）在独立工作树实施对话中的执行计划，主工作区已有未提交改动。

## 行为变化

两种主模型协议在连接完成后可中断发送或等待读取，包括响应头尚未返回的情况。页面接到停止操作立即反馈，保留待发送文字和附件，等持久化终态后恢复发送。重复停止只登记一次。停止或收尾期间的新消息不插入旧运行。已提交的写入和回执仍可查询。

## 影响文件

- `omrs/llm/transport.py`、`omrs/llm/openai_compat.py`：登记并中断实际连接，保留标准库的代理和 TLS 处理。
- `omrs/agent/runtime.py`、`omrs/agent/store.py`：停止事件顺序、并发名额与同事务终态。
- `assets/app/features/assistant/` 的控制器、状态和视图：反馈、重试和恢复发送。
- `tests/test_llm_chat.py`、`tests/test_llm_responses.py`、`tests/test_agent_pagination.py`、`tests/e2e/assistant_abort.py`、`tests/e2e/assistant_permissions.py`：模型、运行和页面回归，权限菜单截图前等待悬停通知收起。
- `AI/agent.md`、`AI/api.md`、前端分册和根 `README.md`：同步可观察行为、接口和验证路径。重新生成路由索引和任务日志索引。

## 已执行验证

- `python3 -m unittest tests.test_llm_chat tests.test_llm_responses tests.test_agent_loop tests.test_agent_pagination tests.test_agent_permissions tests.test_agent_review -q` 通过 85 项。覆盖两协议的响应头、首帧前后及错误体中止，另验证停止与连接登记竞态。本地 HTTPS 合成服务同样验证响应头和响应体中止，使用临时信任证书，实测各约 0.2 毫秒。
- `python3 -m unittest discover -s tests -p 'test_*.py' -q` 初次使用通用解释器时，作业帮扫码测试因缺少 Segno 报错。按 `AI/environment.md` 改用既有完整依赖解释器，最终通过 1231 项。日志为 `/tmp/omrs-assistant-abort-unittest-full.log`。
- `python3 tests/e2e/assistant_abort.py` 在真实浏览器验证首包等待期间停止、失败重试、再次发送、保留文字和附件、已提交写入与回执。补测 320px 停止中界面无横溢和按钮重叠。最终两次点击到已中止分别为 0.127 秒和 0.105 秒。初跑因 Playwright 路由回调使用内置方法失败，改用普通函数后通过。
- Node 601 项、组件浏览器 35 项、UI 纪律和 58 组对比度通过。助手、Responses、切换会话、审核和用量的浏览器回归分别通过 59、30、2、28、7 项。日志在 `/tmp/omrs-assistant-abort-gates`。
- `python3 tests/e2e/assistant_permissions.py` 初跑及复跑在窄屏检查处被悬停的写入通知遮住按钮。测试移开光标并等待通知收起后通过 27 项，日志为 `/tmp/omrs-assistant-abort-permissions-fixed.log`。
- 助手移动输入和历史回放浏览器回归分别通过 23、24 项，日志在 `/tmp/omrs-assistant-abort-extra-gates`。
- `python3 tests/visual/run.py --ref 55afe35 --pages assistant` 比对桌面和手机的双主题助手空闲页，0/4 有差异，无页面脚本错误。停止中的状态由专项浏览器测试断言。报告在 `/tmp/omrs-assistant-abort-visual/report.html`。
- `python3 tests/check_docs.py --diff 55afe35` 初跑因 API 文档新增了路由引用，生成索引后复跑通过，167 份文档、0 处问题、3 条原有大小提醒。`git diff --check` 通过。

## 未执行验证

未请求真实上游模型、未发布或重启生产。DNS、建连、TLS 握手和独立图片转述不在本次快速中止验收范围。
