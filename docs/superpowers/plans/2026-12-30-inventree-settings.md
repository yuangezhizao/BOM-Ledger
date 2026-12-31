# BOM-Ledger — InvenTree 系统设置与库存历史实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把稳定的系统设置写进 `setup` 并列出改动；库存历史由自己的插件只记有变化的零件；时区漏设时报错；另写一份设置的说明。

**Architecture:** `setup_data.py` 增加设置表、时区检查与两个插件的启用，`cli.py` 输出第三行，不加命令参数。库存历史插件是放进 InvenTree 数据目录的单文件，与条码插件并列；单元测试用照 1.8.0 源码写的替身代替数据库，覆盖接口造不出的跨天情况。

**Tech Stack:** Python 3.12、click、pytest；InvenTree 1.8.0。

**Spec:** [`docs/superpowers/specs/2026-12-30-inventree-settings-design.md`](../specs/2026-12-30-inventree-settings-design.md)（下称 spec）

**状态：** 已实现，PR [#13](https://github.com/yuangezhizao/BOM-Ledger/pull/13) 已改为 ready、未合并；合并前审查见 §6；Task 0–4 已完成，验证见 §4。已完成的 Task 只留落地指针。

---

## 1. Global Constraints

- 审查与调用子代理另外征求同意；执行者不合并。
- 不在开发实例 `~/inventree-dev` 上运行集成测试，它有真实数据；用自己的空实例 `~/inventree-settings`（1.8.0，端口 8084）。
- 新增测试先看到失败再写实现。

## 2. Review Focus

- **库存历史插件**：
  - 没有变化时一次都不写。
  - 只换掉当天的记录，不碰以前的；任何一步出错或功能关掉时，都不能先删后不写。
  - 定时任务与动作同时运行时不重复。
- **`setup`**：只写表中的设置；时区没有设时什么都不写；已有库存项归零不删与改前相同；上传上限只调高、不调低。
- **CI**：冒烟检查确实核对三行，少一行或有改动时会失败。

## 3. Tasks

### Task 0：rebase 与核对 ✅

落地：接在 PR #12 之后；9 个设置在 1.8.0 上都能读写（spec §2.6）。

### Task 1：设置表与写入 ✅

落地：`src/bom_ledger/setup_data.py` 的 `SETTINGS`、`ensure_settings`；`ensure_currency` 并入，`keep_depleted_stock` 只处理库存项。

### Task 2：库存历史插件与时区检查 ✅

落地：`inventree_plugins/bom_ledger_stock_history.py`、`scripts/inventree-plugin.sh`、`setup_data.py` 的 `ensure_plugins` 与 `check_timezone`（spec §3.5、§3.6）。

### Task 3：输出与 CI ✅

落地：`src/bom_ledger/cli.py` 的 `setup`、`.github/workflows/bom-ledger-ci.yml` 的冒烟检查。

### Task 4：说明文档 ✅

落地：`docs/settings.md`；`docs/stocktake.md` §3、§4；`docs/cli.md` §4、`docs/deploy.md` §2、`tests/README.md`、README「文档」。

### Task 5：审查与收尾

- [x] 两轮审查，处理后改为 ready（§6）。
- [x] PR #12 合并后 rebase 到 `dev`。
- [ ] 合并之后（开发实例已是 1.8.0）：重新运行 `scripts/inventree-plugin.sh ~/inventree-dev` 与 `setup`，一小时后核对有库存的零件各有一条历史；再删去预览实例 `~/inventree-preview` 与 `~/inventree-settings`。

## 4. 验证证据

都是 2026-12-31 在 1.8.0 上的结果。

- **真实数据**（开发实例备份的副本：2302 个零件，4090 个库存项；用的是审查修复之前的版本，修复没有改数量与金额的算法，没有重跑）：
  - `setup` 改动 5 项：扫码记录条数、库存历史、自动盘点周期、插件的定时任务、地区格式。
  - 第一次运行给 2209 个有库存的零件各记一条，用时 29 秒，总金额 5948.223985 元，与官方给全部零件记录时算出的相同；再运行时 0 条，0.04 秒。
  - 把记录的日期改到十天前，由后台进程按计划运行：没有变化时新增 0 条；改了一种料的数量后只新增这一条，十天前的保留；同一天再改时换成最新的数量。
- **时区漏设时**：从 `.env` 中删去后 `setup` 报错退出，什么都没有写入。
- **逐处改坏代码**（`tests/README.md` §5）：两轮审查后各改坏 10 处与 11 处，都有测试能发现；其中在库与停用的过滤只有连着真实数据库的集成测试能发现。接口不能写过去的日期，跨天与跨午夜靠单元测试的替身。
- **显示偏好的脚本**（`docs/settings.md` §4）：在 1.7.6 与 1.8.0 的全新浏览器中都没有误报，改动几项后都能列出。
- **没有做**：Cloud Agent 的草稿 Build。`.cursor/install.sh` 只改了一处注释，但它调用的 `scripts/inventree-plugin.sh` 多复制一个文件、多重启 worker；CI 用同一个脚本。

## 5. 与计划的偏离

- **地区格式**原定写 `zh-CN`，1.8.0 保存时不接受，改为 `zh-Hans-CN`（spec §2.6）。
- **插件多了一个立即运行的动作**，原计划没有；没有它，集成测试只能等每小时的定时任务。

## 6. 合并前审查

- **第 1 轮，全量**，`21982cb`：`gpt-6.3-astra` 审代码，`gemini-4-neon` 审文档，各 13、11 分钟，$4.6、$3.0。2 个 Important，其余 Minor。
- **第 2 轮，增量**，`a486610`：`gpt-6.3-astra`，12 分钟，$4.1。没有 Critical 与 Important，Minor 一次修完后停止。
- **Codex**，改为 ready 时与每次推送后自动触发：安全审查都没有问题；代码审查 `7d0175e`、`23c0059` 各 1 条，核实都是 Minor，前一条已修，后一条不修。
- 子代理的思考等级都是 `high`。没有影响现有数据的问题：插件还没有在开发实例上运行过。

已修。前一天的记录丢失、同一天有两条、定时任务丢失，执行者在测试实例上复现过；其余按审查者的实验结果与源码核对：

| 问题 | 触发条件 | 核实后 |
| --- | --- | --- |
| 前一天的记录被换掉，不会恢复 | 一个零件的比较与写入之间跨过午夜 | Important |
| `docs/settings.md` 写了 1.8.0 已去掉的报告选项 | 照文档操作 | Important |
| 同一天有两条记录时，当天再变要晚一小时才改对；两条本身仍可能出现（下表） | 插件与官方的「+」同时写 | Minor |
| 自带的每日任务多记一轮 | `setup` 在两项设置之间中断 | Minor |
| 动作返回的个数偏大 | 与定时任务同时运行，或锁住零件之前数量又变回 | Minor |
| 动作返回别的请求的结果 | 两个动作请求交错 | Minor |
| 4 处改坏后测试发现不了，设置的目标值没有独立核对 | — | Minor |
| 界面名称、CI 核对的行数、重装插件的说法过时；没有写明午夜前后的改动记到第二天；定时任务丢失时怎样恢复写得不对 | 看文档时 | Minor |
| 第 2 轮：行锁、动作只运行一次、开关不读缓存、设置的写入次序，改坏后单元测试发现不了 | — | Minor |
| 第 2 轮：「每天最多一条」「准确的日期看表格」「有未来日期的记录就报错」说得太绝对 | 看文档时 | Minor |
| Codex：打开「排除外部库位」后，外部库位的库存每小时重写，或漏记变化；没有库位的库存相同（第 1 轮报过，当时定为不修） | 打开这个设置，并有这两种库存；现在都没有 | Minor |

决定不修：

| 问题 | 理由 |
| --- | --- |
| 插件与官方的「+」或批量生成同时写，当天留下两条 | 根治要给 InvenTree 的表加约束，升级时容易出问题；不影响库存数量 |
| 比较之后、InvenTree 读数量之前又变回，多一条相同的 | 时间极短，不丢数据 |
| Codex：有模板零件与变体时，模板没有历史，或每小时重写 | 没有用到，也没有计划；要按上下级汇总数量，还牵涉加锁，不是一个参数能解决的（spec §3.5） |
| 启动配置覆盖了表中的设置时，`setup` 仍显示成功 | 本项目不用这种覆盖（spec §2.10） |
| 读库存历史的开关时数据库断开，当成关闭 | 下一小时照常记 |
| 运行途中关掉库存历史，这一次仍写完 | 不丢数据 |
| 只有 worker 在运行时，装插件不重启它；只有 server 在运行时，会把 worker 也启动 | 两者总是一起启停 |
| 动作出错时接口返回 404「No matching action found」 | InvenTree 把插件的异常都这样返回，spec §3.5 写明看日志 |
| 冒烟检查不能发现末尾多出的空行 | 不影响使用 |
| 激活插件时注册表重载没有完成 | InvenTree 的其他进程会自动恢复；重启也能恢复 |

## 附录 A

只记以后还会用到、容易踩坑、不容易自己写出的部分；都在本仓根目录运行。

### A.1 用开发实例的数据另起一个预览实例

想让作者看某个设置或插件的效果、又不能动开发实例时用。只读开发实例，写入都在副本中。

1. 复制 `~/inventree-dev` 的 `docker-compose.yml`、`Caddyfile`、`.env` 到新目录，再改三处，缺一处就会与开发实例冲突：
   - `docker-compose.yml` 中写死的 `container_name: inventree-*` 换成别的前缀。
   - `.env` 的 `COMPOSE_PROJECT_NAME`。
   - `.env` 加 `INVENTREE_HTTP_PORT` 与 `INVENTREE_HTTPS_PORT`，先看别的会话占用了哪些端口。
2. 照开发实例写 `docker-compose.override.yml`，`INVENTREE_TRUSTED_ORIGINS` 中的地址都要带上新端口，否则从 Tailscale 打开时网页报错。
3. 用 `sudo cp -a` 复制数据目录中的 `config.yaml`、`oidc.pem`、`secret_key.txt`、`plugins`、`plugins.txt`、`media`、`static`；不要复制 `pgdb`，开发实例正在写它。
4. 先只启动 db 与 cache，用 `pg_dump` 导出开发实例的数据库并导入，再启动其余容器。没有复制 `static` 时要 `docker compose exec -T inventree-server invoke static`，否则网页空白。
5. 改了插件文件要同时重启 server 与 worker。
- **临时借用空实例**：不想再起一个时，停掉 server 与 worker，把空实例的数据库改名留着，新建同名的库导入真实数据；测完删去、把名称改回，再重启 cache。
- 浏览器的登录状态按主机名保存，不分端口：同一个 IP 上开着几个实例时，登录一个会顶掉另一个，图片与 PDF 的链接随之打不开（401）。用无痕窗口打开预览实例，或把文件复制到工作区的 `.orca/` 给作者看。
- 约占 2.3 GB 内存；用完后 `docker compose down` 并删去目录。本 PR 的一份在 `~/inventree-preview`（端口 8083），作者要求留到合并之后再删。账号密码与开发实例相同。

### A.2 用无头浏览器登录 InvenTree，核对页面或截图

不用作者的 Chrome：另起 `google-chrome --headless=new`，调试端口与 9399 错开，`--user-data-dir` 用空目录，得到的就是全新浏览器的默认状态。Node 22 自带 `WebSocket`，不必装 Playwright。

- **登录框**：用户名的输入框没有 `type`，要用 `input:not([type=password])` 选；直接给 `value` 赋值不起作用，要调 `HTMLInputElement` 原型上的 setter，再派发 `input` 事件。
- **页面空白、找不到输入框**：多半是空实例没有收集静态文件，见 A.1 第 4 步。
- **等待**：页面由 JavaScript 画出，跳转后等 5–7 秒再读内容或截图；登录页第一次打开更慢。
- **按钮**：多数只有图标，按 `aria-label`（如 `action-menu-…`）找；中文的菜单名在 `aria-label` 中会变成一串 `-`，要逐个点开看菜单项的文字。
