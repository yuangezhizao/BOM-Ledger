# BOM-Ledger — GitHub Actions CI 设计规格

- **日期**：2026-12-16
- **状态**：已合并（PR [#3](https://github.com/yuangezhizao/BOM-Ledger/pull/3)，合并提交 `2992088`）；Q1–Q13 均已定，V1、V2、V4–V6 已通过（plan §5）；V3 的本机试跑与作者触发的草稿 Build 已通过，新 Agent 中的核对暂缓；合并前审查的结果与不采纳见 plan §5.5；V7 待作者核对（plan Task 12）
- **分支**：`pi/github-actions-ci`，起点 `origin/dev` `16ae25b`（PR [#2](https://github.com/yuangezhizao/BOM-Ledger/pull/2) 合入），PR [#3](https://github.com/yuangezhizao/BOM-Ledger/pull/3)，开发期为草稿
- **范围来源**：
  - PR1 spec [`2026-11-30-lcsc-order-import-design.md`](2026-11-30-lcsc-order-import-design.md) §3.5 后续 PR 的第 2 项「GitHub Actions CI」。
  - PR2 spec [`2026-12-14-bom-ledger-cloudagent-env-design.md`](2026-12-14-bom-ledger-cloudagent-env-design.md) §7 与 Q4：CI 中复用一次性实例的写法跑全部测试；运行镜像推到 GHCR，供服务器拉取。Q4 在仓库私有时定为私有包，仓库公开后改为公开包（Q8）。
  - 作者指定的参考：luckfox-pico 仓 PR [#2](https://github.com/yuangezhizao/luckfox-pico/pull/2)、lvgl 仓 PR [#4](https://github.com/yuangezhizao/luckfox_pico_lvgl_example/pull/4)、[#12](https://github.com/yuangezhizao/luckfox_pico_lvgl_example/pull/12)、[#16](https://github.com/yuangezhizao/luckfox_pico_lvgl_example/pull/16)、rkmpi 仓 PR [#2](https://github.com/yuangezhizao/luckfox_pico_rkmpi_example/pull/2)、rknn 例程仓 PR [#2](https://github.com/yuangezhizao/luckfox_pico_rknn_example/pull/2)、toolkit 仓 PR [#2](https://github.com/yuangezhizao/rknn-toolkit2/pull/2)、rknn_model_zoo 仓 PR [#2](https://github.com/yuangezhizao/rknn_model_zoo/pull/2)，优先参考最新的 rknn_model_zoo 仓 PR #2（2026-12-15 合入）。
- **参考实现**：rknn_model_zoo 仓 [`dev` `2e5aeea`](https://github.com/yuangezhizao/rknn_model_zoo/tree/2e5aeea1415d8edce552881c2868316a25923e18)（PR #2 合入）的 `.github/` 与 `tests/tools/docs/`，下称参考仓；其设计与取舍见该仓 CI spec [`2026-12-15-rknn-model-zoo-github-actions-ci-design.md`](https://github.com/yuangezhizao/rknn_model_zoo/blob/2e5aeea1415d8edce552881c2868316a25923e18/docs/superpowers/specs/2026-12-15-rknn-model-zoo-github-actions-ci-design.md)，下称参考 CI spec。
- **关联计划**：[`../plans/2026-12-16-bom-ledger-github-actions-ci.md`](../plans/2026-12-16-bom-ledger-github-actions-ci.md)

---

## 1. 概述与目标

PR2 让 Cloud Agent 开机即可跑全部测试，并提供了 `bom-ledger` 的运行镜像，但本仓还没有 CI，因此：

- 90 个测试（单元 85、集成 5）只在 Agent 或本机手动运行，PR 合并前没有自动检查。
- 运行镜像只在 Agent 中构建过，没有分发渠道；服务器上仍不能运行 `bom-ledger`（PR2 spec Q4 的代价）。
- 文档检查要临时克隆 toolkit 仓的脚本；根 `AGENTS.md` 的 8 KiB 预算与 ShellCheck 0 条只是文字约定。
- `.cursor/Dockerfile` 能否重建只有在下一次 Environment Build 时才知道。

目标：

1. **测试**：每个指向 `dev` 的 PR、`dev` 的推送与每月一次，在 runner 上起一次性 InvenTree 1.7.6，运行全部测试，集成测试不能被静默跳过（§3.3）。
2. **一次性实例的共用脚本**：准备实例的命令抽成 `scripts/inventree-dev.sh`，README「开发」、`.cursor/install.sh` 与 CI 共用（§3.4、Q2）。
3. **运行镜像**：在同一实例上冒烟；`dev` 推送后发布到 GHCR 并签名，供服务器拉取（§3.5）。
4. **检查**：ShellCheck、文档检查（脚本入库）、根 `AGENTS.md` 体积检查、`.cursor/Dockerfile` 的构建检查（§3.6–§3.9）。
5. **说明**：新增 `.github/AGENTS.md`，更新三份 `AGENTS.md`、README 与 `tests/README.md`（§3.10）。

前提：作者已在开发开始前（2026-12-16）把仓库改为公开（Q9），签名与 runner 的规格都以此为准。

**不在本规格范围**：

- 自动部署到 cn-tx-bj3-c9（Q7）。
- ruff、mypy 等新增的代码检查；Dependabot。
- Python 多版本矩阵：PR1 spec Q8 只用 3.12。
- 版本号、Git 标签与 Release；改动 `src/` 与现有测试。
- 锁定间接依赖（§2.6）。

## 2. 背景

### 2.1 本仓现状（2026-12-16）

| 方面 | 现状 |
| --- | --- |
| 仓库 | 公开（作者于 2026-12-16 开发开始前由私有改为公开，Q9），非 fork，默认分支 `dev`；workflow 为 0 个，Actions 已启用 |
| 测试 | `pytest --collect-only` 共 90 个，`-m integration` 5 个；Agent 中全部测试约 7 秒（PR2 spec §2.4） |
| shell 脚本 | `git ls-files '*.sh'` 共 3 个：`.cursor/install.sh`、`.cursor/start.sh`、`.cursor/start-inventree.sh`，都是本仓的 |
| 一次性实例的写法 | README「开发」与 `.cursor/install.sh` 两处，`.cursor/AGENTS.md` 要求同步修改 |
| 运行镜像 | 根目录 `Dockerfile`（`python:3.12-slim` 锁 digest）与白名单 `.dockerignore`；README「运行镜像」写明发布随 CI PR 补充 |
| 文档检查 | 参考仓的 `check-headings.py` 检查本仓 4 个文件，0 处；`check-samples.sh` 的 `mk` 样例要替换的原文在本仓 PR1 的 spec 与 plan 中都存在（§3.7） |
| 根 `AGENTS.md` | 6,031 字节，预算 8 KiB |

### 2.2 参考仓的 CI

6 个参考仓都是公开仓库，`dev` 上的 workflow：

| 仓库（`dev`） | workflow | 主要 job |
| --- | --- | --- |
| [luckfox-pico](https://github.com/yuangezhizao/luckfox-pico)（[`665c7f1`](https://github.com/yuangezhizao/luckfox-pico/tree/665c7f10a132718ea2b9cb5fa25670c5197c9aba)） | [`build-luckfox-pico-firmware.yml`](https://github.com/yuangezhizao/luckfox-pico/blob/665c7f10a132718ea2b9cb5fa25670c5197c9aba/.github/workflows/build-luckfox-pico-firmware.yml) | `build-image`、固件编译（`actions/cache` 缓存 buildroot 下载） |
| [luckfox_pico_lvgl_example](https://github.com/yuangezhizao/luckfox_pico_lvgl_example)（[`11497f3`](https://github.com/yuangezhizao/luckfox_pico_lvgl_example/tree/11497f3d57d1e74eeade30a07e79a19c0f7f2369)） | [`build-luckfox-lvgl-demo.yml`](https://github.com/yuangezhizao/luckfox_pico_lvgl_example/blob/11497f3d57d1e74eeade30a07e79a19c0f7f2369/.github/workflows/build-luckfox-lvgl-demo.yml)、[`agents-md-size.yml`](https://github.com/yuangezhizao/luckfox_pico_lvgl_example/blob/11497f3d57d1e74eeade30a07e79a19c0f7f2369/.github/workflows/agents-md-size.yml) | `build-image`、demo 编译 |
| [luckfox_pico_rkmpi_example](https://github.com/yuangezhizao/luckfox_pico_rkmpi_example)（[`cf2a0db`](https://github.com/yuangezhizao/luckfox_pico_rkmpi_example/tree/cf2a0dbb99416858454bef9f9108a028362e75d9)） | [`build-luckfox-rkmpi-example.yml`](https://github.com/yuangezhizao/luckfox_pico_rkmpi_example/blob/cf2a0dbb99416858454bef9f9108a028362e75d9/.github/workflows/build-luckfox-rkmpi-example.yml)、[`agents-md-size.yml`](https://github.com/yuangezhizao/luckfox_pico_rkmpi_example/blob/cf2a0dbb99416858454bef9f9108a028362e75d9/.github/workflows/agents-md-size.yml) | `build-image`、例程编译 |
| [luckfox_pico_rknn_example](https://github.com/yuangezhizao/luckfox_pico_rknn_example)（[`2bd2737`](https://github.com/yuangezhizao/luckfox_pico_rknn_example/tree/2bd2737c0d6b4694384385b72b34adf45cd560ba)） | [`build-luckfox-rknn-example.yml`](https://github.com/yuangezhizao/luckfox_pico_rknn_example/blob/2bd2737c0d6b4694384385b72b34adf45cd560ba/.github/workflows/build-luckfox-rknn-example.yml)、[`agents-md-size.yml`](https://github.com/yuangezhizao/luckfox_pico_rknn_example/blob/2bd2737c0d6b4694384385b72b34adf45cd560ba/.github/workflows/agents-md-size.yml) | `build-image`、例程编译 |
| [rknn-toolkit2](https://github.com/yuangezhizao/rknn-toolkit2)（[`cd8463e`](https://github.com/yuangezhizao/rknn-toolkit2/tree/cd8463ed64a8b3046a2af366097d11342cf821e3)） | [`rknn-toolkit2-ci.yml`](https://github.com/yuangezhizao/rknn-toolkit2/blob/cd8463ed64a8b3046a2af366097d11342cf821e3/.github/workflows/rknn-toolkit2-ci.yml)、[`agents-md-size.yml`](https://github.com/yuangezhizao/rknn-toolkit2/blob/cd8463ed64a8b3046a2af366097d11342cf821e3/.github/workflows/agents-md-size.yml) | `build-image`、示例运行、交叉编译、`shellcheck`、`doc-check` |
| [rknn_model_zoo](https://github.com/yuangezhizao/rknn_model_zoo)（[`2e5aeea`](https://github.com/yuangezhizao/rknn_model_zoo/tree/2e5aeea1415d8edce552881c2868316a25923e18)） | [`rknn-model-zoo-ci.yml`](https://github.com/yuangezhizao/rknn_model_zoo/blob/2e5aeea1415d8edce552881c2868316a25923e18/.github/workflows/rknn-model-zoo-ci.yml)、[`agents-md-size.yml`](https://github.com/yuangezhizao/rknn_model_zoo/blob/2e5aeea1415d8edce552881c2868316a25923e18/.github/workflows/agents-md-size.yml) | `build-image`、模型转换、demo 编译、`shellcheck`、`doc-check` |

共同的主干是 `build-image`：以 `.cursor/Dockerfile` 构建 GHCR 上的 CI 镜像，tag 为该文件的内容哈希；只在 `dev` 上构建并签名（`actions/attest`），PR 上先用 `gh attestation verify` 核对签名来自 `dev` 再复用（dest-lock），其余 job 在该镜像的容器中运行；每月 1 日无缓存重建。各仓都没有单独检查 `.cursor/Dockerfile` 的 workflow，`build-image` 顺带检查了它。

CI 镜像的使用者（2026-12-16 核对各仓的 `.cursor/` 与 workflow）：

- **toolkit 仓的 CI 镜像有下游**：rknn_model_zoo 仓的两份 Dockerfile 按 digest `COPY --from` 它，升级 digest 时手动 `gh attestation verify`（该仓 `.cursor/Dockerfile` 的注释）。
- **另外 5 个仓的 CI 镜像没有下游**，只给本仓 CI 的容器 job 用；Cloud Agent 都从 Dockerfile 直接构建，不拉 GHCR。签名在这些仓中只保护一件事：PR 复用的、可被覆盖的同名 tag 确实出自 `dev`。
- 用 CI 镜像的原因：toolkit 与交叉工具链装起来很久，镜像让 CI 与 Cloud Agent 用同一个环境。

### 2.3 本仓与参考仓的差异

本仓是 Python 加 InvenTree，runner 自带 Python 3.12.3 与 Docker（§2.4），不需要 CI 镜像（Q1）；要签名的是有下游的运行镜像。

| 方面 | 参考仓 | 本仓 |
| --- | --- | --- |
| 推到 GHCR 的镜像 | `.cursor/Dockerfile` 构建的 CI 镜像 | 根目录 `Dockerfile` 构建的运行镜像 |
| 镜像的下游 | 只有 toolkit 仓的有（rknn_model_zoo） | 服务器 |
| tag | Dockerfile 的内容哈希 | `dev` 与 `sha-<7 位>`（Q3） |
| 签名 | CI 镜像：attest + dest-lock | 运行镜像：attest；不复用镜像，不需要 dest-lock（Q1） |
| job 在哪运行 | CI 镜像的容器中 | runner 上 |
| 测试 | 转换模型、交叉编译，没有 pytest | pytest 加一次性 InvenTree，核对集成测试没被跳过 |
| 产物 | 固件、demo、模型打包成 artifact | 运行镜像，不上传 artifact |
| 定时运行 | 无缓存重建 CI 镜像并运行全部 job | `test` 每月运行、不重建运行镜像（FROM 锁定 digest、不装 apt 包，Q5）；`.cursor/Dockerfile` 每月无缓存构建一次（Q6） |
| GHCR 包 | 公开 | 公开，服务器匿名拉取（Q8） |
| `doc-check` | CI 镜像中，改 Dockerfile 的 PR 上被跳过 | runner 上，不会被跳过 |
| PR 的最终形态 | `build-image` 在合并前必然失败（GHCR 中还没有 `dev` 签名的镜像） | 全部通过 |
| `.cursor/Dockerfile` 的检查 | `build-image` 顺带 | 单独的 `cloud-env-image.yml`（Q6） |
| 部署 | 无 | 无，作者手动拉取（Q7） |

逐文件的处理：

| 参考仓文件 | 本仓处理 |
| --- | --- |
| `.github/workflows/rknn-model-zoo-ci.yml` | 改为 `bom-ledger-ci.yml`，job 换成 `test`、`publish-image`、`shellcheck`、`doc-check`（§3.2–§3.7） |
| `.github/workflows/agents-md-size.yml` | 照搬，预算 8 KiB（与有体积检查的另外 4 个仓相同） |
| `.github/AGENTS.md` | 结构照搬，内容按本仓改写 |
| `tests/tools/docs/check-headings.py`、`compare-tokens.py` | 逐字复制 |
| `tests/tools/docs/check-samples.sh` | `S1130`、`P1130` 改指本仓 PR1 的 spec 与 plan，变量名、样例写法与个数不变（§3.7） |
| — | 新增 `cloud-env-image.yml`（§3.9、Q6）与 `scripts/inventree-dev.sh`（§3.4、Q2） |

### 2.4 公开仓库的 Actions、GHCR 与 runner

- **runner**：公开仓库的 `ubuntu-24.04` 为 4 vCPU、16 GB 内存、14 GB SSD，私有仓库为 2 vCPU、8 GB（[GitHub-hosted runners reference](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)）。一次性 InvenTree 常驻约 1.3–1.9 GB（PR2 spec §3.4）。
- **runner 镜像**：`20261129.29.1` 带 Python 3.12.3、Pip 24.0、Docker 28.0.4、Docker Compose 2.38.2、ShellCheck 0.9.0（[runner-images](https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2404-Readme.md)）；`python3-venv`、`python3-markdown-it` 未列出：前者 V5 中实测可用，后者由 `doc-check` 用 apt 安装（plan §5.3）。
- **计费**：公开仓库的标准 runner 免费；私有仓库从每月 12 美元（Free）或 18 美元（Pro）的额度中扣，Linux 2 核每分钟 0.006 美元（[GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)、[Product usage included](https://docs.github.com/en/billing/reference/product-usage-included)）。
- **签名**：Free、Pro、Team 计划只在公开仓库提供 artifact attestation（[Using artifact attestations](https://docs.github.com/en/enterprise-cloud@latest/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations)）。公开仓库用 Sigstore 的公共实例，签名写入公开可读、不可修改的透明日志，其中有仓库名、workflow 与提交（[Artifact attestations](https://docs.github.com/en/actions/concepts/security/artifact-attestations)）。
- **GHCR**：
  - 包只继承仓库的访问权限、不继承可见性：仓库改为公开后，已有的私有包仍是私有（[Configuring a package's access control](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility)）。
  - 新建的包：本仓公开后由 CI 首次推送创建的 `bom-ledger` 为公开，匿名即可拉取（2026-12-16 V5 实测，plan §5.3），与 rknn_model_zoo 仓 CI spec Q8 记录的现象相同；改为私有要在包的设置页操作。
  - 镜像带 `org.opencontainers.image.source` 标签、首次推送时即与仓库关联；公开包匿名即可拉取，私有包要用 classic PAT（`read:packages` 范围），GitHub Packages 不接受 fine-grained PAT（[Working with the Container registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)）。
  - 计费：公开包免费。私有包有每月的额度（Free 计划存储 500 MB、流量 1 GB，Pro 计划 2 GB、10 GB，存储与 Actions 的 artifact 共用），但容器镜像的存储与流量目前单独免费，收费前至少提前一个月通知；Actions 用 `GITHUB_TOKEN` 拉取不计流量（[GitHub Packages billing](https://docs.github.com/en/billing/concepts/product-billing/github-packages)）。2026-11 有人质疑私有容器镜像在计费，GitHub 文档团队答复 ghcr.io 的存储不在 `actions_storage` 计费项中（[github/docs#46909](https://github.com/github/docs/issues/46909)）。
  - 本仓运行镜像每个版本压缩后 49.1 MB（9 层，V5 实测）。
- **Docker Hub 限流**：GitHub 托管的 runner 拉取公开镜像不受限流（[Actions limits](https://docs.github.com/en/actions/reference/limits)）；InvenTree 的 5 个镜像都在 Docker Hub。
- **定时任务**：公开仓库 60 天没有活动时，定时 workflow 自动停用（[Disabling and enabling a workflow](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)）。

### 2.5 公开后可见的内容

公开后，Actions 的历史与日志也对所有人可见（[Setting repository visibility](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility)）。作者改为公开前（2026-12-16）扫描全部历史与两个 PR：

- **git 历史**：Initial commit `d052f01` 的作者邮箱是 `root@yuangezhizao.cn`；其余提交为 `cursoragent@cursor.com` 与 noreply 地址。
- **部署方式**：README 写明 InvenTree 用「公网 IP + 非标准端口、HTTP 明文」访问、防火墙按来源 IP 放行，以及服务器名与到期日；没有写具体的 IP 与端口。
- **PR**：PR1 的 17 条、PR2 的 8 条评论与正文（含 Cursor 的链接）。
- **没有问题的**：历史中没有手机号、令牌、私钥与真实订单文件；唯一的密码 `dev-admin-pass` 只用于一次性实例（PR2 spec §3.5）。

### 2.6 运行镜像与 `.venv` 的差异

测试用的 `.venv` 与运行镜像装的是同一份代码，安装方式与运行条件不同，pytest 全部通过不能说明运行镜像可用：

| 方面 | `.venv`（测试） | 运行镜像 |
| --- | --- | --- |
| 安装方式 | `pip install -e ".[dev]"`，editable | `pip install /tmp/build`，先用 hatchling 1.33.0 构建 wheel 再安装 |
| 代码来源 | `.pth` 把工作区的 `src/` 加进 `sys.path` | wheel 中的文件 |
| 能 import 的文件 | `src/` 下的任何文件 | 只有 `[tool.hatch.build.targets.wheel]` 打进 wheel 的 |
| Python | Ubuntu 24.04 的系统 Python 3.12.3（带 Debian 补丁） | 官方 CPython 3.12.16，Debian 13 |
| pip | 24.0 | 25.0.1 |
| 依赖 | 带 pytest、xlwt | 只有运行依赖 |
| 间接依赖 | 不锁定，取安装那天的版本 | 不锁定，取构建那天的版本 |
| 命令入口 | 测试用 `CliRunner` 在进程内调用 `main` | `[project.scripts]` 生成的 `bom-ledger` |
| 运行身份 | 当前用户 | uid 1000，工作目录 `/work`，导出以只读方式挂载 |
| 连接 InvenTree | `http://localhost`，经 Caddy | `inventree_default` 网络中直连 `http://inventree-server:8000` |
| 令牌 | shell 的环境变量 | `docker run -e` |

- 打包漏文件、入口写错、slim 镜像缺东西、容器网络中的地址不对，只有对运行镜像冒烟才能发现（Q4）。
- 间接依赖（如 urllib3、certifi）在两处可能是不同的版本；锁定它们要引入锁文件，不在本 PR 范围。

### 2.7 CI 中的一次性 InvenTree

按 README「开发」：从 InvenTree `1.7.6` 标签下载 `docker-compose.yml`、`.env`、`Caddyfile`，`.env` 锁定 `INVENTREE_TAG=1.7.6` 并写入开发用管理员账号，`invoke update` 初始化数据库，`up -d --wait` 等五个容器健康，再带唯一的 `name` 取令牌。

- 8 核的 Agent 上首次 `invoke update` 4 分 11 秒（含拉取约 2.0 GB 镜像），`up -d` 17 秒（PR2 spec §2.4）；4 核 runner 上准备实例共 5 分 40 秒（plan §5.3）。
- Cloud Agent 中自定义网络不通的问题出在平台写入的 `FORWARD DROP`（PR2 spec §2.6），runner 上没有这条规则，compose 默认的桥接网络可以直接使用（plan §5.3）。
- 集成测试在缺环境变量时 skipped（`tests/integration/conftest.py`）。CI 中要核对 skipped 为 0，否则实例没起来也会显示通过（§3.3）。

## 3. 设计（以 §8 QA 结论为准）

### 3.1 新增与修改的文件

| 文件 | 新增 / 修改 | 说明 |
| --- | --- | --- |
| `.github/workflows/bom-ledger-ci.yml` | 新增 | 主 workflow：`test`、`publish-image`、`shellcheck`、`doc-check`（§3.2–§3.7） |
| `.github/workflows/agents-md-size.yml` | 新增 | §3.8 |
| `.github/workflows/cloud-env-image.yml` | 新增 | §3.9 |
| `.github/AGENTS.md` | 新增 | 改 workflow、排查 CI 时要知道的事（§3.10） |
| `scripts/inventree-dev.sh` | 新增 | 准备一次性实例（§3.4） |
| `.cursor/install.sh` | 修改 | InvenTree 一段改为调用 `scripts/inventree-dev.sh`（§3.4） |
| `tests/tools/docs/` 下三个脚本 | 新增，可执行位 | §3.7 |
| 三份 `AGENTS.md`、README、`tests/README.md` | 修改 | §3.10 |
| 本 spec 与 plan | 新增 | PR 的最后一个提交 |

不改 `src/`、现有测试与两份 Dockerfile。

### 3.2 workflow 结构与触发

```mermaid
flowchart LR
  subgraph W["bom-ledger-ci.yml"]
    T["🧪 test<br/>一次性 InvenTree · 全部测试<br/>运行镜像构建与冒烟"] -->|仅 dev| P["🐳 publish-image<br/>推送 GHCR · attest"]
    SC["🐚 shellcheck"]
    DC["📝 doc-check"]
  end
  subgraph S["agents-md-size.yml"]
    AS["📏 根 AGENTS.md 体积"]
  end
  subgraph E["cloud-env-image.yml"]
    CE["🐳 .cursor/Dockerfile 构建检查"]
  end
  P --> G[("ghcr.io/yuangezhizao/bom-ledger")]
  G -.->|docker pull| SV["cn-tx-bj3-c9（作者手动）"]
```

- **触发**（Q5）：`pull_request`（`dev`）、`push`（`dev`，`paths-ignore: '**.md'`）、`workflow_dispatch`、`schedule` `0 0 1 * *`（每月 1 日北京时间 08:00）。
- **并发**：`concurrency.group` 含事件名，同参考仓；但 `dev` 上的 `push` 与 `workflow_dispatch` 共用一组，因为两者都会更新 `:dev`（参考仓的 tag 是内容哈希，没有这个问题）。只有 `pull_request` 取消同组正在运行的 run；其余不取消正在运行的 run，不会在推送与签名之间被打断。同组只保留一个等待中的 run，新 run 会替换并取消它（Q12）。
- **job 通则**：都 `runs-on: ubuntu-24.04`，按 job 设最小 `permissions`，都设 `timeout-minutes`；`actions/checkout` 一律 `persist-credentials: false`；不用容器 job。`run:` 中的外部输入（分支名等）经 `env` 传入，不直接展开 `${{ }}`。
- **Action 版本**：取 2026-12-16 的最新主版本，与参考仓相同的保持相同：`actions/checkout@v7`、`docker/login-action@v4`、`actions/attest@v4`、`docker/setup-buildx-action@v4`、`docker/metadata-action@v6`、`docker/build-push-action@v7`。不锁 SHA，与参考仓一致（§6）。

各事件下的行为：

| 事件 | `test` | `publish-image` | `shellcheck`、`doc-check` |
| --- | --- | --- | --- |
| `pull_request` | 运行 | 跳过 | 运行 |
| `push(dev)` | 运行 | 推送 `sha-<7 位>` 并 attest，`dev` 按 §3.5 更新 | 运行 |
| `schedule` | 运行 | 跳过 | 跳过 |
| `workflow_dispatch` | 运行 | 在 `dev` 上时同 `push(dev)` | 运行 |

### 3.3 `test`：一次性 InvenTree 与全部测试

- **Python**：系统 `python3`（3.12.3）在仓库根目录建 `.venv`，`pip install -e ".[dev]"`，与 README「开发」、`.cursor/install.sh` 相同；不用 `actions/setup-python`，测的就是 Ubuntu 24.04 的系统 Python（PR1 spec Q8）。
- **实例**：`bash scripts/inventree-dev.sh "$RUNNER_TEMP/inventree-dev"`（§3.4），再在该目录 `docker compose up -d --wait --wait-timeout 300`。
  - 步骤失败或测试失败时，折叠打印 `docker compose ps` 与各容器最后 200 行日志（`if: failure()`）。
- **令牌**：`curl -u admin:dev-admin-pass "http://localhost/api/user/token/?name=ci-<run_id>-<run_attempt>"`，取到后先 `::add-mask::` 再写入 `GITHUB_ENV`；取不到时打印响应并失败。
- **测试**：设置 `INVENTREE_API_HOST=http://localhost`、`BOM_LEDGER_TEST_INSTANCE=1` 与令牌后，运行根 `AGENTS.md` 的命令 `.venv/bin/pytest -q -W error::DeprecationWarning`，另加 `-rs --junitxml`。
  - 用 JUnit XML 核对：`skipped` 为 0，且 `integration` 标记的测试数不少于 `--collect-only -m integration` 的结果；任一不符即失败。
- **run 摘要**：InvenTree 版本（`/api/` 返回的 `version`）、准备实例的耗时、Docker 与 Compose 版本、runner 的核数与内存、测试总数与集成测试数、冒烟结果。

### 3.4 `scripts/inventree-dev.sh`（Q2）

把准备一次性实例的命令从 `.cursor/install.sh` 抽成共用脚本，README「开发」、`install.sh` 与 CI 都调用它。

- **用法**：`bash scripts/inventree-dev.sh <实例目录>`，目录不存在时创建；要求 Docker 守护进程已运行。
- **内容**：原样搬自 `install.sh` 的 InvenTree 一段：
  - 三个文件任一不存在、或 `.env` 的 `INVENTREE_TAG` 与脚本中的不符时，从 `1.7.6` 标签下载到 `.part` 再改名；锁定 `INVENTREE_TAG`、断言该行存在，写入开发用管理员账号。
  - `docker compose pull --quiet`，`docker compose run --rm inventree-server invoke update`。
  - 版本号与管理员账号只写在这里。
- **不做的**：不拉起、不停止守护进程，不 `up`，不改属主。这些在三处调用方各不相同：
  - `install.sh`：守护进程没有运行时拉起、结束时停止；以 root 运行，三个文件的属主改回 `ubuntu`。
  - CI：守护进程已运行；脚本之后 `up -d --wait`。
  - README：读者已有 Docker，脚本之后 `docker compose up -d`。
- **位置**：放在 `scripts/` 而不是 `.cursor/`：README「开发」面向在自己机器上开发的人，`.cursor/` 下的文件会被当作 Cloud Agent 专用。
- **影响**：
  - 改了 `install.sh`，按 `.cursor/AGENTS.md`「验证」要在本机试跑（PR2 plan 附录 A.4）并做草稿 Build、在新 Agent 中核对；草稿 Build 要用 Cursor 的工具，由作者触发（V3）。
  - `.cursor/AGENTS.md`「一次性 InvenTree」一条的同步要求改为指向该脚本；README「开发」改为调用它。

### 3.5 运行镜像：冒烟与发布（Q1、Q3、Q4）

`test` 跑完测试后，在同一个 job 中构建运行镜像并对刚才的实例冒烟：

- **构建**：`docker/build-push-action`，`load: true`、不推送，tag 为 `bom-ledger:ci`；只在本机冒烟，不附带 provenance（BuildKit 默认附在镜像上的构建记录，未签名；`publish-image` 保留 `docker/build-push-action` 的默认值，公开仓库为 `mode=max`）；层写入 `cache-to: type=gha,mode=max`，供 `publish-image` 复用。
- **冒烟**（Q4）：
  - `--version` 与 `pyproject.toml` 的 `version` 相同。
  - 以非 root 运行：`docker run --entrypoint id` 的 uid 为 1000。
  - 加入 `inventree_default` 网络，`INVENTREE_API_HOST=http://inventree-server:8000`，运行 `setup` 并输出四个 pk；再对用 `tests/conftest.py` 的 `order_row()` 生成的合成导出运行 `import-orders`，与 PR2 spec §4 的 V3 相同。
  - 合成导出写在 `$RUNNER_TEMP`，订单编号带 `run_id`，与集成测试一样可以在同一实例上反复运行。

`publish-image` 只在 `dev` 上运行（`push` 或 `workflow_dispatch`），`needs: test`：

- **权限**：`contents: read`、`packages: write`、`id-token: write`、`attestations: write`；`docker/login-action` 用 `GITHUB_TOKEN` 登录 `ghcr.io`。
- **镜像**：`ghcr.io/yuangezhizao/bom-ledger`（owner 转小写），tag 为 `dev`（随 `dev` 前移）与 `sha-<7 位提交号>`（每个提交一个），不打 `latest` 与版本号（Q3）。在同一提交上重跑发布会以新 digest 覆盖该提交的 `sha-` tag（Q13）。
- **防止 `:dev` 回退**（Q11）：推送前取 `dev` 的最新提交，与本次提交相比除 `.md` 外有差异时只推 `sha-` tag、不动 `:dev`，否则照常更新 `:dev`。较早的手动触发可能排在新推送之后才运行，不核对就会把 `:dev` 改回旧版本；只差 `.md` 的新提交因 `paths-ignore` 不触发 CI，运行镜像也不含 `.md`，只比较是否同一提交会让 `:dev` 停在旧版本。
  - 两种结果的区别：两者都推送并签名这次的镜像，差别只在 `:dev` 指向哪里。`sha-<7 位>` 每个提交一个，正常只在首次发布时写入（Q13）；`dev` 只有一个，服务器 `docker pull …:dev` 拉到的就是它当前指向的镜像。

    | | 更新 `:dev` | 只推 `sha-` |
    | --- | --- | --- |
    | 推送的 tag | `dev` 与 `sha-<7 位>` | 只有 `sha-<7 位>` |
    | 镜像与签名 | 推送并签名 | 同样推送并签名 |
    | `:dev` 指向 | 改为这次的镜像 | 不变，仍是之前的镜像 |
    | 服务器拉 `:dev` | 拉到这次的镜像 | 拉到之前的镜像；要用这次的，按 `:sha-<7 位>` 拉取 |

  - 何时只推 `sha-`，有两种情形：
    - 提交 A 的 run 运行期间又推送了新提交 B：A 走到发布时 `dev` 的最新提交已是 B，两者有代码差异，A 只推 `sha-`，`:dev` 留给随后运行的 B 更新。
    - 推送 B 之后又重跑了旧提交 A 的 run：A 发布时同样只推 `sha-`，不把 `:dev` 改回 A。
  - 两种情形中 B 只改了 `.md` 时，镜像内容相同且 B 不触发 CI，A 照常更新 `:dev`。
- **构建**：`push: true`、`cache-from: type=gha`，层取自 `test` 的缓存；tag、标签与 OCI 注解取自 `docker/metadata-action`，其中 `org.opencontainers.image.source` 让首次推送的包关联本仓（§2.4）；digest 取自 `docker/build-push-action` 的输出，签名前核对格式，不再按 tag 查询。
- **签名**（Q1）：`actions/attest@v4`，`subject-name` 为镜像名、`subject-digest` 为上一步的 digest，`push-to-registry: true`，写法同参考仓 `build-image` 的签名步骤。
  - 不做 dest-lock：本仓不复用 GHCR 中的镜像，每次都从源码构建；签名是给下游核对的。
- **run 摘要**：镜像引用与 digest、服务器上的拉取命令与核对签名的命令。

服务器上的用法写进 README「运行镜像」：

- 包公开，作者在服务器上直接 `docker pull ghcr.io/yuangezhizao/bom-ledger:dev`，不用登录（Q8），运行命令同现有的 `docker run …`。
- 可选核对签名：`docs/deploy.md` §5 先取拉取到的镜像的 digest，核对与运行都用它（对 `:dev` 核对时，它可能已指向另一个镜像）；run 摘要也给出按 digest 核对的命令，都是 `gh attestation verify … --repo yuangezhizao/BOM-Ledger --source-ref refs/heads/dev --signer-workflow yuangezhizao/BOM-Ledger/.github/workflows/bom-ledger-ci.yml@refs/heads/dev`；要固定版本时按 digest 拉取，回退时用旧的 `sha-` tag。
- CI 不连服务器（Q7）。

### 3.6 `shellcheck`

- runner 上直接运行，不依赖其他 job，`schedule` 跳过。
- `shellcheck -x -P SCRIPTDIR`，默认级别（含 style），要求 0 条；文件为 `git ls-files -z -- '*.sh'`：`.cursor/` 下 3 个、`scripts/inventree-dev.sh` 与 `tests/tools/docs/check-samples.sh`，都是本仓维护的，不像参考仓那样要排除上游脚本。

### 3.7 文档检查脚本与 `doc-check`

- **脚本位置**（执行者的决定）：与有检查脚本的另外 5 个仓相同，放在 `tests/tools/docs/`（luckfox-pico 仓没有这些脚本）。pytest 只收集 `test_*.py`，三个脚本不会被当作测试；`tests/README.md` 补一句说明。
- **`check-headings.py`、`compare-tokens.py`**：逐字复制参考仓 `2e5aeea` 的文件（与 toolkit 仓 `cd8463e` 相同）。
- **`check-samples.sh`**：以参考仓的文件为底，`S1130`、`P1130` 改指本仓 PR1 的 spec 与 plan（日期恰好同为 2026-11-30，变量名不变）；要替换的原文 `### Task 1：`、`### Task 2：`、`### Task 7：`、`（Task 7）`、`**Q2. ` 都存在，样例写法与个数不变；开头注释改为本仓。
- **`doc-check` job**：runner 上运行，`sudo apt-get install -y --no-install-recommends python3-markdown-it`（与 `.cursor/Dockerfile` 同一个 Ubuntu 包，noble 中为 3.0.0），依次运行 `check-headings.py` 与 `check-samples.sh`，每次完整运行；检出只取 `docs`、`tests`。
- **`docs/superpowers/AGENTS.md`「检查」**：改为在仓库根目录运行入库的脚本，删去临时克隆 toolkit 仓的说明，写明 `mk` 样例改写 PR1 的 spec 与 plan；「改写已有文档」中 `compare-tokens.py` 的取法同步修改。

### 3.8 `agents-md-size.yml`

照搬参考仓：单独的 workflow，`push`（`dev`）与 `pull_request`（`dev`）中改了根 `AGENTS.md` 时触发，在 runner 上运行，超过 8,192 字节时失败。单独成 workflow 的原因同参考仓：主 workflow 的 `push` 有 `paths-ignore: '**.md'`，只改 `AGENTS.md` 的 `dev` 推送不会触发主 workflow。

### 3.9 `cloud-env-image.yml`（Q6）

- **触发**：`pull_request`（`dev`）与 `push`（`dev`）中改了 `.cursor/Dockerfile` 或本 workflow 时；`schedule` `0 0 1 * *`；`workflow_dispatch`。PR 上按整个 PR 的改动判断路径，所以包含这些文件的 PR 每次推送都会运行。
- **内容**：`docker build --check -f .cursor/Dockerfile .` 无告警，再构建一次（`schedule` 时 `--no-cache`），不推送；核对默认用户 `ubuntu`、`python3 -m venv`、markdown-it-py、Docker、Compose、ShellCheck、Tailscale 与 `sudo -n`。构建上下文同 `environment.json` 的 `..`，即仓库根目录。
- **能发现的问题**：apt 包改名或下架、Docker 与 Tailscale 的源不可用、`DOCKER_VERSION` 不存在。月度无缓存构建对应参考仓 `build-image` 的月度重建。
- **不能代替草稿 Build**：平台的 `install`、`start` 与快照只有草稿 Build 才会运行（`.cursor/AGENTS.md`「验证」）。

### 3.10 文档

- **`.github/AGENTS.md`**（新增）：结构同参考仓（各 job、检出范围、其他 job），内容为本仓：
  - `test`：实例由 `scripts/inventree-dev.sh` 准备、skipped 为 0 的核对、失败时看哪段日志、令牌带唯一 `name`。
  - 运行镜像：冒烟内容、`publish-image` 只在 `dev` 上运行、tag 的含义、签名与核对命令、GHCR 包为公开、旧版本的清理。
  - 同一 PR 的新推送会取消旧 run；公开仓库 60 天无活动时定时运行被停用。
  - `cloud-env-image.yml` 能、不能发现什么。
- **根 `AGENTS.md`**：「开发与测试」加 CI 常识（触发、PR 上的新推送会取消旧 run、集成测试在 CI 中必须运行）与入库的 `check-headings.py`；去向表加「改 workflow、排查 CI 失败 → `.github/AGENTS.md`」；仍不超过 8 KiB。
- **`.cursor/AGENTS.md`**：「CI」一条改为指向 `.github/AGENTS.md`；「一次性 InvenTree」一条改为 `install.sh` 调用 `scripts/inventree-dev.sh`。
- **`docs/superpowers/AGENTS.md`**：§3.7。
- **README**：
  - 「运行镜像」先写从 GHCR 匿名拉取与核对签名，本地 `docker build` 留作开发用。
  - 「开发」的一次性实例改为运行 `scripts/inventree-dev.sh`；加一句 CI 的说明。
- **`tests/README.md`**：「运行」加一句 CI 中运行全部测试；说明 `tests/tools/docs/` 不是 pytest 测试。

### 3.11 不做的事

- 不构建 CI 镜像、不用容器 job，不做 dest-lock（Q1）。
- 不自动部署，CI 不保存服务器的任何凭据（Q7）。
- 不缓存 InvenTree 的 Docker 镜像：2.0 GB 的 `docker save`/`load` 与直接拉取耗时相近，Actions 缓存额度也只有 10 GB。
- 不改包的可见性，保持首次推送时的公开（Q8）。
- 不加 README 徽章，不加 Dependabot，不发布 Release。

## 4. 验证

| 编号 | 验证 | 方式 |
| --- | --- | --- |
| V1 | 静态检查 | actionlint（仓库外下载的二进制）对三个 workflow 0 条；ShellCheck 0 条；`check-headings.py` 0 处、`check-samples.sh` 全部符合；与参考仓的脚本、`agents-md-size.yml` 只差预期部分；根 `AGENTS.md` 不超过 8 KiB |
| V2 | 本机复现 | 本 VM 中暂停 Agent 的实例（官方 compose 写死了 `container_name`，两个实例不能并存），在新目录中原样执行 `test` 的各步，结束后恢复 Agent 的实例 |
| V3 | 共用脚本 | 本 VM 按 PR2 plan 附录 A.4 试跑 `install.sh` 三次（Build 时、重复、实例运行中）、标签不符时一次与 `start-inventree.sh` 两次，再跑全部测试；作者在 Cursor 中触发草稿 Build，并在新 Agent 中核对（PR2 plan 附录 A.2） |
| V4 | 门禁的反例 | 不设环境变量时集成测试 skipped → 核对失败；一个测试失败 → job 失败；`--version` 与 `pyproject.toml` 不符 → 冒烟失败；令牌取不到 → 失败并打印响应 |
| V5 | 开发期 CI | PR 上全部 job 通过，记录准备实例、测试、构建镜像的耗时与 runner 配置；临时提交让 `publish-image` 在 PR 上推送临时 tag `pr-3-<7 位>`，核对 GHCR 包的可见性与关联本仓，核对 attest 与 `gh attestation verify`；另推一个改坏 spec 标题的临时提交，只有 `📝 文档检查` 失败 |
| V6 | 最终形态 | rebase 删去临时提交后，PR 上全部 job 通过，`publish-image` 跳过 |
| V7 | 合并后 | `push(dev)` 推送 `dev` 与 `sha-` 两个 tag 并 attest，「核对是否为 dev 的最新提交」一步输出 `latest=true`；作者在服务器上拉取、运行 `--version`，可选核对签名。由作者执行，结果记入下一个 PR |

## 5. 提交与 PR

- 分支 `pi/github-actions-ci`：`pi/` 前缀区分 pi 与 Cursor Cloud Agent（`cursor/`）开发的分支。PR 指向 `dev`，开发期为草稿；spec 与 plan 先推送，设计问题定下后再实施。
- 提交的清单、拆分与各自的理由以 `git log` 为准，写法按根 `AGENTS.md`「提交约定」「Cursor Cloud specific instructions」；spec 与 plan 在最后一个提交。
- V5 的临时提交只在开发期存在，已删去，运行记录见 plan §5.3。
- 合并前精简 plan，只保留未入库的内容：验证证据、偏离、合并后步骤与可复用的命令。

## 6. 风险

- **公开后的信息**：§2.5 列出的内容对所有人可见；部署的安全靠防火墙的来源 IP 限制，不靠保密（Q9）。
- **外部依赖**：每次运行都从 GitHub raw 下载 InvenTree 的三个文件、从 Docker Hub 拉取约 2.0 GB 镜像、从 PyPI 安装依赖；任一不可用时 `test` 失败，重跑即可。
- **InvenTree 周边镜像不锁定**：`postgres:17`、`redis:7-alpine`、`caddy:alpine` 是会前移的标签（PR2 spec §6）；月度 `schedule` 用来尽早发现（Q5）。
- **定时运行被停用**：公开仓库 60 天无活动时停用，在 Actions 页或用 `gh workflow enable` 启用。
- **共用脚本改动了 Cloud Agent 的 `install`**：作者触发的草稿 Build 已成功，新 Agent 中的核对暂缓；万一合并后的 Environment Build 失败，新 Agent 会继续用上一次成功的 Build（PR2 spec §6）。
- **签名的边界**：attest 证明镜像由本仓 `dev` 上的本 workflow 构建，不防有写权限的人改 workflow；服务器上核对签名是可选的。
- **GHCR 的旧版本**：每次 `dev` 推送留下一个 `sha-` 版本（约 49 MB 压缩层）与签名；公开包免费，旧版本只为回退保留，需要时清理。
- **`sha-` tag 可能被覆盖**：在同一提交上重跑发布会以新 digest 覆盖它，旧镜像变为 untagged、仍可按 digest 拉取（Q13）。
- **镜像公开**：任何人都能拉取运行镜像与旧版本；其中只有已公开的本仓代码与公开依赖，不含令牌与订单数据（Q8）。
- **第三方 Action 用可变标签**：`publish-image` 带写包与签名的权限运行它们，上游标签被攻陷时可以窃取令牌、推送恶意镜像（Codex 安全审查 P1）；与参考仓一样暂时接受（Q10）。服务器拉取后、运行前可按 digest 用 `gh attestation verify` 核对来源（`docs/deploy.md` §5）。
- **与参考仓相同、暂不修改的写法**（2026-12-16 合并前审查中指出，作者决定只记录）：
  - `set -o pipefail` 下 `tailscale version | head -1`（`cloud-env-image.yml`）：`head` 先退出时上游可能收到 SIGPIPE，理论上会偶发失败；rkmpi、rknn 例程、toolkit、rknn_model_zoo 仓的 `gcc --version | head -1` 相同。
  - 「核对 digest」一步没有写 `set -euo pipefail`（`bom-ledger-ci.yml`）：Actions 的 `shell: bash` 已带 `-e -o pipefail`，该步也显式 `exit 1`；luckfox-pico、lvgl、rkmpi、rknn 例程仓都有不写 `set -e` 的多行步骤。
  - 要改时各仓一起改（§7）。
- **间接依赖不锁定**：`.venv` 与运行镜像中的间接依赖可能不同版本（§2.6），冒烟能发现不兼容。
- **Docker 版本不同**：runner 为 28.0.4、Cloud Agent 为 28.5.2、服务器为 29.9.2，本仓只用到 compose 与 buildx 的常用功能。

## 7. 后续

- 合并后核对 V7；服务器上改用 GHCR 的镜像运行 `bom-ledger`（`docs/deploy.md` §5）。
- CLI 稳定后再定版本号、Git 标签与 Release，`publish-image` 届时加版本号 tag。
- 跨仓：参考仓列出的是各仓 `build-image` 去掉 `docker/login-action`、uClibc 工具链锁定提交、GHCR 发布改用 environment 保护的凭据（参考 CI spec §7），本仓的 `publish-image` 同样用到 `docker/login-action` 与 GHCR 发布凭据，涉及第一、三项，工具链一项不涉及；§6 中与参考仓相同的两处写法也随各仓一起改。
- 跨仓：toolkit、rkmpi、rknn 例程、rknn_model_zoo 仓的 `.github/AGENTS.md` 与 workflow 注释同样写「其余排队、不互相取消」，没有说明同组只保留一个等待中的 run（Q12），各仓文档要一起改正。
- 其余功能 PR 的顺序不变（PR1 spec §3.5）。

## 8. QA（grilling 记录）

grilling 指按决策树逐轮向作者提问、每题附推荐答案的设计访谈。只记录设计决策与约束澄清。

每条的写法相同：先一行结论，再依次是背景（可选）、备选、推荐及理由、代价、与参考仓（可选）、答。要比较多项时备选写成表格。作者选了与推荐不同的方案时写「执行者推荐」，结论以「答」为准；「答」是作者回答经润色后的版本。开发中的追问只要改变了结论或补充了备选，就并入对应的条目；只为澄清事实的已写进 §2，不再单列。

**Q1. 是否构建 CI 镜像，签名放在哪**

结论：不构建 CI 镜像，job 都在 runner 上运行；只给有下游的运行镜像签名（A）。

- **背景**：参考仓以 `.cursor/Dockerfile` 构建 CI 镜像并签名，其余 job 在镜像中运行（§2.2）。本仓已公开，签名可用（Q9）。
- **备选**：

| | A | B：照搬参考仓 |
| --- | --- | --- |
| CI 镜像 | 不构建 | 构建，attest + dest-lock |
| `test` | runner | runner |
| `doc-check` | runner | CI 镜像中 |
| 运行镜像 | attest | attest |
| `.cursor/Dockerfile` 的检查 | `cloud-env-image.yml`（Q6） | `build-image` 顺带，月度无缓存重建 |
| 改 `.cursor/Dockerfile` 的 PR | 全部 job 照常运行 | 合并前 `build-image` 必然失败，要用临时提交验证 |
| GHCR 包 | 1 个 | 2 个 |
| 与参考仓的结构 | 不同（§2.3） | 相同 |

- **`test` 在两种方案中都在 runner 上**：容器 job 中起 compose 要用宿主的 Docker，而 compose 按容器内的路径写绑定挂载，宿主上不存在；容器内的 `localhost` 也不是宿主。
- **推荐 A**：
  - 签名要有核对的人才有意义。参考仓中只有 toolkit 仓的 CI 镜像有下游；本仓有下游的是运行镜像（服务器），签名放在这里。
  - 参考仓用 CI 镜像，是因为 toolkit 与交叉工具链装起来很久。本仓的依赖只有 Python 包，`pip install` 约 20 秒；B 中 CI 镜像只剩 `doc-check` 一个使用者。
- **代价**：与参考仓结构不同；`doc-check` 不在 Cloud Agent 的镜像中运行，用的是同一个 Ubuntu 包。
- **答**：作者希望尽量与参考仓对齐，问到签名在参考仓是否有下游；确认只有 toolkit 仓的有下游后，以「签名要有下游才有意义」为准，按推荐 A。

**Q2. 一次性 InvenTree 的准备写在哪里**

结论：抽成共用脚本 `scripts/inventree-dev.sh`，README「开发」、`.cursor/install.sh` 与 CI 都调用它（B），本 PR 就做。

- **背景**：准备实例的命令此前在 README「开发」与 `install.sh` 两处，`.cursor/AGENTS.md` 要求同步修改。
- **备选**：
  - A：workflow 中按 `install.sh` 的 InvenTree 一段再写一份，共三处。
  - B：抽出共用脚本，三处调用。
  - C：workflow 直接调用 `install.sh`。不可行：它还会安装 `openssh-server`、轮换 host key、下载 grilling，且写死 `/home/ubuntu/inventree-dev`。
- **执行者推荐 A**：B 要改 `install.sh`，按 `.cursor/AGENTS.md`「验证」要做草稿 Build，本 PR 的范围变大。
- **选 B 的理由**：改动只是把 `install.sh` 的一段原样搬出（脚本约 30 行，`install.sh` 减少约 20 行，workflow 只要 2 行），换来版本号与管理员账号只写在一处。
- **代价（B）**：草稿 Build 要用 Cursor 的工具，在 pi 中开发时由作者触发（V3）。
- **位置**：`scripts/` 而不是 `.cursor/`：README「开发」面向在自己机器上开发的人，`.cursor/` 下的文件会被当作 Cloud Agent 专用。
- **答**：改动不大，本 PR 就做，选 B，放在 `scripts/`。

**Q3. 运行镜像何时发布、打哪些 tag**

结论：只在 `dev` 上发布，tag 为 `dev` 与 `sha-<7 位>`（A）。

- **备选**：
  - A：`push(dev)` 与 `dev` 上的手动触发发布 `dev`、`sha-<7 位>`；PR 上只构建、冒烟。
  - B：在 A 的基础上加 `latest`。
  - C：只在推送 `v*` Git 标签时发布版本号 tag（如 `0.1.0`），`dev` 推送不发布。
  - D：只打 `dev`；对应的提交从 Attestations、run 摘要或镜像的 `org.opencontainers.image.revision` 标签查。
  - E：`dev` 加源码内容哈希（对 Dockerfile、`pyproject.toml`、`src/` 计算），GHCR 中已有该 tag 时跳过推送。
  - F：只用根目录 Dockerfile 的内容哈希（参考仓的写法）。
- **推荐 A**：
  - 本仓没有 Release 流程，`pyproject.toml` 一直是 0.1.0；`dev` 就是作者在用的版本。
  - `dev` 随分支前移，服务器上 `docker pull` 即更新；`sha-` 对应一个提交，回退时用它。
  - `latest` 与 `dev` 含义重复，C 要先定版本号规则，都留到以后（§7）。
- **D、E、F 被否决**：
  - F：运行镜像 `COPY` 了 `pyproject.toml` 与 `src/`，只改代码时 Dockerfile 的哈希不变，同一个 tag 会先后指向代码不同的镜像。参考仓的 CI 镜像不 `COPY` 仓库文件，内容完全由 Dockerfile 决定，哈希才能当 tag。
  - E：间接依赖不锁定（§2.6），同一份源码隔几天重建时依赖可能不同，哈希只是近似；还要加「是否已存在」的判断。
  - D：GHCR 包页面不显示 `revision` 标签，`dev` 前移后旧版本变成 untagged，与 provenance、签名的 untagged 条目混在一起，回退要先查 digest；以后清理 untagged 版本时旧镜像会被一起删掉。
- **代价**：每次 `dev` 推送多一个 GHCR 版本（§6）；服务器拉 `dev` 时不知道是哪次提交，要看 run 摘要或镜像的 `org.opencontainers.image.revision` 标签。
- **与参考仓**：同样只在 `dev` 上发布；参考仓的 tag 是 Dockerfile 的内容哈希，用于复用，本仓不复用，tag 给服务器用（§2.3）。
- **答**：作者提出 D、F 后重新讨论，按推荐 A。

**Q4. 运行镜像的冒烟做到什么程度**

结论：对 `test` 中的一次性实例运行 `setup` 与 `import-orders`（B）。

- **备选**：
  - A：只看 `--version` 与非 root 用户。
  - B：A 加上加入 `inventree_default` 网络运行 `setup` 与合成导出的 `import-orders`，即 PR2 spec §4 的 V3。
  - C：不冒烟，只构建。
- **推荐 B**：
  - 运行镜像与测试用的 `.venv` 在安装方式、Python、入口与网络上都不同（§2.6），A 测不到它能否连上 InvenTree、读取订单导出（冒烟用 `.xlsx`）。
  - 实例在同一 job 中已经起好，B 多花约 30 秒。
- **代价**：`test` 同时负责测试与镜像，失败时要看是哪一步；合成导出用 `tests/conftest.py` 的 `order_row()` 生成，测试夹具的改动会影响冒烟。
- **与参考仓**：参考仓同样核对产物本身（ELF 兼容性、模型的版本与大小），不只看构建成功。
- **答**：按推荐 B。

**Q5. 是否加月度定时运行**

结论：加 `schedule`，每月 1 日运行 `test`，不发布（A）。

- **备选**：
  - A：每月 1 日北京时间 08:00 运行 `test`；`publish-image`、`shellcheck`、`doc-check` 跳过。
  - B：不定时，只在 PR、推送与手动时运行。
- **推荐 A**：
  - Python 依赖、FROM 与 InvenTree 都已锁定，代码不变时结果只会因外部变化而变：`postgres:17` 等前移的标签、Docker Hub 与 GitHub raw 的可用性、runner 镜像的更新。本仓提交不频繁，月度运行能在作者要用之前发现。
  - 公开仓库不计分钟数。
- **代价**：失败时作者会收到通知邮件，要判断是外部变化还是偶发；公开仓库 60 天无活动时定时运行被停用（§2.4）。
- **与参考仓**：时间相同（`0 0 1 * *`）；参考仓用它无缓存重建 CI 镜像、吸收 apt 更新，本仓的运行镜像 FROM 锁定 digest、不装 apt 包，不需要靠月度重建吸收系统更新，所以不发布（重建也不会逐字节相同，Q13）。
- **答**：按推荐 A。

**Q6. CI 是否检查 `.cursor/Dockerfile` 能否构建**

结论：单独的 `cloud-env-image.yml`，改了 `.cursor/Dockerfile` 时构建一次，每月无缓存构建一次，都不推送（C）。

- **背景**：Q1 选 A，没有 `build-image` 顺带检查 `.cursor/Dockerfile`。
- **备选**：
  - A：按路径触发，`docker build --check` 与构建。
  - B：不检查，仍按 `.cursor/AGENTS.md`「验证」在 Agent 中构建并做草稿 Build。
  - C：A 加上每月无缓存构建。
- **推荐 C**：参考仓靠 `build-image` 的月度无缓存重建发现 apt 源与 Tailscale 源的变化，本仓用 C 补上；公开仓库不计分钟数，月度多约 5 分钟的构建没有成本。
- **代价**：多一个 workflow；它不能代替草稿 Build（§3.9）。
- **与参考仓**：另外 6 个仓都没有这样的 workflow，它们的 `build-image` 本身就用 `.cursor/Dockerfile` 构建（§2.2）。
- **答**：按推荐 C。

**Q7. CI 是否自动部署到 cn-tx-bj3-c9**

结论：不自动部署（A），作者在服务器上手动拉取。

- **备选**：
  - A：CI 只发布到 GHCR，作者在服务器上 `docker pull`。
  - B：`publish-image` 之后经 SSH 登录服务器拉取新镜像，要在 GitHub Secrets 中保存服务器的 SSH 私钥，并放行 GitHub runner 的来源 IP。
- **推荐 A**：
  - `bom-ledger` 是作者按需运行的命令行工具，不是常驻服务，镜像更新后不需要立即生效。
  - 服务器防火墙只放行作者的来源 IP（PR1 spec §3.4），B 要放开 SSH；GitHub 中也会多一份能登录正式服务器的凭据。
  - 根 `AGENTS.md` 要求测试绝不能指向正式实例；CI 不接触服务器，这条边界最清楚。
- **代价**：每次更新要手动 `docker pull`。
- **与参考仓**：参考仓都不部署。
- **答**：按推荐 A。

**Q8. 运行镜像的 GHCR 包公开还是私有**

结论：保持公开，服务器匿名拉取，不需要 PAT（B）。

- **背景**：PR2 spec Q4 在仓库私有时定为私有包。仓库公开后，CI 首次推送新建的包默认为公开（§2.4）；GitHub Packages 只接受 classic PAT，fine-grained PAT 不能用。
- **备选**：
  - A：作者在包的设置页改为私有，服务器用 `read:packages` 范围、设过期时间的 classic PAT `docker login ghcr.io`，PAT 由作者自己创建、只保存在服务器的 Docker 凭据中。
  - B：保持公开，服务器匿名拉取；镜像中只有本仓代码与公开依赖，不含令牌与订单数据。
- **推荐 B**：
  - 本仓代码已公开，私有包不再保护任何内容。
  - 公开包始终免费；私有容器镜像目前免费，但收费后 Free 计划 500 MB 的存储约 10 个版本就占满（每个 49.1 MB，§2.4），要定期清理。
  - 不用维护 PAT：它会过期，且 classic PAT 不能只限定一个包，能读作者名下的全部私有包。
- **代价**：任何人都能拉取运行镜像与旧版本。
- **与参考仓**：6 个参考仓的包都是公开的；rknn_model_zoo 仓同样是首次推送新建即公开，作者答复保持公开（该仓 CI spec Q8）。
- **答**：按推荐 B。

**Q9. 是否把仓库改为公开**

结论：改为公开（A），作者已在开发开始前（2026-12-16）完成。

- **背景**：私有仓库在 Free、Pro 计划下不能用 attest，标准 runner 为 2 vCPU 并计分钟数（§2.4）。
- **备选**：
  - A：改为公开。
  - B：保持私有，不签名。
- **推荐 A**：
  - 签名可用（Q1），标准 runner 免费且为 4 vCPU、16 GB。
  - 公开后可见的内容见 §2.5：部署只写了方式，没有具体的 IP 与端口，安全靠防火墙的来源 IP 限制；Initial commit 的邮箱要改写历史才能去掉，不建议改写。
- **代价**：git 历史、PR 与 Actions 日志都对所有人可见；任何人都可以 fork 并提交 PR，来自 fork 的 PR 拿到只读令牌、读不到 Secrets，`publish-image` 只在 `dev` 上运行。
- **与参考仓**：6 个参考仓都是公开仓库。
- **答**：按推荐 A。

**Q10. 发布 job 的第三方 Action 是否锁定到完整 SHA**

结论：不锁定，与参考仓一致（A）；风险记在 §6。

- **背景**：合并前审查中 Codex 安全审查（P1）指出，`publish-image` 以 `packages: write`、`id-token: write`、`attestations: write` 运行 `docker/login-action@v4` 等可变标签，上游被攻陷时可以窃取令牌、推送恶意 `dev` 或 `sha-` 镜像。
- **备选**：
  - A：不修改，与参考仓一致，在线程中回复取舍。
  - B：只把 `publish-image` 中的 6 个 Action 锁定到完整 SHA，注释写版本号。
  - C：本仓全部 Action 锁定 SHA。
- **执行者推荐 B**：本仓的运行镜像被服务器拉取，攻击面比参考仓只给 CI 用的镜像大；只改一个 job 的 6 处，维护成本低。
- **选 A 的理由**：与参考仓保持一致，以后要改时各仓一起决定；服务器可用 `gh attestation verify` 核对来源。
- **代价（A）**：上游标签被攻陷时，发布 job 中的令牌与镜像都可能受影响。
- **B、C 的代价**：本仓没有 Dependabot，锁定后要手动升级。
- **与参考仓**：参考仓都用主版本标签；rknn_model_zoo 仓的 Codex 安全审查提过同类意见，作者同样决定不修改。
- **答**：选 A。

**Q11. 什么情况下更新 `:dev`**

结论：与 `dev` 的最新提交相比除 `.md` 外没有差异时更新，否则只推 `sha-`（B）；两种结果的区别见 §3.5。

- **背景**：合并前审查发现，较早的手动触发可能排在新推送之后才运行，把 `:dev` 改回旧版本（Codex P2）。初版修复只在本次提交就是 `dev` 的最新提交时更新；复审又发现，只改 `.md` 的新提交因 `paths-ignore` 不触发 CI，`:dev` 会一直停在旧版本。
- **备选**：
  - A：仍只比较是否同一提交；`:dev` 停住时在 `dev` 上手动触发一次，写进 `::warning::` 与 `.github/AGENTS.md`。
  - B：`git fetch` `dev` 的最新提交后 `git diff --quiet <本次> FETCH_HEAD -- . ':(exclude)*.md'`，没有差异就更新。
- **推荐 B**：约多 3 行，既不回退也不停住，「`dev` 随分支前移」不必靠人记得手动触发；运行镜像只 `COPY` `pyproject.toml` 与 `src/`，只差 `.md` 时镜像内容相同。
- **代价**：发布前多一次匿名 `git fetch`；`git diff` 出错时 job 失败，不会静默不更新。
- **与参考仓**：参考仓的 tag 是 Dockerfile 的内容哈希、不随分支前移，没有这个问题。
- **答**：按推荐 B。

**Q12. 并发组只保留一个等待中的 run 怎么处理**

结论：接受 GitHub 默认的 `queue: single`，不改 workflow，改正文档中的说法（A）。

- **背景**：合并前审查中 Codex（P2）指出，同一并发组默认只保留一个等待中的 run，新 run 会替换并取消它，`cancel-in-progress: false` 只保护正在运行的 run（[Control workflow concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency)）。旧 run A 运行、新提交 B 等待时再重跑一个旧 run，B 会被取消；旧 run 因与 `dev` 有代码差异只推 `sha-`（Q11），`:dev` 不会回退，但要等下次推送或手动触发才前移到 B。
- **备选**：
  - A：接受，改正 workflow 注释、`.github/AGENTS.md` 与 §3.2 中「其余排队」的说法，写明 `:dev` 没有前移时在 `dev` 上手动触发一次。
  - B：`publish-image` 设 job 级并发组与 `queue: max`，放开 `dev` 上 run 级的串行；PR 仍取消旧 run。
- **推荐 A**：要同时有 3 个 run 才会发生，最坏情况是 `:dev` 暂不前移、不会回退，手动触发即可恢复。
- **代价（A）**：发生时 `:dev` 要等下次推送或手动触发才前移；运行日志中有「只推 sha- tag」的告警。
- **B 的代价**：`queue: max` 不能与 `cancel-in-progress: true` 同用；actionlint 1.7.12（2026-12-16 的最新版）不认识 `queue` 键，会报语法错误；PR 上触发不了 `publish-image`，合并前验证不了。
- **与参考仓**：参考仓同样用默认的单个等待槽，文档也写成「排队、不互相取消」（§7）。
- **答**：按推荐 A；`dev` 只接受合并，短时间内不会有多个 run。

**Q13. 重跑发布时是否保留已有的 `sha-` tag**

结论：接受覆盖，改正文档中「`sha-` 不再改动」的说法（B）。

- **背景**：合并前审查中 Codex（P2）指出，在同一提交上重跑发布或手动触发时，`docker/metadata-action` 把本次运行时间写进 `org.opencontainers.image.created`，provenance 中也有本次 run 号，所以即使所有层命中缓存，digest 也会变，同名 `sha-` tag 被覆盖。GHA 缓存过期（7 天）后再重跑，未锁定的间接依赖也可能不同（§2.6）。
- **备选**：
  - A：发布前检查 `sha-` tag 是否已存在，存在且 `gh attestation verify` 确认出自本仓 `dev` 上的本 workflow 时，不重建、不推送；需要更新 `:dev` 时用 `docker buildx imagetools create` 指向已有 digest。
  - B：接受覆盖，文档写明 `sha-` 正常只在首次发布时写入，需要逐字节固定时按 digest 拉取。
- **推荐 B**：要在同一提交上重跑发布才会发生，`dev` 只接受合并，很少这样做；覆盖它的是同一份源码的重建，旧镜像与签名仍可按 digest 取到。
- **A 的代价**：约多 20 行；必须先核对签名再跳过，否则推送之后、签名之前失败的 run 重跑时会留下没有签名的 `sha-`；PR 上触发不了 `publish-image`，合并前验证不了。
- **代价（B）**：`sha-` 不是严格不可变；README 中按 `sha-` 回退的镜像可能是重跑后的版本。
- **与参考仓**：参考仓的 tag 是 Dockerfile 的内容哈希，复用时先 dest-lock，不重建，没有这个问题。
- **答**：按推荐 B。
