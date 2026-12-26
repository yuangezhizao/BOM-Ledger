# BOM-Ledger — 工程收尾与在途订单修复实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 立创在途订单再导入时按最新的导出收货；CI 与 Cloud Agent 的 Build 不再因 443 端口、Docker Hub 限额或缺条码插件而失败。

**Architecture:** 导入分两层修：`lcsc_orders.py` 以整张订单为单位合并多份导出，`orders_sync.py` 在收货前对齐商品行，对齐函数由淘宝导入抽出共用。环境只改 `scripts/inventree-dev.sh`、`.cursor/install.sh` 与 CI 中启动实例的一步。

**Tech Stack:** Python 3.12、pytest、bash、Docker Compose、GitHub Actions；InvenTree 1.7.6。

**Spec:** [`docs/superpowers/specs/2026-12-25-ci-and-in-transit-design.md`](../specs/2026-12-25-ci-and-in-transit-design.md)（下称 spec）

**状态：** 已合并（PR #8，合并提交 `ee67260`）；Task 1–9 已完成，验证见 §4，合并前审查见 §6。本 plan 已精简：已完成的 Task 只留落地指针，提交的组织以 `git log` 为准，这里只留 git 与 CI 中看不到的验证证据与可沿用的做法。

---

## 1. Global Constraints

- 开发、开发完成后的审查与调用子代理都先征求作者同意；执行者不合并。
- 作者的实例 `~/inventree-dev` 有真实数据，不在上面运行集成测试，也不重跑 `scripts/inventree-dev.sh`；用空实例 `~/inventree-test`（PR7 plan 附录 A.1）与 CI。
- 本 PR 合并前，不重新导入含在途订单的立创对账单。
- 真实对账单含收货人，只在本机核对，不进仓库；测试只用合成数据。
- 已有测试的断言不改；抽出 `sync_lines` 后淘宝的测试照常通过。

## 2. Review Focus

- **新旧导出一起传**：`import-orders *.xls` 中有同一订单的几份时，只按进度最高的一份入账，与文件顺序无关。
- **中途断网**：对齐商品行时中断，重新导入后结果与不中断时相同。
- **手工收过货**：与导出对不上时报错并写明订单编号，不改采购单与库存。
- **正常流程不误报**：没有手工收过货时，重复导入没有写入，也不报错。
- **限额之外的失败**：断网或 compose 文件有错时，重试用完后的信息能看出真正的原因。

## 3. Tasks

### Task 1：以整张订单合并立创导出 ✅

落地：`src/bom_ledger/lcsc_orders.py`（spec §3.1）。

### Task 2：收货前对齐立创在途采购单的商品行 ✅

落地：`src/bom_ledger/orders_sync.py` 的 `sync_lines`、`add_lines`、`cancel_order` 与 `receive_outstanding`，淘宝共用；`docs/orders.md` §1、§3（spec §2.4、§3.2）。

### Task 3：同一份 HAR 中的重复订单比较进度 ✅

落地：`src/bom_ledger/taobao_orders.py`（spec §3.2）。

### Task 4：CI 避开 443 端口冲突 ✅

落地：`.github/workflows/bom-ledger-ci.yml`（spec §3.3）。

### Task 5：拉取镜像失败时重试 ✅

落地：`scripts/inventree-dev.sh`（spec §3.4）。

### Task 6：Cloud Agent 自动安装条码插件 ✅

落地：`.cursor/install.sh`（spec §3.5）。

### Task 7：按 digest 验签并运行 ✅

落地：`docs/deploy.md` §5（spec §3.6）。

### Task 8：整体验证 ✅

落地：§4。

### Task 9：合并前审查，改为 ready ✅

落地：§6；PR3 r4960948718 与 PR7 r5056230243 已回复并解决；审查记录在 PR 评论区。

## 4. 验证证据

