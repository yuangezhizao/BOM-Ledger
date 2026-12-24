# BOM-Ledger — 立创订单字段补全实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让 `import-orders` 把立创商城对账单中目前丢掉的字段写进 InvenTree：品牌与型号建为制造商零件，封装与订单级信息写成参数，运费写成附加行；已签收的订单去掉个人信息后归档为 CSV；一次性实例可经 Tailscale 访问。

**Architecture:** 解析层（`lcsc_orders.py`）多读几列，并把费用行按位置归属到订单；写入层（`orders_sync.py`）在现有的零件、采购单流程上补写制造商零件、参数与附加行，全部按名称或「对象 + 模板」幂等；归档（`archive.py`）与导入各自读同一份对账单（spec Q8）。单元测试用合成导出与内存中的假 InvenTree，集成测试用一次性实例。

**Tech Stack:** Python 3.12、inventree 0.25.1、xlrd 2.0.2、openpyxl 3.1.5、pytest 9.2.0、xlwt 1.3.0；InvenTree 1.7.6（API 570）；Docker Compose 覆盖文件、Tailscale MagicDNS。

**Spec:** [`docs/superpowers/specs/2026-12-21-lcsc-order-fields-design.md`](../specs/2026-12-21-lcsc-order-fields-design.md)（下称 spec）

