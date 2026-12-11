# aria2 下载器（aria2-for-agent）

把 aria2 的下载内核装进 AI 技能：多连接、断点续传、限速、后台任务，结果是一段能解析的 JSON，而不是一屏进度条。

## 这是什么

AI 默认的下载姿势通常是单连接 `curl`：大文件慢，断了从头来，命令超时就断在半路。aria2 是成熟的下载内核，但参数多、输出刷屏，agent 很难判断「到底下没下完、文件在哪」。

这个技能做三件事：

1. 随包带 Windows / Linux / macOS 的 aria2c，装完就能用，不依赖系统安装
2. 把参数收敛成一套稳定默认值：8 连接、自动续传、重试 5 次、自动改名不覆盖
3. 把结果变成 JSON：路径、字节数、耗时、速度、失败原因；长下载可以后台跑，用任务 ID 查进度

## 怎么装

两种包，内容一样，区别只在二进制什么时候到手：

| 包 | 大小 | 适合谁 |
| --- | --- | --- |
| `aria2-for-agent-1.0.0-full.zip` | 8.6 MB | 从 GitHub 下，离线开箱，装完就能用 |
| `aria2-for-agent-1.0.0-skill.zip` | 约 60 KB | SkillHub 上架用（平台不收二进制），首次下载时自动取 8.6 MB 内核 |

解压后：

```bash
python install.py
```

脚本会探测本机的技能目录（WorkBuddy / QClaw / Claude Code），确认后复制。也可以手动把整个目录放到 `~/.workbuddy/skills/aria2-for-agent`。

装完**新开一个会话**，技能才会被扫描到。轻量包首次使用时需要联网拉一次内核，之后完全离线。

## 怎么用

```bash
# 自检（第一次或报错时）
python scripts/aria2dl.py doctor --json

# 前台下载
python scripts/aria2dl.py get <URL> -d <目录> --json

# 大文件后台下载，立即返回任务 ID
python scripts/aria2dl.py get <URL> -d <目录> --detach --json

# 查进度 / 等完成 / 取消
python scripts/aria2dl.py status <任务ID> --json
python scripts/aria2dl.py wait <任务ID> --timeout 300 --json
python scripts/aria2dl.py cancel <任务ID>
```

常用参数：

| 参数 | 作用 |
| --- | --- |
| `-d, --dir` | 保存目录 |
| `-o, --out` | 指定文件名（单 URL） |
| `-x, --threads` | 每文件连接数，默认 8 |
| `--limit 2M` | 限速 |
| `-H "Cookie: …"` | 附加请求头，可重复 |
| `--checksum sha-256=…` | 下载后校验 |
| `--proxy` | 走代理 |
| `--detach` | 后台任务 |

默认行为：不覆盖同名文件（自动改名为 `name.1.zip`）、断点续传、失败重试 5 次。实际落盘路径以返回的 `path` 为准。

## 支持平台

| bundle 内路径 | 平台 | 来源 |
| --- | --- | --- |
| `win-x64/aria2c.exe` | Windows 10/11 x64 | abcfy2 静态构建 |
| `linux-x64/aria2c` | Linux x86_64（任意发行版） | abcfy2 musl 静态构建 |
| `macos-arm64/aria2c` | Apple Silicon | jingjingxyk 静态构建 |
| `macos-x64/aria2c` | Intel Mac | jingjingxyk 静态构建 |

四个平台的二进制打在一个 `scripts/aria2c-bundle.tar.xz` 里，首次运行时按当前平台提取（约 3 秒，只一次）。这样整个包 8.6 MB，压进 SkillHub 的 10 MB 上限。来源与 SHA-256 见 `references/binaries.md`。

## 出问题怎么办

先跑 `python scripts/aria2dl.py doctor --json`，看 `aria2.path` 和 `ca_bundle` 是否正常。

| 现象 | 处理 |
| --- | --- |
| `code: 3` | 链接 404，确认地址 |
| `code: 24` | 需要认证，用 `-H` 传 Cookie/Token |
| `code: 9` | 磁盘满，换目录 |
| `code: 19` | 解析失败，检查网络或代理 |
| `code: 8` | 服务器不支持续传，删掉残留 `.aria2` 文件重下 |
| macOS 首次运行被拦截 | `xattr -d com.apple.quarantine scripts/macos-arm64/aria2c` |

不支持 BT 种子、磁力链接和视频网站流媒体。要下视频用 yt-dlp 类工具。

## 许可

本技能 GPL-3.0-or-later。随包的 aria2 二进制为 GPL-2.0-or-later，全文在各平台目录的 `COPYING`。
