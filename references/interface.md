# 接口

安装依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

二维码登录是必需前置步骤（游客态无法拿到可靠评论数据；不会保存登录态；抓取入口在未发现环境变量时会自动调用此流程）：

```powershell
python scripts/qr_login.py
```

Windows 默认会新开独立 PowerShell 窗口显示二维码，避免二维码被 AI 对话框当作普通文本渲染；需要留在当前终端时使用 `--no-popup`。

同步示例（临时凭证通过当前进程环境注入）：

```powershell
python scripts/bilibili_comments.py crawl --target https://www.bilibili.com/video/BV1ZuYm67EzV --pages 20 --formats csv,jsonl,parquet
```

Bilibili 二维码登录接口使用 `web/qrcode/generate` 和 `web/qrcode/poll`；状态码 86101 表示未扫码，86090 表示已扫码未确认，86038 表示失效，0 表示成功。成功响应 URL 只在内存中解析为 Cookie 字符串和 `bili_jct`。

批量示例：

```powershell
python scripts/bilibili_comments.py crawl-user --uid 123456 --max-targets 100 --since 2025-01-01 --until 2025-12-31 --background
python scripts/bilibili_comments.py status --work-dir PATH_TO_TASK_DIR
python scripts/bilibili_comments.py resume --work-dir PATH_TO_TASK_DIR
python scripts/bilibili_comments.py cancel --work-dir PATH_TO_TASK_DIR
```

也可通过环境变量 `BILI_COOKIE`、`BILI_JCT` 临时传入以跳过二维码。任务目录由 `--work-dir` 指定，默认创建带时间戳的独立目录。

`crawl-user` 会读取用户空间动态列表，按 `--max-targets` 串行抓取；`--type` 可限定 1、11 或 17。状态文件为任务目录中的 `manifest.json`，失败目标写入 `failed_targets.json`。
