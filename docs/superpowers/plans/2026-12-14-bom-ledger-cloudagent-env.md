# BOM-Ledger — Cloud Agent 环境实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 以 rknn_model_zoo 仓 `dev` `0c07ec0` 的 Cloud Agent 环境为底，为本仓加上配置即代码的环境：开机即有装好开发依赖的 `.venv` 与运行中的一次性 InvenTree 1.7.6；另加 `bom-ledger` 的运行镜像；合并前用草稿 Build 与新 Agent 验证。

**Architecture:** 推送 spec 与 plan、开草稿 PR（Task 1）；环境 Dockerfile（Task 2）；`environment.json` 与三个脚本（Task 3）；运行镜像（Task 4）；两份 `AGENTS.md`（Task 5）；README、`tests/README.md` 与 PR1 plan 的补充（Task 6）；V1 与 V4（Task 7）；草稿 Build 与新 Agent（Task 8）；整理提交、精简 plan、PR 正文（Task 9）；作者在合并后核对（Task 10）。

**Tech Stack:** Dockerfile、bash、Docker 28.5.2 与 Compose、InvenTree 1.7.6 官方 Compose、Python 3.12、ShellCheck、Cursor Cloud 的 `trigger-environment-build` 与 `Task`。

**Spec:** [`docs/superpowers/specs/2026-12-14-bom-ledger-cloudagent-env-design.md`](../specs/2026-12-14-bom-ledger-cloudagent-env-design.md)（下称 spec）

