#!/usr/bin/env python3
"""比对文档改写前后的信息标记，找出改写中可能漏掉的内容。
用法（仓库根目录）：compare-tokens.py <改写前的提交> <文件…>；对每个文件比较该提交中的版本与工作区中的版本。
标记为行内代码、带单位的数字、链接，以及 §、Q、Task、附录引用；改写前有、改写后没有的逐个打印，有缺失时退出 1，取不到改写前的版本时退出 2。
缺失不一定是漏掉：行内代码拆开写、数字换了单位等写法变化同样会列出，要逐条确认；规则见 docs/superpowers/AGENTS.md「改写已有文档」。
"""
import re
import subprocess
import sys

PATTERNS = [
    r"`[^`\n]+`",
    r"\d[\d,.]*\s?(?:KiB|KB|MB|GB|字节|秒|分钟)",
    r"https?://[^\s)\]>]+",
    r"§\d+(?:\.\d+)*|\bQ\d+\b|Task \d+|附录 [A-Z](?:\.\d+)?",
]


def tokens(text):
    found = set()
    for pattern in PATTERNS:
        found.update(re.findall(pattern, text))
    return found


def main(argv):
    if len(argv) < 3:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    rev, files = argv[1], argv[2:]
    total = 0
    for path in files:
        proc = subprocess.run(["git", "show", f"{rev}:{path}"], capture_output=True, encoding="utf-8")
        if proc.returncode != 0:
            print(f"{path}：取不到 {rev} 中的版本：{proc.stderr.strip()}", file=sys.stderr)
            return 2
        with open(path, encoding="utf-8") as fh:
            new = fh.read()
        before = tokens(proc.stdout)
        missing = sorted(before - tokens(new))
        total += len(missing)
        print(f"{path}：{len(before)} 个标记，缺失 {len(missing)} 个")
        for token in missing:
            print(f"  {token}")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
