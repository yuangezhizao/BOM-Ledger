# BOM-Ledger — 立创订单入库实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 交付命令行工具 `bom-ledger` 的第一部分：`setup` 初始化 InvenTree 的库位、供应商与分类，`import-orders` 把立创商城「导出物料明细」导入为零件、供应商零件与采购单，已签收的收货入库，其余按立创状态记为在途。

**Architecture:** InvenTree 是库存账的唯一事实来源，`bom-ledger` 只做转换，不保存第二份库存数量。表格解析、状态换算、配置、客户端封装、CLI 与导入编排（借助内存中的假 InvenTree）用单元测试覆盖，真实的 InvenTree 调用用一次性实例上的集成测试覆盖。

**Tech Stack:** Python ≥ 3.12（用户在 Ubuntu 24.04 上用系统自带的 3.12）；inventree 0.25.1（InvenTree 官方 Python 库）；click 8.5.1；openpyxl 3.1.5；xlrd 2.0.2；requests 2.34.2；pytest 9.2.0；xlwt 1.3.0（开发依赖，测试中生成 `.xls`）；hatchling 1.33.0（构建后端）；InvenTree 1.7.6（官方 Docker Compose）。

**Spec:** [`docs/superpowers/specs/2026-11-30-lcsc-order-import-design.md`](../specs/2026-11-30-lcsc-order-import-design.md)（下称 spec）

