# 随包二进制

全部为 aria2 1.37.0。构建来源不同，行为一致：Windows 构建使用 WinTLS（系统信任库），Linux/macOS 静态构建使用 OpenSSL。

一个平台一个文件，原样存放，不打包、不再嵌一层压缩。完整包内直接就是可执行文件，装完即可用。

| 路径 | 平台 | 大小 | SHA-256 | 来源 |
| --- | --- | --- | --- | --- |
| `bin/win-x64/aria2c.exe` | Windows x64 | 7.05 MB | `93c02a8d…d7103a` | abcfy2/aria2-static-build 1.37.0（mingw 静态） |
| `bin/linux-x64/aria2c` | Linux x86_64 | 13.44 MB | `80e577dc…8790c22` | abcfy2/aria2-static-build 1.37.0（musl 静态） |
| `bin/macos-arm64/aria2c` | Apple Silicon | 6.24 MB | `bde54d61…00b4381` | jingjingxyk/build-static-aria2 v1.1.0 |
| `bin/macos-x64/aria2c` | Intel Mac | 6.38 MB | `29229cbc…bcdd02` | jingjingxyk/build-static-aria2 v1.1.0 |
| `bin/ca-certificates.crt` | 通用 | 0.18 MB | `e356a521…2f12` | curl.se/ca/cacert.pem（Mozilla 根证书） |

完整哈希与下载地址在 `tools/binaries.json`，打包脚本逐个核对，不一致直接失败。

## 轻量包怎么取

SkillHub 版不含二进制（平台只收文本）。首次运行时 `aria2dl.py` 按当前平台去 GitHub Release 下载对应的一个文件：

- 资产名：`aria2c-win-x64.exe` / `aria2c-linux-x64` / `aria2c-macos-arm64` / `aria2c-macos-x64`
- 校验：`BINARY_SHA256` 写死在代码里，与上表一致
- 缓存：`~/.aria2dl/bin/<平台>/`
- 加速：`ARIA2FA_ASSET_BASE` 指向前缀，只用它拼资产名

证书在轻量包里同样不带；系统证书存在就用系统的，没有才下 `ca-certificates.crt`。

## 为什么不用官方 Windows 构建

aria2 官方 Release 的 Windows 构建使用 WinTLS，`--ca-certificate` 会被忽略（日志里有 `TLS CA bundle files are not supported`），且对部分站点的证书链握手失败。abcfy2 的 mingw 静态构建同样是 1.37.0，直接用系统信任库，实测对 GitHub、curl.se 等站点正常。

## CA 证书怎么用

- **Windows**：不使用包内证书，`--ca-certificate` 不传，走系统信任库。`doctor` 会显示「系统信任库（WinTLS）」。
- **Linux / macOS**：优先系统证书；包内 `bin/ca-certificates.crt` 存在时用它。文件过期后 HTTPS 站点会报证书错误，换一份新的 `cacert.pem` 即可。

## 许可

aria2 为 GPL-2.0-or-later，全文见 `references/COPYING.md`。本技能代码为 GPL-3.0-or-later，见仓库根 `LICENSE.md`。分发包含二进制的技能包时，两份许可证都要保留。

## 升级二进制

1. 下载对应平台的新构建，替换 `bin/<平台>/` 下的文件
2. 更新 `tools/binaries.json` 的 `sha256` 与 `bytes`
3. 同步改 `scripts/aria2dl.py` 的 `BINARY_SHA256`
4. 更新本文件的表格
5. 升 `SKILL.md` 的 `version`（包内容变了）
6. 跑 `python tools/build_skill_package.py --out dist`，哈希校验会先拦一次
