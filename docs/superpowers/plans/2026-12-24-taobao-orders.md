# BOM-Ledger — 淘宝订单导入与 InvenTree 账号分配实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把作者在淘宝买的元件订单导入 InvenTree 并归档；作者与导入命令各用一个账号，重建开发实例后作者可以开始盘点。

**Architecture:** 三个新命令共用一份解析结果：`match-taobao` 维护本机的对应表，`import-taobao` 与 `archive-taobao` 按对应表写 InvenTree 与 CSV。写采购单的步骤复用立创导入中已有的函数。`accounts` 命令建组、授权与建账号。

**Tech Stack:** Python 3.12、click、requests、inventree 0.25.1；pytest；InvenTree 1.7.6。

**Spec:** [`docs/superpowers/specs/2026-12-24-taobao-orders-design.md`](../specs/2026-12-24-taobao-orders-design.md)（下称 spec）

**状态：** 已合并（PR #7，合并提交 `e4a2da9`）；Task 1–9 已完成，验证与合并前审查见 §4。本 plan 已精简：已完成的 Task 只留落地指针，提交的组织以 `git log` 为准，这里只留 git 中看不到的验证证据与可沿用的命令。

---

## 1. Global Constraints

- 开发完成后的审查与调用子代理先征求作者意见；执行者不合并。
- 仓库是公开的。作者的导出、照片、对应表、商品图片与淘宝昵称不进仓库；测试只用合成数据。提交前在暂存区中搜索 4 个昵称与 `mi_id=`，应没有结果。
- 作者的实例上有真实数据，不运行集成测试；本机另起一个空实例（附录 A.1），并看 CI。

## 2. Review Focus

- **隐私**：归档与测试数据中没有私人商品、昵称、`mi_id`。
- **金额**：每单各行金额与运费之和等于实付；混有私人商品时只少掉跳过的行。
- **可重复**：重复导入没有写入；`match-taobao` 不改作者填过的内容。
- **不半途而废**：没核对完的订单整单不导入；未知状态在写入前报错。
- **立创导入不变**：抽出共用函数后，原有测试不改断言仍通过。
- **权限**：`bom-ledger` 账号能完成两种导入，不能管理账号。

## 3. Tasks

### Task 1：解析导出 ✅

落地：`src/bom_ledger/taobao_orders.py`、`tests/taobao.py`（spec §2.3）。

### Task 2：对应表与候选编号 ✅

落地：`src/bom_ledger/taobao_map.py`、`eda_search.py`（spec §2.4、§3.2）；作者的对应表在 Cursor 的持久存储中。

### Task 3：金额分摊 ✅

落地：`src/bom_ledger/taobao_sync.py`（spec §3.4）。

### Task 4：导入 ✅

落地：`src/bom_ledger/taobao_sync.py`；与立创共用的步骤在 `orders_sync.py`（spec §3.3、§3.4）。

### Task 5：归档 ✅

落地：`src/bom_ledger/taobao_archive.py`、`taobao/`；`archive.py` 与 `lcsc/orders.csv` 改为按下单时间升序（spec §3.5）。

### Task 6：账号与默认货币 ✅

落地：`src/bom_ledger/accounts.py`、`setup_data.py` 的 `ensure_currency`、`tests/integration/test_taobao.py`、`test_setup.py`；CI 冒烟核对的 `setup` 输出（spec §3.6、§3.8）。

### Task 7：文档 ✅

落地：README、`docs/`、`tests/README.md`；根 `AGENTS.md` 与 `docs/superpowers/AGENTS.md` 的约定（spec §3.9）。

### Task 8：真实数据 ✅

落地：§4。

### Task 9：合并前审查，改为 ready ✅

落地：§4.3、附录 A.3。

## 4. 验证证据

### 4.1 对应表的核对

对应表由执行者预填，导入前用两种办法核对：

