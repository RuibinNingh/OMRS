# 前端：浏览器验收与回归入口

> **速查**
> - 职责：跨页面的浏览器验收与回归入口：MCP 扩展与调度验收、公式定界符、共享请求 ID、局域网 HTTP 请求编号
> - 入口：`tests/e2e/question_workflow.py`、`tests/e2e/mcp_review_sessions.py`、`tests/e2e/math_delimiters.py`、`tests/e2e/problems_http.py`、`assets/app/core/request-id.js`
> - 不变量：验收一律用临时 Vault 与随机端口，清除生产控制环境变量；浏览器取页面实际加载的版本化模块，不另导入一份未连接服务的模块
> - 必跑测试：上面各 E2E、`tests/app/math-delimiters.test.mjs`
> - 相关：`AI/frontend/architecture.md`（架构与页面契约）、`AI/environment.md`（隔离实例）

本分册收拢与单个页面无关、跨模块的浏览器验收说明；页面自身的验收写在对应页面分册。

## MCP 扩展验收

真实 SDK 与临时 Web 共用测试 Vault，验证查询扩展、密钥权限和计划进度。

运行记录跳转草稿的浏览器验收等待详情业务内容载入后再检查来源与正文，不把详情加载容器当作完成信号；具体等待条件见 `AI/environment.md`「已知坑」。



MCP 确认 hash 在 core/api.js 的401跳转和 PIN 登录 destination 中保留；history 页面自行解析 operation 查询参数。所有新增动态视图继续使用 html/morph 和页面动作代理。



## MCP 调度验收覆盖

设置页新增默认关闭的 session:create 授权，复用既有弹窗、权限映射和组件，不引入全局入口。tests/e2e/mcp_review_sessions.py 用真实官方 SDK 与临时 Vault 验证网页授权、创建计划可见、反馈进度与撤销重试；settings.test.mjs 验证权限映射与呈现。

浏览器测试需要直接调用领域模块时，从 performance resource 记录取得页面实际加载的版本化模块 URL；不得用未版本化路径导入另一个未连接服务的模块实例。对话内审批回归见 `tests/e2e/assistant_review.py`，覆盖实际变更数量、草稿保存失败、未保存保护、单份入库和双主题多宽度。

## 公式定界符兼容

题目与聊天的公式定界符转换由 `domain/question/math-text.js` 共享；`tests/app/math-delimiters.test.mjs` 与后端读取同一份合成夹具，验证代码保护和缓存。`tests/e2e/math_delimiters.py` 通过真实 MCP、审核页面、题库详情和离线导出验证完整答案，使用临时 Vault 与随机端口。

## 共享请求ID与回归入口

core/request-id.js统一练习和标记撤销的安全随机请求ID；统一使用getRandomValues生成16字节、32个十六进制字符的ID；练习请求另加PR-前缀。详情失效同时隔离pending请求。测试的草稿／助手真实导航帮助函数放在tests/e2e_navigation.py，不向生产页面注入状态。

## 局域网HTTP请求编号回归

问题接口和错因草稿统一调用`core/request-id.js`，安全随机源为getRandomValues。`tests/e2e/problems_http.py`把`http://omrs-lan.test/**`代理到合成Vault的随机回环服务，保持原Host、Origin、PIN登录与Cookie，不替换浏览器crypto；明确检查非安全上下文、randomUUID不可用及getRandomValues可用。

提醒素材的控制器分工、对话框与浏览器回归见`AI/frontend/review.md`。


`domain/items.js` 校验answer-v1后读取掌握度，共享严格低掌握与按池排序；`core/format.js::formatMastery`向下显示整数。综合验收 `tests/e2e/mastery_value.py` 测四宽度，OMRS_E2E_SHOTS存图；复核短日共享。
