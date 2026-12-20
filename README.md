# Bilibili Comment Skill

面向智能体的 Bilibili 视频/动态评论抓取 Skill。它把目标解析、二维码登录、评论与楼中楼分页、去重、断点状态和数据导出封装成一个统一入口。

## 特性

- 必须登录后抓取；游客态无法获得可靠评论信息。
- Windows 默认弹出独立 PowerShell 窗口显示二维码，扫码成功后自动取得 `SESSDATA`、`bili_jct` 等临时凭证。
- 支持视频 `type=1`、图片动态 `type=11`、文字/分享动态 `type=17`。
- 支持 BV 号、AV 号、动态长数字和 Bilibili URL。
- 支持一级评论、楼中楼、置顶评论、用户空间批量抓取和断点续跑。
- 输出 CSV、JSONL、Parquet；按 `rpid` 去重并报告统计。
- 单目标默认最多 20 页，批量默认最多 100 个目标；支持后台进程、状态查询、暂停、取消和恢复。

## 安装

需要 Python 3.10+：

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

## 快速使用

直接抓取一个视频。没有 `BILI_COOKIE` 和 `BILI_JCT` 时，会自动打开二维码登录窗口：

```powershell
python scripts\bilibili_comments.py crawl `
  --target "https://www.bilibili.com/video/BV1juYp63Eb3/" `
  --pages 20 `
  --formats csv,jsonl,parquet
```

二维码也可以单独运行：

```powershell
python scripts\qr_login.py
```

二维码有效期约 180 秒。扫码成功后，登录脚本在标准输出返回 JSON；凭证只在当前进程中使用，不写入文件。需要在当前终端显示二维码时使用 `--no-popup`。

用户空间批量抓取：

```powershell
python scripts\bilibili_comments.py crawl-user `
  --uid 123456 `
  --max-targets 100 `
  --since 2025-01-01 `
  --until 2025-12-31 `
  --background
```

任务目录中的 `manifest.json` 保存状态，`checkpoint.json` 保存页级进度，`failed_targets.json` 保存批量失败项。详细参数见 [references/interface.md](references/interface.md)。

## 输出字段

结果保留 `raw_json` 原始评论对象，并提供统一字段：`comment_id`、`parent_id`、`user_id`、`username`、`text`、`like_count`、`published_at`、`ip_location`、`level`、`reply_count`、`is_top`、`target`、`type`。

## 说明

请遵守 Bilibili 用户协议和适用法律法规，控制请求频率，不要将本工具用于未经授权的大规模采集或商业用途。

## License

本仓库当前版本采用 [MIT + NO CLAUDE License（MITNC-1.0）](LICENSE)。
