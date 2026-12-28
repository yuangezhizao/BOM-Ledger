# BOM-Ledger — 代码格式化与基础 Lint 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 全部 Python 代码由 ruff 统一格式化，行为不变；CI 检查格式与 Lint。

**Architecture:** 配置、手工修正、导入排序、格式化各自成一个提交，格式化提交只含工具的改动；两个机械提交的哈希写进 `.git-blame-ignore-revs`。CI 新增一个只检查、不改文件的 job。

**Tech Stack:** Python 3.12、ruff 0.17.8、pytest、GitHub Actions。

**Spec:** [`docs/superpowers/specs/2026-12-26-ruff-format-design.md`](../specs/2026-12-26-ruff-format-design.md)（下称 spec）

**状态：** 已合并（PR #9，合并提交 `1bc750b`）；Task 1–8 已完成，验证见 §4，合并前审查见 §5。已完成的 Task 只留落地指针。

---

## 1. Global Constraints

- 作者看过草稿 PR 并同意后才改代码；审查与调用子代理另外征求同意；执行者不合并。
- 本 PR 合并前不开其他改 Python 代码的分支。
- 不改测试的预期结果，不削弱断言（`B905` 使两处 CSV 断言多了长度检查），不顺手重构；发现的缺陷只记下来。
- 导入排序与格式化两个提交只含 ruff 的改动，不手改。
- 作者的实例 `~/inventree-dev` 有真实数据，不在上面运行集成测试；用 `~/inventree-test`（PR7 plan 附录 A.1）与 CI。
- 两个机械提交之前的提交不再改动，否则它们的哈希会变；修正并入其后的提交。

## 2. Review Focus

- **格式化提交**：前后每个文件的 AST 相同；没有改到 `tests/tools/docs/`、`*.md`。
- **`strict=True`**：`taobao_sync.py` 的商品行与分摊金额总是一一对应，正常导入不会因此报错。
- **`.git-blame-ignore-revs`**：两个哈希都在 PR 的提交中，改为 ready 前再核对。
- **CI**：格式不合格与 Lint 报错时都会失败，不只是警告。

## 3. Tasks

### Task 1：ruff 配置与依赖 ✅

落地：`pyproject.toml`（spec §3.3）。

### Task 2：手工处理 16 处 Lint ✅

落地：`src/bom_ledger/` 的 `taobao_sync.py`、`inventree_client.py`、`sheets.py` 与 5 个单元测试文件（spec Q6）。

### Task 3：导入排序 ✅

落地：单独的提交，哈希见 `.git-blame-ignore-revs`。

### Task 4：格式化 ✅

落地：单独的提交，哈希见 `.git-blame-ignore-revs`。

### Task 5：`.git-blame-ignore-revs` ✅

落地：`.git-blame-ignore-revs`、README「开发」（spec §3.2）。

### Task 6：CI 与说明文档 ✅

落地：`bom-ledger-ci.yml` 的 `ruff` job、`.github/AGENTS.md`、根 `AGENTS.md`、`tests/README.md` §1（spec §3.4）。

### Task 7：整体验证 ✅

落地：§4。

### Task 8：合并前审查，改为 ready ✅

落地：§5；审查记录在 PR 评论区。只能用 **Create a merge commit** 合并。

## 4. 验证证据

- **格式化没有改变代码**：格式化提交前后，每个 Python 文件的 AST 相同（附录 A.1）；没有改到 `tests/tools/docs/` 与 `*.md`。
- **全部测试**：在空实例 `~/inventree-test` 上运行 339 个，全部通过，没有 skipped。
- **CI 的检查会失败**：在本机原样运行 `ruff` job 的命令，现状通过；格式不合格、有没用到的导入时各报出文件与行号并失败；`pyproject.toml` 中没有 ruff 或写成 `>=`、`0.17.*` 等范围时，在安装一步失败。
- **`git blame`**：`orders_sync.py` 的 457 行中，不忽略时 161 行归到两个机械提交，忽略后剩 8 行。

## 5. 合并前审查

- **第 1 轮，全量**（`gpt-6.3-astra`，`high`）：没有 Critical；1 条 Important、2 条 Minor，核实后都已修正。
  - CI 接受 `ruff==0.17.*` 这样的范围，装到的版本可能与本机不同；改为只接受精确版本。
  - 「ruff 与 Black 逐字节相同」漏写了先整理导入顺序的前提。
  - 「不改测试的断言」与 `B905` 的改动不符。
- **第 2 轮，全量**（`gemini-4-neon`，`high`，不告诉第 1 轮查出过什么）：没有问题；§5 所记的修正都已核实。

## 附录 A

### A.1 核对格式化没有改变代码

格式化之后、提交之前，在仓库根目录运行，与 `HEAD` 比较：

```bash
python3 - <<'EOF'
import ast, subprocess
files = subprocess.check_output(["git", "ls-files", "*.py"], text=True).split()
old = lambda f: subprocess.check_output(["git", "show", f"HEAD:{f}"], text=True)
bad = [f for f in files if ast.dump(ast.parse(old(f))) != ast.dump(ast.parse(open(f, encoding="utf-8").read()))]
print("AST 不同：", bad)
EOF
```

### A.2 核对 `.git-blame-ignore-revs`

每个哈希都应在当前分支中，没有输出即通过；合并后把 `HEAD` 换成 `origin/dev` 再核对一次：

```bash
grep -v '^#' .git-blame-ignore-revs | while read -r h; do [ -z "$h" ] || git merge-base --is-ancestor "$h" HEAD || echo "不在分支中：$h"; done
```