**状态：** 已合并（PR [#4](https://github.com/yuangezhizao/BOM-Ledger/pull/4)，合并提交 `7318534`）；Task 1–14 已完成，最终审查与偏离另有记录（§5.4、§6）。本 plan 已精简：已完成的 Task 只留落地指针，保留验证证据、偏离、未入库的事项与以后可沿用的命令（§7、附录 A）。

---

## 1. Global Constraints

- 分支 `pi/lcsc-order-fields`，起点 `origin/dev` `2992088`；PR [#4](https://github.com/yuangezhizao/BOM-Ledger/pull/4) 指向 `dev`，开发期为草稿，合并前审查后改为 ready；执行者不合并。
- 真实导出只放在 `/tmp`，不进本仓库；测试只用合成数据，spec 与提交说明中不出现收货人、手机、地址、发票抬头、客户编号与真实订单编号。只有 `archive-orders` 生成的 `lcsc/` 进仓库（spec Q6）。
- 集成测试与真实数据演练只用本 VM 的一次性实例，不连 cn-tx-bj3-c9；实例导入真实数据后，集成测试报错停止，改看 CI（spec §3.7）。
- 提交身份只用 `Cursor Agent <cursoragent@cursor.com>`。`Co-authored-by` 视开发工具而定：
  - 经 pi-coding-agent 开发时不带：作者要求只以 Cursor 用户为作者，每次会话先把两个 `*.cursor.co-author` 钩子的 `CO_AUTHORS` 清空。
  - 作者直接在 Cursor 中开发时，Cursor 自动追加作者本人的地址，不必手动删除（根 `AGENTS.md` 只允许该地址）。
- rebase 与 `--amend` 保留 author time；spec 与 plan 放在 PR 的最后一个提交。
- remote 地址中嵌的令牌已过期：fetch、push 用 `gh auth token` 拼出的一次性地址（附录 A.1），不改 git 配置；输出中的令牌先打码。
- 改了 spec 或 plan 运行 `python3 tests/tools/docs/check-headings.py`；改了 `.cursor/` 按 `.cursor/AGENTS.md`「验证」。

## 2. Review Focus

- **幂等**：再导入同一批文件时，不新建制造商、制造商零件、参数模板、参数与附加行，也不更新它们。
- **费用行归属**：费用行只归属到紧邻其前的订单；没有前一个订单时报错。
- **已锁定的采购单**：收货后只补缺的参数，不再改附加行；旧导出不改掉已有的值。
- **归档不含个人信息**：生成的 CSV 中没有收货人、快递单号、发票号与开票时间，测试中用合成的值核对。
- **Tailscale 配置不影响 CI**：覆盖只在 Cloud Agent 的 `start` 中写入（spec §3.6）。

## 3. 提交

以 `git log origin/dev..` 为准。每个功能提交带上它的测试与说明（README、`tests/README.md`、`AGENTS.md` 中对应的段落）；与单个功能无关的 README「在 InvenTree 中查看」单独一个提交；`lcsc/` 的归档数据在倒数第二个，spec 与本 plan 在最后一个。

## 4. Tasks

### Task 1：spec 与 plan，推送并开草稿 PR，grilling ✅

spec §5 的 Q1–Q12；草稿 PR #4。

### Task 2：真实数据检查点 1（PR1 的版本） ✅

证据见 §5.1。

### Task 3：解析对账单的新列与费用行 ✅

`src/bom_ledger/lcsc_orders.py`；测试见 `tests/README.md` 的 `test_lcsc_orders.py`。

### Task 4：制造商与制造商零件 ✅

`src/bom_ledger/orders_sync.py` 的 `ensure_manufacturer_part`。

### Task 5：参数：封装与订单级信息 ✅

`src/bom_ledger/orders_sync.py` 的 `ensure_templates`、`sync_order_parameters`、`order_date`；收货批号在 `receive_outstanding`。

### Task 6：附加行：运费 ✅

`src/bom_ledger/orders_sync.py` 的 `sync_freight`；`src/bom_ledger/inventree_client.py` 的 `delete`；CI 冒烟的期望输出在 `.github/workflows/bom-ledger-ci.yml`。

### Task 7：订单归档 `archive-orders` ✅

`src/bom_ledger/archive.py`、`cli.py` 的 `archive-orders`；归档数据在 `lcsc/`。

### Task 8：Tailscale 访问 ✅

`.cursor/inventree-tailscale.sh`，由 `.cursor/start-inventree.sh` 与 `.cursor/start.sh` 调用；说明在 `.cursor/AGENTS.md`。核对见 §5.3；新 Agent 中的核对作者决定不做，见 §6、§7。

### Task 9：文档 ✅

README「日常流程」「在 InvenTree 中查看」「命令参考」，`tests/README.md`，`.cursor/AGENTS.md`、`.github/AGENTS.md` 与根 `AGENTS.md`。

### Task 10：真实数据检查点 2（本 PR 的版本） ✅

证据见 §5.1。

### Task 11：测试与真实数据隔离、精简描述（spec Q10、Q11） ✅

`tests/integration/conftest.py` 的 `client`；描述字段在 `orders_sync.py`。证据见 §5.2。

### Task 12：真实数据检查点 3 ✅

证据见 §5.1。

### Task 13：整理提交、精简 plan ✅

提交顺序见 §3；本 plan 即精简后的版本。

### Task 14：合并前审查，改为 ready ✅

结果见 §5.4。

## 5. 验证证据

### 5.1 真实数据检查点

每次按附录 A.2 重建实例后导入 2024 Q4 至 2026 Q4 的 9 份对账单；第三次的数据留给作者在界面中检查。

| 检查点 | 版本 | 首次导入 | 再导入 |
| --- | --- | --- | --- |
| 1（Task 2） | `dev`（PR1） | 订单行 2903、零件 1755、采购单 173、收货 170、在途 3，486 秒 | 6 秒，计数除订单行外都是 0 |
| 2（Task 10） | 本分支 | 同上，另写入参数 1161、运费 15，622 秒 | 2 秒，计数除订单行外都是 0 |
| 3（Task 12） | 本分支，精简描述后 | 同检查点 2，632 秒 | 计数除订单行外都是 0 |

- 部分发货与退款（spec §2.5）：8 个部分发货的商品，采购单行数量与已收都等于实发；3 个不发或全额退款的商品没有采购单行。
- 新字段（检查点 2、3）：制造商 223、制造商零件 1755 且供应商零件全部指向它；封装参数 1755；采购单参数空值不写，快递公司只有 132 张有值；运费附加行 15 行合计 36 元，同一包裹没有两行，未发货的一行描述为空；库存项 2878 个，批号都等于订单编号；`start_date` 没有缺失。
- 描述（检查点 3）：采购单描述为下单时间，供应商零件描述为空，运费描述为 `快递单号 JDVC…`。
- 归档：170 张已签收的订单，876 KB；第二次运行全部「已存在且相同」；检查过不含收货人、快递单号、发票号与客户编号。

### 5.2 测试与 CI

- 全部测试 118 个：单元 112、集成 6。逐个提交检查过单元测试都通过（附录 A.4）。根 `AGENTS.md` 为 6710 字节。
- 改坏验证：去掉「已完成的采购单只补缺」、去掉运费退回时的删除、把运费附加行挪到下单之后，各有一个单元测试失败。改坏与还原落在同一秒、文件大小又相同时，Python 会沿用改坏版本的 `.pyc`，验证前后要删 `__pycache__`。
- 集成测试的防护：在有 173 张真实订单的实例上，6 个集成测试都报错停止，采购单数不变。
- CI：最终形态的全部测试 skipped 0、集成测试运行 6 个，冒烟两次的输出与期望一致；第 2 轮审查后补的参数与运费重复导入断言在真实 InvenTree 上通过（`7ece541`）。开发期有一次失败是 runner 上 `apt-get update` 访问 packages.microsoft.com 返回 403、Docker 端口映射出错，与改动无关。

### 5.3 Tailscale

- `shellcheck -x -P SCRIPTDIR` 三个脚本都是 0 条。
- 本机按启动顺序试跑 `start-inventree.sh` 与 `inventree-tailscale.sh`：`localhost`、`http://<IP>`、`http://<短名>`、`http://<短名>.<tailnet>.ts.net` 的网页与 API 都是 200，IP 与短名登录 200；全部测试在这个配置下通过。
- 作者在 MacBook 上打开三种地址成功（本 VM，脚本手动试跑）。
- 作者从本分支做的草稿 Build：前两次撞上 Docker Hub 的匿名拉取限额，第三次成功。
- 合并前把脚本注释改为中文、短名改取 `.Self.DNSName` 的第一段后，按启动顺序重跑：三种地址的网页与登录都是 200。

### 5.4 合并前审查

#### 5.4.1 第 1 轮：执行者自审（`b3c7727`）

本环境没有子代理工具，按 `requesting-code-review` 的审查清单由执行者在会话中逐项审查 `origin/dev..HEAD`：`src/`、测试、脚本与 workflow、三份说明文档与 spec、plan。

- 没有 Critical 与 Important。
- Minor 4 条，修复 2 条：
  - `archive-orders` 遇到不是数字的小计金额时抛出 `InvalidOperation`，不属于 `ValueError`，命令行会打印 traceback：改为一行报错，补单元测试。
  - `inventree-tailscale.sh` 的短名取 `.Self.HostName`，Tailscale 会把主机名规范化：改取 `.Self.DNSName` 的第一段。
- 只记录、不修改 2 条：
  - 实例中已有同名、但 `model_type` 不同的参数模板，或与品牌同名的非制造商公司时，新建会撞唯一约束而报错。一次性实例与正式实例都由本工具建这些对象，遇到时手工改名。
  - 订单级字段取订单的第一行；重叠导出时同一订单的行理论上可能来自不同文件，按 PR1 的进度规则，同一订单的行进度相同，取自同一份。
- 作者另要求：`.cursor/start-inventree.sh` 与 `.cursor/inventree-tailscale.sh` 的注释改为中文；spec 表头去掉其他项目没有的「参考格式」。

#### 5.4.2 第 2 轮：最终审查（`13b2626` 全量）

- 做法：三个独立的 `pi -p` 进程并行审查，模型 `github-copilot/gemini-4-neon:high`，只开放 `read` 与 `bash`，各在一份只读副本中运行，PR 资料预先导出、不给 GitHub 凭据。分工为 A 代码与构建、B 事实与复现（只有 B 复跑命令）、C 规范与表述。审查后三份副本、主工作区与远端分支都没有变化。
- Codex 在 PR 改为 ready 时对 `4d5d0bf`、应作者的 `@codex Review` 对 `13b2626` 各做了代码审查与安全审查，都没有提出问题。
- 结果：B 1 条 Important；A 3 条、B 6 条、C 9 条 Minor。B 复跑的单元测试、逐个提交的测试、文档检查、ShellCheck、合成导出的 `archive-orders` 与 `lcsc/` 全量扫描都与文档一致。
- 处理：去重并逐条核实后为 1 条 Important、12 条 Minor，全部修复。
  - Important：spec §2.2 的「快递公司」统计把一份与季度重叠的导出重复计入（304 行），时间段的说法也不准；改为按 9 份季度导出统计：整单为空 38 张、235 行。
  - 代码：没有运费时 `OrderLine.freight` 是整数 0，改为 `Decimal(0)` 并补断言；集成测试补参数与运费重复导入不写入的断言，由 CI 验证。
  - 文档：README「日常流程」中 PR1 的旧说法、「在 InvenTree 中查看」中尾差的措辞，`tests/README.md` 的费用行说法，`.cursor/AGENTS.md` 的文件清单，代码注释中两份 spec 的引用写法，spec 与 plan 中引用的位置与「计数全为 0」的说法，PR 正文的 CI 链接、PR 正文的 plan 节号。
  - 提交：3 个提交标题改为动宾短语。

#### 5.4.3 第 3 轮：增量复审（`13b2626` → `7ece541`）

- 做法：同样三个审查者与模型（附录 A.5），只审查修复带来的改动、改写的提交说明与更新的 PR 正文，并核对第 2 轮的问题是否改对。Codex 在推送 `7ece541` 后自动、又应执行者的 `@codex review` 各做了一次代码审查与安全审查，都没有提出问题。
- 结果：第 2 轮的问题都已改对，没有引入新问题；A 未发现需要修改的问题，B 1 条 Minor，C 2 条 Minor，去重后 2 条，都在本 plan 的审查记录中：§5.4.2 把 Minor 数记为 11 条（PR 正文的 CI 链接与 plan 节号是两条，应为 12 条）、把尾差的措辞归到 README「日常流程」。都已修复。
- 停止规则（作者确认）：第 4 轮只派 B、C 对之后的文档改动做增量复审；没有 Critical 与 Important 即结束，只剩关于审查记录自身措辞的 Minor 时修复并补记一句，不再审查。

#### 5.4.4 第 4 轮：增量复审（`7ece541` → `68e0799`）

B、C 只看 plan 的改动与 PR 正文：B 未发现需要修改的问题；C 2 条关于审查记录措辞的 Minor（Codex 对 `7ece541` 的触发方式、把 PR 正文也写成以 fixup 并入提交），按停止规则修复后结束审查，核实时补记了作者对 `13b2626` 发起的 Codex 审查。Codex 在推送 `68e0799` 后自动审查，没有提出问题。

## 6. 与计划的偏离及原因

1. **重建开发实例不重跑共用脚本**（Task 2、10、12）：`scripts/inventree-dev.sh` 的 `docker compose pull` 撞上 Docker Hub 的匿名拉取限额而退出。改为本地镜像直接启动，靠 `INVENTREE_AUTO_UPDATE=True` 迁移、手动 `invoke static`（附录 A.2）；脚本本身未改（§7）。
2. **新 Agent 中的地址核对不做**（Task 8）：作者在 MacBook 上打开了本 VM 的三种地址，决定本 PR 不再在新 Agent 中核对（§5.3）。
3. **中途插入 Task 11–14**：作者在界面中检查真实数据后提出测试隔离、描述冗余与总价尾差（spec Q10–Q12），合并前又要求审查；按位置插入，原「整理提交」顺延为 Task 13。
4. **运费描述改了两次**（Task 6）：先按作者要求写快递公司；发现京东发货的订单从 2026-03 起不填快递公司，改为「立创商城配送费（快递单号 …）」；精简描述时只留快递单号（spec Q4、Q11）。整理后的提交中只有最终的写法。
5. **一个集成测试只由 CI 验证**（Task 11）：在清空后的实例上跑全部测试时，供应商零件描述的新断言写成了空字符串，API 返回的是 `None`。改为断言为空时，实例已换成真实数据，集成测试不再在本机运行，由 CI 验证通过（spec §3.7）。
6. **提交整理了四次**（Task 13、14）：
   - 第一次用 rebase 把开发期的 12 个 spec 与 plan 提交并为一个、移到最后，README 的 3 个提交并为一个。
   - 第二次从 `origin/dev` 重建全部提交：作者指出提交带了 `Co-authored-by`，与「只以 Cursor 用户为作者」不符，清空钩子后重建；同时按作者要求把文档并入功能提交，测试隔离改动了后面几个提交共用的测试编号，挪到最前。
   - 第三次用 fixup 把第 1 轮审查的修复与脚本注释的中文化并入对应提交。
   - 第四次按第 2 轮审查再从 `origin/dev` 重建：修复分散在 7 个提交中，有的紧挨后面提交的改动，fixup 容易冲突；同时把 3 个提交标题改为动宾短语。
   - 第一、二次核对过整理后的树与整理前相同，第四次核对过与试跑的修复结果相同；每次都沿用原提交的 author time，并逐个提交跑过单元测试。
   - 之后的文档修订以 fixup 并入最后一个提交，PR 正文同步更新。
7. **合并前审查没有子代理**（Task 14）：本环境没有子代理工具，第 1 轮由执行者在会话中按审查清单进行；之后改为用独立的 `pi -p` 进程并行审查（§5.4、附录 A.5）。

## 7. 未入库的事项

- 新 Agent 中从另一台 tailnet 设备核对三种地址：作者决定本 PR 不做，以 MacBook 上的核对为准（§5.3）；以后在新 Agent 中打不开时，先看 `/tmp/cursor/start-user/start-user.log` 中的 `inventree-tailscale:` 一行。
- `scripts/inventree-dev.sh` 每次都 `docker compose pull`，在 Docker Hub 限额下会失败（§5.3、附录 A.2）；本地已有镜像时可以容忍拉取失败或重试，未在本 PR 处理。
- cn-tx-bj3-c9 上的正式实例尚未部署；部署后用本 PR 的版本导入全部季度的对账单。

## 附录 A

### A.1 推送与获取

remote 地址中嵌着过期的令牌，会盖过 `gh` 的凭据，推送时直接用 `gh auth token`。强制推送后获取要带 `+`，否则远端跟踪引用不会更新。

```bash
url="https://x-access-token:$(gh auth token)@github.com/yuangezhizao/BOM-Ledger.git"
git push --force-with-lease=pi/lcsc-order-fields:"$(git rev-parse origin/pi/lcsc-order-fields)" "$url" pi/lcsc-order-fields
git fetch -q "$url" +pi/lcsc-order-fields:refs/remotes/origin/pi/lcsc-order-fields
```

### A.2 用真实数据重建开发实例

不重跑 `scripts/inventree-dev.sh`：其中的 `docker compose pull` 会撞上 Docker Hub 的匿名拉取限额。`.env` 的 `INVENTREE_AUTO_UPDATE=True` 让 server 启动时完成迁移，但不收集静态文件，界面要手动 `invoke static`。

```bash
cd ~/inventree-dev && docker compose down && sudo rm -rf inventree-data
docker compose up -d --wait --wait-timeout 600
docker compose exec -T inventree-server invoke static
export INVENTREE_API_HOST=http://localhost
export INVENTREE_API_TOKEN=$(curl -s -u admin:dev-admin-pass "http://localhost/api/user/token/?name=pi-$(date +%s%N)" | python3 -c "import json,sys;print(json.load(sys.stdin)['token'])")
.venv/bin/bom-ledger setup && .venv/bin/bom-ledger import-orders /tmp/cdp/dl/\(*.xls
```

- 约 2 分钟重建、10 分钟导入；`docker-compose.override.yml` 不在数据目录中，Tailscale 的配置保留。
- 导入真实数据后，集成测试在这个实例上报错停止（spec §3.7）。

### A.3 下载立创商城的对账单

在已登录的「我的订单」页面（`member.szlcsc.com`）的控制台中运行；每段不超过 3 个月（spec §2.1）。本 VM 的 Chrome 开着 CDP 端口 9399，可以用 `Runtime.evaluate` 在该页面执行同样的代码，下载目录用 `Browser.setDownloadBehavior` 指定。

```js
for (const [bt, et] of [["2026-10-01", "2026-12-31"]]) {
  const a = document.createElement("a");
  a.href = `https://order.szlcsc.com/async/order/lsit/export?bt=${bt} 00:00:00&et=${et} 23:59:59`;
  document.body.append(a); a.click(); a.remove();
}
```

### A.4 逐个提交跑单元测试

`.venv` 是可编辑安装，指向主工作区的 `src`；在 worktree 中要用 `PYTHONPATH` 指向 worktree 的 `src`，否则测的是主工作区的代码。

```bash
git worktree add -q /tmp/wt HEAD
for c in $(git rev-list --reverse origin/dev..HEAD); do
  git -C /tmp/wt checkout -q "$c"
  echo "$(git log -1 --format=%h "$c") $(cd /tmp/wt && PYTHONPATH=/tmp/wt/src "$OLDPWD/.venv/bin/python" -m pytest -q -p no:cacheprovider tests/unit | tail -1)"
done
git worktree remove --force /tmp/wt
```

### A.5 用独立的 pi 进程并行审查

本环境没有子代理工具，三个审查者各开一个 `pi -p` 进程，从空白上下文开始，看不到开发对话。

```bash
H=$(git rev-parse HEAD); mkdir -p /tmp/review/context /tmp/review/gh-empty /tmp/review/sessions
for r in A B C; do git worktree add -q --detach /tmp/review/$r "$H"; done
# 把 PR 标题、正文、评论、提交说明与最新 CI 结果用 gh 与 git log 导出到 /tmp/review/context/，审查者不调用 gh
cd /tmp/review && for r in A B C; do
  (cd "$r" && GH_CONFIG_DIR=/tmp/review/gh-empty pi -p --model github-copilot/gemini-4-neon:high \
     --tools read,bash --no-extensions --no-skills --session-dir /tmp/review/sessions/$r \
     @../prompt-common.md @../prompt-$r.md "开始审查。" > ../report-$r.md 2>&1) &
done; wait
```

- 只读靠三层：不给 `edit` 与 `write`；每人一份独立副本；`GH_CONFIG_DIR` 指向空目录，没有 GitHub 凭据。`bash` 仍能写文件，结束后核对副本、主工作区与远端分支都没有变化。
- `--no-extensions --no-skills` 去掉 superpowers 的启动流程与同步插件；副本中的 `AGENTS.md` 照常加载。
- 公共提示写 PR、范围、只读规则、严重程度、合并门槛、已知且接受的事项与输出格式（含「不予评判」）；分工提示写 A 代码与构建、B 事实与复现、C 规范与表述。只有 B 复跑命令，不跑附录 A.1–A.3、集成测试与写入 `http://localhost` 的命令。
- 增量复审另加一份提示，给出 `git diff <上一轮 head>..<新 head>`、改写前后的提交说明与上一轮的报告。全量一轮约 9 分钟，增量约 3 分钟。
- 汇总由执行者完成：逐条到代码与文档中核实、去重、按严重程度排序；修改等作者确认。