**状态：** 已合并（PR [#1](https://github.com/yuangezhizao/BOM-Ledger/pull/1)，合并提交 `92f57cf`）；Task 1–17 已完成，验证证据见 §6，偏离见 §7。

---

## 1. 全局约束

- 仓库 `yuangezhizao/BOM-Ledger`（目前私有，以后可能开源）；命令名 `bom-ledger`，包名 `bom_ledger`（spec Q5）。
- Python ≥ 3.12，用系统 Python 建虚拟环境（spec Q8）。
- InvenTree 访问一律经官方库 `inventree.api.InvenTreeAPI`，接口路径相对 `/api/`、不带开头斜杠（如 `part/`）。
- 不在本地保存库存数量，也没有其他本地状态（spec §3.1）。
- 立创元件 Part 的 IPN 与立创商城 SupplierPart 的 SKU 都是 C 编号（spec Q6）。
- 库位树：`待分拣区`、`元件柜`、`项目袋`（spec §3.2）。
- 有签收日期的订单才收货；其余订单按立创状态文字设为逻辑上等同「已下单」的自定义状态（spec Q9）。
- 本 PR 不调用任何非官方接口（spec Q4）。
- 真实订单导出与 BOM 不进仓库，测试只用合成数据（spec Q5）。
- 提交信息按 [rknn-toolkit2 `AGENTS.md`「提交约定」](https://github.com/yuangezhizao/rknn-toolkit2/blob/dev/AGENTS.md#提交约定)：标题 `<type>(<scope>): <emoji> <描述>`，正文为「- 」开头的要点，文末 `Refs: docs/superpowers/specs/2026-11-30-lcsc-order-import-design.md §X`。
- 分支 `cursor/bom-ledger-mvp-c056`，基于 `dev`。
- spec 与本 plan 放在 PR 最后一次提交；rebase 与 `--amend` 保留 author time。

## 2. 范围

本 plan 包括：

- 项目骨架、订单明细解析、InvenTree 客户端与基础数据、订单导入与订单状态、部署与使用说明、真实数据验证（Task 1–6）。
- 错误处理与中文文案、测试补强、同步已取消的订单、回归验证（Task 7–10）。
- 保留同一份导出中键相同的多行、令牌在服务器本机生成、连接失败与坏文件的一行提示、以供应商零件判断零件是否已建（Task 11–14）。
- 依赖锁定为最新版本、README 的命令参考、令牌与请求失败及损坏文件的校验（Task 15–17）。

后续 PR 不在本 plan 内：Cloud Agent 环境（含 `bom-ledger` 的容器）、GitHub Actions CI、BOM 导入与等效料、项目预留与取料、完工扣减、Jira 写回、腾讯文档在线表格读写；期初实物盘点与改用开放平台订单接口的时机未定（spec §3.5）。

## 3. 开发环境：一次性 InvenTree 实例

- 建实例与安装开发依赖的命令见 `README.md`「开发」，镜像锁定 1.7.6。
- 取令牌、运行测试与集成测试的注意事项见 `tests/README.md`。
- 在 Cursor 云端 VM 上，Docker 的 iptables 要用 legacy 后端，否则 compose 的自定义网络不通、一次性实例要改用 host 网络（附录 A.3）。

## 4. 提交

共 8 个，以 `git log` 为准：`.gitignore` 一个在最前，Task 1–5 各一个，`docs/superpowers/AGENTS.md`（spec 与 plan 的写法规则）一个，spec 与本 plan 在最后一个。后续修复以 fixup 并入对应提交，author time 不变（附录 A.1）。

- `.gitignore` 整体采用 [github/gitignore 的 Python.gitignore](https://github.com/github/gitignore/blob/main/Python.gitignore)（上游提交 a9866bc），不加本仓规则，以后同步上游时整体替换。
- 本地工作目录（如 `.superpowers/`）写进 `.git/info/exclude`，不进 `.gitignore`。

---

## 5. Tasks

各 Task 先写失败测试、确认失败后再实现（先红后绿）。代码以仓库为准，这里只记落地文件与关键结果；执行结果见 §6，与计划的偏离见 §7。

### Task 1：项目骨架与命令入口 ✅

落地：`pyproject.toml`（依赖锁定精确版本、命令入口 `bom-ledger`、pytest 标记 `integration`）、`src/bom_ledger/__init__.py`（`__version__` 从包元数据读取）、`src/bom_ledger/cli.py`（click 命令组）、`tests/unit/test_cli.py`。

- [x] 失败时为 `ModuleNotFoundError: No module named 'bom_ledger.cli'`；通过后 `bom-ledger --version` 输出 `bom-ledger, version 0.1.0`。

### Task 2：立创商城订单明细解析 ✅

落地：`src/bom_ledger/sheets.py`（读取 `.xls`、`.xlsx` 的第一个工作表）、`src/bom_ledger/lcsc_orders.py`（解析「导出物料明细」并跨文件合并）、`tests/conftest.py`（合成的订单明细夹具）、`tests/unit/test_lcsc_orders.py`、`tests/unit/test_sheets.py`。

- [x] 失败时为 `ModuleNotFoundError: No module named 'bom_ledger.lcsc_orders'`，实现后单元测试通过。
- [x] 用真实导出核对行数、订单数与 C 编号数，结果见 §6「订单解析」，命令见附录 A.2。

### Task 3：InvenTree 客户端、配置与基础数据 ✅

落地：`src/bom_ledger/config.py`（环境变量配置）、`src/bom_ledger/inventree_client.py`（官方库的薄封装）、`src/bom_ledger/setup_data.py`（库位树、供应商、分类）、`setup` 命令、`tests/integration/conftest.py`、`tests/integration/test_setup.py`、`tests/unit/test_inventree_client.py`、`tests/unit/test_config.py`。

- 官方库的 `post`、`patch` 失败时只记日志并返回 None，封装层把 None 转成异常。
- InvenTree 的部分列表过滤不是精确匹配，`find_one` 在结果里再精确比对。
- [x] 失败时为 `ModuleNotFoundError: No module named 'bom_ledger.inventree_client'`；通过后 `bom-ledger setup` 输出四个 pk，见 §6「基础数据」。
- [x] 未设置 `BOM_LEDGER_TEST_INSTANCE=1` 时集成测试显示为 skipped。

### Task 4：订单导入与订单状态 ✅

落地：`src/bom_ledger/orders_sync.py`（订单到零件、供应商零件、采购单、订单状态与收货）、`import-orders` 命令、`tests/unit/test_order_states.py`、`tests/integration/test_orders.py`。

- 零件描述存立创「商品名称」，关键词存「品牌 封装」。
- 采购单以订单编号为 `supplier_reference`，重复导入不重复建单。
- 有签收日期才收货；其余订单按导出的状态文字设为自定义状态，逻辑键 20（已下单），遇到新文字自动新建（spec Q9）。
- [x] 失败时为 `ModuleNotFoundError: No module named 'bom_ledger.orders_sync'`；通过后 `bom-ledger --help` 列出 import-orders、setup 两个命令。

### Task 5：部署与使用说明 ✅

落地：`README.md`（`dev` 上只有标题行，整体替换）、`tests/README.md`（运行、目录与各文件覆盖的内容、新增测试的约定）。

- [x] `bom-ledger --help` 与 `bom-ledger import-orders --help` 中的命令与选项名称与 README 一致。

### Task 6：真实数据端到端验证 ✅

不提交代码，在全新的一次性实例上用真实数据跑完整流程。

- [x] 全部测试、首次导入、再导入与订单状态的结果见 §6。

### Task 7：错误处理、边界情况与中文文案 ✅

各项先红后绿，并入括号中的 Task 提交。

落地：

- CLI：命令组 `_Group` 把配置、InvenTree 与文件格式错误转为 `click.ClickException`，只输出一行提示；`import-orders` 的文件参数 `dir_okay=False`（Task 4）。
- `__version__` 从包元数据读取，版本号只在 `pyproject.toml`（Task 1）。
- `pyproject.toml` 声明 `requests==2.34.2`（Task 3）。
- `Client.get`、`list` 在官方库返回 None 时抛 `InvenTreeError`；`find_one` 两边都不是 None 才比较（Task 3）。
- 收货数量用 Decimal 计算；分类名截断到 100 字后再去掉首尾空白（Task 4）。
- 解析测试断言全部字段，`_line` 的签收日期默认为空（Task 2）；`test_setup` 检查供应商与分类根节点的属性（Task 3）。
- 报错、`pyproject.toml` 的 description 与 pytest 标记说明、集成测试的跳过原因都用中文（Task 1–3）。

### Task 8：测试补强 ✅

落地：

- `tests/unit/test_sheets.py`、`tests/unit/test_lcsc_orders.py`：用 xlwt（开发依赖 1.3.0）生成 `.xls`，解析结果与 `.xlsx` 相同；`blank()` 的判断（Task 2）。
- `Client.list` 遇到分页结果时按 `offset` 取到最后一页，分页行为的实测见 spec §2.3（Task 3）。
- `tests/unit/test_orders_sync.py`：内存中的假 InvenTree，状态流转按 spec §2.3 的实测（Task 4）。
- `tests/integration/test_orders.py` 断言 `states_updated`，覆盖「立创商城处理中 → 开始打包 → 已发货（未签收）」（Task 4）。

### Task 9：同步立创已取消的订单 ✅

落地：

- 实测取消接口，结果见 spec §2.3。
- `read_order_file` 保留已取消的行；`read_order_files` 的进度为「签收 > 取消 > 已发货 > 其他」（Task 2）。
- `sync_orders`：已取消的订单只对已下单的采购单调用取消接口；结果与命令输出增加「取消」计数（Task 4）。
- README 的取消说明（Task 5）。
- spec 的导入规则与订单状态映射（spec §3.3、Q9）。
- `tests/README.md` 的测试清单（Task 5）。

### Task 10：回归验证 ✅

- [x] 结果见 §6。

### Task 11：保留同一份导出中键相同的多行 ✅

先红后绿，并入括号中的 Task 提交。

落地：

- `read_order_files` 的键加上该键在本文件中的出现序号：同一份导出中订单编号、C 编号、数量与下单时间都相同的多行都保留，不同导出之间按出现序号一一对应去重（Task 2）。
- `tests/unit/test_lcsc_orders.py`：同一份导出的两行都保留；两份导出都含这两行时仍为两行，并取进度高的一份（Task 2）。
- `tests/unit/test_orders_sync.py`：同一订单两行相同 C 编号建两条采购单行、共用一个零件（Task 4）。
- `tests/README.md` 的对应条目（Task 5）与 spec §3.3。
- [x] 修复前，同一份导出的两行被读成一行（`assert 1 == 2`）。
- [x] 导入侧的测试修复前就通过：导入本来就按行建采购单行。
- [x] 9 份真实导出中没有这样的行，附录 A.2 的输出仍为 `2903 173 1755 2`。

### Task 12：令牌在服务器本机生成 ✅

落地：

- README「部署」写明 API 令牌在服务器本机请求生成，用户名与密码不经公网发送；具体命令部署时实测后补充（Task 5）。
- spec Q3 的方案 C 记下这项缓解与仍存在的代价。

### Task 13：连接失败与坏文件只输出一行提示 ✅

先红后绿，并入括号中的 Task 提交。

落地：

- `Client.connect` 把官方库建连时抛出的异常（拒绝连接、认证失败、超时、地址格式错误，类型各不相同）转为 `InvenTreeError`，提示检查地址、端口、防火墙与令牌（Task 3）。
- `read_rows` 把不是工作簿的文件转为带文件路径的 `ValueError`（Task 2；捕获范围见 Task 17）。
- `read_order_file` 的订购数量不是正整数或单价不是非负数时，抛出带文件路径与商品编号的 `ValueError`（Task 2）。
- 单元测试覆盖以上三种情况（Task 2、3）。
- `tests/README.md` 同步测试清单（Task 5）。
- spec 同步校验与错误提示的说明（spec §3.3）。
- [x] 修复前，端口不通与令牌错误都打印 traceback，最后一行都是 `ConnectionError: Authentication at InvenTree server failed`；传入非 Excel 文件时打印 `XLRDError` 或 `BadZipFile` 的 traceback。
- [x] 修复后三种情况都只输出一行 `Error: …`，退出码 1；端口不通与令牌错误时输出中没有令牌，令牌夹换行的情况见 Task 17。官方库自己的诊断日志仍写到 stderr。
- [x] 9 份真实导出解析出的总数量与总金额与修复前相同。

### Task 14：已有供应商零件时不再建零件 ✅

先红后绿，并入括号中的 Task 提交。

落地：

- `ensure_lcsc_parts` 以立创商城供应商零件的 SKU 判断 C 编号是否已建，已有供应商零件时不再按 IPN 查找或新建零件（Task 4）。
- 假 InvenTree 的 `part/` 列表按 `IPN_regex` 过滤，新增「IPN 改过后新订单不重复建零件」的单元测试（Task 4）。
- `tests/README.md` 同步测试清单（Task 5）。
- spec 同步零件去重的说明（spec §3.3）。
- [x] 修复前，IPN 改过后新订单又建了一个零件（`assert 1 == 0`）。

### Task 15：依赖锁定为最新版本 ✅

click、pytest 与构建依赖 hatchling 的版本改动并入 Task 1 的提交（三者在其中首次声明）。xlwt 与 requests 分别在 Task 2、3 中声明，已是最新版本。`tests/README.md` 并入 Task 5 的提交，Tech Stack 在最后一个提交。

落地：

- 依赖锁定为 2026-12-13 PyPI 上的最新版本：click 8.5.1、pytest 9.2.0、inventree 0.25.1、openpyxl 3.1.5、xlrd 2.0.2、requests 2.34.2、xlwt 1.3.0。xlwt 自 2017 年起没有新版本。
- 构建依赖 hatchling 锁定为 1.33.0（`[build-system]`）。
- Tech Stack 与 `tests/README.md` 同步。
- [x] 在全新实例上用最终代码与依赖重跑全部验证（§6）。
- [x] hatchling 1.33.0 下重新安装开发环境，`bom-ledger --version` 输出 `bom-ledger, version 0.1.0`，单元测试 `85 passed, 5 skipped`，全部测试 `90 passed`；它只影响构建，不重跑导入验证。

### Task 16：README 的命令参考 ✅

并入 Task 5 的提交；spec 的改动在最后一个提交。

落地：

- README「日常流程」之后加「命令参考」：命令与参数、环境变量、输出中各计数的含义、出错时的一行提示与退出码；完整选项以 `--help` 为准。
- 记下拆出 `docs/cli.md` 的条件（spec §3.5）。
- [x] README 中的命令、参数与 `bom-ledger --help`、`bom-ledger setup --help`、`bom-ledger import-orders --help` 一致。
- [x] 实测退出码：没有给文件、传了目录时为 2（click 的用法错误）；缺环境变量时为 1，只输出一行 `Error: …`。

### Task 17：令牌、请求失败与损坏文件的校验 ✅

先红后绿，并入括号中的 Task 提交。

落地：

- `load_settings` 拒绝含可见 ASCII 以外字符（空格、换行、控制字符、非 ASCII）的令牌，报错不含令牌（Task 3）。原因：令牌夹换行时，requests 的 `InvalidHeader` 信息带出整个令牌，经 `Client.connect` 打到终端。
- `Client._call` 把 `HTTPError` 以外的 requests 异常（断网、超时、响应不是 JSON）转为只含方法、路径与异常类型的 `InvenTreeError`，提示检查网络后重新执行（Task 3）。
- `read_order_file` 拒绝负单价，0 元仍放行（Task 2）。原因：负单价要到建采购单行时才失败，此时已有写入。
- `read_rows` 把 xlrd 与 openpyxl 读损坏文件时抛出的异常都转为带文件路径的 `ValueError`，带 errno 的 `OSError` 照常抛出（Task 2）。原因：实测截断或改坏字节的工作簿会抛出 `IndexError`、`struct.error`、`zlib.error`、`KeyError` 等十余种异常，无法逐个列举。
- `test_connect_failure_raises_one_line_error` 只验证一行提示与去掉异常链；令牌不外泄由 `test_config.py` 的配置校验覆盖（Task 3）。
- `tests/README.md` 同步测试清单，README「命令参考」写明令牌的格式要求与断网后的处理（Task 5）。
- spec 同步校验与错误提示的说明（spec §3.3）。
- [x] 修复前，令牌夹换行时 `bom-ledger setup` 输出的一行错误中含 `Token <令牌>`；导入中途断开连接时打印 `requests.exceptions.ConnectionError` 的 traceback；截断的 `.xls` 打印 `CompDocError` 的 traceback。
- [x] 修复后：令牌夹换行时输出 `Error: INVENTREE_API_TOKEN 只能含可见的 ASCII 字符，检查复制时是否混入了空格或换行`，退出码 1；请求阶段断开连接时为一行 `InvenTree GET part/ 请求失败（ConnectionError）；检查网络后重新执行`。
- [x] 对一份 `.xls` 与一份 `.xlsx` 各做 300 次截断与 500 次随机改写 5 个字节，读不出的全部报 `ValueError`。
- [x] 在全新实例上用最终代码重跑全部验证，结果见 §6。

## 6. 验证证据

环境：2026-12-13（UTC+8），Python 3.12.3；InvenTree 1.7.6 官方 Docker 全新实例，云端 VM 上用 host 网络，API 地址 `http://localhost:8000`（附录 A.3）。测试结果来自最终提交；导入与 API 统计来自同一份运行时代码与依赖，最终提交只多了文档与构建后端 hatchling 的版本（Task 15）。先导入真实数据，再跑集成测试，避免测试新建的自定义状态改变真实数据的状态键。

- 单元测试：不设置实例环境变量，运行 `.venv/bin/pytest -q -W error::DeprecationWarning`，结果 `85 passed, 5 skipped`，约 0.4 秒。
- 全部测试：设置 `BOM_LEDGER_TEST_INSTANCE=1`、`INVENTREE_API_HOST`、`INVENTREE_API_TOKEN` 后运行 `.venv/bin/pytest tests -q -W error::DeprecationWarning`，结果 `90 passed`，约 17 秒。
- 逐个提交：8 个提交分别检出后运行全部测试，都通过（附录 A.1）。
- 订单解析：对 2026-12-12 的 9 份导出运行附录 A.2 的命令，输出 `2903 173 1755 2`。
  - 末尾的 2 是已取消的订单数，共 34 行，与 spec §2.2 的统计一致。
  - 文件正序与倒序读取，结果相同。
  - 未签收的 7 张合并发货订单都读为「已发货」，签收日期为空。
- 基础数据：`.venv/bin/bom-ledger setup` 输出 `待分拣区=1 元件柜=2 项目袋=3 立创商城=1`，重复执行输出相同。
- 首次导入：在全新实例上运行 `time .venv/bin/bom-ledger import-orders <订单导出目录>/*.xls`，输出 `订单行 2903，新建零件 1755，新建采购单 173，收货 163，更新状态 10，取消 0`，耗时 7 分 0 秒。
- 再导入：同一命令输出 `订单行 2903，新建零件 0，新建采购单 0，收货 0，更新状态 0，取消 0`，约 1.3–1.7 秒；跑完集成测试后再导入，输出相同。
- 订单状态（经 API 统计 `order/po/` 与 `stock/`）：
  - 163 张采购单完成（状态 30）。
  - 7 张为「已发货（未签收）」、3 张为「立创商城处理中」，都是状态 20。
  - 在库的 2825 个库存项全部在「待分拣区」。
  - 自定义状态为 1001「已发货（未签收）」与 1002「立创商城处理中」。
- 已取消的订单（经 API 统计 `order/po/` 与 `part/`）：
  - 2 张已取消的订单都没有采购单。
  - 零件与供应商零件各 1755 个；只出现在已取消订单中的 3 个 C 编号都没有建零件。
- CI：仓库还没有 GitHub Actions（spec §3.5 的后续 PR）；PR 上只有 GitGuardian 的密钥扫描，已通过。

## 7. 与计划的偏离及原因

实现与 spec 一致（spec §3.3）。下列偏离都已并入对应 Task 的提交。

- **多份导出合并**（Task 2）：`read_order_files` 对重复的行保留进度最高的一份（签收优先于发货），进度相同取后读的文件；计划写法是保留先读到的一份。
  - 原因：同一时间段导出多次时，按文件名排序后旧导出先被读到，实测 7 张已发货订单被回退为「开始打包」。
- **解析校验**（Task 2）：缺表头或缺列时抛出带文件路径的 `ValueError`；商品行缺订单编号或订单状态时报错；短行的缺失单元格按空值处理，数字 0 不再被当成空值。
  - 原因：计划写法在缺表头时抛出不带信息的 `StopIteration`；订单状态为空时会先建好采购单再抛 `KeyError`。
- **关闭工作簿**（Task 2）：`read_rows` 读取 `.xlsx` 后在 `finally` 中关闭工作簿。
  - 原因：openpyxl 只读模式不关闭会一直占用文件句柄。
- **错误信息不含令牌**（Task 3）：`Client` 把官方库的 `HTTPError` 转为只含方法、地址、状态码与响应体的 `InvenTreeError`，并去掉异常链。
  - 原因：官方库的 `HTTPError` 信息带 `AUTHORIZATION` 请求头，任何一次请求失败都会把 API 令牌打到终端。
- **配置**（Task 3）：`Settings` 的令牌不进 repr；环境变量先去掉首尾空白再判断是否为空。
  - 原因：减少令牌出现在日志或调试输出里的途径。
- **只处理已下单的采购单**（Task 4）：`sync_orders` 只对状态 20 的采购单更新状态和收货，已完成或已取消的不动；遗留的待下单（PENDING）采购单使导入报错并指出订单编号。
  - 原因：重新导入旧导出时，计划写法会给已完成的采购单设在途状态，InvenTree 返回 400，整个导入中止。
  - 原因：中断留下的待下单采购单会被状态检查永久跳过，缺的订单行无人发现。
- **先解析后连接**（Task 4）：`import-orders` 解析完全部文件才连接 InvenTree。
  - 原因：坏文件不应产生任何写入。
- **测试**（Task 2–4）：
  - 新增 `tests/unit/test_sheets.py`、`test_inventree_client.py`、`test_config.py`。
  - 集成测试改用每次运行唯一的订单号，覆盖在途、签收收货到待分拣区、旧导出重导与待下单报错。原因：固定订单号在复用的实例上只走幂等分支。
  - 测试总数因此多于计划的 6 个，实际数量见 §6。
- **README**（Task 5）：
  - compose 文件的下载地址锁定 1.7.6 标签。原因：`stable` 分支会前移，与锁定的镜像版本不一致。
  - 运行测试的命令与测试清单放在 `tests/README.md`，spec §4 只留指针。原因：紧挨测试代码，改测试时会一并更新。
  - 分为「部署」与「开发」两节，各自包含 InvenTree 与 `bom-ledger`；一次性实例的命令放在「开发」，并把镜像锁定为 1.7.6。原因：两种场景都需要 InvenTree，照 README 就能搭起开发环境；官方 `.env` 默认的 `stable` 镜像会前移。
- **CLI 错误提示并入 Task 4**（Task 7）：计划写的是 Task 3。
  - 原因：`cli.py` 在 Task 1、3、4 的提交中都有改动，`test_cli.py` 在 Task 1、4 中有改动，Task 4 还在 `cli.py` 开头加了导入；拆进 Task 3 时，rebase 会与 Task 4 的相邻改动冲突。
- **只为要处理的采购单准备自定义状态与零件**（Task 8）：自定义状态只为新建或已下单的采购单准备，零件只为新建的采购单准备。
  - 原因：编排的单元测试发现，重导旧导出时虽然不改采购单，仍会为它的立创状态新建自定义状态。
- **实测与计划预期的差异**（Task 6）：
  - 再导入约 1.5 秒，快于原型的约 7 秒，因为已完成的采购单不再逐张查询订单行。
  - 全新实例上没有出现「开始打包」，它只在较早的导出里出现。

## 附录 A

只留以后还会用到、容易踩坑且不易自己写出的命令，都在本仓根目录运行。部署的命令见 `docs/deploy.md`，安装与一次性实例的命令见 `README.md`。

### A.1 整理提交

- fixup 用 `git rebase -i --autosquash origin/dev` 并入，同时把 `docs(superpowers)` 的 spec 与 plan 提交移回末尾。
- rebase 与 `--amend` 默认保留 author time，不要加 `--reset-author`、`--ignore-date`。
- 完成后确认文件树与整理前相同、author time 不变，再逐个提交运行全部测试：

```bash
PY=$PWD/.venv/bin/python
for c in $(git rev-list --reverse origin/dev..HEAD); do
  git worktree add -q --detach /tmp/wt "$c"
  echo "$(git log -1 --format=%h "$c") $(cd /tmp/wt && if [ -d tests ]; then set -o pipefail; PYTHONPATH=src "$PY" -m pytest tests -q -p no:cacheprovider | tail -1 || echo FAILED; fi)"
  git worktree remove --force /tmp/wt
done
```

- 必须带 `PYTHONPATH=src`：`.venv` 里是 `pip install -e .` 的可编辑安装，指向本仓根目录的 `src/`，不带时每个工作树测的都是当前检出的代码。

### A.2 核对真实导出的规模

输出不含已取消订单的行数、订单数与不同 C 编号数，以及已取消的订单数，与 spec §2.2 的规模比对（以导出时间为准）。

```bash
.venv/bin/python -c "import glob; from bom_ledger.lcsc_orders import CANCELLED, read_order_files as r; a=r(sorted(glob.glob('<订单导出目录>/*.xls'))); l=[x for x in a if x.status != CANCELLED]; print(len(l), len({x.order_no for x in l}), len({x.c_code for x in l}), len({x.order_no for x in a}) - len({x.order_no for x in l}))"
```

### A.3 云端 VM 上的一次性实例

Cursor 云端 VM 的 legacy iptables 表中默认存在 `FORWARD` 丢包策略（推断为平台写入）：Docker 用 Ubuntu 24.04 默认的 nft 后端时，compose 建的自定义网络中容器之间不通（docker0 正常），README「开发」的命令起不来；按 Cursor 文档「Running Docker」把 iptables 切到 legacy 后原样可用，Cloud Agent 环境的镜像已这样配置（[`2026-12-14-bom-ledger-cloudagent-env-design.md`](../specs/2026-12-14-bom-ledger-cloudagent-env-design.md) §2.6）。后端不能切换时，改用下面的 host 网络写法（spec §3.4）。§6 的验证证据都在这样的实例上得到。

先按 README「开发」运行一次 `scripts/inventree-dev.sh`：它下载好 `.env` 等文件后，在 `invoke update` 处因网络不通失败。在实例目录中执行下面的命令，再重新运行脚本；文件已在且版本相同时脚本不再下载，`docker compose` 自动加载覆盖文件：

```bash
sed -i -e 's/^INVENTREE_DB_HOST=.*/INVENTREE_DB_HOST=127.0.0.1/' -e 's/^INVENTREE_CACHE_HOST=.*/INVENTREE_CACHE_HOST=127.0.0.1/' -e 's|^INVENTREE_SITE_URL=.*|INVENTREE_SITE_URL="http://localhost:8080"|' .env
cat > docker-compose.override.yml <<'YAML'
services:
  inventree-db:
    network_mode: host
  inventree-cache:
    network_mode: host
  inventree-server:
    network_mode: host
  inventree-worker:
    network_mode: host
  inventree-proxy:
    network_mode: host
    ports: !reset []
    environment:
      INVENTREE_SITE_URL: "http://:8080"
      INVENTREE_SERVER: "http://127.0.0.1:8000"
YAML
```

- host 网络下没有容器服务名解析，数据库与缓存都指向 `127.0.0.1`。
- Caddy 改为监听 8080，并转发到 `127.0.0.1:8000` 上的 server；界面经 `http://localhost:8080` 打开。
- 导入与集成测试只调用 API，直连 `http://localhost:8000`，不受 INVE-E1 影响；令牌也从 8000 端口取。
- 当前用户不在 docker 组，`docker compose` 要加 `sudo`。
