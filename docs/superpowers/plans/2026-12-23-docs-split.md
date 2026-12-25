# BOM-Ledger — README 拆分与文档去重实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** README 只做入口，其余拆进 `docs/` 下的四份文档；按「一处正文」清理重复；代码注释、说明与已合并 spec、plan 中指路的引用改到新位置；一并处理以前攒下的文档事项，并写下 plan 开头与合并前精简的规则。

**Architecture:** 只改 Markdown、注释与 CI 的文档检查，不改代码与行为。先原样搬移，再按规则去重，便于分别核对没有漏与改得对；已合并的 spec 与 plan 只改指路的引用与「状态」。

**Tech Stack:** Markdown（GitHub 渲染、Mermaid）；`tests/tools/docs/` 的检查脚本；ShellCheck。

**Spec:** [`docs/superpowers/specs/2026-12-23-docs-split-design.md`](../specs/2026-12-23-docs-split-design.md)（下称 spec）

**状态：** 已合并（PR [#6](https://github.com/yuangezhizao/BOM-Ledger/pull/6)，合并提交 `fde9571`）；Task 1–8 已完成，验证与合并前审查见 §5。本 plan 已按 `docs/superpowers/AGENTS.md`「合并前精简」精简：已完成的 Task 只留落地指针，提交的组织以 `git log` 为准。

---

## 1. Global Constraints

- 作者要求进入开发与开发完成后的审查都先征求意见；作者已同意开发（2026-12-24）。
- 分支 `pi/docs-split`，PR 指向 `dev`；执行者不合并。
- 不改代码与行为。`.cursor/` 下的文件与 `scripts/inventree-dev.sh` 只改注释或说明，不做草稿 Build（spec Q2）；用 `git diff` 确认只有注释行变化。
- 已合并的 spec 与 plan：只改指路的引用与「状态」，章节号、Q 号、Task 号不变，`check-samples.sh` 替换的原文不动（spec §3.5）。
- 提交只以 Cursor Agent 为作者，不带 `Co-authored-by`：每次提交前确认两个 `*.cursor.co-author` 的 `CO_AUTHORS` 为空；rebase 与 `--amend` 保留 author time。

## 2. Review Focus

- **没有漏**：旧 README 的每条信息都在新文档中，标记核对见 §4。
- **没有断**：每个「`<文件>`「<节>」」引用与相对链接都能找到目标。
- **一处正文**：同一件事不在两份文档中各写一遍正文，例外只有安全警告与根 `AGENTS.md` 的常用命令。
- **历史不失实**：已合并文档中记事的引用没有被改。

## 3. Tasks

### Task 1：spec 与 plan，推送并开草稿 PR ✅

落地：spec 的 QA；草稿 PR [#6](https://github.com/yuangezhizao/BOM-Ledger/pull/6)。

### Task 2：搬移 ✅

落地：README 与 `docs/deploy.md`、`docs/orders.md`、`docs/stocktake.md`、`docs/cli.md`；`.cursor/inventree-tailscale.sh`、`scripts/inventree-dev.sh`、`scripts/inventree-backup.sh`、根 `Dockerfile`、`bom-ledger-ci.yml` 的注释（spec §3.1、§3.4）。

### Task 3：一处正文与去重 ✅

落地：根 `AGENTS.md`、`.github/AGENTS.md`、`.cursor/AGENTS.md`、README「开发」，以及搬移后与标题重复的三处说法（spec §3.3）。

### Task 4：已合并的 spec 与 plan ✅

落地：5 份 spec 与 PR1、PR3、PR4、PR5 的 plan，`docs/superpowers/AGENTS.md`「改写已有文档」（spec §3.5）。

### Task 5：验证并推送 ✅

落地：§5。

### Task 6：整理提交、精简 plan ✅

落地：本 plan。

### Task 7：一并处理以前攒下的文档事项 ✅

落地：spec §3.7 的表、§3.8 的 plan 开头与 §3.9 的合并前精简；PR #1、#3、#4 的正文；PR 中列出其他仓的评论。

### Task 8：合并前检查，改为 ready ✅

落地：§5 的「合并前检查」与「合并前审查」；PR 正文。作者要求只用一个独立的 `pi -p` 进程审查，不按 PR4、PR5 的做法开三个。

## 4. 可沿用的命令

在仓库根目录运行。移动或改名文档、改标题后，用它核对引用与链接；旧 README 的标记核对与「只改注释」的 diff 核对较简单，不再单列（做法见 spec §3.2、§3.4）。

「`<文件>`「<节>」」与「`<文件>` §N」引用、相对链接是否都能找到目标（只查被 git 跟踪的 `.md`、`.sh`、`.yml`、`Dockerfile`；参数为要跳过的路径前缀）：

```bash
python3 - <<'PY'
import os, re, subprocess, sys
files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "*.md", "*.sh", "*.yml", "Dockerfile"], capture_output=True, text=True, check=True).stdout.split()
heads = {}
def headings(path):
    if path not in heads:
        heads[path] = {re.sub(r"^#+\s*", "", l).strip() for l in open(path, encoding="utf-8") if re.match(r"#{1,6} ", l)} if os.path.exists(path) else None
    return heads[path]
ref = re.compile(r"`?(README(?:\.md)?|tests/README\.md|docs/[a-z]+\.md)`?「([^」]+)」")
numref = re.compile(r"`?(tests/README\.md|docs/[a-z]+\.md)`? §(\d+)")
link = re.compile(r"\]\(((?!https?:|#|mailto:)[^)\s#]+)")
for f in files:
    if any(f.startswith(s) for s in sys.argv[1:]):
        continue
    for n, line in enumerate(open(f, encoding="utf-8"), 1):
        for target, num in numref.findall(line):
            h = headings(target)
            if h is None or not any(x.startswith(num + ". ") for x in h):
                print(f"{f}:{n}: {target} §{num}")
        for target, sec in ref.findall(line):
            path = "README.md" if target == "README" else target
            h = headings(path)
            if h is None or sec.split(" → ")[-1] not in h:
                print(f"{f}:{n}: {target}「{sec}」")
        if f.endswith(".md"):
            for t in link.findall(line):
                if not os.path.exists(os.path.normpath(os.path.join(os.path.dirname(f), t))):
                    print(f"{f}:{n}: 链接 {t}")
PY
```

- 已合并的 spec 与 plan 中记事的引用会被列出，逐条确认是记事而非指路。
- 带编号的文档按「`<文件>` §N」核对编号存在；它们的「节名」引用会因标题带编号而被列出，如已合并 spec 中的 `tests/README.md`「注意」。

## 5. 验证证据

均在 2026-12-24、本 PR 的最终提交上于本机运行。

- **标记**（spec §3.2）：旧 README 的 117 个标记中，新文档缺 5 个，都是有意的改写；搬移的提交上缺失为 0。
  - `Caddyfile`、`docker-compose.yml`、`INVENTREE_TAG=1.7.6`：来自 README「开发」中复述 `scripts/inventree-dev.sh` 步骤的一条，按规则以脚本为准（spec §3.3）。
  - `/api/user/token/`：移进了 `docs/deploy.md` §3 的命令中（spec §3.7）。
  - 一个以 `http://` 开头的「链接」：旧句子「尚未实测」紧跟在 `http://` 之后，被正则连在一起当成了链接，这句已按 spec §3.7 改正。
- **逐行**：旧 README 的非空行中，没有原样出现在新文档中的是 11 个标题（加了编号或改了级别）、10 行表格（日常流程表加了「详见」列，组成表改了引用）与 17 行正文，都是有意改写：改了引用或措辞、与标题重复或拆到别处，README「开发」中与「安装」、脚本重复的 3 行；其中 Caddy 一条与概念表的库位一行是 spec §3.7 改正的过时说法。
- **引用与链接**：本 PR 改动的文件与全部非 superpowers 文件中，引用都能找到标题、相对链接都存在；本 spec 中两处 README「部署」是在引述旧说法。已合并文档中余下 12 处都是记事，`tests/README.md`「注意」实为 §5，仍有效。
- **已合并文档**：`compare-tokens.py ea3c02a` 对改动的 10 份，只有 PR5 plan 缺 8 个标记：7 个来自合并成一句的「文档去重」一项，内容在本 spec §2.2、§3；1 个是 plan 开头删去的「根 `AGENTS.md`「优先级」」一句（spec §3.8）。
- **PR 正文**：PR #1、#3、#4 改为 `blob/dev/` 后，6 个 spec 与 plan 链接都返回 200。
- **Mermaid**：spec 与 `docs/orders.md` 的两张图用 mermaid-cli（`minlag/mermaid-cli`）渲染成功。
- **合并前审查**：作者要求只用一个独立的 `pi -p` 进程（`gemini-4-neon:high`）按 8 项审查 `c87c67a`，约 7 分钟。报 1 条 Important（PR1 plan 附录 A.3 改写后照做会失败：运行脚本之前 `.env` 还不存在）与 5 条 Minor（plan §5 的数字停在 Task 7 之前、旧 README 的总行数、根 `AGENTS.md` 没写检查 `docs/*.md` 的方法、一处提交说明的指代、三处规则措辞与做法不一致），执行者逐条核实都属实，都已修复；修复范围小，由执行者在当前会话中核对，不再复审。GitHub 上的 Codex 对 `c87c67a` 没有提出问题。
- **合并前检查**：通读本 PR 改动的全部文件；用 §4 核对引用与链接，本 PR 改动的文件与全部非 superpowers 文件 0 处，已合并文档中余下的都是记事；逐个提交跑文档检查与 ShellCheck；作者时间、签名与提交说明按根 `AGENTS.md`「提交约定」核对。
- **其他**：`bom-ledger-ci.yml` 的 actionlint 通过（CI 不运行它）；改过注释的三个脚本 `bash -n` 通过；`.cursor/` 的脚本与 `inventree-dev.sh` 的 diff 只有注释行。文档检查、ShellCheck 与全部测试以 PR 上的 CI 为准。

## 6. 与计划的偏离及原因

- **README「开发」还去掉了克隆与建虚拟环境**：拆分后「安装」与「开发」都写了同样的三行，按规则只留「安装」，「开发」只加装开发依赖的一行。
- **指针写「见脚本中的注释」**：spec 原写「见脚本开头」，但 `scripts/inventree-dev.sh` 开头只写用途，步骤在正文的注释中。
- **说明文档加了标题编号**（spec §3.6）：作者在实施后提出，四份文档编号并调整 `cli.md` 的节序，指向它们的引用改为 §N，CI 的文档检查另查这几份；规则加进根 `AGENTS.md` 与 `docs/superpowers/AGENTS.md`「检查」。
- **指路的引用是 14 处**：PR2 spec Q4 的「代价」一条（README「部署」）讲的是当时那段时间的情况，归为记事，不改；PR3 plan「Task 12」中的「用 README 的命令」按正则没有查到，在 Task 7 中补上。
- **插入 Task 7**（spec §3.7、Q4、Q5）：作者在实施后要求一并处理以前攒下的文档事项、统一 plan 的开头、写下合并前精简的规则，审查顺延为 Task 8。
