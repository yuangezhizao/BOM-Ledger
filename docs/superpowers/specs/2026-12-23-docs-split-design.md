# BOM-Ledger — README 拆分与文档去重设计规格

- **日期**：2026-12-23
- **状态**：已合并（PR [#6](https://github.com/yuangezhizao/BOM-Ledger/pull/6)，合并提交 `fde9571`）；Q1–Q5 均已定；验证与合并前审查见 plan §5；正式实例部署时核对 `docs/deploy.md` §3 生成令牌的命令
- **分支**：`pi/docs-split`，起点 `origin/dev` `ea3c02a`（PR [#5](https://github.com/yuangezhizao/BOM-Ledger/pull/5) 合入），PR [#6](https://github.com/yuangezhizao/BOM-Ledger/pull/6)
- **范围来源**：
  - PR1 spec [`2026-11-30-lcsc-order-import-design.md`](2026-11-30-lcsc-order-import-design.md) §3.5：「命令参考」超过一屏时拆出 `docs/cli.md`。
  - PR5 plan [`2026-12-22-stocktake-locations.md`](../plans/2026-12-22-stocktake-locations.md) §7「文档去重」：PR5 开发中作者定下一件事只在一处写正文，并查出三组重复。
  - 作者 2026-12-23 要求：拆分 README，顺带查看其他文档；排在 BOM 导入之前（PR5 spec §3.8）。
  - 作者在实施后追加：说明文档编号、一并处理以前攒下的文档事项、统一 plan 的开头、写下合并前精简的规则（§3.6–§3.9）。
- **参考实现**：README 只做入口、详细内容放进 `docs/` 参照 [GitHub Docs：About READMEs](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-readmes) 与 [GDS：Writing READMEs](https://gds-way.digital.cabinet-office.gov.uk/manuals/readme-guidance.html)；按读者要做的事分文件借用 [Diátaxis](https://diataxis.fr/)。
- **关联计划**：[`../plans/2026-12-23-docs-split.md`](../plans/2026-12-23-docs-split.md)

---

## 1. 背景与目标

README 同时写给三类读者：日常导入与盘点的使用者、偶尔部署运维的人、开发者。「命令参考」57 行，已满足 PR1 spec §3.5 拆出 `docs/cli.md` 的条件；下一个 PR（BOM 导入）还要新增命令。另外几份 `AGENTS.md`、`tests/README.md` 与 README 之间有重复说明，改一处容易漏改另一处（PR5 plan §7）。

目标：

1. **README 只做入口**：简介、安装、日常流程、文档索引与开发，其余按要做的事拆进 `docs/` 下的四份文档（§3.1、Q1）。
2. **一处正文**：在根 `AGENTS.md` 写下规则，一件事只在一处写正文，其他地方写一句指针；按规则清理已有的重复（§3.3）。
3. **引用不失效**：代码注释、`AGENTS.md`、`tests/README.md` 中指向 README 各节的引用改到新位置（§3.4、Q2）；已合并的 spec 与 plan 中指路的引用与「状态」同样更新（§3.5、Q3）。
4. **攒下的文档事项**：以前的 PR 留下的与通读时发现的文档问题一并处理（§3.7）。
5. **写下规则**：plan 的开头（§3.8）与合并前怎样精简 spec、plan（§3.9），以后不必每个 PR 重新交代。

**不在本规格范围**：

- 不改代码与行为；只改注释、说明文档与 spec、plan。
- 不建文档站点（MkDocs 等），不加 Diátaxis 的四类目录；只借用「按读者要做的事分文件」。
- 不加 CI 检查链接；本 PR 验证时一次性核对（§4）。

## 2. 现状

### 2.1 README 各节的规模

| 节 | 行 | 读者 |
|---|---|---|
| 简介与组成 | 11 | 全部 |
| 部署 → InvenTree（含插件、令牌） | 38 | 部署 |
| 部署 → 备份与恢复 | 13 | 部署 |
| 部署 → 扫码用的 App | 9 | 盘点 |
| 部署 → bom-ledger、运行镜像 | 34 | 安装、部署 |
| 日常流程 | 22 | 使用 |
| 日常流程 → 盘点 | 18 | 盘点 |
| 在 InvenTree 中查看 | 36 | 使用 |
| 命令参考 | 57 | 查阅 |
| 开发 | 27 | 开发 |

- 「日常流程」表格之后的 9 条是导入的行为规则（合并发货的运费、重复导入、取消等），不是操作步骤。
- 「命令参考」中 `labels` 的打印设置是盘点时的操作，查阅命令的人用不到。
- 盘点要用到的内容分散在三节：App 的安装在「部署」，打印设置在「命令参考」，操作在「盘点」。

### 2.2 重复说明

PR5 已查出三组（PR5 plan §7），本次通读又发现一处：

| 内容 | 现在写在 | 处理 |
|---|---|---|
| 集成测试只能指向一次性实例 | 根 `AGENTS.md`、README「开发」、`tests/README.md` §5 | 安全警告，按例外保留 |
| 运行全部测试的命令 | 根 `AGENTS.md`、`tests/README.md` §1 | 常用命令，按例外留在根 `AGENTS.md` |
| 取令牌要带唯一的 `name` 的原因 | 根 `AGENTS.md`、`tests/README.md` §1、`.github/AGENTS.md`「全部测试」 | 只在 `tests/README.md` §1，另两处写指针（`.github/AGENTS.md` 一处是本次新发现） |
| `scripts/inventree-dev.sh` 做什么 | README「开发」、`.cursor/AGENTS.md`「一次性 InvenTree」、脚本开头 | 只留脚本开头，另两处写指针 |

README 与 `.github/AGENTS.md` 都写了运行镜像的 `sha-` tag 会被覆盖、App 只有在 `dev` 上手动运行才用正式签名。前者写使用者要怎么做，后者写 workflow 为什么这样，角度不同，保留。

### 2.3 指向 README 各节的引用

| 位置 | 引用的节 | 拆分后 |
|---|---|---|
| `.cursor/install.sh`、`.cursor/AGENTS.md`、`.cursor/inventree-tailscale.sh`、`scripts/inventree-dev.sh`、`.github/AGENTS.md`、`bom-ledger-ci.yml`、`tests/README.md`、根 `AGENTS.md` | 「开发」 | 仍有效（§3.1） |
| `.cursor/inventree-tailscale.sh`、`scripts/inventree-dev.sh`、`scripts/inventree-backup.sh` | 「部署」 | 失效 |
| 根 `Dockerfile` | 「部署 → bom-ledger」 | 失效 |
| `bom-ledger-ci.yml` | 「运行镜像」 | 失效 |
| 已合并的 5 份 spec 与 5 份 plan | 各节，约 100 处 | 见 §3.5 |

源码与插件中没有引用 README。

## 3. 设计

### 3.1 文档结构

```mermaid
flowchart LR
    R["README.md<br/>简介、安装、日常流程、文档索引、开发"]
    R --> D["docs/deploy.md<br/>InvenTree 部署、插件、令牌、备份恢复、运行镜像"]
    R --> O["docs/orders.md<br/>导出、导入规则、归档、在 InvenTree 中查看"]
    R --> S["docs/stocktake.md<br/>标签打印、App、盘点操作"]
    R --> C["docs/cli.md<br/>参数、环境变量、输出、报错"]
    O -.-> C
    S -.-> C
```

| 原 README 的节 | 去向 |
|---|---|
| 简介与组成 | README 开头 |
| 部署 → bom-ledger 的安装（venv 与环境变量） | README「安装」 |
| 部署 → InvenTree、插件、令牌、备份与恢复、运行镜像 | `docs/deploy.md` |
| 部署 → 扫码用的 App | `docs/stocktake.md` |
| 日常流程的表格 | README「日常流程」，每行链接到对应文档 |
| 日常流程之后的导入规则、淘宝采购 | `docs/orders.md` |
| 盘点 | `docs/stocktake.md` |
| 在 InvenTree 中查看 | `docs/orders.md` |
| 命令参考（`labels` 的打印设置除外） | `docs/cli.md` |
| `labels` 的打印设置 | `docs/stocktake.md` |
| 开发 | README「开发」，缩短（§3.3） |

- **按要做的事分文件**：部署、导入订单、盘点、查命令各看一份。以后 BOM 导入新增 `docs/bom.md`，README 只加一行索引。
- **cli 只放参考**：参数、环境变量、输出格式与报错；「为什么这样导入」写在 `docs/orders.md`，核对订单时才看，「怎么打印、怎么扫」写在 `docs/stocktake.md`。
- **安装与开发留在 README**：GitHub 与 GDS 都建议首次运行的步骤留在首页，安装只有约 8 行；8 个文件中 12 处注释与说明引用 README「开发」，保留这一节它们都不用改。开发不并入 `tests/README.md`，也不建 `CONTRIBUTING.md`（个人项目，没有外部贡献者）。
- **README 加「文档」一节**：一张表列出每份文档与什么时候看，是 `docs/` 的唯一索引。
- 文件名用英文，正文用中文；标题编号，引用写成 `docs/deploy.md` §4（§3.6）。

### 3.2 拆分的做法

- **先搬移、后改写**：搬移与改写分开提交，审查时能分别核对「没有漏」与「改得对」。
- **核对没有漏**：`compare-tokens.py` 只比较同一文件的前后版本；拆分时借用它的 `tokens()`，把旧 README 的标记与新 README、`docs/*.md` 的标记合集相比。

### 3.3 一处正文的规则与清理

- **规则**写进根 `AGENTS.md` 的去向表：一件事只在一处写正文，其他地方写一句指针；例外是安全警告与根 `AGENTS.md` 中的常用命令（PR5 plan §7）。
- **改功能时同步的文档**也写进去向表：改命令的参数、输出或报错同步 `docs/cli.md`，改导入或盘点的行为同步 `docs/orders.md`、`docs/stocktake.md`；「项目」一条的「用法见 `README.md`」补上「文档」一节的索引。拆分后改功能的 PR 不能只看 README，要写明同步哪份文档。
- **清理**按 §2.2 的表执行：
  - 根 `AGENTS.md` 运行测试一条去掉取令牌的原因，指向 `tests/README.md` §1。
  - `.github/AGENTS.md`「全部测试」的令牌一条同上。
  - README「开发」不再重复「安装」中的克隆与建虚拟环境，只留安装开发依赖、调用 `scripts/inventree-dev.sh`（做什么见脚本中的注释）、API 地址、开发用管理员、换成全新实例与测试的指针；集成测试的安全警告保留。
  - `.cursor/AGENTS.md`「一次性 InvenTree」去掉脚本的步骤，留指针。
  - 脚本开头只写用途与「可以重复运行」，下载、锁版本、写管理员等步骤在正文的注释中，所以指针写「见脚本中的注释」。

### 3.4 代码注释与说明中的引用

失效的引用（§2.3）改为指向新位置（Q2）。`.cursor/` 下的文件与 `scripts/inventree-dev.sh` 只改注释，不做草稿 Build；改用 `git diff` 确认只有注释行变化，再运行 ShellCheck 与 `bash -n`。

### 3.5 已合并的 spec 与 plan

已合并文档中的 README 引用分两类，只改第一类（Q3）：

- **指路的**：告诉读者去 README 哪里找，如「步骤写在 README」「（README「部署」）」「用 README 的命令核对签名」，共 14 处。内容搬走后改为新位置；早已失效的一并改正，如 PR1 plan 附录 A.3 的「README「开发」的 `invoke update`」（PR3 起在 `scripts/inventree-dev.sh` 中）。
- **记事的**：记录那个 PR 对 README 做了什么，如「README 新增「在 InvenTree 中查看」」，约 85 处。当时还没有 `docs/`，改了反而失实，不改。

「状态」与 plan 开头的说明：

- 5 份 spec 的「状态」与 5 份 plan 的「状态」写成「已合并（PR #N，合并提交 `xxx`）」，其余内容不变；plan 的「状态」原在开头的 `>` 一行中，本 PR 移成单独一行（§3.8）。
- PR5 plan §7 与 PR1 spec §3.5 中已完成的事项在原位置换成一句「已完成」与出处，信息不删，也不会被当成仍待办：文档去重由本 PR 完成；正式签名已由作者在 `dev` 上手动运行核对（2026-12-23，证书 `5c67858c…`，文件名不带 `-testkey`）。
- 以后的 PR 合并后，由下一个 PR 顺带改它的「状态」，规则写进 `docs/superpowers/AGENTS.md`「改写已有文档」（Q3）。
- 不改章节号与 Q 号，`check-samples.sh` 替换的原文不动。

### 3.6 标题编号

`docs/` 下的四份与 `tests/README.md` 一样编号，引用写 §N；README 与各 `AGENTS.md` 不编号，引用写「节名」。作者在实施后提出编号，由执行者判断。

| 文档 | 节 |
|---|---|
| `docs/deploy.md` | 1. InvenTree、2. 条码插件、3. 生成 API 令牌、4. 备份与恢复、5. 运行镜像 |
| `docs/orders.md` | 1. 导出与导入、2. 归档、3. 淘宝采购、4. 在 InvenTree 中查看 |
| `docs/stocktake.md` | 1. 抽屉标签、2. 扫码用的 App、3. 盘点 |
| `docs/cli.md` | 1. 命令一览、2. 环境变量、3. 出错时、4–7. `setup`、`import-orders`、`archive-orders`、`labels` |

- **编号的理由**：spec、plan 与 `tests/README.md` 已编号并以 §N 引用，`docs/` 下按节查阅的文档沿用；§N 比节名短，改标题文字时引用不失效。
- **不编号的**：README 是 GitHub 的首页入口；各 `AGENTS.md` 是规则清单，按「节名」引用的有几十处（如 `.cursor/AGENTS.md`「验证」），编号收益小、改动面大。
- **新节加在末尾**：插入会改动后面的编号与指向它们的引用。`cli.md` 把通用的环境变量与出错时放在各命令之前，命令按命令一览的顺序，以后新增命令接在末尾。
- **CI 检查**：`check-headings.py` 默认只查 spec 与 plan，且与其他仓共用，不改它；CI 的文档检查另对 `docs/*.md` 与 `tests/README.md` 运行一次。
- 规则写进根 `AGENTS.md` 去向表的「写或改说明文档」一行。

### 3.7 一并处理的文档事项

作者在实施后要求尽可能一并修一版。来源是 5 份 plan 的未入库事项与附录、PR 正文与评论、PR3 至 PR5 的开发会话，以及本次通读。

| 事项 | 处理 |
|---|---|
| 推送令牌过期的绕法只记在 PR3、PR4 plan 的附录里，PR4 与本 PR 各重新踩了一次；整理提交、并行审查等也各有新旧几版 | `docs/superpowers/AGENTS.md` 新增「可沿用的做法」索引，每件事只指向最新的一版；根 `AGENTS.md` 去向表按报错原文指过去 |
| `.cursor/AGENTS.md`、`.github/AGENTS.md` 写「命令见 spec 所链 plan 的附录」，没说是哪一节 | 改为具体的附录号与链接 |
| `docs/deploy.md` §1 称 Caddy 的 `http://` 覆盖在桥接网络下尚未实测 | PR4 spec §2.9 已在同为桥接网络的一次性实例上验证，改为已实测，仍保留部署后先确认公网端口 |
| `docs/deploy.md` §3 自 PR1 起写着「具体命令部署时实测后补充」 | 补上与一次性实例、CI 同样写法的命令，注明尚未在正式实例上运行 |
| `docs/orders.md` §4 的库位仍写「以后分到元件柜」 | 改为盘点时移到抽屉；项目袋留给正在备料的项目（PR5 spec Q5） |
| `docs/orders.md` 含淘宝采购，标题却是「立创订单」 | 改为「采购订单」 |
| PR3 plan「Task 12」中的「用 README 的命令核对签名」是指路的引用，按「README「节」」的写法没有查到 | 改为 `docs/deploy.md` §5，指路的引用共 14 处 |
| PR1 spec §3.5「拆出 `docs/cli.md`」一项已由本 PR 完成 | 照 PR5 plan §7 的写法标为已完成 |
| PR #1、#3、#4 正文中 spec 与 plan 的链接指向已删除的分支 | 照 PR #5 改为 `blob/dev/`；改的是 GitHub 上的正文，不在仓库中 |

不在本 PR 处理的遗留事项：`inventree-dev.sh` 撞 Docker Hub 拉取限额（PR4 plan §7）、iOS 不能自动换 runner、`dev` 的分支保护、新 Agent 的 `start` 不装插件（PR5 plan §7），都要改代码、环境或由作者决定；`.github/AGENTS.md` 的篇幅与 `tests/README.md` 的覆盖清单是内容所需，不重排。

### 3.8 plan 的开头

`> **For agentic workers:**` 一行照 superpowers writing-plans 模板的原文；状态写在 `**Spec:**` 之后单独的 `**状态：**` 一行；某个 PR 自己的执行要求写进 Global Constraints（Q4）。

| 写法 | 本仓 | 作者的其他仓 |
|---|---|---|
| 模板原文 | PR1 | luckfox-pico、luckfox_pico_lvgl_example 的几乎全部 plan |
| 中文句子：本仓的例外、执行方式与状态写在这一行 | PR2–PR6 | rknn_model_zoo、rknn-toolkit2、luckfox_pico_rkmpi_example、luckfox_pico_rknn_example |
| 模板原文，状态单独一行 | 本 PR 起，含改写后的 PR1–PR5 | luckfox-pico 的 2 份 plan |

- 本仓的 6 份 plan 都换成模板当前的原文；PR1 原来的版本多「(recommended)」。
- 原来这一行中的信息都移到「状态」或 Global Constraints，不删：PR2 的「独立核对是 Task 8 与 Task 9」、本 PR 的「开发与审查前征求作者意见」进 Global Constraints，其余进「状态」；只有「本仓不必严格遵循 superpowers」一句删去，它在根 `AGENTS.md`「优先级」中。
- 其他仓不在本 PR 改，作者以后决定是否一起对齐；清单留在 PR 的评论中。

### 3.9 合并前精简的规则

作者每个 PR 都要贴同一段提示词，说明合并前怎样精简 spec 与 plan；`docs/superpowers/AGENTS.md` 中只有「只写当前结论」与「已完成的 Task 换成落地指针」两条。本 PR 把它写成该文件的「合并前精简」一节（Q5）：

- **以 git 为准**：不写提交的组织、整理过程、CI run 的链接与 git 中看得到的事实；验证证据只留 git 与 CI 都看不到的结果。
- **命令**：只记以后还会用到、容易踩坑、模型自己写不出来的；已入库的脚本只写指针。
- **QA**：删去没有借鉴意义的条目，只影响本 PR 的取舍与附录中的表格并入正文。
- 执行者补的三点：新增可沿用的做法时同步改索引（§3.7 的推送一例就是埋在附录里才反复踩坑）；QA 合并前可以重编号并同步引用，合并后不再改；「信息不删」只管合并后改写已有文档，与合并前的删减不冲突。

## 4. 验证

- 旧 README 的标记都出现在新文档中（§3.2）。
- 仓库中指向本地文件的 Markdown 链接都存在；以「`<文件>`「<节>」」形式引用的节都能在该文件中找到标题。
- `check-headings.py`（含 `docs/*.md` 与 `tests/README.md`）、`check-samples.sh` 通过；改了注释的脚本 ShellCheck 0 条、`bash -n` 通过；`.cursor/` 与 `inventree-dev.sh` 的 diff 只有注释行。
- 根 `AGENTS.md` 不超过 8,192 字节。
- PR 上的 CI 通过；Mermaid 图在 GitHub 上能渲染。

## 5. QA（grilling 记录）

只保留对后续仍有约束或借鉴意义的决策。每条先写结论，再写备选、理由与作者的答复。作者表示不熟悉文档的写法，多数决定按执行者的推荐，看成品后再提修改；只影响本 PR 结构的取舍（安装、开发与导入规则放在哪里、根 `AGENTS.md` 加哪些行、编号、一并处理的事项）已并入 §3。

**Q1. 拆成几份文档**

结论：README 只做入口，按要做的事拆成 `docs/deploy.md`、`docs/orders.md`、`docs/stocktake.md`、`docs/cli.md`（§3.1）。

- 备选：
  - A：PR5 原定的三份，README 留简介、安装、日常流程、盘点与「在 InvenTree 中查看」（约 110 行），另拆 `cli.md`、`deploy.md`。改动最小，但盘点要在三份文档之间来回切换。
  - B：按要做的事拆成五份（推荐）。
  - C：只拆 `cli.md`，刚满足 PR1 §3.5 的条件，部署与开发仍混在 README 中。
- 推荐理由：做一件事只看一份文档；BOM 导入等后续功能各加一份，README 不再变长。代价是多两个文件、多几条链接。
- 答：按推荐（B）。

**Q2. 代码注释中失效的 README 引用**

结论：改为指向新位置；`.cursor/` 与 `scripts/inventree-dev.sh` 只改注释，不做草稿 Build（§3.4）。

- 备选：A 改，只改注释时不做草稿 Build（推荐）；B 改，照常做草稿 Build；C 不改，README 留「部署」小节作指针，读者多跳一次，「与 README「部署」相同」这类说法也不再准确。
- 推荐理由：草稿 Build 验证的是环境的行为，只改注释不改变行为；用 diff、ShellCheck 与 `bash -n` 足以证明。
- 答：按推荐（A），作者豁免根 `AGENTS.md`「开发与测试」中「改了 `.cursor/` 或 `scripts/inventree-dev.sh` 按 `.cursor/AGENTS.md`「验证」一条验证」在只改注释时的要求。

**Q3. 已合并的 spec 与 plan**

结论：更新已合并文档中指路的 README 引用与「状态」，记事的引用不改（§3.5）。

- 备选：
  - A：不改，旧文档是当时的记录，旧 README 在 git 中可查；在 `docs/superpowers/AGENTS.md` 中写明合并后不回头改。
  - B：引用全部改到新位置，「状态」改为已合并。
  - C：只改「状态」。
- 执行者原推荐 A；作者选 B。
- 追问：B 的范围。约 100 处引用中只有 14 处是指路的，其余记录当时对 README 的改动，改成 `docs/` 会失实；执行者建议收窄为只改指路的引用与「状态」（B′）。
- 答：按 B′。
- 追问：以后合并的 PR 由谁改「状态」。下一个 PR 顺带改，规则写进 `docs/superpowers/AGENTS.md`；备选是不定规则、过时了再批量改，或「状态」只写到合并前（即回到 A）。每次只改两行，「状态」不会再停在「未合并」。答：按推荐。

**Q4. plan 开头的写法**

结论：`>` 一行照模板原文，状态单独一行，PR 自己的执行要求进 Global Constraints（§3.8）。

- 作者原本尽量照模板写，后来因提示词的要求，这一行变成了中文句子；作者问统一成哪种好。
- 备选：A 模板原文；B 中文句子；C 模板原文，状态单独一行（推荐）。
- 推荐理由：
  - 这一行是 writing-plans 规定每份 plan 都要有的、写给执行者的指令，照原文跨仓一致，模板更新时能直接替换。
  - 中文句子把三件事放在一行：本仓的例外已在根 `AGENTS.md`「优先级」，按「一处正文」不再重复；只有状态是每份 plan 自己的，单独一行与 spec 对应，合并后改状态只改这一行（Q3）。
  - 原文要求用 subagent-driven-development 或 executing-plans，后者就是在当前会话中按 Task 执行；根 `AGENTS.md` 也优先于技能，与本仓的做法不冲突。
- 答：按推荐；其他仓的清单留在 PR 的评论中，以后再定。

**Q5. 合并前精简写成规则**

结论：作者的提示词连同执行者补的三点写进 `docs/superpowers/AGENTS.md`「合并前精简」（§3.9）。

- 作者每个 PR 都贴同一段提示词：命令只记三类、QA 删去没有借鉴意义的条目并把取舍移入正文、能在 git 中看到的不再重复。
- 执行者建议写成规则：agent 写或改 spec、plan 前按根 `AGENTS.md` 的去向表会读到该文件，作者不必再贴；只在本仓生效，其他仓要各自加。
- 答：作者此前没想到，同意写进去。