- **真实对账单**（11 份，2937 行、175 张订单）：改为整张订单合并后，结果与改动前相同，与文件的先后顺序无关。
- **真实的在途订单**（2026-12-26 从立创商城导出的第四季度，12 张）：在空实例上比较三种导入，采购单的状态、商品行、运费、参数与库存全部相同，再导入一次都没有写入（做法见附录 A.1）。
  - 只导入最新的一份：7 张已签收的收货，5 张在途。
  - 按旧到新逐份导入 4 份旧快照，再导入最新的：旧快照中在途的 7 张收货，数量没有变化。
  - 先导入改大数量、每单多加一行的版本，再导入最新的：12 张的商品行都改回，库存等于已签收的数量。真实数据中还没有遇到在途时缺货，所以用这种办法代替。
- **开发实例**（只读核对）：173 张立创采购单的商品行与导出按 spec §3.2 比较全部相同，重新导入不会改动；全部 5 张在途采购单（立创 3 张、淘宝与天猫 2 张）都没有手工收过货。
- **真实 HAR**（4 份）：改动前后解析的结果相同；没有重复的订单。
- **空实例**（`~/inventree-test`）：339 个测试全部通过，其中集成测试 24 个。
- **拉取重试**（假的 `docker` 与 `sleep`）：第一次成功、第三次成功、全部失败但镜像齐全、全部失败且缺镜像、读不出镜像列表、列表为空，6 种情况的退出码、次数与提示都符合 spec §3.4。
- **草稿 Build**（2026-12-26，由作者在 Cursor 中触发）：约 7 分钟构建成功；在其上起的新 Agent 没有手动安装插件，当时的全部测试通过。之后 `scripts/inventree-dev.sh` 只改了「读不出镜像列表」时的报错，没有重做。
- **按 digest 核对并运行**：本机照 `docs/deploy.md` §5 运行，核对通过；`--signer-workflow` 换成别的分支时核对失败。
- **443 端口**：在 CI 中用临时提交先监听 `127.0.0.2:443`，实例照常启动，全部测试通过，注解写明地址与进程名；临时提交已删去。合并后在 `dev` 的 CI 中遇到了 runner 自带的 `outbound-proxy`，占用者已证实（spec §2.2）。

## 5. 与计划的偏离及原因

- **关掉 InvenTree 的商品行合并**：Task 2 的集成测试发现补上的行随旧行一起被删（spec §2.4）。淘宝导入也有这个缺陷，所以单独成一个提交，放在 Task 2 之前。
- **手工收过货的几种情形**：原计划只处理「要删的行已收过货」，后来补上多收、取消、收齐后完成采购单与收货前的核对（spec §3.2）。
- **根 `AGENTS.md` 的两条约定**：作者在开发中要求区分 pi 与 Cursor 的 `Co-authored-by`、git 操作默认用 Cursor 的凭据，原计划没有。

## 6. 合并前审查

结论：没有遗留的 Critical 与 Important。共 4 轮，每轮都用新的只读子代理，思考等级都是 `high`；每条问题由执行者复现或对照原文核实，修改经作者同意。表中的严重程度是核实后的，同一问题只计一次。改为 ready 后 GitHub 上的 Codex 审查了整个 PR，代码审查与安全审查都没有提出问题。

| 轮 | 范围 | 提交 | 审查者 | 结果 |
| --- | --- | --- | --- | --- |
| 1 | 全量 | `78e6bf8` | Gemini、GPT 各审代码，Gemini 审文档 | 8 Important、8 Minor |
| 2 | 增量；另加代码全量 | `44237c6` | Gemini 审增量，GPT 审全部代码 | 2 Important、5 Minor |
| 3 | 增量 | `65a4c24` | Gemini、GPT 审同一份改动 | 3 Minor |
| 4 | 全量 | `fc60d62` | 同第 1 轮 | 10 Minor |

Gemini 为 `github-copilot/gemini-4-neon`，GPT 为 `openai-codex/gpt-6.3-astra`。

