#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# aria2-for-agent · aria2dl
# Copyright (C) 2026 TechOtakuMeow
# SPDX-License-Identifier: GPL-3.0-or-later
"""aria2dl —— 把 aria2 变成 AI 能直接调用的下载器。

    前台：  python scripts/aria2dl.py get <URL> [-d 目录] [--json]
    后台：  python scripts/aria2dl.py get <URL> -d 目录 --detach
    查进度：python scripts/aria2dl.py status <任务ID>
    等完成：python scripts/aria2dl.py wait <任务ID>
    取消：  python scripts/aria2dl.py cancel <任务ID>
    自检：  python scripts/aria2dl.py doctor

只用标准库，Python 3.8+。随包带 aria2c 与 CA 证书，不依赖系统安装。
"""
import argparse
import json
import lzma
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.parse
import uuid

VERSION = "1.0.0"
NAME = "aria2-for-agent"
BUNDLE_NAME = "aria2c-bundle.tar.xz"
BUNDLE_SHA256 = "71580127921a5b26a638f3c4659155009b2e58004d125fe7fa0b49d649fba583"
BUNDLE_URL = "https://github.com/TechOtakuMeow/aria2-for-agent/releases/download/v{version}/aria2c-bundle.tar.xz"

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

EXIT_REASONS = {
    0: "成功",
    1: "未知错误",
    2: "超时",
    3: "资源不存在（404）",
    4: "达到最大重试次数",
    5: "速度低于阈值且超时",
    6: "网络问题",
    7: "下载未完成",
    8: "服务器不支持断点续传",
    9: "磁盘空间不足",
    10: "文件大小或校验值不一致",
    11: "同一文件已在下载队列",
    12: "同一种子已在下载",
    13: "文件已存在",
    14: "重命名失败",
    15: "无法打开文件",
    16: "无法创建或截断文件",
    17: "文件系统错误",
    18: "无法创建目录",
    19: "域名解析失败",
    20: "Metalink 解析失败",
    21: "FTP 命令失败",
    22: "HTTP 响应头异常",
    23: "重定向次数过多",
    24: "HTTP 认证失败（401）",
    25: "ETag 与本地文件不一致",
    26: "文件不存在",
    27: "磁力链接格式错误",
    28: "参数错误",
    29: "服务器无法处理请求",
    30: "RPC 响应解析失败",
    31: "保留错误码",
    32: "校验值不匹配",
}


# ---------------------------------------------------------------- 环境探测

def tool_root():
    """scripts/ 所在目录。源码布局是仓库根，包内布局是 scripts/ 的上一级。"""
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (here, os.path.dirname(here)):
        if os.path.isdir(os.path.join(cand, "scripts")):
            return cand
    return os.path.dirname(here)


def binary_dir(root, tag=None):
    """二进制与证书所在目录。SkillHub 版放在 scripts/ 下（平台只收文本目录）。"""
    base = os.path.join(root, "scripts")
    return os.path.join(base, tag) if tag else base


def platform_tag():
    """包内 bin/ 下的平台目录名。"""
    system = platform.system()
    machine = platform.machine().lower()
    if system == "Windows":
        return "win-arm64" if machine in ("arm64", "aarch64") else "win-x64"
    if system == "Linux":
        return "linux-arm64" if machine in ("aarch64", "arm64") else "linux-x64"
    if system == "Darwin":
        return "macos-arm64" if machine in ("arm64", "aarch64") else "macos-x64"
    return None


def exe_name():
    return "aria2c.exe" if os.name == "nt" else "aria2c"


def extract_member(bundle, member, target):
    """从 bundle 提取 member 到 target。原子替换，失败不留半截文件。"""
    if os.path.isfile(target):
        make_executable(target)
        return target
    tmp = target + ".part"
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with tarfile.open(bundle, "r:xz") as tf:
            try:
                info = tf.getmember(member)
            except KeyError:
                return None
            source = tf.extractfile(info)
            if source is None:
                return None
            with source, open(tmp, "wb") as out:
                shutil.copyfileobj(source, out, 1 << 20)
        os.replace(tmp, target)
        make_executable(target)
        return target
    except (OSError, lzma.LZMAError, tarfile.TarError) as exc:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        sys.stderr.write("解压 %s 失败：%s\n" % (bundle, exc))
        return None


