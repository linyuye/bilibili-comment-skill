---
name: bilibili-comments
description: 必须完成 Bilibili 二维码登录后，抓取视频或动态评论；游客态拿不到可靠评论信息。支持用户空间批量采集、楼中楼、断点续跑及 CSV/JSONL/Parquet 输出。
---

# Bilibili 评论抓取

使用 `scripts/bilibili_comments.py` 的统一入口执行任务。必须先完成登录：游客态无法获得可靠评论信息，不能在未登录状态下反复尝试 API、猜测接口或伪造结果。缺少临时凭证时，必须直接调用随 Skill 提供的 `scripts/qr_login.py`，不要自行编写二维码生成、轮询或 Cookie 解析代码；等待用户扫码确认后，将脚本输出的凭证仅注入当前抓取进程。

先解析 URL、BV/AV 或动态长数字；纯数字无法确定类型时，通过目标页面或评论请求判断，仍不明确再询问用户。支持 `type=1` 视频、`11` 图片动态、`17` 文字/分享动态；其他类型可识别但报告为暂不支持。

登录统一使用二维码流程：调用 `scripts/qr_login.py` 请求二维码链接，在 PowerShell/CMD 中以 ASCII 图形显示；用户用 Bilibili 手机客户端扫码后，轮询登录状态并从成功响应 URL 解析 `SESSDATA`、`bili_jct` 等 Cookie。凭证只在当前进程中传递，绝不写入磁盘；二维码约 180 秒失效，失效后重新申请。

单目标默认最多 20 页，用户空间批量默认最多 100 个目标，超过上限先请求确认。任务串行运行，请求间随机延时并对 429/连续错误自适应退避。短任务同步执行；需要非阻塞运行时显式使用后台进程并返回任务 ID，可查询、暂停、取消和从 checkpoint 续跑。

每个任务使用独立目录保存 `manifest.json`、`request.json`、页级/目标级 `checkpoint.json`、`failed_targets.json` 及结果文件。结果同时输出 CSV、JSONL 和 Parquet；保留原始 API 字段并补充统一字段（`comment_id`、`parent_id`、`user_id`、`username`、`text`、`like_count`、`published_at`、`ip_location`、`is_top`、`target`）。按 `rpid` 去重并报告去重数，原始响应仅在显式开启时保存。

详细参数和状态格式见 [references/interface.md](references/interface.md)。二维码登录细节见 `scripts/qr_login.py` 的命令行帮助。