- **HAR 与 Excel**：4 个账号的订单、金额、状态、款式、数量逐字段比对，完全一致。
- **子代理只读核对 592 行**（`openai-codex/gpt-6.3-astra`，`high`，约 6 分半）：报出 16 处明确的错误，对照原文逐条核实，全部成立并改正；每件个数没有发现错误。以后核对新商品时留意这几类：
  - 漏合并 8 处：同规格的铜柱、同标题的 0.96 寸屏。
  - 立创其实有 4 处：`ATGM336H-5N71`；Pico H 在立创的型号是订货号 `SC0917`。
  - 立创编号配错 3 处：CR1220 电池座配成电池；`CM1010-A` 配成它所替代的 `HY2213`。
  - 不该合并 1 处：两种 2 路继电器板，其中一种带光耦隔离。
- **存疑的约 30 处**要看实物才能定，保持现状，盘点时发现不对再改。其中 `HUSB238_002D` 归到 `HUSB238_002DD` 是执行者的判断：型号只差末尾一个字母，封装相同。

### 4.2 重建实例与真实数据

2026-12-25 在作者的开发实例上完成，耗时约 25 分钟：重建 3 分钟，立创导入 12 分钟，淘宝 9 分钟。

- **库位**：50 个库位的主键、名称、上级与重建前逐行相同，已贴的抽屉标签继续有效。
- **立创**：173 张采购单的编号与状态同重建前；库存 2878 条、72162 个，与 `lcsc/` 归档的总数一致。
- **淘宝与天猫**：943 张采购单，其中 941 张已收货，2 张在途。逐单、逐编号与 `taobao/` 归档比对：
  - 每单的入库数量、每个编号的数量、供应商与平台、店铺与账号参数全部一致。
  - 每单总价等于入账金额加实际运费，误差都在 1 分以内；合计 4680.50 元。
  - 593 个供应商零件都有店铺备注与链接。
- **零件**：共 2233 个，其中 `TB-` 编号 362 个；编号没有重复，价格都以人民币计。
- **重复导入**：5 次导入各再运行一次，写入都是 0。
- **操作记录**：订单、零件与库存都在 `bom-ledger` 名下，`admin` 只有 4 条：建供应商与分类、改两项设置。
- **App**：作者用 `yuangezhizao` 扫抽屉标签正常；把 20 个 `C7433470` 从「待分拣区」移到 `B-R04`，历史中的操作人是 `yuangezhizao`。

### 4.3 合并前审查

结论：没有遗留的 Critical 与 Important。共 4 轮子代理审查（2 轮全量、2 轮增量），另有 Codex 在每次推送后自动审查。

子代理都是只读的，模型为 `github-copilot/gemini-4-neon`、`high`；全量由两个并行：A 代码与构建，B 事实与规范。每条都由执行者复现或对照原文核实，作者同意后修改；做法见附录 A.3。

- **第 1 轮全量**（`5bcb289`）：2 条 Critical、1 条 Important，其余为 Minor。已导入的真实数据没有受影响：没有负的金额，也没有把退款的商品入库。
  - Critical：在途时导入过的订单，之后部分退款，再导入时退款的商品也会收货。改为收货前先更新采购单（spec §3.4）。
  - Critical：各行都进位、实付只有几分钱时，金额最大的一行变成负数。改为不够扣时扣下一行；没有改用最大余数法，那会改变已归档的金额。
  - Important：同一编号有几行、后面的行没填型号等时，`parts.csv` 中的这些列变空。核实时又发现导入建零件也有同类问题，一起修复（spec §3.2）。
  - Minor，已修复：HAR 缺字段时报错不指明订单；`--user bom-ledger` 会把导入账号设为超级管理员；单元格中的换行读取后前后文字粘连；中断留下的采购单遇到订单关闭时没有提示；两个提交标题不是动宾短语；`docs/orders.md` 与 `tests/README.md` 有几处没有补上淘宝；spec 没有说明 483 与 482 个编号的差别。
  - Minor，不修改：新建零件途中断网时，可能漏写封装参数与制造商零件；概率低，不影响库存。
  - 不成立：删除遇到 403 时没有提示换令牌。官方库对 300 以上的状态都抛异常，提示照常显示。
- **第 2 轮增量复审**（`6f7f427`，新的子代理，同一模型，约 8 分钟）：第 1 轮的问题都已修好，满足合并门槛；1 条 Minor 是 spec 表头的状态没有同步，已修复。
  - 约 5 万组随机金额：没有负数，旧算法不为负的结果与原来逐分相同。
  - 更新在途采购单时，在每一次写入的前后各中断一次再重跑，结果都与不中断时相同，没有重复入库。
  - 逐处撤回修复后重跑单元测试，10 处核心修复都有测试能发现。