**状态：** 已合并（PR [#2](https://github.com/yuangezhizao/BOM-Ledger/pull/2)，合并提交 `16ae25b`）；Task 1–9 已完成，剩下作者在合并后核对的 Task 10。

---

## 1. Global Constraints

- 在当前会话中按 Task 顺序执行；独立的核对是 Task 8 的新 Agent 与 Task 9 的只读审查。
- 分支 `cursor/cloudagent-env-953a`，起点 `dev` `92f57cf`；PR 指向 `dev`，执行者不合并。
- 参考源取 rknn_model_zoo 仓 `dev` `0c07ec0`，下称参考仓（spec §2.2）。
- 不改 `src/`、`tests/` 下的代码；`git add` 只写明确的路径。
- 提交作者与提交者均为 `Cursor Agent <cursoragent@cursor.com>`，SSH 签名；环境注入了 `GIT_AUTHOR_*`、`GIT_COMMITTER_*` 时，创建或改写提交前加 `env -u GIT_AUTHOR_NAME -u GIT_AUTHOR_EMAIL -u GIT_COMMITTER_NAME -u GIT_COMMITTER_EMAIL`；rebase 与 `--amend` 保留 author time。
- `Co-authored-by` 只能是 `远哥制造 <yuangezhizao@users.noreply.github.com>`，每次 Run 第一次提交前核对 `~/.cursor/agent-hooks/*/` 中的 `*.cursor.co-author`。
- 提交信息按根 `AGENTS.md`「提交约定」（Task 5 新增，内容同参考仓）；文末 `Refs: docs/superpowers/specs/2026-12-14-bom-ledger-cloudagent-env-design.md §X`。
- spec 与 plan 按 `docs/superpowers/AGENTS.md` 写，提交、推送前按其「检查」一条检查，不为 0 处时中止。
- 当前 VM 的 Docker 只用于验证；一次性实例与测试令牌只在本机，不写进仓库以外的地方。

## 2. Review Focus

- **与参考仓的差异是否只有预期部分**：`start.sh` 只差 `repo_slug`；`install.sh` 前两段逐字相同；Dockerfile 的 Tailscale 层及之后逐字相同；包组按 spec §3.2 增删。
- **Docker 层**：与官方写法一致（spec §2.5），版本锁定，`ubuntu` 不用 `sudo` 能运行 `docker`。
- **InvenTree**：`install.sh` 与 README「开发」的命令一致；`install.sh`、`start-inventree.sh` 都能重复执行；`start` 中 InvenTree 失败不阻止远程接入，反之亦然。
- **运行镜像**：构建上下文不含 `.venv` 与订单导出；非 root；README 的用法能直接运行。
- **文档**：根 `AGENTS.md` ≤ 8,192 字节；取令牌的命令都带唯一 `name`。

## 3. 提交

按改动对象拆分为 7 个（spec §5），以 `git log` 为准：

1. `chore(cloud-env): 🐳 新增 Cloud Agent 环境的 Dockerfile`
2. `feat(cloud-env): ✨ 新增 environment.json 与 install、start 脚本`
3. `chore(docker): 🐳 新增 bom-ledger 的运行镜像`
4. `docs(agents): 📝 新增根 AGENTS.md 与 .cursor/AGENTS.md`
5. `docs(readme): 📝 补充运行镜像与 Cloud Agent 的说明`（含 `tests/README.md` 的取令牌命令，二者都是这次环境变化带来的使用说明）
6. `docs(superpowers): 📝 纠正 PR1 plan 中云端 VM 桥接网络不通的说法`
7. `docs(superpowers): 📝 新增 Cloud Agent 环境 spec 与 plan`

spec 与 plan 的提交开发期最先推送，Task 9 用 rebase 移到末尾（附录 A.1）。

## 4. Tasks

代码以仓库为准，这里只记落地文件与关键结果；执行结果见 §5，与计划的偏离见 §6。

### Task 1：spec 与 plan，推送并开草稿 PR ✅

落地：草稿 PR [#2](https://github.com/yuangezhizao/BOM-Ledger/pull/2)。

- [x] 文档检查 0 处，推送后开草稿 PR 指向 `dev`。
- [x] 作者审阅 spec 与 plan，确认 Q5–Q7 后同意实施（2026-12-14）。

### Task 2：环境 Dockerfile ✅

落地：`.cursor/Dockerfile`（spec §3.2）。

- [x] `docker build --check` 无告警，无缓存构建成功（§5.2）。
- [x] 镜像内的默认用户、Python、Docker 与 iptables 后端与预期相同（§5.2）。

### Task 3：`environment.json` 与三个脚本 ✅

落地：`.cursor/environment.json`、`.cursor/install.sh`、`.cursor/start-inventree.sh`、`.cursor/start.sh`（spec §3.3、§3.4）；`start.sh` 由参考仓复制，只改 `repo_slug`。

- [x] ShellCheck 0 条，`environment.json` 通过官方 schema（§5.1）。
- [x] 本机从全新状态、重复执行、实例运行中与标签变化后试跑，都退出 0（§5.3、附录 A.4）。偏离见 §6 第 1、3 条。

### Task 4：`bom-ledger` 的运行镜像 ✅

落地：`Dockerfile`、`.dockerignore`（spec §3.6）。

- [x] `--check` 无告警；以非 root 运行，构建上下文只有 `pyproject.toml` 与 `src/`（§5.4）。
- [x] 对一次性实例运行 `setup` 与两次 `import-orders`，输出与预期相同（§5.4）。

### Task 5：两份 `AGENTS.md` ✅

落地：根 `AGENTS.md`、`.cursor/AGENTS.md`（spec §3.7）。

- [x] 根 `AGENTS.md` 为 6,031 字节，不超过 8 KiB；相对链接都存在。
- [x] 根 `AGENTS.md` 的测试命令在 V4 中逐字运行通过（§5.5）。

### Task 6：README、`tests/README.md` 与 PR1 plan 的补充 ✅

落地：README 的「运行镜像」一段与「开发」中的指针；`tests/README.md` 的取令牌命令与 Cloud Agent 一条；PR1 plan 附录 A.3 与 §3 的纠正（spec §3.7）。

- [x] `git grep` 中没有其他把 8000 当作 Cloud Agent 中地址的地方；PR1 plan 的 `compare-tokens.py` 缺失 0 个。
- [x] README 的运行镜像命令在 V4 中运行通过（§5.5）。

### Task 7：V1 静态检查与 V4 文档中的命令 ✅

- [x] V1 全部通过（§5.1）。
- [x] V4 全部通过（§5.5）。

### Task 8：V5 草稿 Build 与 V6 新 Agent ✅

- [x] V5 草稿 Build `SUCCEEDED`，`install.sh` 退出码 0（§5.6，做法见附录 A.2）。
- [x] V6 新 Agent 中手动运行 `start` 后五个容器健康，全部测试通过；`start` 不自动执行，见 §6 第 2 条（§5.7）。

### Task 9：整理提交、精简 plan、PR 正文 ✅

- [x] 合并前审查到某一轮没有 Critical 与 Important（§5.8）。
- [x] 提交按附录 A.1 整理，spec 与 plan 在最后一个提交；文件树、author time 与签名核对通过。
- [x] 精简 plan；PR 正文已更新，标为 ready。
- [x] 最终审查：A 代码与构建、B1 事实与复现、B2 事实核对、C 规范与表述四位只读审查者并行审查全部改动（模型都是 `gemini-4-neon-high`，作者指定），只有 B1 执行命令；问题经作者确认后修复（§5.8、§6 第 3 条）。
- [x] 最后一次完整审查：同样的四位分工与模型，审查最终审查修复后的全部改动；只有 Minor，修复后由执行者自查结束（§5.8）。

### Task 10：作者在合并后核对（V7）

- [ ] 在 Dashboard 中把本仓 saved environment 的 **environment.json location** 改为 `.cursor/environment.json`（spec Q7）。
- [ ] 首个正式 Build `SUCCEEDED`；新 Agent 中 `start-user.log` 有两个 `complete`，V6 的其余检查通过。
- [ ] `tailscale status --json` 的 `.Self.HostName` 为 `cursor-agent-for-bom-ledger-<…>`，tailnet SSH 成功、`root` 被拒（`TAILSCALE_AUTHKEY` 已由作者于 2026-12-15 更换，§5.7）。
- [ ] 结果记入下一个 PR 的 spec 或 plan。

## 5. 验证证据

V1–V4 于 2026-12-14 至 15（UTC+8）在当前 VM（默认镜像，Docker 28.5.2，`fuse-overlayfs`，`iptables-legacy`）执行，当前用户不在 `docker` 组，Docker 命令都用 `sudo -n`。

### 5.1 V1 静态检查

- `start.sh` 与 rknn_model_zoo 仓 `0c07ec0` 只差第 3 行 `repo_slug`；`install.sh` 前 21 行与其逐字相同；Dockerfile 从 Tailscale 一节起与其逐字相同。
- ShellCheck 0.9.0 对三个脚本 0 条；`environment.json` 合法，按官方 schema 校验 0 个错误。
- 根 `AGENTS.md` 6,031 字节；新增文件模式均为 `100644`；`src/` 与 `tests/` 下的代码相对 `dev` 无改动。
- 文档检查 0 处；PR1 plan 改写后 `compare-tokens.py` 缺失 0 个。

### 5.2 V2 环境镜像

| 项 | 结果 |
| --- | --- |
| `docker build --check` | 无告警 |
| 无缓存构建 | 47 秒，镜像 777 MB |
| 默认用户 | `ubuntu` uid 1000，组含 `docker`，`sudo -n` 可用 |
| Python | 3.12.3，`python3 -m venv` 可用 |
| Docker | 28.5.2，Compose v5.8.1；`daemon.json` 为 `fuse-overlayfs`；`iptables` 为 legacy |
| 其他 | Tailscale 1.106.5、ShellCheck 0.9.0 |

### 5.3 Task 3：`install.sh` 与 `start-inventree.sh` 的重复执行

先停掉 Docker、删掉实例目录，接近 Build 时的状态；镜像已在本地，拉取镜像的耗时见 §5.6。

| 运行 | 退出码 | 耗时 | 结束后 Docker | API |
| --- | --- | --- | --- | --- |
| `install.sh` 第 1 次 | 0 | 255 秒 | 已停 | — |
| `install.sh` 第 2 次 | 0 | 72 秒，没有重新下载 compose 文件 | 已停 | — |
| `start-inventree.sh` 第 1 次 | 0 | 28 秒，五个容器健康 | 运行 | 200 |
| `start-inventree.sh` 第 2 次 | 0 | 0 秒 | 运行 | 200 |
| 实例运行中再跑 `install.sh` | 0 | 66 秒，没有重新下载 | 运行 | 200 |
| `.env` 的标签改为 1.7.5 后再跑 | 0 | 66 秒，重新下载，标签恢复为 1.7.6 | 运行 | 200 |

### 5.4 V3 运行镜像

- `--check` 无告警；无缓存构建 5 秒，镜像 135 MB，构建上下文 22.76 kB。
- 用户 `bom-ledger`（uid 1000）；`/tmp/build` 不存在；`bom-ledger` 0.1.0、`inventree` 0.25.1。
- 加入 `inventree_default` 网络后，`setup` 输出 `待分拣区=1 元件柜=2 项目袋=3 立创商城=1`；用 `tests/conftest.py` 的 `ORDER_HEADER` 与 `order_row()` 生成的一行已签收导出（订单编号带纳秒时间，在同一实例上反复运行也是新订单），第一次输出 `订单行 1，新建零件 1，新建采购单 1，收货 1，更新状态 0，取消 0`，第二次除订单行外都是 0。

### 5.5 V4 文档中的命令

- 根 `AGENTS.md` 的测试命令逐字运行：`90 passed`，6.7 秒。
- README「运行镜像」的 `docker run` 命令在合成的 `.xls`（xlwt 生成）所在目录运行，导入一行并收货。

### 5.6 V5 草稿 Build

- 第一次（`bld-20261214-745b76cb-…`）：Docker 镜像构建以退出码 0 完成（apt 层 28 秒、Docker 层 129 秒），导出与检查点之后直接 `FAILED`，没有进入 `environmentSetup`，日志中没有报错。
- 用同一提交（`0448897`）重试的 `bld-20261214-059bece3-75d0-4b9e-88ba-0b8667251192` 为 `SUCCEEDED`，全程约 7 分 45 秒：镜像构建命中缓存，平台准备约 2 分钟，用户 `install` 约 5 分钟（其中拉取镜像与 `invoke update` 约 4 分 14 秒），`install.sh` 退出码 0，快照就绪。由此判断第一次是平台的偶发失败。

### 5.7 V6 新 Agent

在 V5 的 Build 上起新 Agent（只读核对，2026-12-15 01:00 左右，UTC+8）：

| 项 | 结果 |
| --- | --- |
| 启动来源 | environment-info 的 build 为 `bld-20261214-059bece3-…`；Ubuntu 24.04.5；`ubuntu` 在 `docker` 组 |
| `start` 自动执行 | 没有执行，`/tmp/cursor/` 不存在；saved environment 为 `{}`（§6 第 2 条） |
| 手动运行 `start` 命令 | `start-inventree: complete`；`start.sh` 在 `tailscale up` 处失败 |
| Docker | 不加 `sudo` 可用；28.5.2、`fuse-overlayfs`、`iptables-legacy`；五个容器健康，API 返回 200 |
| Python | `.venv` 中 Python 3.12.3、`bom-ledger` 0.1.0 |
| 全部测试 | 根 `AGENTS.md` 的命令逐字运行，`90 passed`，7.24 秒 |
| grilling | `SKILL.md` 属主 `ubuntu`，SHA-256 `10ff989e…`，与参考仓 plan §5.5 记录的相同 |
| 内存 | 进程合计约 4.2 GiB，InvenTree 五个容器约 1.2 GiB |

- Tailscale 报 `invalid key: API key does not exist`：用户级 Secret `TAILSCALE_AUTHKEY` 格式正常（`tskey-auth-` 前缀），已过期或被吊销，与本 PR 无关；作者已于 2026-12-15 更换，远程接入在 V7 中核对。`start.sh` 的其余部分与参考仓相同，未在本 PR 中验证。

### 5.8 合并前审查

| 轮次 | head | 模型 | Critical | Important | Minor |
| --- | --- | --- | --- | --- | --- |
| 1 全量 | `4f99e80` | `gemini-4-neon-high` | 0 | 3 | 5 |
| 2 增量 | `59ccf9a` | 同上 | 0 | 2 | 3 |
| 3 增量 | `135f0d5` | 同上 | 0 | 1 | 0 |
| 4 增量 | `1dfb99f` | 同上 | 0 | 0 | 1 |

最终审查（全量 `70f75dd`，四位并行，模型都是 `gemini-4-neon-high`）：

| 审查者 | 范围 | Critical | Important | Minor |
| --- | --- | --- | --- | --- |
| A | 代码与构建，只做静态检查 | 0 | 0 | 0 |
| B1 | 事实与复现，在新克隆中复跑 V1–V4、附录 A.3–A.5 与草稿 Build 的记录 | 0 | 0 | 0 |
| B2 | 事实核对，只读交叉核对 | 0 | 1 | 7 |
| C | 规范与表述 | 0 | 0 | 7 |

- B1 复跑的数值与本节一致：环境镜像无缓存构建 39 秒、777 MB；运行镜像 7 秒、135 MB；附录 A.4 的五次运行与 §5.3 相同；测试 `90 passed`。Tailscale 不锁版本，复跑时为 1.106.6。
最后一次完整审查（全量 `e70d9bf`，四位全新上下文并行，分工与模型同上）：

| 审查者 | Critical | Important | Minor |
| --- | --- | --- | --- |
| A | 0 | 0 | 0 |
| B1 | 0 | 0 | 0 |
| B2 | 0 | 0 | 3 |
| C | 0 | 0 | 3 |

- B1 再次复跑的数值与本节一致：环境镜像无缓存构建 49 秒、777 MB；运行镜像 5 秒、135 MB；附录 A.4 的五次运行与 §5.3 相同；测试 `90 passed`。
- 6 条 Minor 都是措辞与格式，修复后由执行者核对并跑文档检查，不再另起审查（作者决定）。
- 各轮的问题都经执行者核实并修复，内容见 §6 第 3 条；审查者复跑的 V1 检查全部通过。第 2 轮另经 V6 实例的 environment-info 与 start 日志核实，草稿 Build 上的新 Agent 确实只运行了平台自己的 start 步骤。

## 6. 中途遇到的问题与偏离

1. **`service docker start` 在守护进程已运行时返回 1**（Task 3 试跑时发现，作者同意后改入 Task 3 的代码）：计划写法在 `set -e` 下直接中止，`start-inventree.sh` 因此不能重复执行（Agent 被 fork 时 `start` 会再跑一次），`install.sh` 在已运行 Docker 的 VM 上也会中止，绕过后末尾的 `service docker stop` 还会停掉正在服务的实例。改为只在 `docker info` 失败时启动；`install.sh` 只在自己启动了守护进程时才 `down` 与停止。
2. **草稿 Build 上的新 Agent 不执行 `start`**（Task 8 V6）：新 VM 上 `/tmp/cursor/` 不存在。Agent 从指定的 Build 启动磁盘，但 `start` 取自 saved environment，本仓的 saved environment 为平台自动建的 `{}`。V6 改为手动运行同一条命令验证脚本本身，`start` 的自动执行在合并并指向 location 后的 V7 中核对；spec §2.3、§4 与 `.cursor/AGENTS.md`「验证」一条随之改写。
3. **合并前审查的修复**（Task 9，并入对应的提交）：
   - 第 1 轮：
     - `install.sh` 只在 `.env` 不存在时下载 compose 文件，增量 Build 在旧快照上重跑时升级 `inventree_tag` 不会生效；改为任一文件缺失或标签不符时重新下载，并校验替换生效。
     - `install.sh` 等待守护进程超时时补打 `/var/log/docker.log`。
     - 附录 A.1 的核对命令漏掉 `amend!` 提交。
     - spec 中的包组计数（B 类 15 个、C 类 9 个）、Docker 升级方法、运行镜像的安装写法、`install.sh` 停止守护进程的条件与日期口径，改为与代码和实测一致。
   - 第 2 轮：`.cursor/AGENTS.md`「验证」一条把 location 的指向写成「本文件」，Task 8 的 V6 预期与附录 A.2 仍要求读 `start-user.log`；标签比对改为按字面量匹配并在不符时打印原因；V7 写明核对 `start-user.log`。
   - 第 3 轮：附录 A.2 的两种条件在「已指向但分支改了 `start`」时重叠，改为三种互斥的情况。
   - 第 4 轮：附录 A.2 的第三种情况补上「等旧的 `start` 结束」，避免与后台的 `start` 并发。
   - 最终审查：
     - spec 的 V6 写成两个脚本都打印 `complete`，实际 `start.sh` 因密钥失效没有通过；改为只认 `start-inventree.sh`，`start.sh` 移到 V7（spec §4）。
     - 「`FORWARD DROP` 由平台写入」与「11-30 的 spike 同因」两处推断在多处写成了确认，改回推断的口径，包括 `.cursor/Dockerfile` 的注释、PR1 plan 附录 A.3 与两个提交说明。
     - 其余为过时措辞、外部链接锚点、修复前的验证记录、长句与引用数量等写法问题。
     - 作者决定 `install.sh` 新增段落与 `start-inventree.sh` 保持英文注释，与同一脚本中复制自参考仓的部分一致。
   - 最后一次完整审查：
     - spec 把参考仓 CI PR 在 VM 上临时安装的 Docker 写成了「CI 中」（spec §2.5）。
     - 附录 A.5 的修饰语容易把 `FORWARD` 策略读成已确认由平台写入。
     - spec Q9 的改动处数已过时，改为不写精确数字。
     - Task 9 标题漏了完成标记；本条中「第 1 轮」与「最终审查」两项原是长句，拆成子项。

## 附录 A

只留以后还会用到、容易踩坑、不易自己写出的命令，都在本仓根目录运行。

### A.1 整理提交与核对

沿用参考仓 plan 附录 A.4：用 `GIT_SEQUENCE_EDITOR` 把标题含「新增 Cloud Agent 环境 spec 与 plan」的提交移到末尾，`--autosquash` 并入 `fixup!` 与 `amend!`（后者同时替换提交说明，author time 取原提交）；完成后核对文件树相同、author time 与标题不变、每个提交都带签名块。

```bash
cat > /tmp/seq.py <<'EOF'
import os, sys
p = sys.argv[1]; key = os.environ["SPEC_SUBJECT"]
todo = [l for l in open(p).read().splitlines() if l and not l.startswith("#")]
spec = [l for l in todo if key in l]
open(p, "w").write("\n".join([l for l in todo if key not in l] + spec) + "\n")
EOF
T=$(git rev-parse HEAD^{tree}); git log --format='%ad %s' --date=iso dev..HEAD | grep -vE ' (fixup|amend|squash)!' > /tmp/before.txt
SPEC_SUBJECT='新增 Cloud Agent 环境 spec 与 plan' GIT_SEQUENCE_EDITOR='python3 /tmp/seq.py' git rebase -i --autosquash dev
[ "$(git rev-parse HEAD^{tree})" = "$T" ] && echo "文件树相同"
diff <(sort /tmp/before.txt) <(git log --format='%ad %s' --date=iso dev..HEAD | sort) && echo "author time 与标题不变"
for c in $(git rev-list dev..HEAD); do echo "${c:0:7} sig=$(git cat-file -p "$c" | grep -c 'BEGIN SSH SIGNATURE')"; done
```

- 不要用 `git log --format=%G?` 判断签名：本机没有配置 `gpg.ssh.allowedSignersFile`，签名存在也显示 `N`。
- 推送整理后的分支用 `git push --force-with-lease`。

### A.2 草稿 Build 与新 Agent（V5、V6）

`trigger-environment-build` 的参数：

- `refs`：`[{ "repoUrl": "github.com/yuangezhizao/bom-ledger", "ref": "<本分支已推送的完整提交 SHA>" }]`，`repoUrl` 取 environment-info 的 `repos`。
- `environmentJson`：saved environment 是 DB 管理时（location 还没指向仓库文件），传 `.cursor/environment.json` 的完整内容；指向之后只传 `refs`，工具会拒绝 `environmentJson`。
- 用 `refs` 的草稿 Build 不能被激活，也不改 saved environment。
- 第一次草稿 Build 曾在镜像构建完成后直接 `FAILED`、日志中没有报错，用同一提交重试即成功（§5.6）；遇到同样的情况先重试一次。
- 用 `list-environment-builds` 每 30 秒查一次状态，结束后用 `environment-build-logs` 读日志；新 Agent 用 `Task`，`machine` 为 `{ "type": "new_cloud_vm", "environment_build_id": "<buildId>", "base_branch": "<分支>" }`。

新 Agent 的提示词要点：

- 只读核对，不提交、不推送；逐项报告命令与输出。
- 按三种情况核对 `start`：
  - location 已指向 `.cursor/environment.json`，且分支没改 `start`：先读 `/tmp/cursor/start-user/start-user.log` 与 `start-user.status`，确认服务由 `start` 拉起后再动手。
  - location 尚未指向：先确认 `/tmp/cursor/` 不存在，再逐字手动运行分支上 `environment.json` 的 `start` 命令。
  - 已指向但分支改了 `start`：新 Agent 已自动运行 `dev` 上旧的 `start`；等 `start-user.status` 出现（旧的 `start` 结束）后，再逐字手动运行分支上的新命令。
- 固定的检查：`docker compose -f /home/ubuntu/inventree-dev/docker-compose.yml ps`、根 `AGENTS.md` 的测试命令、`tailscale status --json | jq -r .Self.HostName`、`ss -ltn`。

### A.3 与参考仓比对（同步另外 6 个仓的环境改动时）

```bash
R=https://raw.githubusercontent.com/yuangezhizao/rknn_model_zoo/0c07ec0/.cursor   # 换成参考仓的新提交
diff <(curl -fsSL $R/start.sh) .cursor/start.sh   # 只差第 3 行 repo_slug
diff <(curl -fsSL $R/install.sh) <(head -n 21 .cursor/install.sh) && echo "install.sh 前两段相同"
diff <(curl -fsSL $R/Dockerfile | sed -n '/^# Tailscale/,$p') <(sed -n '/^# Tailscale/,$p' .cursor/Dockerfile) && echo "Tailscale 层及之后相同"
```

- `install.sh` 的前 21 行是从参考仓逐字复制的两段，本仓的 Python 与 InvenTree 两段接在其后；参考仓这两段的行数变了，`head -n` 的行数要同步改。
- Dockerfile 只有 Tailscale 一节及之后与参考仓逐字相同；之前的包组与 Docker 层是本仓自己的（spec §3.2）。

### A.4 本机试跑环境脚本（改 `install.sh` 或 `start-inventree.sh` 后、草稿 Build 之前）

在本仓根目录运行。默认镜像的 VM 已装好 Docker，配置与本仓镜像相同（spec §2.5），可以直接试跑。

```bash
(cd ~/inventree-dev && sudo -n docker compose down); sudo -n rm -rf ~/inventree-dev; sudo -n service docker stop   # 回到 Build 时的状态
for i in 1 2; do sudo -n -E bash .cursor/install.sh > /tmp/install-$i.log 2>&1; echo "install $i exit=$?"; done
for i in 1 2; do sudo -n -E bash .cursor/start-inventree.sh > /tmp/start-$i.log 2>&1; echo "start $i exit=$?"; done   # 第 2 次即 fork 后重跑
sudo -n -E bash .cursor/install.sh > /tmp/install-3.log 2>&1; echo "install while running exit=$? api=$(curl -s -o /dev/null -w '%{http_code}' http://localhost/api/)"
```

- 必须以 `sudo -n -E` 运行，与 `environment.json` 相同：不带 `-E` 时 `HOME` 变成 `/root`，grilling 技能写错位置。
- 第一次运行前要停掉 Docker：Build 时守护进程没有运行，只有这样才会走到「自己拉起、结束时停止」的分支。
- 预期见 §5.3：两次 `install.sh` 都退出 0，第二次不重新下载；两次 `start-inventree.sh` 都打印 `start-inventree: complete`；实例运行中重跑 `install.sh` 后 API 仍返回 200。
- `start.sh` 会向 tailnet 注册节点，不在本机试跑。

### A.5 桥接网络排查（自定义网络不通时）

先用探针确认现象（spec §2.6），再看 legacy 表的 `FORWARD` 策略：

```bash
docker network create probe
docker run -d --rm --name probe-srv --network probe busybox:1.36 sh -c 'mkdir -p /w && echo hi > /w/index.html && httpd -f -p 80 -h /w'
docker run --rm --network probe busybox:1.36 wget -q -O- -T 5 http://probe-srv/   # 容器之间：域名与 TCP
docker run --rm --network probe busybox:1.36 wget -q -O /dev/null -T 8 https://pypi.org/simple/ && echo outbound-ok
docker rm -f probe-srv; docker network rm probe
update-alternatives --query iptables | grep ^Value
sudo -n iptables-legacy-save -c | grep -E '^:FORWARD|ANYRUN|DOCKER-FORWARD'
```

- 用 `busybox` 镜像：`alpine` 的 busybox 没有 `httpd`。容器名至少两个字符，单个字符会被 Docker 拒绝。
- 本仓的环境镜像中 `ubuntu` 在 `docker` 组，可以直接运行 `docker`；在默认镜像的 VM 上要加 `sudo -n`。2026-12-15 在默认镜像的 VM 上实测：容器之间返回 `hi`，出外网正常，legacy 的 `FORWARD` 策略为 `DROP`。

只为排查而切换 iptables 后端时（镜像中固定为 legacy），先停 Docker 并清掉两个后端中 Docker 的规则，再切换：

```bash
sudo -n service docker stop
sudo -n iptables-legacy-save | grep -v -E 'docker0|br-|DOCKER' | sudo -n iptables-legacy-restore     # 保留 legacy 表中原有的 ANYRUN 链与 FORWARD 策略
sudo -n ip6tables-legacy-save | grep -v -E 'docker0|br-|DOCKER' | sudo -n ip6tables-legacy-restore
sudo -n nft flush ruleset
B=legacy   # 或 nft
sudo -n update-alternatives --set iptables /usr/sbin/iptables-$B && sudo -n update-alternatives --set ip6tables /usr/sbin/ip6tables-$B
sudo -n service docker start
```

- 运行中直接切换会留下另一个后端的旧规则，同网段的新网络一直不通（spec §2.6 的坑）。
- `nft flush ruleset` 清掉全部 nft 规则：Cursor Cloud 的 VM 上平台的 `ANYRUN` 规则与默认的 `FORWARD` 策略都在 legacy 表中，可以这样做；在别的环境先 `sudo -n nft list ruleset` 确认没有别的规则。
