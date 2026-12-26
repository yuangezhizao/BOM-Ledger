# spec 与 plan

写或改 `docs/superpowers/specs/`、`docs/superpowers/plans/` 下的文档前读本文件。

## 推进 PR

- **先推草稿 PR**：先推送只含 spec 与 plan 的草稿 PR，与作者对齐后再开发。
- **不确定时先问**：用 `grilling` 技能提问，等作者答复后再动手。
  - 要问的：需求没有写清，而做法会影响数据格式、编号、文件结构、已定的结论或作者的使用方式。
  - 直接做的：改错字、补测试、修正与已定结论不符的实现。审查发现的问题除外，先给作者看。
  - 能自己查到的事实不问作者；技能中「派子代理去查」一句不适用，调用子代理仍要先征得同意。
- **提问附推荐**：每个问题写明备选、推荐与理由；涉及外部工具或通行做法时，先联网查官方文档与最佳实践。
- **改为 ready 前**：完整看一遍 spec、plan、PR 正文与每个提交的说明，更新成与代码一致，并告诉作者改了哪些；再按「合并前精简」处理。
- **ready 不等于合并**：满足合并条件后只改为 ready，由作者合并。
- **合并前发一次审查记录**：全部审查（含改为 ready 后的 Codex）结束、问题处理完之后，在 PR 评论区发一条审查记录，供以后的 PR 参考；中途不发，避免反复修改。
  - 每一轮：全量还是增量、审查的提交、模型与思考等级、结果与处理。
  - 总结：哪些做法有效、漏了什么、下次怎样改进；可以沿用的做法同时写进 plan 附录。
- **PR 评论的第一行标明模型**：如 ``> `[Pi] (github-copilot) claude-opus-5.6 • high` ``，在 Cursor 中写 ``> `[Cursor] <模型名>` ``。

## 写法

- **先结论后依据**：每节、每个 QA 条目先用一两句话写结论，再写理由、数据与引用。
- **一个要点只讲一件事**：一两句话写完，超过时拆成子项。
- **比较用子项或表格**：备选方案、多个对象的同一属性用子项或表格；表格单元格只放短事实，解释写在表格外。
- **术语先解释**：读者未必熟悉的工具、API、缩写在第一次出现时解释，或集中在一节中解释后引用。
- **图按需用**：流程或关系用 Mermaid 比文字更直观时才画图。
- **引用放句末**：§、Q 与外部文档的引用放在句末括号中，一句不超过两处。
- **对话中定下的当轮写进文档**：与作者对齐一轮后，先把结果写进 spec 再继续：事实与做法进正文，取舍、备选与作者的答复进 QA，核对与实测的结果进 plan 的验证证据。只在对话里说过的不算记录；改为 ready 前再对照会话查一遍有没有漏。
- **只写当前结论**：被推翻的中间状态删去，被否决的备选与理由保留。

## 格式

- **标题编号**：`## 2. 背景`、`### 2.2 小节`、`#### 2.2.1 小节`，最多四级，引用写成 §2.2.1。代码块内以 `#` 开头的行不是标题。
- **Task**：
  - plan 的 Task 标题写成 `### Task N：…`（全角冒号）。Task 号只用数字，即序号，不叠章节号，从 0 或 1 起逐个加 1。
  - Task 放在单独的 Task 章（如 `## 4. Tasks`），Task 以外的小节照常编号，不与 Task 混在同一章。
  - 执行中途插入 Task 时按位置插入，后面的 Task 顺延并同步引用。
  - 精简 plan 时保留已完成 Task 的标题，正文换成落地指针；不删 Task、不重新编号，因为其他文档、提交说明与检查样例会引用 Task 号。
- **spec 表头**：标题写 `# <仓库名> — <主题>设计规格`，下面依次是「日期」「状态」「分支」「范围来源」「参考实现」「关联计划」，再用 `---` 与正文分开。
  - 「分支」写分支名、起点（`origin/dev` 的提交号与它对应的 PR）与本 PR 的链接。
  - 「范围来源」「参考实现」有多条时用子项；没有参考实现时省略该项。
