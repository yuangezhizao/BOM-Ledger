# spec 与 plan

写或改 `docs/superpowers/specs/`、`docs/superpowers/plans/` 下的文档前读本文件。

## 写法

- **先结论后依据**：每节、每个 QA 条目先用一两句话写结论，再写理由、数据与引用。
- **一个要点只讲一件事**：一两句话写完，超过时拆成子项。
- **比较用子项或表格**：备选方案、多个对象的同一属性用子项或表格；表格单元格只放短事实，解释写在表格外。
- **术语先解释**：读者未必熟悉的工具、API、缩写在第一次出现时解释，或集中在一节中解释后引用。
- **引用放句末**：§、Q 与外部文档的引用放在句末括号中，一句不超过两处。
- **只写当前结论**：被推翻的中间状态删去，被否决的备选与理由保留。

## 格式

- **标题编号**：`## 2. 背景`、`### 2.2 小节`、`#### 2.2.1 小节`，最多四级，引用写成 §2.2.1。代码块内以 `#` 开头的行不是标题。
- **Task**：
  - plan 的 Task 标题写成 `### Task N：…`（全角冒号）。Task 号只用数字，即序号，不叠章节号，从 0 或 1 起逐个加 1。
  - Task 放在单独的 Task 章（如 `## 4. Tasks`），Task 以外的小节照常编号，不与 Task 混在同一章。
  - 执行中途插入 Task 时按位置插入，后面的 Task 顺延并同步引用。
  - 精简 plan 时保留已完成 Task 的标题，正文换成落地指针；不删 Task、不重新编号，因为其他文档、提交说明与检查样例会引用 Task 号。
- **附录**：写成 `## 附录 A`，附录内小节写成 `### A.1`，与正文分开编号。
- **QA**：
  - 设计决策写成 QA 条目，标题用加粗的 `**Q1. …**`，从 Q1 连续编号。
  - 条目内先写结论，再按决定点分条写备选、推荐理由、代价与答复。
  - 追问并入原条目，不新开编号。
  - PR 合并后不再改动编号；要删掉某条时，在原位置留一句「已并入 Qn」。

## 改写已有文档

- **编号不变**：章节号、Q 号、Task 号、附录号会被代码注释、其他 spec 与其他仓库引用；改写前用 `git grep` 查出引用，改写后编号不变。
- **信息不删**：只删被推翻的中间状态与按轮次罗列经过的段落；改写后运行 `compare-tokens.py <改写前的提交> <文件…>`（取法见「检查」），逐条确认缺失项是写法变化还是漏掉。
- **单独提交**：只改结构的提交与改事实的提交分开。
- **范例**：[rknn_model_zoo 仓的 Cloud Agent 环境 spec](https://github.com/yuangezhizao/rknn_model_zoo/blob/dev/docs/superpowers/specs/2026-11-30-rknn-model-zoo-cloudagent-env-design.md) 的 Q5 与 §3.4；更多见 [yuangezhizao/rknn-toolkit2](https://github.com/yuangezhizao/rknn-toolkit2) 仓的 CI spec Q2 与 §3.4。

## 检查

- 本仓不放检查脚本，用 `yuangezhizao/rknn-toolkit2` 仓 `dev` 的同名脚本，各仓规则相同。每次新检出一份，不复用旧目录（旧检出可能不是当前的规则）：`T=$(mktemp -d)/tk-docs && git clone -q --depth 1 --filter=blob:none --sparse -b dev https://github.com/yuangezhizao/rknn-toolkit2.git "$T" && git -C "$T" sparse-checkout set tests/tools/docs`。
- 改了 spec 或 plan 后，在本仓根目录运行 `python3 "$T"/tests/tools/docs/check-headings.py [文件…]`：不带参数时检查全部 spec 与 plan，有问题时逐行打印并退出 1。
- 改写已有文档后运行 `python3 "$T"/tests/tools/docs/compare-tokens.py <改写前的提交> <文件…>`。
- 两者都用系统 `python3` 运行，不要用本仓的 `.venv`（其中没有 markdown-it-py）；`check-headings.py` 还依赖 `python3-markdown-it`，本机缺失时 `sudo apt-get install -y python3-markdown-it`。
