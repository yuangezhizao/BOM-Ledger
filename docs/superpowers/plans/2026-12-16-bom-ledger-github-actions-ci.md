# BOM-Ledger — GitHub Actions CI 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为本仓新增 GitHub Actions：runner 上起一次性 InvenTree 1.7.6 运行全部测试（实例由新的共用脚本 `scripts/inventree-dev.sh` 准备）、运行镜像的冒烟与发布到 GHCR 并 attest、ShellCheck、文档检查（脚本入库）、根 `AGENTS.md` 体积检查、`.cursor/Dockerfile` 的构建检查，以及 `.github/AGENTS.md` 与相关说明。

**Architecture:** 推送 spec 与 plan、开草稿 PR、grilling（Task 1）；共用脚本与 `install.sh`（Task 2）；检查脚本入库与 `docs/superpowers/AGENTS.md`「检查」（Task 3）；主 workflow 的 `test`、`publish-image`（Task 4）；`shellcheck`、`doc-check`（Task 5）；体积检查与 Cloud Agent 镜像的构建检查（Task 6）；`AGENTS.md`、README 与 `tests/README.md`（Task 7）；本地 V1–V4（Task 8）；开发期 CI（Task 9）；整理提交、V6、精简 plan（Task 10）；合并前审查（Task 11）；作者执行的项（Task 12）。

**Tech Stack:** GitHub Actions（`ubuntu-24.04`）、GHCR、`actions/checkout@v7`、`actions/attest@v4`、`docker/login-action@v4`、`docker/setup-buildx-action@v4`、`docker/metadata-action@v6`、`docker/build-push-action@v7`、Docker Compose、InvenTree 1.7.6 官方 Compose、Python 3.12 与 pytest、bash、ShellCheck、actionlint、markdown-it-py。

**Spec:** [`docs/superpowers/specs/2026-12-16-bom-ledger-github-actions-ci-design.md`](../specs/2026-12-16-bom-ledger-github-actions-ci-design.md)（下称 spec）

