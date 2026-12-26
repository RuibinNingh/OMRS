# 2026-12-26 审核中心与题库加载合入 main 并部署 v3.5.1

> **任务**
> - 标识：library-cache-deploy
> - 状态：已交付

## 背景

用户原话：「可以,合并审核中心试用版,和这个修改,提交main部署生产,推送GitHub」。执行者 Claude Code，完整模式。基线为生产 v3.5.0（`569c421`），`main` 为 `7805dbc`。实现见 `2026-12-25_review-focus.md` 与 `2026-12-26_library-cache.md`。

## 行为变化

- `main` 快进到 `0f61ffb`，包含审核中心 v3.5.0 与题库加载 v3.5.1，两者已在生产运行。
- 公网题库画廊只请求可见范围附近的题面和题图。
- 公网刷新暂不能省去正文：Nginx 全局 `proxy_cache` 剥掉条件请求头，v3.4.0 起的 JSON 重验证在公网同样没有生效。Nginx 未获单独授权，线上配置未改。

## 影响文件

- `AI/environment.md`、`AI/api.md`、`AI/changelog.md`：当前生产版本与代理要求。`2026-12-26_library-cache.md` 追加勘误。
- 本日志与脚本生成的 `AI/logs/log.md`。
- 外部变更：主站 `10-release.conf` 指向 `/root/workspace/apps/releases/omrs-0f61ffb` 并重启。Nginx 与作业帮网关未改。发布证据在 `/mnt/storage/archives/omrs/releases/OMRS-v351-95a37de44e4e/`。

## 已执行验证

- 发布目录 1811 个文件，与提交的文件数一致；源码归档 SHA-256 为 `38875d769b7623afa65485acf488337ee698942b37cc1b2e655197c1ee7a93bb`。
- 用发布目录的部署解释器和临时 Vault 运行 e2e：library_cache 11、ai_review_focus 47、questions 112 项通过。后端相关 96 项通过。
- 切换前五类运行任务均为 0，无恢复意图。停服快照逐文件核对 1321 个文件，SHA-256 为 `7968fe1d44998b24a4a0226c2cc9db8e6cb64b404285305e0f09c5a7423f4dbf`。
- 切换后 7 个数据库、56 张表的原业务列无差异，1265 个原正文、配置与附件无变化或缺失。`/api/status` 为 v3.5.1、469 道题，主站与作业帮网关均 active。
- 本机直连生产后端：题面与题图带标签复验均为 304、0 字节。经公网入口未登录访问状态、题图、题面均为 401。
- 公网访问日志中 `/api/stats` 自 v3.4.0 上线后没有 304。隔离 Nginx 复现：开启全局 `proxy_cache` 时题图与统计带标签仍返回 200 和完整正文，加 `proxy_cache off;` 后均为 304、0 字节。

## 未执行验证

没有生产 PIN 会话，未在登录后的线上页面操作。未改线上 Nginx，公网 304 待授权后验证。未重跑其余 e2e；全量单测 1180 项通过的记录见实现日志。实体手机、Safari、Firefox 未测。