def find_aria2(explicit=None):
    """返回 (路径, 来源)。顺序：包内 → 用户缓存 → 按需下载 → PATH。"""
    if explicit:
        path = os.path.abspath(explicit)
        return (path, "指定") if os.path.isfile(path) else (None, None)
    tag = platform_tag()
    root = tool_root()
    if tag:
        for cand_tag in (tag, "win-x64" if tag == "win-arm64" else None):
            if not cand_tag:
                continue
            # 包内已提取
            path = os.path.join(binary_dir(root, cand_tag), exe_name())
            if os.path.isfile(path):
                make_executable(path)
                return path, "随包"
            bundle = os.path.join(binary_dir(root), BUNDLE_NAME)
            if os.path.isfile(bundle) and extract_member(bundle, "%s/%s" % (cand_tag, exe_name()), path):
                return path, "随包"
            # 用户缓存（SkillHub 轻量包首次使用后放在这里）
            cached = os.path.join(data_dir(), "bin", cand_tag, exe_name())
            if os.path.isfile(cached):
                make_executable(cached)
                return cached, "缓存"
            # 轻量包：没有随包二进制，取一次并缓存
            bundle = ensure_bundle(root)
            if bundle and extract_member(bundle, "%s/%s" % (cand_tag, exe_name()), cached):
                return cached, "已下载"
    for name in ("aria2c", "aria2c.exe"):
        found = shutil.which(name)
        if found:
            return found, "系统 PATH"
    return None, None


def find_ca():
    if os.name == "nt":
        # Windows 构建走 WinTLS，用系统信任库，自定义 CA 文件会被忽略。
        return None
    root = tool_root()
    local = os.path.join(binary_dir(root), "ca-certificates.crt")
    if os.path.isfile(local):
        return local
    cached = os.path.join(data_dir(), "ca-certificates.crt")
    if os.path.isfile(cached):
        return cached
    bundle = os.path.join(binary_dir(root), BUNDLE_NAME)
    if os.path.isfile(bundle) and extract_member(bundle, "ca-certificates.crt", local):
        return local
    bundle = ensure_bundle(root)
    if bundle and extract_member(bundle, "ca-certificates.crt", cached):
        return cached
    for path in (
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/pki/tls/certs/ca-bundle.crt",
        "/usr/local/etc/openssl/cert.pem",
    ):
        if os.path.isfile(path):
            return path
    return None


def make_executable(path):
    if os.name != "nt":
        mode = os.stat(path).st_mode
        if not mode & 0o111:
            os.chmod(path, mode | 0o755)