- **Codex**（`45b93ab`、`d0f4087`）：安全审查没有提出问题；代码审查 2 条（P2），都属实。
- **Codex 第 1 条**，按本 PR 的标准为 Important，已修复：
  - 对应表中「查询失败」的行，作者填了型号、描述等但没填编号，再运行 `match-taobao` 查到唯一结果时，填过的内容会被覆盖，与 spec §3.1「已有的行保持作者填的内容」不符。改为只填空着的列，补了测试；改动小，作者同意不再派子代理复审。
  - 作者现有的对应表没有「查询失败」的行，没有受影响；修复后用真实数据重新运行，对应表与归档都逐字节不变。
  - 第 1 轮的提示要求 A 检查这一点，A 报告没有问题，所以「没有问题」的结论也要看依据。
- **Codex 第 2 条**，Minor，作者决定留到以后的代码优化 PR：同一份 HAR 中同一订单出现两次、旧状态又排在后面时，取到的是旧状态。HAR 按时间记录，作者的 4 份都没有重复的订单；碰到时订单仍按在途处理，不会错误入库。
- **第 3 轮全量**（`d0f4087`，两个新的子代理，约 14 分钟）：B 没有问题；A 报 2 条 Important、4 条 Minor，都属实，在第 1 轮审查的代码中就已存在，增量复审查不到。
  - Important，已修复：已归档的订单后来全部跳过、退款或关闭时，再归档不报错，旧内容一直留着（spec §3.5）。
  - Important，已修复：HAR 中的订单缺少 `shopInfo` 时被漏掉而不提示，下单时间为空时崩溃（spec §3.1）。没有照建议对空页报错：真实的 HAR 中有 2 页本来就没有订单。
  - Minor，已修复：查询失败而作者已标「跳过」的行仍会重查并填上编号；同一时间买了两件相同的下架商品时，`TB-…-SUB-` 编号取决于行的顺序，现有编号不受影响。
  - Minor，不修改：删掉旧令牌后新令牌可能重名，InvenTree 允许重名；归档写到一半中断会损坏文件，可从 git 恢复。
  - A 不能确认在途时改编号会不会被 InvenTree 拒绝；在空实例上实测能正常入库。
- **第 4 轮增量复审**（第 3 轮的修复，新的子代理，约 8 分钟）：没有问题；逐处撤回修复，单元测试都能发现。
- **修复后的核对**：每次修复后都用 4 个账号的真实 HAR 重新匹配与归档，对应表与仓库中的归档都逐字节不变；随机生成 6 万单，各行与运费之和都等于实付，没有负数；在空实例上确认已下单的采购单可以增删商品行。
- **立创导入有同类问题**：读代码发现，在途订单再次导入时也不更新商品行，是本 PR 之前就有的，尚未实测。作者决定另开 PR，修好之前不重新导入有在途订单的对账单。

## 附录 A

### A.1 在同一台机器上另起一个空实例

作者的实例中有真实订单，集成测试不能用它。复制 compose 文件，改掉容器名、项目名与端口即可并存；镜像已在本机，不会撞上 Docker Hub 的限额。约 3 分钟就绪，内存多占约 2 GB。

```bash
mkdir -p ~/inventree-test && cd ~/inventree-test && cp ~/inventree-dev/{docker-compose.yml,.env,Caddyfile} .
sed -i 's/container_name: inventree-/container_name: invtest-/' docker-compose.yml
sed -i 's/^COMPOSE_PROJECT_NAME=.*/COMPOSE_PROJECT_NAME=invtest/' .env
printf '%s\n' 'INVENTREE_HTTP_PORT=8081' 'INVENTREE_HTTPS_PORT=8444' >> .env
printf '%s\n' 'services:' '  inventree-proxy:' '    environment:' '      INVENTREE_SITE_URL: "http://"' > docker-compose.override.yml
docker compose up -d --wait --wait-timeout 900
cd <本仓库> && bash scripts/inventree-plugin.sh ~/inventree-test
```

