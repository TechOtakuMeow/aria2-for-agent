# 随包二进制

全部为 aria2 1.37.0。构建来源不同，行为一致：Windows 构建使用 WinTLS（系统信任库），Linux/macOS 静态构建使用 OpenSSL。

## 为什么打成一个包

四平台二进制分开压 xz 是 10.36 MB，加证书和脚本 10.5 MB，压不进 SkillHub 的 10 MB 上限。打成一个 tar.xz 单流后，xz 能跨文件复用字典——两个 mac 构建大部分相同，重复部分被吃掉——总量降到 8.46 MB。

代价是首次提取要先解压到目标位置（最慢约 3 秒），只发生一次，之后直接用解压出的可执行文件。

## 内容

`bin/aria2c-bundle.tar.xz`（8.46 MB，sha256 `8e34a99f…e4822`）：

| 成员 | 平台 | 解压后 | SHA-256 | 来源 |
| --- | --- | --- | --- | --- |
| `win-x64/aria2c.exe` | Windows x64 | 7.05 MB | `93c02a8d…d7103a` | abcfy2/aria2-static-build 1.37.0（mingw 静态） |
| `linux-x64/aria2c` | Linux x86_64 | 13.44 MB | `80e577dc…8790c22` | abcfy2/aria2-static-build 1.37.0（musl 静态） |
| `macos-arm64/aria2c` | Apple Silicon | 6.24 MB | `bde54d61…00b4381` | jingjingxyk/build-static-aria2 v1.1.0 |
| `macos-x64/aria2c` | Intel Mac | 6.38 MB | `29229cbc…bcdd02` | jingjingxyk/build-static-aria2 v1.1.0 |

`bin/ca-certificates.crt.xz`（0.10 MB，sha256 `4cb42b86…a0d64`）：Mozilla 根证书，来自 curl.se/ca/cacert.pem。

完整哈希、成员哈希和每个成员的上游地址在 `tools/binaries.json`。打包脚本核对 bundle 与证书的 sha256，不一致直接失败。

## 为什么不用官方 Windows 构建

aria2 官方 Release 的 Windows 构建使用 WinTLS，`--ca-certificate` 会被忽略（日志里有 `TLS CA bundle files are not supported`），且对部分站点的证书链握手失败。abcfy2 的 mingw 静态构建同样是 1.37.0，直接用系统信任库，实测对 GitHub、curl.se 等站点正常。

## CA 证书怎么用

- **Windows**：不使用包内证书，`--ca-certificate` 不传，走系统信任库。`doctor` 会显示「系统信任库（WinTLS）」。
- **Linux / macOS**：静态构建没有系统证书路径，统一传 `--ca-certificate=bin/ca-certificates.crt`（首次使用时从 .xz 解压）。文件过期后 HTTPS 站点会报证书错误，换一份新的 `cacert.pem` 即可。

## 许可

aria2 为 GPL-2.0-or-later，全文见 `bin/COPYING`。本技能代码为 GPL-3.0-or-later，见仓库根 `LICENSE.md`。分发包含二进制的技能包时，两份许可证都要保留。

## 升级二进制

1. 下载对应平台的新构建，解压出 `aria2c` / `aria2c.exe`
2. 替换 bundle 里的对应成员（重打 `bin/aria2c-bundle.tar.xz`）
3. 计算成员 sha256 与 bundle 整体 sha256，更新 `tools/binaries.json`
4. 更新本文件的表格
5. 升 `SKILL.md` 的 `version`（包内容变了）
6. 跑 `python tools/build_skill_package.py --out dist`，确认哈希正确且包仍小于 10 MB
