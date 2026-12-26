# 2026-12-26 公网 Nginx 放行条件请求

> **任务**
> - 标识：nginx-revalidate
> - 状态：已交付

## 背景

用户原话：「可以,改NGINX」。执行者 Claude Code，完整模式。接续 `2026-12-26_library-cache-deploy.md` 中等待授权的事项。

## 行为变化

公网入口把 `If-None-Match` 传给 OMRS 后端，未变化的题面、题图和常用只读数据可返回 304。鉴权规则与其它站点未改。

## 影响文件

- 外部变更：`/www/server/panel/vhost/nginx/omrs-home-8472.conf` 的 `location /` 增加一行注释和 `proxy_cache off;`，平滑重载 Nginx。前后配置在 `/mnt/storage/archives/omrs/releases/OMRS-v351-95a37de44e4e/`。
- `AI/environment.md`：现行代理配置。本日志与脚本生成的 `AI/logs/log.md`。

## 已执行验证

- `nginx -t` 通过后于 10:38:37 重载，新工作进程同一时刻启动，前后配置只差新增两行。
- 经公网站点入口带标签请求 `/manifest.webmanifest`、`/sw.js`、`/offline`：访问日志显示改前为 200，改后为 304、0 字节。
- 未登录带 `If-None-Match: *` 访问状态、题图、题面、统计均为 401。首页与作业帮健康检查为 200，两个服务均 active。

## 未执行验证

没有生产 PIN 会话，尚未观察到登录后题面与题图经公网返回 304。后端直连与隔离 Nginx 的同类验证见部署日志。
