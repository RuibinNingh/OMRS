# 展示板归档

> **速查**
> - 职责：记录已归档功能与存量数据的兼容边界
> - 入口：仓库根目录 archive/display-board
> - 不变量：新版不加载展示板业务代码，存量文件随全库备份保留
> - 必跑测试：`tests/test_http_boundaries.py`、`tests/e2e/shell_router.py`
> - 相关：`AI/data/storage.md`、`AI/mcp-storage.md`

展示板源码、专用测试、原始设计文档集中保存在仓库根目录 archive/display-board。新版没有展示板页面、选板操作、HTTP 管理接口或 MCP 展示板工具。旧页面地址按通用路由回到仪表盘。旧导出下载接口返回 404，复习 A4 PDF、A4 HTML 和屏幕版导出可正常使用。历史操作继续可查，存量展示板文件的回执仅供升级时核对。
