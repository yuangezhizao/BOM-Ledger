# BOM-Ledger — Cloud Agent 环境设计规格

- **日期**：2026-12-14
- **状态**：已合并（PR [#2](https://github.com/yuangezhizao/BOM-Ledger/pull/2)，合并提交 `16ae25b`）。V1–V6 通过，合并前审查与复审无遗留问题，验证证据与偏离原因见 plan（§5、§6）；`start` 的自动执行、远程接入与 V7 待改指向 location 后由作者核对
- **分支**：`cursor/cloudagent-env-953a`，起点 `dev` `92f57cf`（PR1 合入），PR [#2](https://github.com/yuangezhizao/BOM-Ledger/pull/2)
- **范围来源**：PR1 spec 的后续 PR 第 1 项（[`2026-11-30-lcsc-order-import-design.md`](2026-11-30-lcsc-order-import-design.md) §3.5、Q8）：Cloud Agent 镜像里能起一次性 InvenTree 供集成测试使用，另提供 `bom-ledger` 的容器。作者要求参考另外 6 个仓的 Cloud Agent 环境 PR #1（§2.2），优先参考最近的一个
- **参考实现**：rknn_model_zoo 仓 [`dev` `0c07ec0`](https://github.com/yuangezhizao/rknn_model_zoo/tree/0c07ec0)（[PR #1](https://github.com/yuangezhizao/rknn_model_zoo/pull/1) 合入，2026-12-05）的 `.cursor/` 与三份 `AGENTS.md`，下称参考仓
- **关联计划**：[`../plans/2026-12-14-bom-ledger-cloudagent-env.md`](../plans/2026-12-14-bom-ledger-cloudagent-env.md)

---

## 1. 概述与目标

本 PR 让 Cloud Agent 一启动就有可用的开发环境：`.venv` 已装好开发依赖，一次性 InvenTree 1.7.6 已在本机运行，单元测试与集成测试都能直接跑。环境以配置即代码的方式放在 `.cursor/`，结构与参考仓相同。

目标：

1. Cloud Agent 的镜像由 `.cursor/Dockerfile` 定义，锁定 FROM 与 Docker 的版本（Q1、Q5）。
2. 每次 Agent 启动时，Docker 与一次性 InvenTree 自动运行，`http://localhost` 即 API 地址（Q3、Q6）。
3. 远程接入、grilling 技能、提交约定与另外 6 个仓相同（Q2）。
4. 提供 `bom-ledger` 的运行镜像，在 Agent 中对一次性实例验证；分发到服务器放在 CI PR（Q4）。
5. 合并前用草稿 Build 与新 Agent 验证整个环境（§4）。

不在本规格范围：

- GitHub Actions CI，以及运行镜像的发布与分发（§7）。
- 改动 `bom-ledger` 的代码与测试。
- cn-tx-bj3-c9 上的部署。

## 2. 背景

### 2.1 本仓现状（2026-12-14）

| 方面 | 现状 |
| --- | --- |
| 分支 | 默认分支 `dev`，PR1 已合入（`92f57cf`） |
| 代码 | `src/bom_ledger/` 8 个模块，`tests/` 单元测试 85 个、集成测试 5 个 |
| Python | `requires-python >= 3.12`，用 Ubuntu 24.04 的系统 Python 3.12（PR1 spec Q8） |
| InvenTree | 开发用官方 Docker Compose 1.7.6 的一次性实例（README「开发」） |
| Agent 文件 | 只有 `docs/superpowers/AGENTS.md`；无 `.cursor/`、根 `AGENTS.md`、`.github/` |

当前 Cloud Agent 的 Environment 是作者为本仓首次启动 Agent 时平台自动建的团队级配置：

- `environmentJson` 为 `{}`，`environmentJsonPath` 为空，即没有指向仓库文件，也没有成功的 Build。
- 本 VM 因此从默认镜像启动（environment-info 的 `resolution` 为 `no_healthy_builds`）。
- 合并后要在 Dashboard 中把它的 environment.json location 指向 `.cursor/environment.json`（§3.1、Q7）。

### 2.2 参考仓的 Cloud Agent 环境

6 个仓的 PR #1 都给仓库加了 Cloud Agent 环境，后 4 个文件构成相同；rknn_model_zoo 最新，本 PR 以它为底。

| 仓库 | PR #1 合并（链接到 PR） | 环境文件 |
| --- | --- | --- |
| [luckfox-pico](https://github.com/yuangezhizao/luckfox-pico) | [2026-07-17](https://github.com/yuangezhizao/luckfox-pico/pull/1) | 两份 Dockerfile、`environment.json`、根 `AGENTS.md` |
| [luckfox_pico_lvgl_example](https://github.com/yuangezhizao/luckfox_pico_lvgl_example) | [2026-07-28](https://github.com/yuangezhizao/luckfox_pico_lvgl_example/pull/1) | 同上 |
| [luckfox_pico_rkmpi_example](https://github.com/yuangezhizao/luckfox_pico_rkmpi_example) | [2026-11-16](https://github.com/yuangezhizao/luckfox_pico_rkmpi_example/pull/1) | 另加 `install.sh`、`start.sh`、`.cursor/AGENTS.md`、`docs/superpowers/AGENTS.md` |
| [luckfox_pico_rknn_example](https://github.com/yuangezhizao/luckfox_pico_rknn_example) | [2026-11-27](https://github.com/yuangezhizao/luckfox_pico_rknn_example/pull/1) | 同上 |
| [rknn-toolkit2](https://github.com/yuangezhizao/rknn-toolkit2) | [2026-11-29](https://github.com/yuangezhizao/rknn-toolkit2/pull/1) | 同上 |
| [rknn_model_zoo](https://github.com/yuangezhizao/rknn_model_zoo) | [2026-12-05](https://github.com/yuangezhizao/rknn_model_zoo/pull/1) | 同上 |

参考仓 `.cursor/` 的分工：

- `Dockerfile`：自建 `ubuntu:24.04`（锁 digest），按用途分组安装 apt 包，再装 Tailscale、写免密 sudo、对所有仓库关闭 Git 的属主检查，末尾 `USER ubuntu`。
- `Dockerfile.luckfox_pico`：以 Luckfox 官方镜像为 FROM 的备选。
- `environment.json`：`build` 指向 `Dockerfile`，`install` 与 `start` 分别以 `sudo -n -E bash` 运行两个脚本。
- `install.sh`：下载固定提交的 grilling 技能；安装 `openssh-server`，每个 Build 快照只轮换一次 host key。
- `start.sh`：用用户级 Secrets `TAILSCALE_AUTHKEY`、`SSH_AUTHORIZED_KEYS` 拉起 Tailscale（节点名 `cursor-agent-for-<repo_slug>-<bcId 第一段>`）与只接受公钥的 sshd。
- `.cursor/AGENTS.md`：改环境前要读的约定（生效条件、规则缓存、验证方法等）。

### 2.3 Cloud Agent 的 Build 与启动

Cloud Agent 的环境分两个阶段：Build 在后台产出磁盘快照，每次新开 Agent 都从最近一次成功的 Build 快照开机。快照只保存磁盘，不保存进程（[官方文档](https://cursor.com/docs/cloud-agent/setup)）。

```mermaid
flowchart LR
    subgraph Build["Build（后台，产出磁盘快照）"]
        B1["底座<br/>默认镜像或 Dockerfile"] --> B2[克隆仓库] --> B3["baseInstall<br/>（只配合默认镜像）"] --> B4[install] --> B5[(快照)]
    end
    subgraph Run["每次 Agent 启动"]
        R1[从快照开机] --> R2[start]
    end
    B5 --> R1
```

术语：

- **底座**：VM 的初始系统。不设置时用 Cursor 维护的默认镜像；也可以换成自己的 Dockerfile（`build`）、已有镜像（`image`）或快照（`snapshot`），三者只设一个。
- **默认镜像**：Cursor 维护的 Ubuntu 24.04，即本 VM。已有 Docker 28.5.2、Python 3.12、git、gh，没有 `python3-venv` 与 Tailscale；内容由平台决定，不能锁定。
- **`baseInstall`**（beta）：默认镜像之上的系统级安装脚本，只在完整 Build 时运行。用了 Dockerfile，Dockerfile 本身就承担这一层。
- **`install`**：仓库级准备脚本，每次 Build 在克隆之后运行，必须可重复执行；产出文件的工作都放这里。
- **`start`**：每次 Agent 启动时以 `bash -l` 分离运行，平台不等待它、也不因它失败而中止 Agent；输出在 `/tmp/cursor/start-user/start-user.log`，退出码写入同目录的 `start-user.status`。

平台在执行 `install`、`start` 前先进入仓库目录（历史 Build 的 `start-user.sh` 第一行为 `cd '/agent/repos/<仓库>'`），所以脚本路径可以写成相对仓库根目录的 `.cursor/…`。

生效条件（[官方 resolution order](https://cursor.com/docs/cloud-agent/setup#environment-resolution-order)）：

- 个人、团队的 saved environment 优先于仓库的 `.cursor/environment.json`，且只在 environment.json location 指向该文件时才读它。
- 平台只在仓库还没有 saved environment 时自动指向该文件；本仓已有自动建的空配置（§2.1），要手动指向。
- Build 读默认分支 `dev` 的配置；分支上的改动用草稿 Build 验证（§4）。
- 从草稿 Build 启动的 Agent 只用该 Build 的磁盘，`start` 仍取自 saved environment；本仓的 saved environment 为空，所以合并并改指向之前，`start` 不会自动执行（2026-12-15（UTC+8）实测，§4 的 V6）。

### 2.4 实测：本 VM 上的一次性 InvenTree（2026-12-14）

按 README「开发」的命令原样执行，默认的桥接网络可用，不需要 PR1 plan 附录 A.3 的 host 网络改写；全部测试通过。

- 环境：默认镜像，Docker 28.5.2，存储驱动 `fuse-overlayfs`，`iptables` 指向 `iptables-legacy`；8 核。
- 桥接网络：容器可以访问外网；Caddy 的 80 端口映射到宿主机，容器之间按服务名解析。
- 耗时：首次 `invoke update` 4 分 11 秒（含拉取镜像），`docker compose up -d` 17 秒。
- 体积：镜像合计约 2.0 GB（`inventree/inventree:1.7.6` 1.39 GB、`postgres:17` 471 MB、`caddy:alpine` 65 MB、`redis:7-alpine` 40 MB）；数据目录 149 MB。
- 内存：跑完测试后五个容器合计约 1.3 GB（server 669 MB、worker 522 MB、Postgres 92 MB）。
- 测试：API 地址 `http://localhost`，`pytest -q -W error::DeprecationWarning` 结果 `90 passed`，约 7 秒。
- 默认镜像没有 `python3-venv`，`python3 -m venv` 报 ensurepip 不可用，与 README 的说明一致。

取令牌的坑：同一用户第二次请求 `/api/user/token/` 不再返回令牌。

- 第一次返回 `{"token": …}`，之后返回 `["Token is not newly created."]`，`tests/README.md` 的取令牌命令因此只在实例上第一次有效。
- 带唯一的 `name` 参数（`/api/user/token/?name=<名字>`）每次都新建一个具名令牌并返回，有效期一年。

与 PR1 的记录不同：PR1 plan 附录 A.3 写的是云端 VM 里「桥接网络不通」。实际不通的只是 compose 建的自定义网络，原因是 legacy 表中默认存在的 `FORWARD` 丢包策略（推断为平台写入）遇上 Docker 的 nft 后端；Docker 用 legacy 后端时正常（§2.6）。

### 2.5 Cloud Agent 中的 Docker

官方文档说明 Cloud Agent 支持 Docker，复杂场景要用 `fuse-overlayfs`、`iptables-legacy`，并给出了 Dockerfile 的推荐写法（[Running Docker](https://cursor.com/docs/cloud-agent/setup#running-docker)）。

- 推荐写法：从 Docker 官方 apt 源安装，`docker-ce` 与 `docker-ce-cli` 锁定 `5:28.5.2-1~ubuntu.24.04~noble`，`containerd.io`、buildx 与 compose 插件不锁定。
- 守护进程：`/etc/docker/daemon.json` 设 `"storage-driver": "fuse-overlayfs"`；`iptables`、`ip6tables` 切到 legacy。
- 用户：`ubuntu` 加入 `docker` 组；守护进程在 `start` 中用 `sudo service docker start` 拉起。
- 本 VM 的默认镜像正是这套配置（版本 28.5.2，`containerd.io` 2.4.3，compose 插件 5.8.1）。
- 官方源中 noble 的 `docker-ce` 有 80 个版本，最新为 29.10.2；cn-tx-bj3-c9 上是 29.9.2（PR1 spec §3.4）。
- 安装后 apt 的 `policy-rc.d` 会拦住守护进程自动启动（VM 没有完整的 systemd），必须显式 `service docker start`（[luckfox-pico 仓环境 spec](https://github.com/yuangezhizao/luckfox-pico/blob/dev/docs/superpowers/specs/2026-07-13-luckfox-cloudagent-env-design.md) §2.3）。

另外 6 个仓都没有把 Docker 写进 Dockerfile，只在开发 VM 上临时安装，用来构建、核对镜像；本仓是第一个在环境镜像中安装 Docker 的。

- luckfox-pico 仓的环境 spec Q5 明确禁止把 Docker 引擎写进该仓的 Dockerfile：编译只靠交叉工具链，不需要在 Agent 内运行容器。
- 临时安装都照官方写法锁定 `docker-ce` 28.5.2：luckfox-pico（07-13）、lvgl 仓（07-24、10-06）、rknn 例程仓（11-27）、toolkit 仓（11-29）、rknn_model_zoo（12-05）。
- rknn 例程仓的初稿用过 Ubuntu 的 `docker.io`，作者要求改为官方写法的 28.5.2（[该仓环境 plan](https://github.com/yuangezhizao/luckfox_pico_rknn_example/blob/dev/docs/superpowers/plans/2026-11-27-rknn-example-cloudagent-env.md) §6 第 2 条）。
- VM 自带 Docker 29.9.2 的记录有两次（rkmpi 仓 11-16、lvgl 仓 10-27），都只用于构建镜像。
- 各仓 CI PR 在 VM 上验证时临时安装的 Docker：rkmpi 仓用 Ubuntu 的 `docker.io`（29.1.3），rknn 例程仓与 toolkit 仓为 28.5.2；GitHub Actions 中用 runner 自带的 Docker。

### 2.6 自定义网络不通的原因

结论：legacy 表中默认存在 `FORWARD` 策略 `DROP`（推断为平台写入，见下文）；Docker 用 nft 后端时，自定义网络的放行规则只写进 nft，转发的包在 legacy 一侧被丢弃。Docker 用 legacy 后端时会把放行规则写进 legacy，不受影响；官方写法把 `iptables` 切到 legacy，正好避开它。

- 内核对每个包两套表都要过；`net.bridge.bridge-nf-call-iptables = 1` 让同一网桥上容器之间的流量也经过 `FORWARD` 链。
- nft 后端本身没有问题：legacy 表的 `FORWARD` 策略为 `ACCEPT` 时，nft 后端也正常（下表 C）。
- 受影响的是经转发的流量：自定义网络中容器之间、容器出外网。宿主机访问映射端口不经转发，实测正常；从 VM 外访问映射端口未测试。
- docker0 只在 legacy 表里有它的放行规则时正常（下表 A），否则同样不通（下表 D 与本 VM 的 nft 一行）。
- legacy 中的这批规则与平台的 `ANYRUN-GUEST-CONTROL-*` 链在同一张表，早于 Docker 安装就已存在；写入方推断为平台层（内核参数含 `anyrun.guest_control_ports=lockdown`），在 rootfs 中没有找到。

PR1 的 VM（PR1 的会话于 2026-12-15（UTC+8）调查，以该 VM 上留存的脚本、apt 日志与 dockerd 日志为准）：

- Docker 由 `get.docker.com` 脚本安装，`docker-ce` 29.10.2，未锁版本；没有 `daemon.json`；`iptables` 为 Ubuntu 24.04 默认的 auto 模式，指向 nft；PID 1 不是 systemd，手动 `nohup dockerd` 启动。
- 这台 VM 从一开始就用 host 网络的覆盖文件，没有试过桥接网络；A.3 的结论沿用自 11-30 另一台 VM 上的 spike，那次没有留下报错记录，推断同因。

两台 VM 上的对照（自定义网络用 busybox 的 httpd 与 wget 测试；每组切换前停掉 Docker 并清掉两个后端中 Docker 的规则，平台的 `ANYRUN` 规则保留）：

| VM | 组 | 状态 | 自定义网络 | docker0 出外网 |
| --- | --- | --- | --- | --- |
| PR1 | A | nft 后端，legacy 原样（`FORWARD DROP`，只放行 docker0） | 域名正常，TCP 与出外网超时 | 正常 |
| PR1 | B | legacy 后端 | 正常 | 正常 |
| PR1 | C | nft 后端，legacy 的 `FORWARD` 为 `ACCEPT` | 正常 | 正常 |
| PR1 | D | 同 C，只把 legacy 的 `FORWARD` 设为 `DROP` | 超时 | 超时 |
| 本 VM | — | legacy 后端（legacy 保留 `FORWARD DROP`） | 正常，InvenTree API 返回 200 | 正常 |
| 本 VM | — | nft 后端（同上） | 超时，InvenTree 的 server 连不上 Postgres | 域名解析失败 |

- A、D 两组中 legacy 的 `FORWARD` 丢包计数分别从 0 涨到 9、13，确认包丢在 legacy 一侧。
- 本 VM 切回 legacy 后再测一次，结果与第一次 legacy 相同。
- 坑：运行中切换后端时，Docker 清不掉另一个后端里的旧规则。实测切回 legacy 后，旧网桥的 `raw` 表规则（`-d 172.18.0.x ! -i br-<旧> -j DROP`）残留，新建的同网段网络一直不通，删掉这些规则才恢复。不要在运行中切换后端；必须切换时，先停 Docker 并清掉两个后端中的 Docker 规则。

## 3. 设计（以 §8 QA 结论为准）

### 3.1 文件清单

| 文件 | 处理 |
| --- | --- |
| `.cursor/Dockerfile` | 以参考仓的为底，换掉 toolkit 层与 Rockchip 专用的包组，加 Docker 层（§3.2） |
| `.cursor/environment.json` | 与参考仓相同，`start` 多运行一个脚本（§3.4） |
| `.cursor/install.sh` | 参考仓的两段，加 Python 与 InvenTree 两段（§3.3） |
| `.cursor/start.sh` | 与参考仓相同，只改 `repo_slug="bom-ledger"` |
| `.cursor/start-inventree.sh` | 新增：拉起 Docker 与一次性 InvenTree（§3.4） |
| `Dockerfile`、`.dockerignore` | 新增：`bom-ledger` 的运行镜像（§3.6） |
| 根 `AGENTS.md`、`.cursor/AGENTS.md` | 新增，结构照搬参考仓，内容按本仓改写（§3.7） |
| `README.md`、`tests/README.md` | 补充运行镜像、Cloud Agent 与取令牌的说明（§3.7） |
| PR1 plan 附录 A.3 | 纠正为先写原因与条件，host 网络写法保留为退路（§3.7） |

- 不带 `Dockerfile.luckfox_pico`：本仓与 Luckfox 无关，备选 FROM 没有用途（Q1）。
- 配置即代码：合并后作者在 Dashboard 把 environment.json location 指向 `.cursor/environment.json`，此后 Build 读仓库中的文件（Q7）。

### 3.2 环境镜像 `.cursor/Dockerfile`

自建 `ubuntu:24.04`，层的顺序为 apt 包、Docker、Tailscale、免密 sudo、`safe.directory`、`USER ubuntu`。除下列差异外，写法与注释的组织照搬参考仓。

- **FROM**：`ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391`（24.04.5，2026-12-14 的 index digest），与当前默认镜像的小版本相同。另外 6 个仓都用 24.04.4 的 digest（`4fbb8e6a…`）；新仓库没有要兼容的旧镜像，取当前版本能带上更新的安全补丁，代价是与它们的 FROM 不同。
- **apt 包组**：取舍只看该 digest 的 `dpkg`（92 个包，下列包均不在 FROM；A 类原有的 `procps` 已在 FROM，不重复），组名与顺序沿用参考仓。

| 组 | 包 | 用途 |
| --- | --- | --- |
| 基础工具 | `ca-certificates git sudo` | 同参考仓 |
| 平台引导 | `curl` | 平台安装 exec-daemon；下载 Docker、Tailscale 的公钥 |
| Python | `python3-venv` | 系统 Python 3.12 与 ensurepip，建 `.venv` |
| 检查工具 | `python3-markdown-it shellcheck` | 文档检查脚本；脚本的 ShellCheck |
| Docker 依赖 | `fuse-overlayfs iptables` | 官方写法要求（§2.5） |
| A 类 | `iproute2 jq` | `start.sh` 依赖 |
| B 类 | 同参考仓 15 个 | 诊断 CLI |
| C 类 | 同参考仓 9 个 | 通用 CLI |

- 去掉的组：参考仓的构建系统、ARM 交叉工具链、native 验证、32 位运行、preview 工具与 toolkit 运行库，都是 Rockchip 开发专用；本仓依赖都有预编译的 wheel，不需要编译器。
- **Docker 层**：按官方写法（§2.5），`docker-ce`、`docker-ce-cli` 锁定 28.5.2（Q5）。
  - 公钥用官方安装文档的 `.asc` 写法（`curl … -o /etc/apt/keyrings/docker.asc`，`signed-by` 指向它），省去 `gnupg`。
  - 带 `--no-install-recommends`，不装 rootless 附件。
  - `daemon.json`、iptables legacy 与 `docker` 组同官方写法；`ubuntu` 已有免密 sudo，加入 `docker` 组不增加权限。
- **Tailscale、免密 sudo、`safe.directory`、`USER ubuntu`**：与参考仓逐字相同。
- 不 `COPY` 仓库内容：平台自行检出代码；构建上下文沿用参考仓的 `..`（仓库根目录），根目录的 `.dockerignore`（§3.6）同样生效，只会让上下文更小。

### 3.3 `install.sh`

以 root 运行（`sudo -n -E`，`HOME` 保持 `/home/ubuntu`），四段依次执行，全部可重复执行。

1. **grilling 技能**：与参考仓逐字相同。
2. **sshd**：与参考仓逐字相同（安装 `openssh-server`，每个快照只轮换一次 host key）。
3. **Python**：以 `ubuntu` 身份在仓库根目录建 `.venv`（已存在则跳过），`.venv/bin/pip install -e ".[dev]"`。
   - 与 README「开发」的命令相同，路径相同，Agent 中的命令可以照搬 README 与 `tests/README.md`。
   - `install` 的结果对应 Build 时 `dev` 的提交；分支改了依赖时，Agent 自己重跑这条 `pip install`（根 `AGENTS.md` 写明）。
4. **一次性 InvenTree**：在 `/home/ubuntu/inventree-dev` 按 README「开发」准备实例，拉取镜像并初始化数据库，结果随快照保存（Q3）。
   - 守护进程没有运行时才拉起（`service docker start` 在已运行时返回 1），等 `docker info` 成功。
   - compose 文件、`.env`、`Caddyfile` 任一不存在，或 `.env` 的 `INVENTREE_TAG` 与脚本中的不符时，从 InvenTree 的 `1.7.6` 标签重新下载（增量 Build 在旧快照上重跑时，升级标签才会生效），`.env` 的改动与 README 相同（锁定 `INVENTREE_TAG=1.7.6`，写入开发用管理员账号）；三个文件属主改为 `ubuntu`。
   - `docker compose pull`，再 `docker compose run --rm inventree-server invoke update`（已初始化时只做空迁移）。
   - 守护进程是本脚本拉起的才 `docker compose down` 并停掉它（Build 时即是）；进程不进快照，`start` 再拉起。实例运行中重跑 `install.sh` 不会中断服务。
   - 这一段与 README「开发」的命令重复，`.cursor/AGENTS.md` 写明两处同步修改。

每次 Build 因此多出约 5 分钟（拉取约 2.0 GB 镜像与 `invoke update`，§2.4）；换来的是每个 Agent 开机即有一个与 Build 时一样干净的实例。

### 3.4 `start`：Docker、InvenTree 与远程接入

`environment.json` 的 `start` 依次以 `sudo -n -E bash` 运行 `.cursor/start-inventree.sh` 与 `.cursor/start.sh`，以 `;` 连接：前一个失败不阻止后一个（Q2）。

```mermaid
sequenceDiagram
    participant P as 平台
    participant I as start-inventree.sh
    participant S as start.sh
    P->>I: Agent 启动
    I->>I: 守护进程未运行时 service docker start，等 docker info
    I->>I: docker compose up -d --wait（约 1 分钟）
    I-->>P: 打印各容器状态（失败也继续）
    P->>S: 运行
    S->>S: Tailscale（缺 Secrets 时失败）
    S->>S: sshd
```

- **`start-inventree.sh`**：
  - 守护进程没有运行时才 `service docker start`（已运行时它返回 1），再等 `docker info` 成功，最多 60 秒；超时打印守护进程日志并退出 1。
  - 在 `/home/ubuntu/inventree-dev` 中 `docker compose up -d --wait`，等五个容器健康后打印 `docker compose ps`。
  - 可重复执行：Agent 被 fork 时 `start` 会在服务仍在运行时再跑一次，两条命令对运行中的服务都不做改动。
- **`start.sh`**：与参考仓相同，只改 `repo_slug`；Tailscale 节点名为 `cursor-agent-for-bom-ledger-<bcId 去掉 bc- 后的第一段>`。
- **退出码**：`start-user.status` 只反映最后一个脚本。两个脚本都在成功时打印一行 `…: complete`，以日志为准。
- **内存**：InvenTree 常驻约 1.3–1.9 GB（§2.4、PR1 spec §2.3）。

### 3.5 一次性 InvenTree 的约定

| 项 | 值 |
| --- | --- |
| 目录 | `/home/ubuntu/inventree-dev`，数据在其中的 `inventree-data/` |
| API 地址 | `http://localhost`（Caddy 80 端口） |
| 管理员 | `admin` / `dev-admin-pass`（与 README「开发」相同） |
| 令牌 | 带唯一的 `name` 请求 `/api/user/token/?name=<名字>`，命令见根 `AGENTS.md`「开发与测试」 |
| compose 网络 | `inventree_default`，容器内直连 `http://inventree-server:8000` |

- 管理员密码只用于本机的一次性实例，写进仓库没有风险；正式实例用 `invoke superuser`（`docs/deploy.md` §1）。
- 令牌带唯一的 `name`，因为不带时只有第一次返回令牌（§2.4）。
- 集成测试只能指向这个实例，绝不能指向 cn-tx-bj3-c9（`tests/README.md`「注意」）。
- 换成全新实例：`docker compose down` 后删除 `inventree-data/`，再执行 `invoke update` 与 `up -d`（README「开发」）。

### 3.6 `bom-ledger` 的运行镜像

仓库根目录新增 `Dockerfile` 与 `.dockerignore`，镜像只含 `bom-ledger` 及其运行依赖；本 PR 只在 Agent 中构建与验证，不发布（Q4）。

- **FROM**：`python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`（2026-12-14 的 index digest），与 PR1 spec Q8 一致，不装 uv。
- **安装**：只把 `pyproject.toml` 与 `src/` 复制到 `/tmp/build`，`pip install /tmp/build` 后删掉该目录（`PIP_NO_CACHE_DIR=1`，不留缓存）；依赖版本由 `pyproject.toml` 锁定，构建后端 hatchling 1.33.0 由 pip 的构建隔离下载。
- **运行**：非 root 用户，工作目录 `/work`，`ENTRYPOINT ["bom-ledger"]`。
- **`.dockerignore`**：白名单写法，只放行 `pyproject.toml` 与 `src/`。`.venv`、订单导出等不会进入构建上下文，导出含收货人（PR1 spec Q5）。
- **用法**：在订单导出所在目录运行，容器加入 InvenTree 的 compose 网络 `inventree_default`，直连 `http://inventree-server:8000`，令牌经环境变量传入；命令见 `docs/deploy.md` §5。
- 与 `.cursor/Dockerfile` 的区别：后者定义 Cloud Agent 的开发 VM，前者是 `bom-ledger` 的运行镜像，用途不同，分别定义（PR1 spec Q8）。

### 3.7 文档

- **根 `AGENTS.md`**（≤ 8,192 字节，与参考仓的上限相同）：
  - 「交互约定」「优先级」照搬参考仓。
  - 「项目」：InvenTree 是唯一的库存账；集成测试只能指向一次性实例；真实订单导出不进仓库。
  - 「开发与测试」：`.venv`、单元与集成测试的命令、一次性实例的地址与取令牌命令；分支改了依赖时重跑 `pip install`；脚本的 ShellCheck 与文档检查。
  - 「提交约定」「Cursor Cloud specific instructions」照搬参考仓，删去 fork 相关的两条（本仓不是 fork，`#N` 解析无歧义；`gh pr create` 不必加 `-R`）。
  - 去向表：改环境读 `.cursor/AGENTS.md`，写 spec 与 plan 读 `docs/superpowers/AGENTS.md`，测试读 `tests/README.md`。
- **`.cursor/AGENTS.md`**：当前活动、Docker 层、一次性 InvenTree（与 README「开发」同步修改）、生效条件（含本仓要手动指向 location）、grilling、用户与远程接入、规则缓存、验证方法、CI 暂无，结构照搬参考仓。
- **`README.md`**：
  - 开头的表中 `bom-ledger` 的部署一格改为指向运行镜像。
  - 「部署 → bom-ledger」加运行镜像的构建与用法；分发到服务器随 CI PR。
  - 「开发」加一句：Cloud Agent 中实例与 `.venv` 已就绪，见根 `AGENTS.md`。
- **`tests/README.md`**：取令牌改为带唯一 `name`（§2.4）；删去「云端 VM 上用 8000 端口」一条，改为指向根 `AGENTS.md`。
- **PR1 plan 附录 A.3**：纠正原文「云端 VM 里 Docker 的桥接网络不通」的说法，编号与标题不变（`docs/superpowers/AGENTS.md`「改写已有文档」）。
  - 开头先写结论：不通的是 compose 建的自定义网络，docker0 正常；原因是 legacy 表中默认存在的 `FORWARD DROP`（推断为平台写入）遇上 Docker 的 nft 后端；按官方写法切到 legacy 后，README「开发」的命令原样可用，Cloud Agent 环境的镜像已这样配置（本 spec §2.6）。
  - host 网络覆盖文件与其下的说明保留，改称「后端不能切换时的退路」；PR1 §6 的验证证据确实在这样的实例上得到，那一句不动。
  - PR1 plan §3「在 Cursor 云端 VM 上，一次性实例要改用 host 网络」一句随之改为同样的条件。
  - 只改事实，单独提交；改写后用 `compare-tokens.py` 核对没有漏掉信息。
- `docs/superpowers/AGENTS.md` 不改。

### 3.8 不做的事

- 不改 `src/` 与 `tests/` 下的代码。
- 不做 CI，不发布运行镜像，不在 cn-tx-bj3-c9 上部署。
- 不锁定 InvenTree 官方 compose 中 `postgres:17`、`redis:7-alpine`、`caddy:alpine` 的 digest：沿用官方文件，与正式部署一致（§6）。

## 4. 验证

V1–V4 在当前 VM 完成；V5、V6 用草稿 Build 与在其上启动的新 Agent 完成，都在合并前；`start` 的自动执行（§2.3）、远程接入与 V7 由作者在合并后核对。

| 编号 | 验证 | 方式 |
| --- | --- | --- |
| V1 | 静态检查 | 与参考仓比对；ShellCheck；JSON；文档检查；根 `AGENTS.md` 大小 |
| V2 | 环境镜像 | `docker build --check` 与 `docker build`；镜像内的用户、版本与包 |
| V3 | 运行镜像 | 构建；对一次性实例运行 `setup` 与 `import-orders` |
| V4 | 文档中的命令 | README、`tests/README.md`、根 `AGENTS.md` 中新增的命令逐条运行 |
| V5 | 草稿 Build | `trigger-environment-build`，配置与 `.cursor/environment.json` 相同，`refs` 指向本分支 |
| V6 | 新 Agent | 在 V5 的 Build 上启动，手动运行 `start` 命令后核对服务与全部测试 |
| V7 | 合并后 | location 指向仓库文件，首个正式 Build 与 Agent |

- **V1**：`start.sh` 与参考仓只差 `repo_slug`；`install.sh` 的前两段与参考仓逐字相同；Dockerfile 的 Tailscale 层及之后与参考仓逐字相同；ShellCheck 0 条（含 style 级）；`environment.json` 合法且符合官方 schema；文档检查 0 处。
- **V2**：默认用户 `ubuntu`，`sudo -n` 可用，在 `docker` 组；`python3` 为 3.12，`python3 -m venv` 可用；`docker` 28.5.2；`tailscale`、`shellcheck` 在；记录构建耗时与体积。
- **V3**：`bom-ledger --version` 为 0.1.0；以非 root 运行；加入 `inventree_default` 网络后 `setup` 输出四个 pk，`import-orders` 导入合成的订单明细；构建上下文中没有 `.venv`。
- **V5**：Build `SUCCEEDED`，`install.sh` 退出码 0，记录耗时；日志中拉取镜像与 `invoke update` 成功。
- **V6**：
  - 逐字运行 `environment.json` 的 `start` 命令，`start-inventree.sh` 打印 `complete`，`docker compose ps` 五个容器健康；`start.sh` 因当时 `TAILSCALE_AUTHKEY` 失效在 `tailscale up` 处失败，移到 V7 核对。
  - `.venv` 已就绪；按根 `AGENTS.md` 取令牌后全部测试通过。
- **V7**：saved environment 的 location 指向 `.cursor/environment.json`，首个正式 Build 成功；新 Agent 中 `start-user.log` 有两个 `complete`，V6 的其余检查通过；`TAILSCALE_AUTHKEY` 已由作者于 2026-12-15 更换，Tailscale 节点名为 `cursor-agent-for-bom-ledger-<…>`，tailnet SSH 成功、`root` 被拒（作者协助）。

## 5. 提交与 PR

- 分支 `cursor/cloudagent-env-953a`，PR 指向 `dev`，开发期为草稿；spec 与 plan 先推送，作者审阅并同意后实施。
- 提交按改动对象拆分：环境 Dockerfile、JSON 与脚本、运行镜像、两份 `AGENTS.md`、README 与 `tests/README.md`、PR1 plan 的补充说明、本 spec 与 plan，以 `git log` 为准。
- spec 与 plan 放在最后一个提交，开发期最先推送，最终用 rebase 移到末尾；修订以 fixup 并入对应提交。
- rebase 与 `--amend` 保留 author time，不用 `--reset-author`、`--ignore-date`、`--date`、`--committer-date-is-author-date`。
- 合并前审查：只读的审查子代理（`gemini-4-neon-high`，作者指定），1 轮全量加增量复审，直到某一轮没有 Critical 与 Important，结果见 plan §5.8。
- 合并前精简 plan，只保留未入库的内容。

## 6. 风险

- **Build 变慢**：每次 Build 拉取约 2.0 GB 镜像并初始化数据库，多出约 5 分钟；Docker Hub 限流或不可达时 Build 失败，Agent 继续用上一次成功的 Build。
- **嵌套的 Docker**：Docker 不用 legacy 后端时，legacy 表中默认存在的 `FORWARD DROP` 会让自定义网络不通（§2.6）。镜像中已切到 legacy，V6 实测可用；平台以后改变规则而不通时，退路是 PR1 plan 附录 A.3 的 host 网络覆盖文件，并改 API 地址（Q6）。
- **InvenTree 周边镜像不锁定**：`postgres:17`、`redis:7-alpine`、`caddy:alpine` 是会前移的标签，某次 Build 可能拉到新的小版本；与正式部署一致，出问题时再加 override 锁定。
- **Docker 版本落后于服务器**：环境用 28.5.2，服务器为 29.9.2；本环境只跑一次性实例与构建运行镜像，没有用到两者有差异的功能（Q5）。
- **常驻内存**：InvenTree 常驻约 1.3–1.9 GB，Agent 的 VM 内存有限时可能影响其他工作；需要时 `docker compose stop`。
- **环境沿用参考仓的既有设计**：Tailscale 注册密钥经命令行传入、同一快照派生的 Run 共用 SSH host key、出口节点与子网路由、sshd 监听 `0.0.0.0:22`、`safe.directory '*'`、Tailscale 公钥在线下载，都与另外 6 个仓相同；要改就跨仓一起改（参考仓 spec §6）。
- **共用的 Secrets 失效**：`TAILSCALE_AUTHKEY` 与另外 6 个仓共用，失效时各仓的远程接入一起不可用（V6 中实测已失效，作者已于 2026-12-15 更换）；`start` 拆成两个脚本后，InvenTree 与测试不受影响（Q2）。
- **合并前不要改 saved environment**：location 指向的文件在 `dev` 上还不存在时，Build 会失败。

## 7. 后续

```mermaid
flowchart LR
    P2["本 PR<br/>Cloud Agent 环境 + 运行镜像"] --> P3["CI<br/>测试 + 发布运行镜像到 GHCR"]
    P3 --> D["服务器上以容器运行 bom-ledger"]
    P3 --> P4["BOM 导入与等效料"]
```

- **CI PR**：GitHub Actions 中复用本 PR 的一次性实例写法跑全部测试；构建运行镜像并推到 GHCR（私有包），服务器 `docker login` 后拉取（Q4）。
- 其余顺序不变：BOM 导入与等效料、项目预留与取料、完工扣减、Jira 写回、腾讯文档读写（PR1 spec §3.5）。
- **V7**：合并后由作者核对，结果记入下一个 PR。

## 8. QA（grilling 记录）

只记录设计决策与约束澄清。每条先写结论，再按决定点列出备选、理由与代价；「答」是作者回答经润色后的版本。

**Q1. 环境底座**

结论：A——自建 `ubuntu:24.04` 的 `.cursor/Dockerfile`，只保留一份（§3.2）。

- **备选**（术语见 §2.3）：
  - A：自建 Dockerfile，系统软件（Docker、Tailscale、apt 包）写在 Dockerfile 中。
  - B：默认镜像 + `baseInstall`，系统软件写在 `baseInstall` 脚本中；默认镜像已带 Docker 与 Python 3.12。
  - C：默认镜像 + `install`，系统软件也写进每次 Build 都运行的 `install`。
- 三者的 `install` 与 `start` 相同（Python 依赖、InvenTree、远程接入），区别只在系统软件放在哪一层。

| | A | B | C |
| --- | --- | --- | --- |
| 版本可锁定 | 能 | 底座不能 | 底座不能 |
| 本地复现 | `docker build` | 不能 | 不能 |
| 与 6 个参考仓 | 同构 | 不同 | 不同 |
| 平台支持 | 正式 | beta | 正式 |

- **推荐 A**：本仓最依赖 Docker 与一次性 InvenTree，A 能把 Docker 版本连同系统一起锁定，出问题时可以在本地复现，且与另外 6 个仓的维护方式一致。
- **代价**：要自己维护 Docker 的安装层；改 Dockerfile 后 Build 要重建镜像。
- **B 的代价**：`baseInstall` 处于 beta、逐步开放；默认镜像变化时环境随之变化，仓库里没有可追溯的改动。官方把 B 列为大多数场景的推荐，但本仓 Tailscale、sshd、诊断工具这几层两种方案都要写，「脚本少」体现不明显。
- **C 的代价**：系统级 apt 安装每次 Build 都重复执行，系统层与仓库层混在一个脚本里。
- **只保留一份**：参考仓的 `Dockerfile.luckfox_pico` 是 Luckfox 开发的备选，本仓用不到。
- **追问：三者的区别，`baseInstall` 与 `install` 各指什么**：见 §2.3 与上表。
- **答**：选 A。

**Q2. 远程接入**

结论：沿用 Tailscale + sshd，`start.sh` 与参考仓相同；Docker 与 InvenTree 由另一个脚本先拉起，与 Tailscale 互不影响（§3.4）。

- **备选**：沿用；或不要远程接入，`start` 只管 Docker 与 InvenTree。
- **推荐沿用**：Secrets（`TAILSCALE_AUTHKEY`、`SSH_AUTHORIZED_KEYS`）与另外 6 个仓共用，已注入本 VM；节点名规则、SSH 接入方式一致。
- **与参考仓的不同**：参考仓的 `start` 只有远程接入；本仓的 `start` 还要拉起开发必需的服务，所以拆成两个脚本，以 `;` 连接，缺 Secrets 时 Tailscale 失败不影响 InvenTree。
- **答**：按推荐。

**Q3. 一次性 InvenTree 的生命周期**

结论：A——`install` 在 Build 时预拉镜像并初始化数据库，`start` 在每次 Agent 启动时自动 `up`（§3.3、§3.4）。

- **备选**：
  - A：Build 时预拉并初始化，每次启动自动 `up`。
  - B：Build 时预拉并初始化，`start` 只起 Docker，需要时由 Agent 运行脚本 `up`。
  - C：都不预备，按需拉取与初始化，每次约 4 分钟。
- **推荐 A**：集成测试是每次改动都要跑的检查；每个 Agent 拿到的都是 Build 时的干净实例，不必清理上一个 Agent 留下的数据。
- **代价**：常驻约 1.3–1.9 GB 内存；每次 Build 多约 5 分钟（§2.4）。
- **答**：按推荐 A。

**Q4. 运行镜像的分发与运行**

结论：C——本 PR 只提供运行镜像的 Dockerfile 并在 Agent 中验证，分发留给 CI PR 推到 GHCR（§3.6、§7）。

- **备选**：
  - A：服务器上 `git clone` 后 `docker build`；仓库私有，服务器要配只读 deploy key。
  - B：在作者的 Ubuntu 上构建，`docker save | ssh cn-tx-bj3-c9 docker load`，服务器不需要仓库凭据。
  - C：本 PR 只给 Dockerfile 并验证；CI PR 推到 GHCR 私有包，服务器 `docker login` 后拉取。
- 三者的运行方式相同：容器加入 InvenTree 的 compose 网络直连 `inventree-server:8000`，令牌不经公网；订单导出先 `scp` 到服务器。
- **执行者推荐 B**：服务器上不放任何 GitHub 凭据，镜像约 200 MB，经 SSH 传输可以接受。
- **答**：选 C，分发与 CI 一起做。
- **代价**：合并后到 CI PR 之间，服务器上仍不能运行 `bom-ledger`，照旧在作者的 Ubuntu 上运行（README「部署」）。

**Q5. Docker 的版本**

结论：`docker-ce`、`docker-ce-cli` 锁定 28.5.2，其余 Docker 包不锁定，照官方 Dockerfile 写法（§2.5、§3.2）。

- **备选**：
  - A：锁定 28.5.2，与官方写法、默认镜像相同。
  - B：锁定服务器的 29.9.2。
  - C：不锁定，像 Tailscale 一样装最新。
- **推荐 A**：28.5.2 是官方为 Cloud Agent 给出、默认镜像在用的版本，本 VM 上实测可用（§2.4）；另外 6 个仓临时安装 Docker 时也都锁定它（§2.5）。29.x 在 Cloud Agent 中没有官方示例，在作者的仓库中只用于构建镜像，没有跑过容器间通信的服务。
- **代价**：与服务器差一个大版本（§6）；升级时改 Dockerfile 中的 `DOCKER_VERSION`，在草稿 Build 中验证。
- **追问：其他仓是否也装了 Docker，版本是多少**：都没有写进 Dockerfile，临时安装时都是 28.5.2，详见 §2.5。
- **答**：按推荐 A。

**Q6. 一次性实例的网络**

结论：用 compose 默认的桥接网络，README「开发」的命令不改；镜像中 iptables 切到 legacy（§3.2，V6 实测可用），不通时的退路是 PR1 plan 附录 A.3 的 host 网络覆盖文件。

- **依据**：本 VM 上桥接网络可用，全部测试通过（§2.4）；两台 VM 的对照确认，legacy 表的 `FORWARD DROP` 与 Docker 的 nft 后端同时存在时自定义网络不通，legacy 后端下正常；PR1 记录的那次没有留下报错，推断同因（§2.6）。
- **备选**：沿用 PR1 的 host 网络覆盖文件。代价：与 README、正式部署的网络不同，API 地址变为 `http://localhost:8000`，界面要经 8080 端口。
- **推荐桥接**：开发、Cloud Agent 与部署用同一套 compose 写法，文档只有一种地址。
- **追问：PR1 的写法能否纠正**：能。PR1 plan 附录 A.3 改为先写准确的现象与原因（自定义网络不通、docker0 正常；Docker 用 legacy 后端时正常），host 网络覆盖文件保留为后端不能切换时的退路；`tests/README.md` 中「云端 VM 用 8000 端口」一条随之改写（§3.7）。
- **答**：按推荐，用桥接网络。

**Q7. 环境配置放在哪里**

结论：配置即代码，放在 `.cursor/environment.json`；合并后作者在 Dashboard 把 location 指向它（§2.3、§3.1）。

- **备选**：
  - A：配置即代码，与另外 6 个仓相同。
  - B：保持 Dashboard 中的配置（DB 管理），由执行者经 `propose-environment-json` 提交，作者点 Save。
- **推荐 A**：配置随代码评审与版本管理；分支上的改动能用草稿 Build 验证。
- **代价**：本仓已有自动建的空配置，平台不会自动指向仓库文件，要作者手动改一次 location。
- **答**：按推荐 A。

**Q8. `install.sh` 中版本号与实例目录的写法**

结论：`inventree_tag`、`inventree_dir` 保持小写的脚本变量，不 `export`；版本号留在 `install.sh` 中，不改为由环境变量提供。

- **备选**：
  - A：保持小写，与同一文件的 `hostkey_stamp`、`start.sh` 的 `repo_slug` 一致。
  - B：小写加 `readonly`，表达这是常量，误改时 bash 报错。
  - C：大写加 `readonly`，即 [Google Shell Style Guide](https://google.github.io/styleguide/shellguide.html#constants-environment-variables-and-readonly-variables) 的常量写法。
  - D：大写并 `export`，与同一文件的 `DEBIAN_FRONTEND` 形式相同。
  - E：版本号由环境变量（Secrets）提供。
- **不 `export`**：两个变量只有脚本自己用。`export` 的 `INVENTREE_TAG` 会在 compose 替换 `docker-compose.yml` 中的 `${INVENTREE_TAG:-stable}` 时盖过 `.env` 的值，以后只改 `.env` 不会生效。`DEBIAN_FRONTEND` 要 `export`，是因为读它的是 `apt-get` 调起的 dpkg 与安装脚本。
- **不用大写**：`install.sh` 前两段与 `start.sh` 从参考仓逐字复制，脚本常量都是小写，改动会破坏逐字比对；大写的 `INVENTREE_*` 又与 InvenTree 自己的配置变量同名空间，容易被误认为外部注入或传给容器的变量。
- **不由环境变量提供**：`environment.json` 没有环境变量字段，只能放进 Secrets。那样升级不经 PR 评审，草稿 Build 不能用分支验证新版本，git 中也查不到某个 Build 用的版本；README 两处的 1.7.6 仍要同步改。
- **执行者推荐 B**。
- **答**：选 A，保持现状。

**Q9. 一次性实例的目录**

结论：保持 `/home/ubuntu/inventree-dev`。

- **备选**：改为 `/home/ubuntu/inventree`。
- **理由**：
  - 与 README「开发」相同，`install.sh` 照搬那一节，Agent 与人看到的是同一个路径。
  - `-dev` 与 `docs/deploy.md` 在服务器上用的 `~/inventree` 区分开，提示这是集成测试会写入的一次性实例。
  - 容器名与网络名由 `.env` 的 `COMPOSE_PROJECT_NAME=inventree` 决定（网络为 `inventree_default`），与目录名无关，改名没有功能上的收益。
- **改名的代价**：两个脚本、`.cursor/AGENTS.md`、README「开发」、spec 与 plan 这 6 个文件中的多处要改，并重做一次草稿 Build。
- **答**：按推荐，保持。
