# BOM-Ledger — 代码格式化与基础 Lint 设计规格

- **日期**：2026-12-26
- **状态**：已合并（PR #9，合并提交 `1bc750b`）；Q1–Q7 均已定；验证见 plan §4，合并前审查见 plan §5
- **分支**：`pi/ruff-format`，起点 `origin/dev` `ee67260`（PR [#8](https://github.com/yuangezhizao/BOM-Ledger/pull/8) 合入），PR [#9](https://github.com/yuangezhizao/BOM-Ledger/pull/9)
- **范围来源**：作者 2026-12-26 要求先做代码格式化与基础 Lint，重构另开 PR
- **关联计划**：[`../plans/2026-12-26-ruff-format.md`](../plans/2026-12-26-ruff-format.md)

---

## 1. 背景与目标

仓库没有格式化与 Lint 的配置，行宽和换行全凭手写。在重构与 BOM 导入之前统一格式，之后的 diff 只剩真正的改动。

1. 全部 Python 代码由同一个工具格式化，行为不变。
2. CI 检查格式与基础 Lint。
3. `git blame` 跳过只改格式的提交。

**不在本规格范围**：重构；共用脚本 `tests/tools/docs/`（Q3）。

## 2. 现状

### 2.1 行宽

没有统一的行宽。4142 行非空代码（不含 `tests/tools/docs/`）的宽度如下，一个汉字按 2 格算，与 ruff 的算法相同：

| 超过的宽度 | 行数 | 占比 |
|---|---|---|
| 88 | 830 | 20% |
| 100 | 550 | 13% |
| 120 | 244 | 6% |
| 140 | 73 | 2% |

95% 的行不超过 124。

### 2.2 ruff 与 Black 的区别

Black 只做格式化；ruff 是格式化与 Lint 合一的工具，它的格式化以替代 Black 为目标。2026-12-26 用 Black 26.12.0 与 ruff 0.17.8 按行宽 120 各格式化一遍本仓，36 个文件有改动：先整理导入顺序时两者的结果逐字节相同；不整理时只有 `inventree_client.py` 差一个空行。所以选哪个几乎不影响代码的样子。

| | Black | ruff |
|---|---|---|
| 格式化 | 有 | 有，与 Black 接近但不保证相同 |
| 导入排序 | 没有，要另加 isort | 有（规则 `I`），接近 isort 的 `black` 配置 |
| Lint | 没有，要另加 Flake8 等 | 有 |
| 风格何时会变 | 同一年内的版本不变，每年第一个版本可能变 | 次版本升级可能变，还没有 1.0 |
| f-string 花括号中的表达式 | 不格式化 | 格式化 |
| 引号、缩进风格 | 基本不可配置 | 可配置 |
| Markdown 中的 Python 代码块 | 不处理 | 默认格式化，要用 `extend-exclude` 关闭 |

- 两者不宜混用：ruff 官方说明它有几处有意与 Black 不同，不适合长期交替使用（[The Ruff Formatter](https://docs.astral.sh/ruff/formatter/)、[Known Deviations](https://docs.astral.sh/ruff/formatter/black/)）。
- 风格的稳定性见 [Black 的 Stability Policy](https://black.readthedocs.io/en/stable/the_black_code_style/index.html) 与 [ruff 的 Versioning](https://docs.astral.sh/ruff/versioning/)。

## 3. 设计

### 3.1 什么时候格式化

- **提交前**：开发者或 agent 在本机运行，会改文件：`.venv/bin/ruff check --fix . && .venv/bin/ruff format .`。命令写进根 `AGENTS.md`。
- **CI**：运行 `ruff check` 与 `ruff format --check`，只检查、不改文件、不提交；有问题时列出文件并失败，由开发者在本机格式化后再推送（Q7）。
- **不用 git 钩子**：`core.hooksPath` 已由 Cursor 占用。

### 3.2 `.git-blame-ignore-revs`

列出只改格式的提交，`git blame` 会跳过它们，显示真正写下这行代码的提交。GitHub 自动读取根目录的这个文件；本机要运行一次 `git config blame.ignoreRevsFile .git-blame-ignore-revs`。

- 本 PR 新增，写入导入排序与格式化两个提交的完整哈希。平时开发不用写，以后再有整仓格式化（如升级 ruff 后风格改变）时才追加。
- 哈希在 rebase、squash 后会变：改为 ready 前核对，合并时用合并提交。
- 2026-12-26 在副本上试跑：`orders_sync.py` 的 457 行中，不忽略时有 161 行归到这两个提交，忽略后剩 8 行。

### 3.3 配置

写在 `pyproject.toml`，只写与默认不同的项；Python 版本由 `requires-python` 推断。

```toml
[tool.ruff]
line-length = 120
# tests/tools/docs 由各仓共用，另开 PR 统一；ruff 默认也格式化 Markdown 中的 Python 代码块，不改历史文档
extend-exclude = ["tests/tools/docs", "*.md"]

[tool.ruff.lint]
# 其余用 ruff 的默认规则集
extend-select = ["B905"]
```

### 3.4 CI

`bom-ledger-ci.yml` 新增一个 job，与 ShellCheck、文档检查并列，不在 `schedule` 时运行；`publish-image` 不依赖它（Q4）。

- ruff 的版本从 `pyproject.toml` 的 `dev` 依赖读出，只在一处维护；缺失或不是 `ruff==X.Y.Z` 这样的精确版本时失败。
- 不用官方的 `ruff-action`：它读不到版本时只警告，然后改用最新版。

## 4. QA（grilling 记录）

**Q1. 用哪个格式化工具**

结论：用 ruff，版本固定在 `pyproject.toml` 的 `dev` 依赖中。

- 备选：Black，另加 isort 与 Flake8。
- 理由：对本仓的格式化结果几乎相同，ruff 一个工具就能同时做导入排序与 Lint（§2.2）。
- 代价：ruff 升级次版本时风格可能变；版本已固定，只在主动升级时遇到。
- 答：按推荐，并要求记下两者的区别。

**Q2. 行宽**

结论：120。

- 备选：100、140。不含导入排序的格式化改动，100 约 +2985/−699 行，120 约 +1757/−478 行，140 约 +1109/−364 行。
- 理由：最接近现在的写法（§2.1）；100 会把代码拆得很碎，140 并排看 diff 时容易超出屏幕。
- 格式化不拆长字符串与注释，之后仍有几十行超过 120，所以不启用 `E501`。
- 答：按推荐。

**Q3. 是否格式化 `tests/tools/docs/`**

结论：本 PR 排除，以后另开 PR 统一格式化并同步到全部仓库。

- 备选：本 PR 一起格式化，再同步到其他仓。
- 理由：这些脚本由各仓共用，约定改规则时各仓一起改；在本 PR 中做要同时开几个仓的 PR。
- 答：按推荐，并记入待办，之后统一对齐全部仓库。

**Q4. 检查不通过时是否阻止发布 `:dev`**

结论：不阻止，`publish-image` 仍只依赖 `test`，与 ShellCheck、文档检查一致。

- 理由：PR 上已经检查过，合并后的结果通常相同。
- 例外：PR 最后一次 CI 之后 `dev` 又有新提交，或 PR 检查失败仍然合并（`dev` 没有分支保护）。这时 `dev` 的 CI 会显示失败，镜像照常发布；格式问题不影响运行。
- 答：不阻止。

**Q5. Lint 规则**

结论：用 ruff 的默认规则集，另加 `B905`。

- 备选：只开 `E4`、`E7`、`E9`、`F`、`I`、`B`、`UP`。
- 区别（ruff 0.17.8）：默认集 407 条，备选 145 条，两者共有 114 条。
  - 只在默认集中的 293 条：`SIM`、`PLE`、`PLW`、`RUF`、`FURB`、`C4`、`PT`、`S` 等组中官方挑选的部分。
  - 只在备选中的 31 条：`B905`（`zip()` 没写 `strict`）与 `E711`、`E731` 等。`B905` 能发现漏行，所以单独加上。
- 默认集随 ruff 的次版本变化；版本已固定，只在主动升级时遇到。
- 默认集多报的 11 处在副本上已全部处理（Q6）。
- 答：用默认集，另加 `B905`。

**Q6. 要手工处理的问题是否放进本 PR**

结论：放进来，单独一个提交，在格式化之前。

- 理由：不处理，CI 的 Lint 一开始就不通过。
- `B905` 3 处：加 `strict=True`。源码只有 `taobao_sync.py` 一处，商品行与分摊金额的个数不一致时改为报错；`split_payment` 每行各算一个金额，正常导入不受影响。
- `F401`、`B008` 各 1 处：删掉没用到的导入；参数默认值中的函数调用提成模块常量。
- 默认集多报的 11 处：
  - `C408` 8 处：测试中的 `dict(a=1)` 改成 `{"a": 1}`。
  - `RUF012` 1 处：测试替身的类属性列表改到 `__init__` 中。
  - `BLE001` 2 处：`inventree_client.py` 与 `sheets.py` 有意捕获所有异常再转成可读的报错，代码中已写明原因；保留写法，加 `# noqa: BLE001`。
- 答：按推荐。

**Q7. CI 是否自动格式化并提交**

结论：不自动提交，只检查。

- 备选：CI 格式化后推回 PR 分支。
- 理由：要给 CI 写仓库的权限；用 `GITHUB_TOKEN` 推送的提交不会触发新的 CI；推回后本机分支落后，还会多出没有签名的提交。
- 答：按推荐。