- **主要问题，都已修复**：
  - 部分取消的订单被旧导出盖掉；单价的舍入与 InvenTree 不同；不认识的状态被盖掉。这 3 条是本 PR 引入的。
  - 手工收过货的几种情形：多收、收齐后停在在途、取消时不提示。
  - 两个导入同时更新一张采购单时重复收货。
- **不修**：
  - 新建零件途中断网时，可能漏写封装与制造商零件（PR7 已接受）。
  - 单价约 100 亿元以上时，因浮点误差报错。
  - 已收数量若以后改成以文字返回，判断会误报；InvenTree 1.7.6 固定返回数字，升级时集成测试能发现。
  - 零元商品的单价被手工清空后不会改回。
- **增量通过后，全量还有没有新问题**：有，但都是 Minor，日常的导入没有再查出问题。

经验：

- **真实实例比替身可靠**：商品行被合并（spec §2.4）是集成测试发现的，舍入、多收与取消不撤回库存是审查者在空实例上发现的。`FakeInvenTree` 只在核对过的行为上可信。
- **两个模型各有所见**：第 1 轮审同一份代码，主要的发现没有重叠。但那时只有 GPT 能用空实例，不能据此比较高低；第 3 轮条件相同，表现接近。
- **审查者常把严重程度标高**：GPT 共标了 7 条 Critical，按触发条件核实后都降级。
- **逐处撤回修复很有用**：查出 6 处改动没有测试能发现，都已补上。
- **执行者的失误**：并行执行两条都会改工作区的命令，一个脚本的改动被收进无关的提交；改名时直接改了已合并的 plan。前者由审查发现，后者也是。

## 附录 A

### A.1 用真实订单在空实例上比较几种导入

同一张订单收货后不能再导入一次，所以每种导入给订单编号加不同的前缀，在同一个空实例（PR7 plan 附录 A.1）上各建一套采购单，再逐单比较。

- 用 `dataclasses.replace(line, order_no=f"SO-V<随机><A/B/C>-{line.order_no}")` 改编号；不要保留「SO 加数字」的原编号，否则 `tests/integration/conftest.py` 会认为实例中有真实订单，集成测试报错。
- 比较采购单的状态与自定义状态、商品行（零件、数量、已收、单价）、附加行、参数与库存；主键与订单编号不比较。
- 模拟在途时缺货：把最新的导出改大数量、每单多加一行、去掉签收日期，先导入它，再导入原来的。
- 下载对账单的做法见 PR4 plan 附录 A.3；导出含收货人，核对完就删。

### A.2 用子代理审查

在 [PR7 plan](2026-12-24-taobao-orders.md) 附录 A.3 的基础上改了下面几点，没有写的照旧。

- **类型**：作者的全局配置中有 `reviewer-neon`（Gemini）与 `reviewer-astra`（GPT），规则相同、只有模型不同，在 `~/.pi/agent/agents/`，不在仓库中；原来的 `reviewer` 改名为前者。
- **分工**：全量由三个并行，两个模型各自独立审全部代码，另一个用 Gemini 审文档的事实与规范；增量任选一个模型。
- **空实例**：审代码的都给 `~/inventree-test`（PR7 plan 附录 A.1），文档的不给。
  - 同时使用时各给一个账号与令牌，减少撞限流；令牌写进各自的临时目录，提示中写明不要打印。
  - 只操作自己建的订单，编号带随机数；不改全局设置，不运行 `tests/integration`。
  - 写明作者的实例在 80 端口，绝对不能连接。
- **提示中要写的**：替身与真实 InvenTree 的行为差异；逐处撤回修复，看有没有测试失败；严重程度要考虑触发条件。增量要逐条列出上一轮的问题，全量不告诉以前查出过什么。
- **何时停**：一轮全量核实后没有 Critical 与 Important 就停，剩下的 Minor 一次修完，不再开新一轮。
- **结束后**：比对 `git status`、全部引用、远端提交与作者实例的记录数；`refs/pull/<N>/merge` 由 GitHub 在推送后生成，它变了不算改动。
