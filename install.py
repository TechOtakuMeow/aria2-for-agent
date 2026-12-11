# -*- coding: utf-8 -*-
# aria2-for-agent · 技能安装器
# Copyright (C) 2026 TechOtakuMeow
# SPDX-License-Identifier: GPL-3.0-or-later
"""把这份技能装进本机已有的 AI agent。

技能名、版本从同目录 SKILL.md 读。这个脚本只负责复制，不改任何配置。

    python install.py                 # 探测目录，逐个确认
    python install.py --yes           # 全部装上，不问
    python install.py --list          # 只列出探测结果
    python install.py --dest <目录>   # 只装到指定目录（父目录即技能根）
"""
import argparse
import io
import lzma
import os
import platform
import re
import shutil
import stat
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLE_NAME = "aria2c-bundle.tar.xz"

CANDIDATES = [
    ("~/.workbuddy/skills", "WorkBuddy / CodeBuddy"),
    ("~/.qclaw/skills", "QClaw / OpenClaw"),
    ("~/.claude/skills", "Claude Code"),
    ("./.workbuddy/skills", "当前目录（项目级）"),
    ("./.claude/skills", "当前目录（项目级）"),
]

SKIP = {
    "__pycache__", ".DS_Store", "install.py",
    ".git", ".github", ".cache", ".workbuddy", "dist", "tools", "docs",
    "README.md", ".gitignore", ".gitattributes",
}


def read_meta():
    name, version = "aria2-for-agent", "?"
    try:
        with io.open(os.path.join(HERE, "SKILL.md"), encoding="utf-8") as fh:
            head = fh.read(4000)
    except OSError:
        return name, version
    for line in head.splitlines():
        m = re.match(r"^(name|version):\s*(.+?)\s*$", line)
        if m:
            if m.group(1) == "name":
                name = m.group(2)
            else:
                version = m.group(2)
    return name, version


def detect():
    found = []
    for raw, label in CANDIDATES:
        path = os.path.abspath(os.path.expanduser(raw))
        parent = os.path.dirname(path)
        if os.path.isdir(parent):
            found.append((path, label))
    return found


def platform_tag():
    system = platform.system()
    machine = platform.machine().lower()
    if system == "Windows":
        return "win-x64"
    if system == "Linux":
        return "linux-arm64" if machine in ("aarch64", "arm64") else "linux-x64"
    if system == "Darwin":
        return "macos-arm64" if machine in ("arm64", "aarch64") else "macos-x64"
    return None


def unpack_binaries(dest):
    """装完把本平台要用的二进制准备好：证书解 .xz，aria2c 从 tar.xz 提取。"""
    tag = platform_tag()
    exe = "aria2c.exe" if os.name == "nt" else "aria2c"
    base_dir = os.path.join(dest, "scripts")
    count = 0

    bundle = os.path.join(base_dir, BUNDLE_NAME)
    if tag and os.path.isfile(bundle):
        target = os.path.join(base_dir, tag, exe)
        if not os.path.isfile(target):
            try:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with tarfile.open(bundle, "r:xz") as tf:
                    member = tf.getmember("%s/%s" % (tag, exe))
                    source = tf.extractfile(member)
                    with source, open(target + ".part", "wb") as out:
                        shutil.copyfileobj(source, out, 1 << 20)
                os.replace(target + ".part", target)
                os.chmod(target, os.stat(target).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                count += 1
            except (OSError, KeyError, lzma.LZMAError, tarfile.TarError) as exc:
                print("  提取 %s 失败：%s" % (exe, exc))

    for base, _dirs, files in os.walk(base_dir):
        for fname in files:
            if not fname.endswith(".xz") or fname == BUNDLE_NAME:
                continue
            src = os.path.join(base, fname)
            target = src[:-3]
            if os.path.isfile(target):
                continue
            try:
                with lzma.open(src) as fh, open(target + ".part", "wb") as out:
                    shutil.copyfileobj(fh, out, 1 << 20)
                os.replace(target + ".part", target)
                count += 1
            except (OSError, lzma.LZMAError) as exc:
                print("  解压 %s 失败：%s" % (fname, exc))

    # 证书也在 bundle 里，Linux/macOS 要用
    if os.path.isfile(bundle):
        cert = os.path.join(base_dir, "ca-certificates.crt")
        if not os.path.isfile(cert):
            try:
                with tarfile.open(bundle, "r:xz") as tf:
                    source = tf.extractfile("ca-certificates.crt")
                    with source, open(cert + ".part", "wb") as out:
                        shutil.copyfileobj(source, out, 1 << 20)
                os.replace(cert + ".part", cert)
                count += 1
            except (OSError, KeyError, lzma.LZMAError, tarfile.TarError) as exc:
                print("  提取证书失败：%s" % (exc,))
    return count


def remove_tree(path):
    """逐层删除，避开沙箱把 shutil.rmtree 替换成回收站操作后失败的情况。"""
    if not os.path.isdir(path):
        return
    for base, dirs, files in os.walk(path, topdown=False):
        for name in files:
            try:
                os.remove(os.path.join(base, name))
            except OSError:
                pass
        for name in dirs:
            try:
                os.rmdir(os.path.join(base, name))
            except OSError:
                pass
    try:
        os.rmdir(path)
    except OSError:
        pass


def copy_to(path, force):
    dest = os.path.join(path, NAME)
    if os.path.abspath(dest).startswith(os.path.abspath(HERE) + os.sep):
        print("  目标在技能目录内部，拒绝：%s" % dest)
        return False
    if os.path.isdir(dest):
        if not force:
            print("  已存在，跳过：%s（要覆盖加 --force）" % dest)
            return False
        remove_tree(dest)
    os.makedirs(path, exist_ok=True)
    shutil.copytree(HERE, dest, ignore=lambda _d, names: [n for n in names if n in SKIP])
    unpack_binaries(dest)
    print("  已装到 %s" % dest)
    return True


def main():
    global NAME
    NAME, version = read_meta()
    parser = argparse.ArgumentParser()
    parser.add_argument("--yes", action="store_true", help="不问，全部装")
    parser.add_argument("--force", action="store_true", help="覆盖已存在的同名技能")
    parser.add_argument("--list", action="store_true", help="只列探测结果")
    parser.add_argument("--dest", help="只装到指定目录的父级")
    args = parser.parse_args()

    print("技能：%s %s" % (NAME, version))
    targets = detect()
    if args.dest:
        targets = [(os.path.abspath(os.path.expanduser(args.dest)), "指定")]
    if not targets:
        print("没找到可用的技能目录，用 --dest 指定。")
        return 1

    print("探测到：")
    for path, label in targets:
        print("  [%s] %s" % (label, path))
    if args.list:
        return 0

    installed = 0
    for path, label in targets:
        if args.yes:
            answer = "y"
        else:
            try:
                answer = input("装到 %s? [y/N] " % label).strip().lower()
            except (EOFError, KeyboardInterrupt):
                break
        if answer == "y" and copy_to(path, args.force):
            installed += 1

    if installed:
        print("\n装好了。重启会话或新开一个对话后生效。")
    return 0 if installed else 1


if __name__ == "__main__":
    sys.exit(main())