**状态：** 已合并（PR [#3](https://github.com/yuangezhizao/BOM-Ledger/pull/3)，合并提交 `2992088`）；Task 1–11 已完成，剩下作者执行的项（Task 12）。

---

## 1. Global Constraints

- 分支 `pi/github-actions-ci`，起点 `dev` `16ae25b`；PR 指向 `dev`，开发期为草稿，作者确认后改为 ready；执行者不合并。
- 参考源取 rknn_model_zoo 仓 `dev` `2e5aeea`（本机 `/agent/repos/rknn_model_zoo` 的 `origin/dev`），下称参考仓。
- 不改 `src/`、现有测试与两份 Dockerfile；`.cursor/` 下只改 `install.sh` 的 InvenTree 一段与 `AGENTS.md`；`git add` 只写明确的路径。
- 执行者不改包的可见性（spec Q8）。
- 本地验证会暂停或重建本 VM 上的一次性实例（作者已同意）：官方 compose 写死了 `container_name`，同一台机器上不能同时运行两个实例（§6 第 1 条）；结束时实例要恢复运行、全部测试通过。
- 提交的身份、签名、`Co-authored-by`、author time 与提交信息按根 `AGENTS.md`「提交约定」「Cursor Cloud specific instructions」；`Refs:` 指向本 spec；spec 与 plan 放在 PR 的最后一个提交。
- Cursor 注入的 git 凭据会过期；过期时 fetch、push 用 `gh auth token` 拼出的一次性地址（附录 A.1），不改 git 配置；输出中的令牌先打码。
- 新增或修改的 `.sh` 跑 `shellcheck -x -P SCRIPTDIR`，要求 0 条；workflow 跑 actionlint；提交、推送前运行文档检查，不为 0 处时中止。

## 2. Review Focus

- **集成测试不会被静默跳过**：JUnit XML 中 skipped 为 0、集成测试数不少于收集到的数（spec §3.3）。
- **令牌不进日志**：取到后先 `::add-mask::`；失败时打印的响应中没有令牌。
- **PR 上不推送镜像**：`publish-image` 只在 `dev` 上运行，`packages: write` 与签名的权限只给这个 job（spec §3.5）。
- **`:dev` 不回退也不停住**：`dev` 上的推送与手动触发共用并发组；与 `dev` 的最新提交除 `.md` 外有差异时只推 `sha-`（spec §3.5、Q11）。
- **共用脚本与原来的 `install.sh` 行为相同**：增量 Build、重复执行、实例运行中执行三种情况（spec §3.4、V3）。
- **与参考仓的差异只有预期部分**：`check-headings.py`、`compare-tokens.py` 逐字相同；`check-samples.sh` 只差开头注释与两份文档的路径；`agents-md-size.yml` 只差文件名注释、预算与出处；attest 步骤与参考仓 `build-image` 的写法相同（§5.1）。

## 3. 提交

以 `git log` 为准。V5 的临时提交只在开发期存在、已删去，运行记录见 §5.3，做法见附录 A.3。整理提交（重排、fixup、改写说明，前后核对文件树与 author time）照 [toolkit 仓 CI plan](https://github.com/yuangezhizao/rknn-toolkit2/blob/cd8463ed64a8b3046a2af366097d11342cf821e3/docs/superpowers/plans/2026-11-30-rknn-toolkit2-github-actions-ci.md) 附录 A.5 执行。

## 4. Tasks

### Task 1：spec 与 plan，推送并开草稿 PR，grilling ✅

落地：草稿 PR [#3](https://github.com/yuangezhizao/BOM-Ledger/pull/3)；grilling 与之后的追问整理为 spec §8 的 Q1–Q9；作者于 2026-12-16 开发开始前把仓库改为公开（spec Q9）。

### Task 2：共用脚本 `scripts/inventree-dev.sh` 与 `install.sh` ✅

落地：`scripts/inventree-dev.sh`，`.cursor/install.sh` 改为调用它，README「开发」与 `.cursor/AGENTS.md`「一次性 InvenTree」同步（spec §3.4）；本机试跑见 §5.2，草稿 Build 见 Task 12。

### Task 3：文档检查脚本入库 ✅

落地：`tests/tools/docs/` 下三个可执行脚本与 `docs/superpowers/AGENTS.md`「改写已有文档」「检查」两节（spec §3.7），与参考仓的差异见 §5.1。

### Task 4：主 workflow 的 `test` 与 `publish-image` ✅

落地：`.github/workflows/bom-ledger-ci.yml` 的头部与前两个 job（spec §3.2、§3.3、§3.5）。

### Task 5：`shellcheck`、`doc-check` ✅

落地：同一 workflow 的后两个 job（spec §3.6、§3.7）。

### Task 6：体积检查与 Cloud Agent 镜像的构建检查 ✅

落地：`.github/workflows/agents-md-size.yml`（spec §3.8）、`.github/workflows/cloud-env-image.yml`（spec §3.9）。

### Task 7：`AGENTS.md`、README 与 `tests/README.md` ✅

落地：新增 `.github/AGENTS.md`，更新根 `AGENTS.md`、`.cursor/AGENTS.md`、README「运行镜像」「开发」与 `tests/README.md`（spec §3.10）。

### Task 8：本地 V1–V4 ✅

落地：§5.1、§5.2；V2 的做法改为暂停 Agent 的实例（§6 第 1 条）。

### Task 9：开发期 CI（V5） ✅

落地：§5.3；新建的 GHCR 包为公开，作者重新答复 Q8（§6 第 2 条）。

### Task 10：整理提交、V6、精简 plan ✅

落地：提交以 `git log` 为准；V6 见 §5.4；本 plan 只保留未入库的内容。

### Task 11：合并前审查 ✅

落地：§5.5；审查汇总发到 PR 评论，Codex 的行内意见逐条回复。

### Task 12：作者执行的项

- [x] 合并前：在 Cursor 中触发草稿 Build（`refs` 指向本分支）：作者于 2026-12-16 触发，结果为 Succeeded（V3）。
- [ ] 在该 Build 上起新 Agent，按 PR2 plan 附录 A.2 核对：本 PR 未在 Cursor 中开发，作者暂不核对，下次在 Cursor 中开发时补做。
- [x] 在 GHCR 包页面删除 V5 的临时 tag `pr-3-…`：作者已删除。
- [ ] 合并后（V7）：`push(dev)` 推送 `dev` 与 `sha-` 两个 tag 并 attest；服务器上匿名拉取、运行 `--version`，用 `docs/deploy.md` §5 的命令核对签名（含 `--signer-workflow`）。

## 5. 验证证据

Task 1 前的现状实测见 spec §2.1–§2.5。以下在本 VM（Cloud Agent，8 核，Docker 28.5.2）与 GitHub Actions 中于 2026-12-16 至 2026-12-17（北京时间）执行。

### 5.1 V1 静态检查

- actionlint 1.7.12 对三个 workflow 0 条（含其调用的 ShellCheck）；ShellCheck 0.9.0 对 `git ls-files '*.sh'` 的 5 个脚本 0 条。
- `check-headings.py` 6 个文件 0 处；`check-samples.sh` 115 个全部符合，从其他目录运行结果相同；`compare-tokens.py HEAD README.md` 退出 0。
- 与参考仓比较（`diff` 参考仓 `origin/dev` 的同名文件）：`check-headings.py`、`compare-tokens.py` 逐字相同；`check-samples.sh` 只差 7 行（开头注释与两份文档的路径）；`agents-md-size.yml` 只差文件名注释、预算与出处。
- 四份 `AGENTS.md` 的相对链接都存在；`pytest --collect-only` 仍为 90 个，`tests/tools/docs/` 不被收集。

### 5.2 V2 本机复现、V3 共用脚本、V4 门禁的反例

- **V3**（PR2 plan 附录 A.4，在 Task 2 的提交上）：停掉实例与 Docker、删掉 `~/inventree-dev` 后，`install.sh` 第 1 次 270 秒、第 2 次 69 秒，`start-inventree.sh` 两次，实例运行中再 `install.sh` 一次，全部退出 0，最后一次时 API 返回 200；三个文件属主为 `ubuntu`。把 `.env` 的 `INVENTREE_TAG` 改为 1.7.5 后再跑 `install.sh`：重新下载，标签改回 1.7.6，没有残留 `.part`；全部测试 `90 passed`。作者触发的草稿 Build 为 Succeeded，新 Agent 中的核对暂缓（Task 12）。
- **V2**（附录 A.2）：`test` 的各步在工作区副本中原样执行、全部通过，先后做了两次（第二次见 §6 第 3 条）：
  - 建 `.venv` 6 秒；准备实例 288、282 秒；测试「共 90 个，skipped 0 个，集成测试运行 5 个」；构建运行镜像 6 秒。
  - 冒烟中 `setup` 输出 `待分拣区=1 元件柜=2 项目袋=3 立创商城=1`；`import-orders` 第 1 次为「订单行 1，新建零件 1，新建采购单 1，收货 1，更新状态 0，取消 0」，第 2 次除订单行外都是 0；run 摘要的 6 行都有值。
- **V4**（在 V2 的实例上单独运行修改过的步骤）：

| 反例 | 结果 |
| --- | --- |
| 测试步骤不设 `BOM_LEDGER_TEST_INSTANCE` | 退出 1：`skipped 5 个、集成测试运行 0/5 个：集成测试没有全部运行` |
| 测试时令牌为 `bad` | 退出 1：集成测试报连接 InvenTree 失败 |
| 取令牌时密码错误 | 退出 1：`取令牌失败，响应：{"detail":"Invalid username/password."}` |
| `pyproject.toml` 的版本改为 0.1.1、镜像不重建 | 冒烟退出 1：`--version 为「bom-ledger, version 0.1.0」，应为「bom-ledger, version 0.1.1」` |
| 失败时的日志步骤 | 打印 `ps -a` 与 5 个容器的日志分组 |

- `cloud-env-image.yml` 的两步在本机原样执行：`--check` 无告警，构建 78 秒、0.78 GB；默认用户 `ubuntu`、Python 3.12.3、`python3 -m venv` 可用、markdown-it-py 3.0.0、Docker 28.5.2、Compose 5.8.1、ShellCheck 0.9.0、Tailscale 1.106.6、`sudo -n` 可用。

### 5.3 V5 开发期 CI

公开仓库的 runner：镜像 `ubuntu-24.04` `20261129.29.1`，Python 3.12.3，Compose 2.38.2。PR 每次推送时三个 workflow 都运行：两个按路径触发的 workflow 比较的是整个 PR 的改动。

- **全部 job**：[run 49780427174](https://github.com/yuangezhizao/BOM-Ledger/actions/runs/49780427174)（`36958e1`），18:57–19:04 全部通过，`publish-image` 跳过。
  - `test` 6 分 38 秒：建 `.venv` 9 秒，准备实例 5 分 40 秒，测试 9 秒（共 90 个、skipped 0、集成 5），构建运行镜像 20 秒，冒烟 4 秒，输出与 V2 相同。
  - `python3 -m venv` 在 runner 上可用（spec §2.4）；compose 默认的桥接网络可用（spec §2.7）。
  - `🐚 ShellCheck` 6 秒、`📝 文档检查` 22 秒；[根 AGENTS.md 体积](https://github.com/yuangezhizao/BOM-Ledger/actions/runs/49780427126)通过；[Cloud Agent 环境镜像](https://github.com/yuangezhizao/BOM-Ledger/actions/runs/49780427145) 2 分 10 秒通过，镜像内容与 §5.2 相同。
- **临时提交 1**（`publish-image` 在 PR 上推送 `pr-3-<7 位>`，附录 A.3）：[run 49781796125](https://github.com/yuangezhizao/BOM-Ledger/actions/runs/49781796125)（`980e894`），全部通过。
  - `publish-image` 36 秒，构建的各层都是 `CACHED`（取自 `test` 的缓存）；digest `sha256:112c11a4…`，attestation 上传到 GHCR 与仓库（[attestation 82184841](https://github.com/yuangezhizao/BOM-Ledger/attestations/82184841)）。
  - 签名内容：SLSA provenance v1，workflow 为本仓 `.github/workflows/bom-ledger-ci.yml@refs/pull/3/merge`，源提交 `dab27b6`。
  - `gh attestation verify … --source-ref refs/pull/3/merge` 退出 0；`--source-ref refs/heads/dev` 退出 1，报 `expected SourceRepositoryRef to be refs/heads/dev, got refs/pull/3/merge`，即 README 的核对命令能拒绝不是 `dev` 构建的镜像。
  - **包为公开**：没有 Docker 凭据时，`ghcr.io/token` 匿名发放了拉取令牌，`docker pull …@sha256:112c11a4…` 与 `--version` 成功。执行者的 `gh` 令牌没有 `read:packages`，读不到包的 API，可见性以匿名拉取为准（spec §2.4、Q8）。
- **临时提交 2**（spec 的 `## 4.` 改为 `## 9.`）：[run 49783269048](https://github.com/yuangezhizao/BOM-Ledger/actions/runs/49783269048)（`eca965c`），只有 `📝 文档检查` 失败，报 2 处章号不连续，退出码 1；其余 job 通过。
- 临时提交在整理提交时删去；GHCR 中的临时 tag `pr-3-…` 作者已删除（Task 12）。

### 5.4 V6 最终形态

- 删去临时提交后的 `93c4f49`：[BOM-Ledger CI run 49800102736](https://github.com/yuangezhizao/BOM-Ledger/actions/runs/49800102736) 中 `test`、`shellcheck`、`doc-check` 通过，`publish-image` 跳过；[根 AGENTS.md 体积](https://github.com/yuangezhizao/BOM-Ledger/actions/runs/49800102692)与 [Cloud Agent 环境镜像](https://github.com/yuangezhizao/BOM-Ledger/actions/runs/49800102693)通过。
- 之后合并前审查的修复又改过 workflow（§5.5），最终形态以合并前最后一次推送的 PR 检查为准，run 链接见 PR 正文与评论「本 PR 的审查汇总」。
- `fc7e3e9` 上 [Cloud Agent 环境镜像 run 49808210652](https://github.com/yuangezhizao/BOM-Ledger/actions/runs/49808210652) 第 1 次失败：apt 取 `python3-setuptools-whl_68.1.2-2ubuntu1.3` 时 `security.ubuntu.com` 返回 404（镜像同步中的瞬时不一致，Dockerfile 与前两次相同）；重跑失败的 job 后通过，`.github/AGENTS.md` 记了这一条。

### 5.5 合并前审查

- **第 1 轮**（2026-12-16，`9c006ba` 全量）：A 代码与构建、B 事实与复现、C 规范与表述，模型都是 `github-copilot/gemini-4-neon:high`，做法见附录 A.5。
  - 结果：A 3 条 Minor；B 1 条 Important、6 条 Minor；C 1 条 Important、7 条 Minor。B 复跑静态检查、全部测试与附录 A.2 的 `test` job，都一次通过。
  - GitHub 上的 Codex 代码审查与安全审查（`9c006ba`）没有提出问题。
- **处理**：核实去重后为 2 条 Important、16 条 Minor（一条报告含多项时按项计，两位审查者重复报告的只计一次），另有 1 条参考 PR 编号有误（见下）；除下面列出的只记录、不采纳的以外都已修复。
  - Important 都是文档的事实错误，已修复：spec §6、§7 把「锁定 SHA」归到参考 CI spec 名下；plan §5.4 说 `93c4f49` 之后只改了 spec 与 plan。
  - 只记录、不修改（作者决定，spec §6）：`set -o pipefail` 下的 `| head -1`、「核对 digest」一步不写 `set -euo pipefail`，参考仓有相同的写法，要改时各仓一起改。
  - 只有本仓有的，已修复：取令牌时断言令牌为非空的单行字符串。
  - 不采纳：删去附录 A.2 末尾的 heredoc 提醒（本 PR 实际踩过，§6 第 3 条）；把句中的括号引用都移到句末（十几处，只改了一句超过两处引用的 3 处）。
  - 作者指定参考时把 lvgl 仓的 CI PR 写成了 #2（补装 `curl` 的修复），spec 表头改为 #4、#12、#16。
- **第 2 轮**（增量复审，`86f7c41`：`9c006ba` 之后的改动、改写的提交说明与 PR 正文；同样三个审查者与模型）：第 1 轮决定修复的都已修复，只记录的两条与参考仓对照属实。
  - A 没有发现问题；B 2 条 Minor；C 2 条 Minor，去重后 3 条：上面的 Minor 计数口径、PR 评论中 lvgl 仓 CI 文档的修改次数、Cloud Agent 镜像构建检查的提交说明漏了 Compose 与 Tailscale。都已修复。
- **第 3 轮**（合并前最终全量，`5db3e18`，同样分工与模型）：A 1 条 Important、2 条 Minor；B 3 条 Important、2 条 Minor；C 2 条 Important、4 条 Minor。B 复跑全部通过。
  - Codex 在 `86f7c41`、`5db3e18` 上另有 3 条行内意见，前两轮只看了 Codex 的摘要评论，漏记了它们。
- **处理**：去重后 6 件 Important 及以上（含 Codex 的 3 条）与 6 条 Minor。
  - `:dev` 可能被较慢的旧 run 改回旧版本（A、Codex P2）：只有本仓有，已修复（spec §3.2、§3.5）。PR 上触发不了 `publish-image`，合并后在 V7 中核对。
  - Action 未锁定到完整 SHA（Codex P1 安全）：作者决定与参考仓一致、暂不修改（spec §6），在线程中回复。
  - 新包默认为 private、README 缺改为 Public 的步骤（Codex P2）：与实测不符，匿名即可取得令牌并列出 tag，而不存在的包返回 `DENIED`；在线程中附证据回复，`.github/AGENTS.md` 补了改为 Public 的退路。
  - 文档的事实错误，已改正：provenance 为 `mode=max` 而非 `mode=min`；审查汇总与本节漏记 Codex 的行内意见；§5.4 说之后 workflow 不变。
  - Minor 全部修复：
    - workflow：`INVENTREE_VERSION` 先赋值再写入。
    - 文档：spec Q4 的 `.xls`、本 plan 开头与 Task 11 的状态、本节的内部条号、`.github/AGENTS.md` 的两处说法。
    - 提交说明：`docs(readme)` 复述了 diff，`refactor(scripts)` 与最终状态有出入。
- **第 4 轮**（增量复审，`cd708fd`：`5db3e18` 之后的改动、改写的提交说明与 Codex 线程中的回复；同样分工与模型）：第 3 轮决定修复的都已修复；A 1 条 Minor，B 3 条 Minor，C 3 条 Minor，没有 Critical 与 Important。
- **处理**：去重后 4 条，都已修复。
  - 只比较是否同一提交时，代码提交的 CI 运行期间若又推了只改 `.md` 的提交（不触发 CI），`:dev` 会停在旧版本：改为除 `.md` 外有差异才不更新 `:dev`（spec §3.5、Q11）。
    - 本机核对（附录 A.6）：本次提交等于 `dev` 的最新提交、只差根目录的 `.md`、另差子目录的 `.md` 时输出 `latest=true`；有代码差异时 `latest=false` 并告警；本次提交不存在时 `git diff` 退出 128，步骤失败。
  - Codex 安全线程中的回复把「锁定 SHA」也归到 spec §7、核对命令与 README 不一致：改正了回复。
  - Task 11 标题补 ✅；本节「两个提交说明」一句写清各自的问题。
  - 作者另要求：
    - Cloud Agent 环境镜像的 run 摘要由代码块改为表格：本机原样执行两步，表格 11 行都有值。
    - 「更新 `:dev`」与「只推 `sha-`」的区别写进 spec §3.5。
    - Codex P1 与 `.md` 判定两个决定补为 spec Q10、Q11。
- **第 5 轮**（合并前最终全量，`52bd244`，同样分工与模型）：A 1 条 Important、1 条 Minor；B 1 条 Important、3 条 Minor；C 3 条 Important、2 条 Minor。B 复跑全部通过。Codex 在 `52bd244` 上新提 1 条 P2。
- **处理**：去重后 3 件 Important、4 条 Minor。
  - 并发组只保留一个等待中的 run，「其余排队」的说法失实（Codex P2，A、B、C 核实属实）：作者决定接受（spec Q12），改正 workflow 注释、`.github/AGENTS.md` 与 spec §3.2，在线程中回复。参考仓有同样的说法，记进 spec §7。
  - spec §3.5 举例的时序矛盾、spec Q10 的「（§7）」指错：改正。
  - Minor 都已修复：
    - workflow 中两处注释没有体现 `.md` 的例外。
    - spec §3.5 的 README 核对命令与 README 不一致。
    - 核对签名的命令补 `--signer-workflow`：格式同参考仓的 dest-lock，在线核对留到合并后的 V7。
    - 本 plan 的 Task 11 写法与几处长句。
- **第 6 轮**（增量复审，`4defc4a`：`52bd244` 之后的改动、改写的提交说明与新的线程回复；同样分工与模型）：第 5 轮决定修复的都已修复，没有 Critical 与 Important。
  - A 3 条、B 4 条、C 5 条 Minor，去重后 6 条，都已修复。
  - 线程回复把「替换了 B 的旧 run」写成「被替换的旧 run」：改正了回复。
  - 附录 A.4 的核对命令漏补 `--signer-workflow`；spec Q12 把 `queue: max` 写成 `queue`、缺了 A 的代价；spec §3.5「两种情形」下并列了 3 项；本节与 §6 仍有几处长句。
- **第 7 轮**（合并前最终全量，`e2c4f97`，同样分工与模型）：A 1 条 Important；B 2 条 Important、3 条 Minor；C 3 条 Important、1 条 Minor。B 复跑全部通过。Codex 在 `e2c4f97` 上新提 1 条 P2。
- **处理**：去重后 3 件 Important、3 条 Minor。
  - 重跑发布会以新 digest 覆盖已有的 `sha-` tag，6 处「不再改动」的说法失实（Codex P2，A、B、C 核实属实）：作者决定接受（spec Q13），改正说法，在线程中回复。
  - PR 正文、审查汇总与本节漏记这条 Codex 意见；本节有「之后不再复审」这类与后续轮次矛盾的预告：补记、删去。
  - Minor：本节第 2 轮标题、§5 的执行日期、spec 状态行不再写死轮数。
- **第 8 轮**（增量复审，`a5147d2`：`e2c4f97` 之后的改动、改写的提交说明与新的线程回复；同样分工与模型）：第 7 轮决定修复的都已修复，没有 Critical 与 Important。
  - B 1 条 Minor：spec Q5、§2.3 与 workflow 注释说运行镜像「重建结果不变」，与 Q13 矛盾；改为「FROM 锁定 digest、不装 apt 包，不需要靠月度重建吸收系统更新」。
- **第 9 轮**（合并前最终全量，`94cbd6d`，同样分工与模型）：没有 Critical 与 Important。A 没有发现问题；B 2 条、C 3 条 Minor，去重后 4 条，都已修复。B 复跑全部通过；Codex 在 `94cbd6d` 上没有新意见。
  - spec Q10：`publish-image` 中的 Action 是 6 个而不是 5 个；「代价」把 A 与 B、C 的代价写在一条里，拆开。
  - 审查汇总评论：第 4 轮一行残留「不再复审」；Codex 一行没有写入 `94cbd6d` 的结果。
- 最终 head 的 run 链接见 PR 正文。

## 6. 与计划的偏离

1. **V2 不另起第二个实例**：官方 compose 写死了 `container_name`，与 Agent 的实例不能并存。改为先 `docker compose down` 掉 `~/inventree-dev` 的实例（数据保留），在新目录中按 CI 原样准备实例并运行，结束后 `down -v` 删掉、再用 `start-inventree.sh` 拉起 Agent 的实例，全部测试通过；`.github/AGENTS.md` 写明了这一点。
2. **新建的 GHCR 包为公开**：spec §2.4 原写仓库公开后包仍为私有，那只对已有的包成立；V5 中新建的包为公开（§5.3），该节已改正。作者重新答复 Q8，保持公开，README 与 `.github/AGENTS.md` 中的 `docker login` 与 PAT 随之删去。
3. **一次误执行**：执行者用 bash heredoc 向 Python 传入本 plan 的改动，附录中的 `EOF` 行提前结束了 heredoc，附录的命令被执行了一遍，结果即 V2 的第二次运行。期间打印了那个临时实例的令牌，实例随后 `down -v` 删除、令牌失效；Agent 的实例数据保留，重新拉起后全部测试通过。之后改文档一律先写成文件再运行。

## 附录 A

只记以后还会用到、容易踩坑、不容易自己写出的部分；都在本仓根目录运行。

### A.1 Cursor 注入的 git 凭据过期时

`~/.gitconfig` 的 `insteadOf` 把 `https://github.com/` 改写成带 Cursor 令牌的地址，令牌约一小时过期。用 `gh` 登录的令牌拼出的地址不以 `https://github.com/` 开头，不会被改写：

```bash
U="https://x-access-token:$(gh auth token)@github.com/yuangezhizao/BOM-Ledger.git"
git fetch -q "$U" '+refs/heads/dev:refs/remotes/origin/dev'
git push "$U" pi/github-actions-ci 2>&1 | sed -E 's#gh[pousr]_[A-Za-z0-9_]+#***#g'
```

### A.2 在本 VM 中运行 workflow 的步骤

`run-job.py` 把某个 job 的步骤导出成脚本：`run:` 原样，`docker/build-push-action` 换成 `docker build`，其余 `uses:` 跳过；值为 `${{ }}` 表达式的 `env` 不导出，要手动设置（如 `cloud-env-image.yml` 的 `NO_CACHE`）。要 `python3-yaml`（`sudo apt-get install -y python3-yaml`）。

```python
# /tmp/run-job.py：python3 /tmp/run-job.py <workflow> <job> <输出目录>
import os, sys, yaml
wf, job, out = sys.argv[1:]
w = yaml.safe_load(open(wf, encoding="utf-8"))
j = w["jobs"][job]
os.makedirs(out, exist_ok=True)
for i, s in enumerate(j["steps"]):
    if "run" in s:
        body = s["run"]
    elif s["uses"].startswith("docker/build-push-action"):
        body = f"docker build -q -t {s['with']['tags']} {s['with']['context']}\n"
    else:
        continue
    env = {**w.get("env", {}), **j.get("env", {}), **s.get("env", {})}
    with open(f"{out}/{i:02d}.sh", "w", encoding="utf-8") as fh:
        fh.write(f"# {s['name']} if={s.get('if', '')}\n")
        fh.writelines(f"export {k}='{v}'\n" for k, v in env.items() if "${{" not in str(v))
        fh.write(body)
```

```bash
python3 /tmp/run-job.py .github/workflows/bom-ledger-ci.yml test /tmp/ci-test
(cd ~/inventree-dev && docker compose down)   # container_name 写死，两个实例不能并存
ws=/tmp/v2-ws tmp=/tmp/v2-tmp; sudo -n rm -rf $ws $tmp; mkdir -p $tmp; rsync -a --exclude .venv --exclude .git ./ $ws/
export RUNNER_TEMP=$tmp GITHUB_ENV=$tmp/env GITHUB_STEP_SUMMARY=$tmp/summary.md GITHUB_RUN_ID=v2$(date +%s) GITHUB_RUN_ATTEMPT=1; : > $GITHUB_ENV
(cd $ws && for s in /tmp/ci-test/*.sh; do grep -q 'if=failure()' $s && continue; ( set -a; . $GITHUB_ENV; set +a; bash $s ) || break; done); cat $GITHUB_STEP_SUMMARY
(cd $tmp/inventree-dev && docker compose down -v); sudo -n rm -rf $ws $tmp; sudo -n -E bash .cursor/start-inventree.sh
```

- 每一步之前 `source` 一次 `GITHUB_ENV`，模拟 Actions 把前面步骤写入的变量带到后面的步骤。
- 反例：复制某一步的脚本，用 `sed` 改其中的命令或导出的 `env` 后，在实例仍运行时单独运行。
- 不要把含 `EOF` 行的文本放进 `<<'EOF'` 的 heredoc（§6 第 3 条）。

### A.3 在 PR 上验证 `publish-image`（改发布或签名时复用）

`publish-image` 平时只在 `dev` 上运行。要在合并前验证，加一个只在开发期存在的临时提交（标题带「🚧 临时」），把 `publish-image` 的 `if:` 与 tag 改为：

```yaml
    if: github.event_name == 'pull_request' || (github.ref == 'refs/heads/dev' && (github.event_name == 'push' || github.event_name == 'workflow_dispatch'))
# docker/metadata-action 的 tags：
          tags: |
            type=raw,value=pr-<PR 号>-{{sha}}
```

- `{{sha}}` 在 `pull_request` 上是合并提交的短 SHA；签名的 `source-ref` 为 `refs/pull/<PR 号>/merge`，所以 `gh attestation verify --source-ref refs/heads/dev` 会拒绝它，这正是要验证的一点。
- 验证后用 `git revert` 撤回，整理提交时与临时提交一起删去；临时 tag 推到公开的包中，要在包页面删除。
- 同一 PR 的新推送会取消正在运行的 run：下一个临时提交要等上一个 run 结束再推。
- PR 上「🧭 核对是否为 dev 的最新提交」比较的是合并提交与 `dev`，有代码差异，输出 `latest=false`；临时 tag 不受影响。

### A.4 从 run 中取结果，核对包的可见性与签名

```bash
J=$(gh run view <run> -R yuangezhizao/BOM-Ledger --json jobs --jq '.jobs[]|select(.name|startswith("🧪"))|.databaseId')
gh run view <run> -R yuangezhizao/BOM-Ledger --log --job "$J" | awk -F'\t' '{print $3}' | grep -v '36;1m' | grep -E '收集到|共 [0-9]+ 个|setup：|import-orders 第'
curl -s "https://ghcr.io/token?scope=repository:yuangezhizao/bom-ledger:pull"   # 公开包匿名即返回 token
gh attestation verify oci://ghcr.io/yuangezhizao/bom-ledger@<digest> --repo yuangezhizao/BOM-Ledger --source-ref refs/heads/dev \
  --signer-workflow yuangezhizao/BOM-Ledger/.github/workflows/bom-ledger-ci.yml@refs/heads/dev; echo "rc=$?"
```

- `--log` 每行前有 job 名与步骤名两列，`awk` 只取第三列；日志会先打印整段脚本（带 `36;1m` 颜色码），不过滤时 `grep` 会匹配到脚本本身。
- 执行者的 `gh` 令牌没有 `read:packages`，读包的 API 返回 403；可见性改用上面的匿名令牌或在没有 Docker 凭据时 `docker pull` 判断。
- `gh attestation verify` 在非终端中成功时不输出，以退出码为准；要看签名内容加 `--format json`。

### A.5 用 `pi -p` 并行做只读审查

当前环境没有子代理工具时，用多个非交互的 `pi` 会话并行审查。审查说明与分工写成文件，PR 信息预先取到 `/tmp/review/input/`（审查者没有 gh 令牌）。PR 信息要包括行内审查评论：Codex 的意见在行内，摘要评论只显示状态，本 PR 前两轮因此漏记了 3 条（§5.5）：

```bash
H=$(git rev-parse HEAD); mkdir -p /tmp/review/{out,ghcfg-empty}
for x in A B C; do git worktree add -q --detach /tmp/review/ws-$x "$H"; done
for x in A B C; do
  (cd /tmp/review/ws-$x && env -u GH_TOKEN -u GITHUB_TOKEN GH_CONFIG_DIR=/tmp/review/ghcfg-empty \
    nohup pi -p --no-session --model "github-copilot/gemini-4-neon:high" --tools read,bash \
    "你是合并前审查者 $x。先完整阅读 /tmp/review/common.md 与 /tmp/review/$x.md，按要求审查当前目录，结果写到 /tmp/review/out/$x.md" \
    > /tmp/review/out/$x.log 2>&1 &)
done
gh api repos/yuangezhizao/BOM-Ledger/pulls/3/comments --jq '.[]|"### id=\(.id) reply_to=\(.in_reply_to_id // "-") \(.user.login) \(.path):\(.line // .original_line)\n\(.body)\n"' > /tmp/review/input/pr-review-comments.md
```

- `GH_CONFIG_DIR` 指向空目录、去掉 `GH_TOKEN`，审查者的 `gh` 没有登录，做不了 GitHub 的写操作；git 的凭据助手也取自 `gh`，但 `~/.gitconfig` 中 `insteadOf` 注入的 Cursor 令牌在有效期内仍能推送，所以「不做 git 写操作、不改文件、只有 B 复跑」写在提示中。
- 每个审查者一个 detached worktree，互不影响；`pi -p` 只在最后输出，进度看 `/tmp/review/out/<代号>.md` 是否已写出。
- 共用说明中列出「已知且接受」的事项（作者已决定不修改、不采纳的条目），否则每轮都会重复报告。
- 结束后 `git worktree remove --force /tmp/review/ws-<代号>`。

### A.6 本机核对发布前的 `:dev` 判定（改「🧭 核对是否为 dev 的最新提交」时复用）

按 runner 的条件：`actions/checkout` 只取本次提交（深度 1），`git fetch` 不带凭据；本机 `~/.gitconfig` 的 `insteadOf` 会改写地址，用 `GIT_CONFIG_GLOBAL=/dev/null` 绕开。

```bash
python3 /tmp/run-job.py .github/workflows/bom-ledger-ci.yml publish-image /tmp/ci-pub; S=$(grep -l '核对是否为 dev' /tmp/ci-pub/*.sh)
T=$(mktemp -d); export GIT_CONFIG_GLOBAL=/dev/null REPO=yuangezhizao/BOM-Ledger
git clone -q --depth 1 -b dev "https://github.com/$REPO.git" $T/w && cd $T/w
run() { GITHUB_OUTPUT=$T/out GITHUB_SHA=$1 bash $S; echo "rc=$? $(cat $T/out)"; : > $T/out; }
run "$(git rev-parse HEAD)"                                                   # 等于 dev：latest=true
echo x >> README.md && git -c user.name=t -c user.email=t@t commit -qam md && run "$(git rev-parse HEAD)"   # 只差 .md：true
echo '#' >> src/bom_ledger/__init__.py && git -c user.name=t -c user.email=t@t commit -qam py && run "$(git rev-parse HEAD)"   # 有代码差异：false
cd /; rm -rf $T; unset GIT_CONFIG_GLOBAL
```

