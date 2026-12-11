# 随包二进制

全部为 aria2 1.37.0。构建来源不同，行为一致：Windows 构建使用 WinTLS（系统信任库），Linux/macOS 静态构建使用 OpenSSL。

二进制以 `.xz` 存放，首次使用时由 `scripts/aria2dl.py` 或 `install.py` 解压到同目录，解压后约 34 MB。这样技能包能压在 10 MB 以内（SkillHub 上限）。

| 文件 | 平台 | 压缩后 | 解压后 | SHA-256（.xz） | 来源 |
| --- | --- | --- | --- | --- | --- |
| `bin/win-x64/aria2c.exe.xz` | Windows x64 | 2.26 MB | 7.05 MB | `9cb9f9b5…e14683` | abcfy2/aria2-static-build 1.37.0（mingw 静态） |
| `bin/linux-x64/aria2c.xz` | Linux x86_64 | 3.81 MB | 13.44 MB | `d02c1976…e466da` | abcfy2/aria2-static-build 1.37.0（musl 静态） |
| `bin/macos-arm64/aria2c.xz` | Apple Silicon | 1.98 MB | 6.24 MB | `82a0ec1a…b4111` | jingjingxyk/build-static-aria2 v1.1.0 |
| `bin/ca-certificates.crt.xz` | 通用 | 0.10 MB | 0.18 MB | `4cb42b86…a0d64` | curl.se/ca/cacert.pem（Mozilla 根证书） |

完整哈希与下载地址在 `tools/binaries.json`，打包脚本会逐个核对，不一致直接失败。

**Intel Mac 不随包。** 那是 2020 年前的老机器，aria2 官方也不提供 1.37 的 darwin 构建。脚本会回退到 PATH，没有就提示 `brew install aria2`。

## 为什么不用官方 Windows 构建

aria2 官方 Release 的 Windows 构建使用 WinTLS，`--ca-certificate` 会被忽略（日志里有 `TLS CA bundle files are not supported`），且对部分站点的证书链握手失败。abcfy2 的 mingw 静态构建同样是 1.37.0，直接用系统信任库，实测对 GitHub、curl.se 等站点正常。

## CA 证书怎么用

- **Windows**：不使用包内证书，`--ca-certificate` 不传，走系统信任库。`doctor` 会显示「系统信任库（WinTLS）」。
- **Linux / macOS**：静态构建没有系统证书路径，统一传 `--ca-certificate=bin/ca-certificates.crt`（首次运行时从 .xz 解压）。文件过期后 HTTPS 站点会报证书错误，换一份新的 `cacert.pem` 即可。

## 许可

aria2 为 GPL-2.0-or-later，全文见 `bin/COPYING`。本技能代码为 GPL-3.0-or-later，见仓库根 `LICENSE.md`。分发包含二进制的技能包时，两份许可证都要保留。

## 升级二进制

1. 下载对应平台的新构建
2. 用 `lzma` 压成 `.xz`，替换 `bin/<平台>/` 下的文件
3. 计算 `.xz` 的 SHA-256，更新 `tools/binaries.json` 的 `sha256` 与 `bytes`
4. 更新本文件的表格
5. 升 `SKILL.md` 的 `version`（包内容变了）
6. 跑 `python tools/build_skill_package.py --out dist`，哈希校验会先拦一次，同时确认包仍在 10 MB 内
