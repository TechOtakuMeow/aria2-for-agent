---
name: aria2-for-agent
slug: aria2-for-agent
displayName: aria2 下载器
display_name: aria2 下载器
display_name_en: aria2 Downloader for Agents
version: 1.0.0
description: |
  用 aria2 内核下载 HTTP/HTTPS/FTP 文件：多连接加速、断点续传、限速、后台任务、结果可解析。
  随包带 Windows / Linux / macOS 的 aria2c，不依赖系统安装。
  触发：下载大文件、下载很慢、下载中断要续传、需要限速、批量下载、要在后台跑长下载。
  不要用于：BT 种子与磁力链接、视频网站流媒体（用 yt-dlp 技能）、需要交互登录的私有资源。
license: GPL-3.0-or-later
tags:
  - download
  - aria2
  - http
  - resume
  - accelerator
agent_created: true
---

# aria2 下载器

## 🎯 什么时候用

需要把文件从网上拉下来，且满足任一条：

- 文件大（> 50 MB）或总时长可能超过一次命令的超时
- 下载中断过，要接着下而不是从头来
- 单连接很慢，想用多连接把带宽吃满
- 要限速，别把用户的网占满
- 一次下多个文件
- 要一个结构化结果（路径、字节数、耗时、速度），而不是一屏进度条

不需要 aria2 的情况：几百 KB 的配置或文本，一次 `curl`/`Invoke-WebRequest` 就够，不必起进程。

## 🚀 三条命令

脚本在技能的 `scripts/aria2dl.py`，所有平台同一个入口。

```bash
# 前台下载（会等它跑完）
python scripts/aria2dl.py get <URL> -d <目录> --json

# 大文件或可能超时：后台跑，立刻拿到任务 ID
python scripts/aria2dl.py get <URL> -d <目录> --detach --json

# 查进度 / 等完成 / 撤销
python scripts/aria2dl.py status <任务ID> --json
python scripts/aria2dl.py wait <任务ID> --timeout 300 --json
python scripts/aria2dl.py cancel <任务ID>
```

**先跑 `doctor` 确认环境**（只在第一次或报错时跑，别每次下都跑）：

```bash
python scripts/aria2dl.py doctor --json
```

它给平台、aria2 路径与版本、CA 证书、任务目录。`ok` 为 false 时才需要处理。

## 🧭 怎么选参数

| 场景 | 参数 |
| --- | --- |
| 默认 | 什么都不加。8 连接、断点续传、自动重试 5 次 |
| 服务器限流、连接数太高反被拒 | `-x 4` 或 `-x 1` |
| 别占满带宽 | `--limit 2M` |
| 需要登录态或防 403 | `-H "Referer: https://…"`、`-H "Cookie: …"` |
| 私有 API 的 Bearer | `-H "Authorization: Bearer …"` |
| 走本机代理 | `--proxy http://127.0.0.1:7890` |
| 知道校验值 | `--checksum sha-256=<hex>`，不匹配会失败 |
| 下完要指定文件名 | `-o name.zip`（单 URL 生效） |
| 覆盖已存在的同名文件 | `--overwrite`（默认自动改名，绝不覆盖） |
| 代理签了自签证书 | 先别下，问用户；确需绕过才加 `--insecure` |

**默认不改名、不覆盖。** 目标目录已有同名文件时 aria2 会生成 `name.1.zip`，结果里的 `path` 是真实落盘位置，以它为准。

## 📦 输出读法

`--json` 的返回：

```json
{
  "ok": true,
  "engine": "aria2 1.37.0 (随包)",
  "items": [
    {"url": "...", "ok": true, "path": "D:\\dl\\x.zip",
     "bytes": 12345678, "seconds": 4.2, "speed_bps": 2939447}
  ]
}
```

- `ok` 判断整体成败；`items[].ok` 判断单个 URL
- 失败项带 `code`（aria2 退出码）、`message`（中文原因）、`detail`（日志尾部）
- 后台模式返回 `task_id`，用 `status` / `wait` 取结果

