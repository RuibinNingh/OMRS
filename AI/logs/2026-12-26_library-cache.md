# 2026-12-26 题库画廊按需加载与题面题图重验证（v3.5.1）

> **任务**
> - 标识：library-cache
> - 状态：已交付

## 背景

用户原话：

> 能不能优化一下OMRS的缓存机制
> 我看每次题库都要重新加载

执行者 Claude Code，完整模式。生产运行的是独立分支 `claude/review-focus` 的 v3.5.0（`569c421`），尚未合入 `main`，因此从该分支的 `b0e1148` 新建分支 `claude/library-cache` 与独立工作树 `/home/ruibinningh/worktrees/OMRS-library-cache`。`main` 与原工作树未改。

只读汇总公网访问日志确认原因：每次打开题库画廊发出约 469 次 `/api/question`，2026-12-26 09:05 一次约 10 秒，随后题图 164 次约 22MB。日志中的 `/api/image` 共 18593 次、3.9GB，均为 200。v3.4.0 的重验证名单没有 `/api/question`，远端题图为 `no-store`，画廊会一次挂载全部卡片。

## 行为变化

- 画廊只挂载可见范围上下 400px 内的卡片题面，滚动时补取。已缓存的详情立即显示。
- `/api/question` 与 `/api/image` 每次先鉴权、读取当前内容再比较 ETag，未变返回无正文的 304。报告内的单图签名地址仍为 `no-store`。
- 远端题图由 `no-store` 改为可存入浏览器私有缓存、使用前必须重验证，与 v3.4.0 起的题库 JSON 规则一致。本机访问由 `max-age=86400` 统一为相同规则。
- 统计数据到达前显示「正在加载题库…」，不再闪出空题库提示。
- 浏览器自带的页内查找只能找到已挂载卡片的题干。

## 影响文件

- `omrs/server.py`、`omrs/http/core.py`：重验证名单、错误正文排除与题图条件响应。
- `assets/app/features/questions/` 的 `index.js`、`list.js`、`questions.css`：按需挂载与加载提示。
- 新增 `tests/e2e/library_cache.py`；修改 `tests/test_http_boundaries.py`、`tests/test_security.py`、`tests/e2e/questions.py`，最后一项的画廊审计改为等待可见卡片就绪。
- `omrs/version.py`、`omrs_dashboard.html`、`README.md`、`AI/README.md`、`AI/changelog.md`：版本与说明。
- `AI/api.md`、`AI/api/queries.md`、`AI/security.md`、`AI/frontend/library.md`、`AI/frontend/architecture.md`：现行契约；`AI/routes.md` 由脚本更新引用。新增本日志并生成 `AI/logs/log.md` 索引。

## 已执行验证

临时 venv 与证据在 `/tmp/omrs-lc/`，全部使用临时 Vault 与回环随机端口。

- `python3 tests/e2e/library_cache.py --count 450 --measure`，1440×900、公网身份会话、不限速，每版各一次，见 `before450.log`、`after450.log`。首次可见卡片就绪 8.95s → 1.53s，题面请求 450 → 20，题图 150 次 17,328,734 字节 → 20 次 2,310,500 字节。刷新 8.15s → 0.74s，正文 17,735,256 字节 → 0（40 个 304）。
- `python3 tests/e2e/library_cache.py`：11/11。改动前同一脚本 4/11。
- 首版在切页返回后再滚动时，旧 DOM 中未挂载的卡片没有重新登记，由该脚本超时发现；改为挂载时才写 `data-qv-for` 后通过。
- `python3 -m unittest discover -s tests -p 'test_*.py' -q`：最终 1180 项通过，见 `unit2.log`。首轮新增用例漏导入 `urlencode` 报错 1 项，补上后全量重跑。
- `node --test tests/app/*.test.mjs` 534/534，`python3 tests/app/run_browser.py` 38/38，`python3 tests/check_ui.py` 零问题，`python3 tests/check_contrast.py` 66 组达标。
- `tests/e2e/` 下 questions 112、dashboard 40、catalog 26、instant 27、reports 24 项通过，web_cache 通过。
- 390×844 临时脚本：跳到末尾和中段后可见卡片均就绪。
- `python3 tests/visual/run.py --ref b0e1148`：48 组无脚本错误，24 组桌面图各差 0.002%，为侧栏版本号；手机图无差异。

## 未执行验证

合并、部署与推送另见 `2026-12-26_library-cache-deploy.md`。未测实体手机、Safari、Firefox 与真实公网耗时，耗时数据来自本机合成样本。其余 e2e 未重跑。

## 勘误（2026-12-26）

刷新 304 与零正文的数据来自浏览器直连后端，未经过生产 Nginx。上线后发现公网 Nginx 的全局 `proxy_cache` 剥掉了条件请求头，公网暂时只有按需加载生效。依据与复现见 `2026-12-26_library-cache-deploy.md`。
