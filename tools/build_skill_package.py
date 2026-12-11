# -*- coding: utf-8 -*-
# aria2-for-agent · 技能包装配
# Copyright (C) 2026 TechOtakuMeow
# SPDX-License-Identifier: GPL-3.0-or-later
"""把仓库装配成技能 zip（SkillHub 送审 / GitHub Release / 装本机）。

    python tools/build_skill_package.py --out dist
    python tools/build_skill_package.py --out dist --install

本仓库就是技能本体：仓库根 = 技能根。装配做的事是**排除**非技能文件，
再核对随包二进制的哈希，然后压成顶层目录 aria2-for-agent/ 的 zip。

进包的（唯一清单）：

    SKILL.md
    scripts/aria2dl.py
    scripts/aria2c-bundle.tar.xz（四平台 aria2c）
    scripts/ca-certificates.crt.xz
    references/*.md（含 COPYING.md / AUTHORS.md）
    install.py
    LICENSE.md

二进制放 scripts/ 而不是 bin/：SkillHub 只收文本目录前缀，bin/ 会被判「不允许的文件类型」。

不进包：tools/ docs/ .github/ .cache/ dist/ README.md .git* .workbuddy/

改包内容（文件清单变了）必须升 SKILL.md 的 version。
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NAME = "aria2-for-agent"
BUNDLE_NAME = "aria2c-bundle.tar.xz"

INCLUDE_FILES = ["SKILL.md", "install.py", "LICENSE.md"]
INCLUDE_DIRS = ["scripts", "references"]
INCLUDE_GLOBS = {"references": (".md",), "scripts": (".py", ".xz")}
UNPACKED = {"aria2c", "aria2c.exe", "ca-certificates.crt"}  # 首次运行解压出的产物，不进包
TOP_EXCLUDE = {
    "tools", "docs", ".github", ".cache", "dist", ".git", ".workbuddy",
    "README.md", ".gitignore", ".gitattributes", "archive",
}


def version_from_skill():
    with open(os.path.join(ROOT, "SKILL.md"), encoding="utf-8") as fh:
        m = re.search(r"^version:\s*(\S+)\s*$", fh.read(), re.M)
    return (m.group(1) if m else "0.0.0").lstrip("v")


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_binaries():
    """按 tools/binaries.json 核对随包二进制，缺文件或哈希不对就失败。"""
    manifest_path = os.path.join(HERE, "binaries.json")
    with open(manifest_path, encoding="utf-8") as fh:
        manifest = json.load(fh)
    problems = []
    for entry in manifest["files"]:
        path = os.path.join(ROOT, entry["path"])
        if not os.path.isfile(path):
            problems.append("缺文件 %s" % entry["path"])
            continue
        actual = sha256(path)
        if actual != entry["sha256"]:
            problems.append("哈希不符 %s\n  期望 %s\n  实际 %s" % (entry["path"], entry["sha256"], actual))
    return problems


def check_encoding():
    """py/sh UTF-8 无 BOM 无 CRLF。"""
    problems = []
    for rel in ("scripts/aria2dl.py", "install.py", "tools/build_skill_package.py"):
        path = os.path.join(ROOT, rel)
        if not os.path.isfile(path):
            continue
        data = open(path, "rb").read()
        if data[:3] == b"\xef\xbb\xbf":
            problems.append("%s 带 BOM" % rel)
        if b"\r\n" in data:
            problems.append("%s 含 CRLF" % rel)
    return problems


def collect(stage, slim=False):
    target = os.path.join(stage, NAME)
    os.makedirs(target)
    for rel in INCLUDE_FILES:
        src = os.path.join(ROOT, rel)
        if not os.path.isfile(src):
            raise SystemExit("装配失败：缺 %s" % rel)
        dst = os.path.join(target, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
    for folder in INCLUDE_DIRS:
        src_dir = os.path.join(ROOT, folder)
        if not os.path.isdir(src_dir):
            raise SystemExit("装配失败：缺目录 %s/" % folder)
        allowed = INCLUDE_GLOBS.get(folder)
        for base, dirs, files in os.walk(src_dir):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git")]
            rel_dir = os.path.relpath(base, ROOT)
            for fname in files:
                if fname.endswith(".pyc") or fname == ".DS_Store":
                    continue
                if fname in UNPACKED:
                    continue
                if slim and fname == BUNDLE_NAME:
                    continue  # 轻量包不含二进制，首次运行时下载
                if allowed and not fname.endswith(allowed):
                    continue
                src = os.path.join(base, fname)
                dst = os.path.join(target, rel_dir, fname)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
    # 可执行位（脚本包内一律可执行；二进制首次运行时才生成）
    for rel in ("scripts/aria2dl.py", "install.py"):
        path = os.path.join(target, rel)
        if os.path.isfile(path):
            os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return target


def make_zip(target, out_dir, version, suffix):
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "%s-%s-%s.zip" % (NAME, version, suffix))
    if os.path.exists(out_path):
        os.remove(out_path)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for base, _dirs, files in os.walk(target):
            for fname in sorted(files):
                full = os.path.join(base, fname)
                arc = os.path.relpath(full, os.path.dirname(target))
                info = zipfile.ZipInfo(arc.replace(os.sep, "/"))
                info.date_time = (2026, 1, 1, 0, 0, 0)
                info.compress_type = zipfile.ZIP_DEFLATED
                mode = os.stat(full).st_mode
                info.external_attr = (mode & 0xFFFF) << 16
                with open(full, "rb") as fh:
                    zf.writestr(info, fh.read())
    return out_path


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


def install(target):
    dest_root = os.path.expanduser("~/.workbuddy/skills")
    dest = os.path.join(dest_root, NAME)
    os.makedirs(dest_root, exist_ok=True)
    if os.path.isdir(dest):
        remove_tree(dest)
    shutil.copytree(target, dest)
    for base, _dirs, files in os.walk(os.path.join(dest, "scripts")):
        for fname in files:
            if fname.startswith("aria2c"):
                path = os.path.join(base, fname)
                os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print("已安装到 %s" % dest)
    return dest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=os.path.join(ROOT, "dist"))
    parser.add_argument("--version", help="覆盖 SKILL.md 里的版本号")
    parser.add_argument("--install", action="store_true", help="装配后复制到 ~/.workbuddy/skills/")
    parser.add_argument("--keep-stage", action="store_true")
    args = parser.parse_args()

    version = (args.version or version_from_skill()).lstrip("v")
    problems = check_binaries() + check_encoding()
    if problems:
        print("装配前检查失败：", file=sys.stderr)
        for problem in problems:
            print("  - " + problem, file=sys.stderr)
        return 1

    stage = tempfile.mkdtemp(prefix="aria2fa-")
    try:
        target = collect(stage)
        full_zip = make_zip(target, os.path.abspath(args.out), version, "full")
        print("完整包：%s" % full_zip)
        print("  字节：%d" % os.path.getsize(full_zip))
        print("  sha256：%s" % sha256(full_zip))

        # 轻量包：去掉 bundle，SkillHub 只收文本
        bundle = os.path.join(target, "scripts", BUNDLE_NAME)
        if os.path.isfile(bundle):
            os.remove(bundle)
        slim_zip = make_zip(target, os.path.abspath(args.out), version, "skill")
        slim_size = os.path.getsize(slim_zip)
        print("轻量包：%s" % slim_zip)
        print("  字节：%d" % slim_size)
        print("  sha256：%s" % sha256(slim_zip))
        if slim_size > 1024 * 1024:
            print("  警告：轻量包超过 1 MB，可能混进了二进制", file=sys.stderr)
        if args.install:
            # 装本机要完整版：从 dist 里的完整包重来一次
            target_full = collect(tempfile.mkdtemp(prefix="aria2fa-full-"))
            install(target_full)
    finally:
        if args.keep_stage:
            print("暂存目录：%s" % stage)
        else:
            shutil.rmtree(stage, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