- **plan 开头**：`> **For agentic workers:**` 一行照 superpowers writing-plans 模板的原文，不写本仓的例外（根 `AGENTS.md`「优先级」已写）；状态写在 `**Spec:**` 之后的 `**状态：**` 一行，与 spec 的「状态」对应；某个 PR 自己的执行要求写进 Global Constraints。
- **附录**：写成 `## 附录 A`，附录内小节写成 `### A.1`，与正文分开编号。
- **QA**：
  - 设计决策写成 QA 条目，标题用加粗的 `**Q1. …**`，从 Q1 连续编号。
  - 条目内先写结论，再按决定点分条写备选、推荐理由、代价与答复。
  - 追问并入原条目，不新开编号。
  - PR 合并后不再改动编号；要删掉某条时，在原位置留一句「已并入 Qn」。

## 合并前精简

开发完成、改为 ready 之前，spec 与 plan 只留以后还用得上、在 git 与 CI 中看不到的内容。

- **以 git 为准**：不写提交的组织、整理提交的过程、CI run 的链接，也不写 git 中看得到的事实（改了哪些文件、文件大小）；验证证据只留 git 与 CI 都看不到的结果，如在本机或实例上的实测与人工核对。
- **命令**：只记以后还会用到、容易踩坑、模型自己写不出来的；已入库的脚本只写指针，不在文档中再留一份。新增或取代可沿用的做法时，同步改下文「可沿用的做法」的索引，否则它会埋在某份 plan 的附录中。
- **QA**：删去对后续没有约束或借鉴意义的条目；只影响本 PR 结构的取舍并入正文，值得单列的点提炼成正文的章节，附录中的表格同样移进正文。合并前可以重新编号，并同步正文、提交说明与 PR 正文中的引用；合并后按「格式」中的 QA 一条不再改编号。
- **plan**：已完成的 Task 只留标题与落地指针；保留验证证据、与计划的偏离及原因、未入库的事项与可沿用的命令，没有偏离时删去该节。
- **信息不删**只管合并后改写已有的文档（下文「改写已有文档」）；合并前按上面几条删去的内容不在此列。

## 改写已有文档