def aria2_version(exe):
    try:
        proc = subprocess.run(
            [exe, "--version"], capture_output=True, text=True, errors="replace", timeout=15
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in (proc.stdout or "").splitlines():
        m = re.match(r"aria2 version (\S+)", line)
        if m:
            return m.group(1)
    return None


# ---------------------------------------------------------------- 通用工具

def human_size(num):
    if num is None:
        return "?"
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(num)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return "%.1f %s" % (value, unit) if unit != "B" else "%d B" % value
        value /= 1024
    return "%.1f TB" % value


def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return name[:200] or None


def infer_name(url, explicit):
    if explicit:
        return safe_name(explicit)
    parsed = urllib.parse.urlparse(url)
    base = urllib.parse.unquote(os.path.basename(parsed.path.rstrip("/")))
    if base and not base.startswith("."):
        return safe_name(base)
    return None


def check_url(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ("http", "https", "ftp"):
        raise ValueError("只支持 http/https/ftp，收到：%s" % (url[:120]))
    if not parsed.netloc:
        raise ValueError("URL 缺少主机名：%s" % (url[:120]))


def pid_alive(pid):
    if not pid:
        return False
    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == 259
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def write_json(path, payload):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def tasks_dir():
    path = os.path.join(os.path.expanduser("~"), ".aria2dl", "tasks")
    os.makedirs(path, exist_ok=True)
    return path


def data_dir():
    path = os.path.join(os.path.expanduser("~"), ".aria2dl")
    os.makedirs(path, exist_ok=True)
    return path


def sha256_file(path):
    import hashlib

    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_bundle(url, dest):
    """下载 bundle 到 dest，校验 sha256 后原子替换。urllib 足够，此时还没有 aria2。"""
    import urllib.request

    tmp = dest + ".part"
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    sys.stderr.write("首次使用，正在下载 aria2 内核（8.5 MB）…\n")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": DEFAULT_UA})
        with urllib.request.urlopen(req, timeout=60) as resp, open(tmp, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = resp.read(1 << 16)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if total and done % (1 << 20) < (1 << 16):
                    sys.stderr.write("\r  已下载 %d%%" % (done * 100 // total))
    except Exception as exc:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        sys.stderr.write("\n下载失败：%s\n" % exc)
        return None
    sys.stderr.write("\n")

    got = sha256_file(tmp)
    if got != BUNDLE_SHA256:
        try:
            os.remove(tmp)
        except OSError:
            pass
        sys.stderr.write("校验失败：期望 %s，实际 %s\n" % (BUNDLE_SHA256[:12], got[:12]))
        return None
    os.replace(tmp, dest)
    return dest


def ensure_bundle(root):
    """定位可用的 bundle：包内 → 用户缓存 → 下载。"""
    local = os.path.join(binary_dir(root), BUNDLE_NAME)
    if os.path.isfile(local):
        return local
    cached = os.path.join(data_dir(), "cache", BUNDLE_NAME)
    if os.path.isfile(cached) and sha256_file(cached) == BUNDLE_SHA256:
        return cached
    url = os.environ.get("ARIA2FA_BUNDLE_URL") or BUNDLE_URL.format(version=VERSION)
    return download_bundle(url, cached)


# ---------------------------------------------------------------- aria2 调用

def aria2_args(exe, opts, ca, log_path=None, single=True):
    threads = max(1, min(int(opts.threads), 16))
    limit_flag = "--max-download-limit" if single else "--max-overall-download-limit"
    args = [
        exe,
        "--no-conf=true",
        "--enable-color=false",
        "--console-log-level=warn",
        "--show-console-readout=true" if opts.progress else "--show-console-readout=false",
        "--summary-interval=5",
        "--max-connection-per-server=%d" % threads,
        "--split=%d" % threads,
        "--min-split-size=1M",
        "--continue=true",
        "--max-tries=%d" % max(1, int(opts.retries)),
        "--retry-wait=3",
        "--connect-timeout=%d" % max(5, int(opts.timeout)),
        "--timeout=%d" % max(5, int(opts.timeout)),
        "--file-allocation=none",
        "--auto-file-renaming=%s" % ("false" if opts.overwrite else "true"),
        "--allow-overwrite=%s" % ("true" if opts.overwrite else "false"),
        "--content-disposition-default-utf8=true",
        "--user-agent=%s" % (opts.user_agent or DEFAULT_UA),
    ]
    if opts.insecure:
        args.append("--check-certificate=false")
    else:
        args.append("--check-certificate=true")
        if ca:
            args.append("--ca-certificate=%s" % ca)
    if opts.limit:
        args.append("%s=%s" % (limit_flag, opts.limit))
    if opts.proxy:
        args.append("--all-proxy=%s" % opts.proxy)
    for header in opts.header or []:
        args.append("--header=%s" % header)
    if log_path:
        args += ["--log=%s" % log_path, "--log-level=notice"]
    return args


def locate_result(dest, name, before):
    """下载结束后定位落盘文件。"""
    try:
        after = [f for f in os.listdir(dest) if not f.endswith(".aria2")]
    except OSError:
        return None
    if name:
        for cand in [name, name + ".1", name + ".2"]:
            path = os.path.join(dest, cand)
            if os.path.isfile(path):
                return path
        for f in after:
            if f.startswith(name + "."):
                return os.path.join(dest, f)
    fresh = [f for f in after if f not in before]
    if fresh:
        newest = max(fresh, key=lambda f: os.path.getmtime(os.path.join(dest, f)))
        return os.path.join(dest, newest)
    return None


def parse_progress_line(line):
    """从 aria2 的 console readout 行取百分比、速度、ETA。"""
    m = re.search(r"\((\d{1,3})%\)", line)
    if not m:
        return None
    parts = {"percent": int(m.group(1))}
    speed = re.search(r"DL:([0-9.]+[KMG]?i?B)", line)
    if speed:
        parts["speed"] = speed.group(1)
    eta = re.search(r"ETA:([0-9hms]+)", line)
    if eta:
        parts["eta"] = eta.group(1)
    return parts


def read_progress(log_path):
    """从 aria2 日志尾部取百分比、速度、ETA。"""
    if not log_path or not os.path.isfile(log_path):
        return {}
    try:
        with open(log_path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 4096))
            tail = fh.read().decode("utf-8", "replace")
    except OSError:
        return {}
    percent = re.findall(r"\((\d{1,3})%\)", tail)
    speed = re.findall(r"DL:([0-9.]+[KMG]?i?B)", tail)
    eta = re.findall(r"ETA:([0-9hms]+)", tail)
    result = {}
    if percent:
        result["percent"] = int(percent[-1])
    if speed:
        result["speed"] = speed[-1]
    if eta:
        result["eta"] = eta[-1]
    return result


def clean_env():
    """去掉环境里的代理变量。aria2 会读 http_proxy/https_proxy，
    继承开发机的代理会让本地地址和直连目标都绕路。代理只认 --proxy。"""
    env = os.environ.copy()
    for key in (
        "http_proxy", "https_proxy", "all_proxy", "ftp_proxy",
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "FTP_PROXY",
    ):
        env.pop(key, None)
    return env


def download_one(url, opts, exe, ca, log_path=None, progress_cb=None):
    dest = os.path.abspath(os.path.expanduser(opts.dir))
    os.makedirs(dest, exist_ok=True)
    before = set(os.listdir(dest))
    name = infer_name(url, opts.out)
    cmd = aria2_args(exe, opts, ca, log_path=log_path, single=True)
    cmd += ["-d", dest]
    if name:
        cmd += ["-o", name]
    if opts.checksum:
        cmd += ["--checksum=%s" % opts.checksum]
    cmd.append(url)

    started = time.monotonic()
    stdout_lines = []
    stderr_text = ""
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            bufsize=1,
            env=clean_env(),
        )
        for line in proc.stdout:
            stdout_lines.append(line.rstrip())
            if parts := parse_progress_line(line):
                if progress_cb:
                    progress_cb(parts)
        stderr_text = (proc.stderr.read() or "").strip()
        code = proc.wait()
    except KeyboardInterrupt:
        return {"url": url, "ok": False, "code": None, "message": "被用户中断"}
    except OSError as exc:
        return {"url": url, "ok": False, "code": None, "message": "无法启动 aria2：%s" % exc}
    elapsed = round(time.monotonic() - started, 2)
    stdout_text = "\n".join(stdout_lines[-200:])

    path = locate_result(dest, name, before)
    size = os.path.getsize(path) if path and os.path.isfile(path) else None
    item = {
        "url": url,
        "ok": code == 0 and bool(path) and (size or 0) > 0,
        "code": code,
        "message": EXIT_REASONS.get(code, "退出码 %s" % code),
        "path": path,
        "bytes": size,
        "seconds": elapsed,
        "speed_bps": int(size / elapsed) if size and elapsed > 0 else None,
    }
    if not item["ok"]:
        detail = ["cmd: " + " ".join(cmd)] + stderr_text.splitlines()[-8:] + stdout_text.splitlines()[-8:]
        if log_path:
            detail += read_log_tail(log_path)
        item["detail"] = [line for line in detail if line.strip()][-14:]
    return item


def read_log_tail(log_path, lines=10):
    try:
        with open(log_path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 8192))
            text = fh.read().decode("utf-8", "replace")
    except OSError:
        return []
    return [line for line in text.splitlines() if line.strip()][-lines:]


# ---------------------------------------------------------------- 命令实现

def cmd_get(opts):
    for url in opts.urls:
        check_url(url)
    exe, source = find_aria2(opts.aria2)
    if not exe:
        tag = platform_tag()
        if tag == "macos-x64":
            hint = "Intel Mac 没有随包 aria2c，装一份：brew install aria2，或从 GitHub 下官方构建放进 PATH。"
        elif tag and tag.startswith("macos"):
            hint = "装一份 aria2：brew install aria2。"
        elif tag and tag.startswith("linux"):
            hint = "装一份 aria2：apt install aria2 / dnf install aria2 / pacman -S aria2。"
        else:
            hint = "装一份 aria2，或把 aria2c 放进 PATH。"
        return fail(opts, "找不到 aria2c（当前平台 %s）。%s" % (tag or platform.system(), hint))
    ca = find_ca()

    if opts.detach:
        return start_detached(opts, exe, ca)

    items = []
    log_path = os.path.join(tasks_dir(), "foreground-%s.log" % time.strftime("%H%M%S"))
    for url in opts.urls:
        if not opts.quiet and not opts.json:
            print("→ %s" % url, flush=True)
        items.append(download_one(url, opts, exe, ca, log_path=log_path))
    ok = all(item["ok"] for item in items)
    payload = {
        "ok": ok,
        "engine": "aria2 %s (%s)" % (aria2_version(exe) or "?", source),
        "items": items,
    }
    return emit(opts, payload, ok)


def start_detached(opts, exe, ca):
    task_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    task_file = os.path.join(tasks_dir(), task_id + ".json")
    payload = {
        "id": task_id,
        "status": "running",
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "updated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "dir": os.path.abspath(os.path.expanduser(opts.dir)),
        "urls": opts.urls,
        "items": [],
        "pid": None,
        "log": os.path.join(tasks_dir(), task_id + ".log"),
    }
    write_json(task_file, payload)
    arg_file = os.path.join(tasks_dir(), task_id + ".args.json")
    write_json(arg_file, serialize_opts(opts))

    cmd = [sys.executable, os.path.abspath(__file__), "_run", task_file, arg_file, exe, ca or ""]
    kwargs = {"close_fds": True}
    if os.name == "nt":
        # 不用 DETACHED_PROCESS：它会让子进程脱离窗口站，WinTLS 与部分沙箱环境
        # 下 aria2 会起不来。CREATE_NO_WINDOW 同样不弹窗，但保留正常的进程环境。
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(cmd, **kwargs)
    payload["pid"] = proc.pid
    write_json(task_file, payload)

    result = {
        "ok": True,
        "task_id": task_id,
        "pid": proc.pid,
        "dir": payload["dir"],
        "status_cmd": "aria2dl.py status %s" % task_id,
        "wait_cmd": "aria2dl.py wait %s" % task_id,
    }
    return emit(opts, result, True)


def serialize_opts(opts):
    keys = (
        "dir", "out", "threads", "limit", "header", "checksum", "proxy",
        "timeout", "retries", "overwrite", "insecure", "progress", "user_agent",
        "quiet", "json",
    )
    return {key: getattr(opts, key) for key in keys}


def cmd__run(task_file, arg_file, exe, ca):
    """后台子进程入口：跑完后把结果写回任务文件。"""
    opts = argparse.Namespace(**read_json(arg_file, {}))
    opts.progress = True  # 后台无控制台，readout 只进管道，用于解析进度
    payload = read_json(task_file, {}) or {}
    payload["status"] = "running"
    write_json(task_file, payload)

    def on_progress(parts):
        payload.update(parts)
        payload["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
        write_json(task_file, payload)

    items = []
    for url in payload.get("urls", []):
        item = download_one(url, opts, exe, ca or None, log_path=payload.get("log"), progress_cb=on_progress)
        items.append(item)
        payload["items"] = items
        payload["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
        write_json(task_file, payload)
    payload["status"] = "done" if all(i["ok"] for i in items) else "failed"
    payload["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write_json(task_file, payload)
    return 0


def cmd_status(opts):
    directory = tasks_dir()
    if opts.task_id:
        payload = read_json(os.path.join(directory, opts.task_id + ".json"))
        if not payload:
            return fail(opts, "找不到任务 %s" % opts.task_id)
        tasks = [payload]
    else:
        files = sorted(
            (f for f in os.listdir(directory) if f.endswith(".json") and not f.endswith(".args.json")),
            key=lambda f: os.path.getmtime(os.path.join(directory, f)),
            reverse=True,
        )[:20]
        tasks = [read_json(os.path.join(directory, f), {}) for f in files]
        tasks = [t for t in tasks if t]

    for task in tasks:
        if task.get("status") == "running" and not pid_alive(task.get("pid")):
            task["status"] = "lost"
            task["note"] = "进程已不存在，任务可能被系统终止"
        task.update(read_progress(task.get("log")))

    if opts.json:
        print(json.dumps(tasks if not opts.task_id else tasks[0], ensure_ascii=False, indent=2))
        return 0

    if not tasks:
        print("没有任务。")
        return 0
    for task in tasks:
        line = "%s  %s  %s%%  %s/s  ETA %s" % (
            task.get("id", "?"),
            task.get("status", "?").upper(),
            task.get("percent", "—"),
            task.get("speed", "—"),
            task.get("eta", "—"),
        )
        print(line)
        for item in task.get("items", []):
            mark = "✔" if item.get("ok") else "✘"
            detail = item.get("path") or item.get("message") or ""
            print("   %s %s" % (mark, detail))
    return 0


def cmd_wait(opts):
    task_path = os.path.join(tasks_dir(), opts.task_id + ".json")
    if not os.path.isfile(task_path):
        return fail(opts, "找不到任务 %s" % opts.task_id)
    deadline = time.monotonic() + max(1, int(opts.timeout))
    while True:
        task = read_json(task_path, {}) or {}
        status = task.get("status")
        if status in ("done", "failed"):
            return finish_task(opts, task)
        if status == "running" and not pid_alive(task.get("pid")):
            task["status"] = "lost"
            task["note"] = "进程已不存在，任务可能被系统终止"
            write_json(task_path, task)
            return fail(opts, "任务进程已消失，未正常结束")
        if time.monotonic() >= deadline:
            task.update(read_progress(task.get("log")))
            if opts.json:
                print(json.dumps(task, ensure_ascii=False, indent=2))
            else:
                print("仍在下载：%s%%  %s/s  ETA %s（任务 %s）" % (
                    task.get("percent", "—"), task.get("speed", "—"),
                    task.get("eta", "—"), opts.task_id))
            return 2
        time.sleep(2)


def finish_task(opts, task):
    payload = {
        "ok": task.get("status") == "done",
        "task_id": task.get("id"),
        "status": task.get("status"),
        "dir": task.get("dir"),
        "items": task.get("items", []),
    }
    return emit(opts, payload, payload["ok"])


def cmd_cancel(opts):
    task_path = os.path.join(tasks_dir(), opts.task_id + ".json")
    task = read_json(task_path, {}) or {}
    pid = task.get("pid")
    if not pid or not pid_alive(pid):
        return fail(opts, "任务不在运行中")
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    else:
        try:
            os.killpg(os.getpgid(pid), 15)
        except OSError:
            os.kill(pid, 15)
    task["status"] = "cancelled"
    task["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write_json(task_path, task)
    return emit(opts, {"ok": True, "task_id": opts.task_id, "status": "cancelled"}, True)


def cmd_doctor(opts):
    exe, source = find_aria2(opts.aria2)
    ca = find_ca()
    report = {
        "platform": "%s %s (%s)" % (platform.system(), platform.release(), platform_tag() or "未识别"),
        "python": platform.python_version(),
        "aria2": {
            "path": exe,
            "source": source,
            "version": aria2_version(exe) if exe else None,
        },
        "ca_bundle": ca or ("系统信任库（WinTLS）" if os.name == "nt" else None),
        "tasks_dir": tasks_dir(),
        "ok": bool(exe),
    }
    if not exe:
        report["hint"] = "没有可用 aria2c：当前平台包里没有，PATH 里也没有"
    if not ca and os.name != "nt":
        report["warning"] = "没有 CA 证书，HTTPS 证书校验可能失效"
    return emit(opts, report, report["ok"])


# ---------------------------------------------------------------- 输出

def emit(opts, payload, ok):
    if opts.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if ok else 1
    if payload.get("ok") and "items" in payload:
        for item in payload["items"]:
            mark = "✔" if item["ok"] else "✘"
            if item["ok"]:
                print("%s %s" % (mark, item["path"]))
                print("  %s / %ss / %s/s" % (
                    human_size(item.get("bytes")), item.get("seconds"),
                    human_size(item.get("speed_bps")) + "/s" if item.get("speed_bps") else "?",
                ))
            else:
                print("%s %s" % (mark, item["url"]))
                print("  %s" % item.get("message"))
                for line in item.get("detail", []):
                    print("  " + line)
        return 0 if ok else 1
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def fail(opts, message):
    if opts.json:
        print(json.dumps({"ok": False, "error": message}, ensure_ascii=False, indent=2))
    else:
        print("✘ " + message, file=sys.stderr)
    return 1


# ---------------------------------------------------------------- 入口

def build_parser():
    parser = argparse.ArgumentParser(
        prog="aria2dl",
        description="aria2 下载执行器：多连接、断点续传、可后台、结果可解析。",
    )
    parser.add_argument("--version", action="version", version="aria2dl %s" % VERSION)
    sub = parser.add_subparsers(dest="command")

    get = sub.add_parser("get", help="下载一个或多个 URL")
    get.add_argument("urls", nargs="+", help="http / https / ftp 地址")
    get.add_argument("-d", "--dir", default=".", help="保存目录，默认当前目录")
    get.add_argument("-o", "--out", help="输出文件名（单 URL 时生效）")
    get.add_argument("-x", "--threads", type=int, default=8, help="每文件连接数，默认 8")
    get.add_argument("-l", "--limit", help="限速，如 2M、500K")
    get.add_argument("-H", "--header", action="append", help="附加请求头，可重复")
    get.add_argument("--checksum", help="校验值，如 sha-256=abcd…")
    get.add_argument("--proxy", help="代理，如 http://127.0.0.1:7890")
    get.add_argument("--timeout", type=int, default=30, help="连接与传输超时秒数")
    get.add_argument("--retries", type=int, default=5, help="最大重试次数")
    get.add_argument("--user-agent", dest="user_agent", help="自定义 UA")
    get.add_argument("--overwrite", action="store_true", help="覆盖同名文件（默认自动改名）")
    get.add_argument("--insecure", action="store_true", help="跳过 HTTPS 证书校验，仅限用户确认后使用")
    get.add_argument("--progress", action="store_true", help="显示 aria2 原生进度")
    get.add_argument("--detach", action="store_true", help="后台下载，立即返回任务 ID")
    get.add_argument("--aria2", help="指定 aria2c 路径")
    get.add_argument("--json", action="store_true", help="JSON 输出")
    get.add_argument("--quiet", action="store_true", help="安静模式")

    status = sub.add_parser("status", help="查看任务状态")
    status.add_argument("task_id", nargs="?", help="任务 ID，省略则列最近任务")
    status.add_argument("--json", action="store_true")

    wait = sub.add_parser("wait", help="等待任务结束")
    wait.add_argument("task_id")
    wait.add_argument("--timeout", type=int, default=600, help="最长等待秒数，默认 600")
    wait.add_argument("--json", action="store_true")

    cancel = sub.add_parser("cancel", help="取消任务")
    cancel.add_argument("task_id")
    cancel.add_argument("--json", action="store_true")

    doctor = sub.add_parser("doctor", help="检查运行环境")
    doctor.add_argument("--aria2")
    doctor.add_argument("--json", action="store_true")

    run = sub.add_parser("_run")
    run.add_argument("task_file")
    run.add_argument("arg_file")
    run.add_argument("exe")
    run.add_argument("ca", nargs="?", default="")
    return parser


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    parser = build_parser()
    opts = parser.parse_args(argv)
    if opts.command == "get":
        return cmd_get(opts)
    if opts.command == "status":
        return cmd_status(opts)
    if opts.command == "wait":
        return cmd_wait(opts)
    if opts.command == "cancel":
        return cmd_cancel(opts)
    if opts.command == "doctor":
        return cmd_doctor(opts)
    if opts.command == "_run":
        return cmd__run(opts.task_file, opts.arg_file, opts.exe, opts.ca)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