## ⚠️ 失败了怎么办

| 现象 | 判断 | 动作 |
| --- | --- | --- |
| `code: 3` | 404，链接失效 | 停下来告诉用户，别换着 URL 猜 |
| `code: 19` | 域名解析失败 | 检查网络/代理；用户在国内时 GitHub 可配合 `github-download-auto-selector` |
| `code: 24` | 401，需要认证 | 问用户要 Cookie/Token，用 `-H` 传 |
| `code: 9` | 磁盘满 | 报给用户，换目录 |
| `code: 4` / `5` | 重试耗尽或太慢 | 换 `--proxy` 或降 `-x`；别无限重试 |
| `code: 8` | 服务器不支持续传 | 删掉残留 `.aria2` 文件后从头下 |
| 速度低于 200 KB/s 且源在 GitHub | 直连线路差 | 先用 `github-download-auto-selector` 选加速节点，把加速 URL 交给 aria2 |

同一 URL 连续失败 2 次就停，把 `message` 和 `detail` 原样报给用户，不要换着参数硬试。

## 🔴 红线

1. **只下 http/https/ftp。** 不支持 BT、磁力、metalink。用户要下种子时说明不在范围内。
2. **不上传、不做种。** aria2 的 BT 能力不启用。
3. **私有资源不绕。** 需要登录或付费的链接，只用用户提供的 Cookie/Token，不猜、不爬登录页。
4. **不覆盖用户文件。** 除非用户明确说覆盖，保持默认的自动改名。
5. **不把带 token 的 URL 写进日志或回复。** 传 header 时单独用 `-H`，别拼进 URL。
6. **下完就报真实路径。** 别根据 URL 猜文件名，以 `path` 字段为准。

## 🧰 平台与随包二进制

`scripts/aria2c-bundle.tar.xz` 一个文件装四个平台的 aria2c，首次运行时按当前平台提取到 `scripts/<平台>/`，最慢约 3 秒，只发生一次：

| bundle 内路径 | 平台 |
| --- | --- |
| `win-x64/aria2c.exe` | Windows 10/11 x64（含 ARM64 模拟） |
| `linux-x64/aria2c` | Linux x86_64，musl 静态，任意发行版 |
| `macos-arm64/aria2c` | Apple Silicon |
| `macos-x64/aria2c` | Intel Mac |

四个构建打成一个 xz 单流是为省体积：分开压 10.36 MB，合成后 8.56 MB，刚好压进 SkillHub 的 10 MB 上限。

**首次使用**：完整包（GitHub 那份）直接把二进制取出来；轻量包（SkillHub 那份）不含二进制，第一次下载时会从 GitHub Release 取 8.56 MB 的 bundle，校验 SHA-256 后缓存到 `~/.aria2dl`。这一步需要联网，之后完全离线。第一次跑 `get` 如果卡在“正在下载 aria2 内核”，是正常现象，等它完成即可。

GitHub 直连慢时，用 `github-download-auto-selector` 拿一个加速前缀，设到环境变量 `ARIA2FA_BUNDLE_URL` 再跑：值必须是完整的 bundle 地址，校验不会跳过。

当前平台不在表内时，脚本回退到 PATH 里的 `aria2c`。两个都没有会明确报错，并给出对应平台的安装命令。

**CA 证书**：Mozilla 根证书（`ca-certificates.crt`）也在同一个 bundle 里，首次运行时一并取出，供 Linux 与 macOS 的静态构建做 HTTPS 校验；Windows 构建使用系统信任库，忽略该文件。遇到 `SSL/TLS handshake failure` 且确认站点正常时，先换源或问用户，别默认关校验。

## 📄 许可

本技能 GPL-3.0-or-later。随包的 aria2 二进制为 GPL-2.0-or-later，许可证全文在各平台目录的 `COPYING`。二进制来源与哈希见 `references/binaries.md`。