- **编号不变**：章节号、Q 号、Task 号、附录号会被代码注释、其他 spec 与其他仓库引用；改写前用 `git grep` 查出引用，改写后编号不变。
- **检查样例的原文不变**：`tests/tools/docs/check-samples.sh` 的 `mk` 样例会替换某两份文档中的原文，改写这两份文档时保留这些原文。
- **信息不删**：只删被推翻的中间状态与按轮次罗列经过的段落；改写后运行 `python3 tests/tools/docs/compare-tokens.py <改写前的提交> <文件…>`，逐条确认缺失项是写法变化还是漏掉。
- **单独提交**：只改结构的提交与改事实的提交分开。
- **合并后的状态与引用**：PR 合并后，下一个 PR 顺带把它的 spec「状态」与 plan「状态」中合并前的说法（如「已实施，PR 已改为 ready、未合并」）整句换成「已合并（PR #N，合并提交 `xxx`）」，其余不变；这项改动并进该 PR 的 spec 与 plan 提交，不单独成一个提交。被引用的文档或章节搬走时，只改指路的引用（告诉读者去哪里找）；记录当时改了什么的引用不改，当时的版本在 git 中可查。
- **范例**：[rknn_model_zoo 仓的 Cloud Agent 环境 spec](https://github.com/yuangezhizao/rknn_model_zoo/blob/dev/docs/superpowers/specs/2026-11-30-rknn-model-zoo-cloudagent-env-design.md) 的 Q5 与 §3.4；更多见 [yuangezhizao/rknn-toolkit2](https://github.com/yuangezhizao/rknn-toolkit2) 仓的 CI spec Q2 与 §3.4。

## 可沿用的做法

以前的 PR 在 plan 中（多在附录）记下的、以后还会用到的做法。同类做法有新旧几版时只列最新的一版；plan 新增或取代某项做法时，同步改这张表。

| 要做的事 | 看哪里 |
|---|---|
| 推送报 `Invalid username or token`（Cursor 注入 `~/.gitconfig` 的令牌已过期）；强制推送后获取 | [PR4 plan](plans/2026-12-21-lcsc-order-fields.md) 附录 A.1 |
| 把 spec 与 plan 的提交连同 fixup 移到最后 | [PR5 plan](plans/2026-12-22-stocktake-locations.md) 附录 A.1 |
| 逐个提交跑单元测试 | [PR4 plan](plans/2026-12-21-lcsc-order-fields.md) 附录 A.4 |
| 用子代理并行审查；没有子代理工具或要拿掉 GitHub 凭据时用独立的 pi 进程 | [PR8 plan](plans/2026-12-25-ci-and-in-transit.md) 附录 A.2；[PR4 plan](plans/2026-12-21-lcsc-order-fields.md) 附录 A.5 |
| 草稿 Build 与在其上起新 Agent | [PR2 plan](plans/2026-12-14-bom-ledger-cloudagent-env.md) 附录 A.2 |
| 本机试跑 `.cursor/` 的环境脚本 | [PR2 plan](plans/2026-12-14-bom-ledger-cloudagent-env.md) 附录 A.4 |
| Docker 自定义网络不通 | [PR2 plan](plans/2026-12-14-bom-ledger-cloudagent-env.md) 附录 A.5 |
| 与参考仓比对 Cloud Agent 环境 | [PR2 plan](plans/2026-12-14-bom-ledger-cloudagent-env.md) 附录 A.3 |
| 在本 VM 中运行 workflow 的步骤 | [PR3 plan](plans/2026-12-16-bom-ledger-github-actions-ci.md) 附录 A.2 |
| 在 PR 上验证 `publish-image`；从 run 中取结果、核对包与签名；本机核对 `:dev` 的判定 | [PR3 plan](plans/2026-12-16-bom-ledger-github-actions-ci.md) 附录 A.3、A.4、A.6 |
| 本机实例有真实数据时，另起一个空实例跑集成测试 | [PR7 plan](plans/2026-12-24-taobao-orders.md) 附录 A.1 |
| 用真实数据重建开发实例 | [PR7 plan](plans/2026-12-24-taobao-orders.md) 附录 A.2 |
| 用真实订单在空实例上比较几种导入 | [PR8 plan](plans/2026-12-25-ci-and-in-transit.md) 附录 A.1 |
| 下载立创商城的对账单 | [PR4 plan](plans/2026-12-21-lcsc-order-fields.md) 附录 A.3 |
| 整仓格式化后核对代码没有改变、`.git-blame-ignore-revs` 的哈希有效 | [PR9 plan](plans/2026-12-26-ruff-format.md) 附录 A |
| 移动或改名文档、改标题后核对引用与链接 | [PR6 plan](plans/2026-12-23-docs-split.md) §4 |

## 检查

- 改了 spec 或 plan 后，在仓库根目录运行 `python3 tests/tools/docs/check-headings.py [文件…]`：不带参数时检查全部 spec 与 plan，有问题时逐行打印并退出 1。`docs/*.md` 与 `tests/README.md` 同样编号，改了它们时把文件作为参数传入。
- 修改检查器时再运行 `bash tests/tools/docs/check-samples.sh`，它是检查器的回归样例，全部符合时末行为「样例 N 个，不符合 0 个」。
- `check-samples.sh` 的 `mk` 样例改写 [yuangezhizao/BOM-Ledger#1](https://github.com/yuangezhizao/BOM-Ledger/pull/1) 的 spec 与 plan，修改这两份文档中被替换的原文（如 `### Task 7：`、`**Q2. `）时同步调整样例。
- 三个脚本与 `yuangezhizao/rknn_model_zoo` 仓 `dev` 的同名脚本相同（`check-samples.sh` 只差这两份文档），各仓规则相同；改规则时各仓一起改。
- CI 的 `📝 文档检查` 运行 `check-headings.py` 与 `check-samples.sh`；`compare-tokens.py` 要人逐条确认结果，不在 CI 中运行。
- 都用系统 `python3` 运行，不要用本仓的 `.venv`（其中没有 markdown-it-py）；`check-headings.py` 依赖 `python3-markdown-it`（`.cursor/Dockerfile` 已安装），本机缺失时 `sudo apt-get install -y python3-markdown-it`。