测试时 `INVENTREE_API_HOST=http://localhost:8081`。用完 `docker compose down`，再删除目录（其中的数据属于容器中的 root，要 `sudo`）。

### A.2 用真实数据重建开发实例

清空与启动沿用 [PR4 plan](2026-12-21-lcsc-order-fields.md) 附录 A.2 的前三行，它之后的导入改为下面的做法：`admin` 的令牌只运行 `setup` 与 `accounts`，导入用 `bom-ledger` 的，否则操作记录又全在 `admin` 名下。

清空之前先备份，并记下库位的主键；`setup` 之后再记一次，两份不同就停下，否则已贴的抽屉标签会指向别的库位：

```bash
bash scripts/inventree-backup.sh --force ~/inventree-dev r2:static/bom-ledger/backup/inventree
locations() { docker exec inventree-db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "select id,name,parent_id from stock_stocklocation order by id"'; }
locations > /tmp/locations-before.txt
# 清空、启动、装条码插件，用 admin 的令牌运行 setup 与 accounts
diff /tmp/locations-before.txt <(locations) && echo 库位一致
```

- 清空后要重新运行 `bash scripts/inventree-plugin.sh ~/inventree-dev`，否则 `setup` 报错。
- 清空时把 `inventree-data` 改名而不是删除，核对完再删，出错时能立刻换回。
- 作者的账号没有密码，要由作者用 `admin` 登录网页设置，再在 App 中重新登录。
- 与归档核对时，采购单总价等于「入账金额」之和加上「运费」与「实付金额」中较小的一个；店铺等参数从 `parameter/?model_type=order.purchaseorder` 读取。

### A.3 用子代理审查

会话中有子代理工具（`@tintinweb/pi-subagents`）时用它；没有这个工具，或要让审查者拿不到 GitHub 凭据时，用 [PR4 plan](2026-12-21-lcsc-order-fields.md) 附录 A.5 的 `pi -p`。两种方式用同一个模型，没有证据说明哪种审得更准。

- **类型**：作者的全局配置中有审查专用的 `reviewer`（`~/.pi/agent/agents/reviewer.md`，不在仓库中），只开放 `read`、`bash`、`grep`、`find`、`ls`，锁定模型、思考等级与 worktree，并写好只读规则、严重程度与输出格式；要换模型时改这个文件。本 PR 前两轮还没有它，用的是 `general-purpose`。
- **没有 `reviewer` 时的参数**：`subagent_type: general-purpose`、`isolated: true`（不加载扩展与技能）、`isolation: worktree`（在提交后的独立副本中运行，看不到未提交的改动），并写明 `model` 与 `thinking`。
- **全量与增量**：增量复审只看改动，通过不代表其他部分没有问题；第 1 轮修了 Critical 时，合并前再做一次全量，并且不告诉审查者以前查出过什么。
- **复审**：另开新的子代理，不用 `resume`，否则会带着上一轮的结论。
- **先备好资料**：PR 正文、提交说明与 CI 结果导出到 `/tmp/review/context/`；公共要求写成一个文件，各子代理先读它；用 `reviewer` 时只需写范围、背景、已知且接受的事项、私人路径与临时目录。
- **只读仍靠提示词**：`bash` 能写文件，也能用本机的 GitHub 凭据，插件没有设置环境变量的选项；`general-purpose` 还有写文件的工具。提示中禁止改仓库、运行 `gh`、连接实例与读取私人目录；派出前记下 `git status`、全部引用、远端提交与实例操作记录的条数，结束后比对。
- **worktree 中没有 `.venv`**：用主工作区的 `.venv`，并设 `PYTHONPATH=$PWD/src`，否则测的是主工作区的代码。
- **要求动手验证**：金额用随机数据，导入在每次写入处模拟中断；第 1 轮的 2 条 Critical 都是这样复现的。「没有问题」也要写明验证了哪些输入。
- **顺序**：先审查代码，再整理提交与精简文档，否则修复后要再整理一遍。
- **换一家的模型再审一次**：保留改为 ready 后的 Codex 审查，它报出了子代理漏掉的问题。
