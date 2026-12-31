# GitHub Actions

改 `.github/workflows/` 下的 workflow 或排查 CI 失败前读本文件。设计与取舍见 spec [`2026-12-16-bom-ledger-github-actions-ci-design.md`](../docs/superpowers/specs/2026-12-16-bom-ledger-github-actions-ci-design.md)。CI 的三个 workflow 都在 runner 上直接运行，不构建、不使用参考仓那样的 CI 镜像（spec Q1）；另有编译官方 App 的 `inventree-app.yml`，见下文「InvenTree App」。

## 触发与并发

- **`bom-ledger-ci.yml`**：指向 `dev` 的 PR、`dev` 上不只改 `.md` 的推送、每月 1 日北京时间 08:00 与手动触发。`schedule` 只跑 `test`，`shellcheck`、`ruff`、`doc-check` 与 `publish-image` 跳过。
- **并发**：`pull_request`、`schedule` 各自成组，`dev` 上的推送与手动触发共用一组（它们都会更新 `:dev`）。只有 `pull_request` 取消同组正在运行的 run；其余不取消正在运行的 run，以免 `publish-image` 在推送之后、签名之前被打断。同组只保留一个等待中的 run（GitHub 默认的 `queue: single`），再有新 run 会替换并取消它；`:dev` 因此没有前移时，在 `dev` 上手动触发一次即可（spec Q12）。同一 PR 的新推送会取消正在运行的 CI，只改文档的修订尽量攒到一起推送。
- **定时运行被停用**：公开仓库 60 天没有活动时，GitHub 会停用定时 workflow；在 Actions 页或用 `gh workflow enable` 启用。
- **外部输入**：`run:` 中的分支名等经 `env` 传入，不直接展开 `${{ }}`；`actions/checkout` 一律 `persist-credentials: false`。

## 全部测试（`test`）

- **实例**：`scripts/inventree-dev.sh "$RUNNER_TEMP/inventree-dev"` 准备一次性 InvenTree，`scripts/inventree-plugin.sh` 复制本仓库的插件，再 `docker compose up -d --wait`；插件由集成测试与冒烟中的 `setup` 启用。脚本与 README「开发」、`.cursor/install.sh` 共用，版本号与开发用管理员账号只改脚本一处；改了它还要按 [`.cursor/AGENTS.md`](../.cursor/AGENTS.md)「验证」做草稿 Build。
- **443 端口**：部分 runner 自带的进程占着 `127.0.0.2:443`，所以启动实例时只绑定 `127.0.0.1:443`；占用者写成 run 摘要页的注解（[spec](../docs/superpowers/specs/2026-12-25-ci-and-in-transit-design.md) §2.2、§3.3）。
- **令牌**：用 `scripts/inventree-token.py` 取，名称为 `ci-<run_id>-<run_attempt>`，原因见 [`tests/README.md`](../tests/README.md) §1；取到后先 `::add-mask::`，取不到时脚本写出原因（其中没有令牌）并失败。
- **测试**：根 `AGENTS.md` 的命令另加 `-rs --junitxml`。集成测试在缺环境变量或实例异常时会 skipped、退出码仍为 0，所以用 JUnit XML 核对 skipped 为 0、集成测试运行数不少于 `--collect-only -m integration` 收集到的数；新增 `skip` 的测试会让这一步失败，要先改核对。
- **失败时**：`📋 实例日志` 折叠打印 `docker compose ps -a` 与每个容器最后 200 行日志。实例起不来先看 `inventree-server` 与 `inventree-db`；拉取镜像失败时脚本自己重试，最多 5 次、共等 7.5 分钟，结果写成 run 摘要页的注解；`invoke update` 失败多是 PyPI 的瞬时故障，重跑即可。
- **外部依赖**：每次从 GitHub raw 下载 InvenTree 的三个文件、从 Docker Hub 拉取约 2.0 GB 镜像、从 PyPI 安装依赖。`postgres:17`、`redis:7-alpine`、`caddy:alpine` 是会前移的标签，月度运行用来尽早发现它们带来的变化。

## 运行镜像

- **冒烟**：`test` 在测试之后构建根目录 `Dockerfile`（`load`、不推送、写入 gha 缓存），对同一实例检查 `--version` 与 `pyproject.toml` 相同、uid 为 1000，再加入 `inventree_default` 网络运行 `setup`（核对行数与三行输出）、`labels A-L01 --small`（核对 Pillow 在运行镜像中可用）与合成导出的 `import-orders`（第一次建 1 个零件与采购单并收货、写入下单时间、签收日期与发票号 3 个参数，第二次除订单行外都是 0）。运行镜像与 `.venv` 的安装方式、Python、入口与网络都不同，pytest 通过不能代替它（spec §2.6）。
- **合成导出**：用 `tests/conftest.py` 的 `ORDER_HEADER` 与 `order_row()` 生成，改这两个夹具时冒烟也受影响。
- **发布**（`publish-image`）：只在 `dev` 上的 `push` 或手动触发时运行，`needs: test`；推送 `ghcr.io/<owner>/bom-ledger` 的 `dev`（随 `dev` 前移）与 `sha-<7 位>`（每个提交一个），层取自 `test` 的缓存。在同一提交上重跑或手动触发会以新的 digest 覆盖该提交的 `sha-` tag：`metadata-action` 把运行时间写进 `org.opencontainers.image.created`，provenance 中也有 run 号；作者接受（spec Q13），被覆盖的旧镜像仍可按 digest 拉取。推送前取 `dev` 的最新提交，与本次提交相比除 `.md` 外有差异时只推 `sha-`、不动 `:dev`（较早的手动触发可能排在新推送之后才运行）；只差 `.md` 时照常更新，因为那类提交不触发 CI。只推 `sha-` 时镜像照常推送并签名，只是 `:dev` 不变，日志中有一条 `::warning::`；两种结果的区别见 spec §3.5。`packages: write` 与签名的权限只给这个 job。
- **签名**：`actions/attest` 为推送的 digest 生成签名的 build provenance（构建来源证明）并推到 GHCR。它与 `docker/build-push-action` 默认附在镜像上的 BuildKit provenance（公开仓库为 `mode=max`，未签名的构建记录）是两回事，核对来源以前者为准。本仓不复用 GHCR 中的镜像，没有参考仓的 dest-lock；签名给服务器核对：`gh attestation verify oci://ghcr.io/<owner>/bom-ledger@<digest> --repo <owner>/BOM-Ledger --source-ref refs/heads/dev --signer-workflow <owner>/BOM-Ledger/.github/workflows/bom-ledger-ci.yml@refs/heads/dev`，run 摘要中有完整命令。
- **GHCR 包**：公开，服务器匿名拉取（spec Q8）。包在仓库公开后由首次推送新建，所以默认公开；首次推送时按 `org.opencontainers.image.source` 关联本仓并继承其访问权限，`publish-image` 用 `GITHUB_TOKEN` 推送。以后改为私有要在包的设置页操作，服务器就要用 `read:packages` 范围的 classic PAT 登录（fine-grained PAT 不能用）。首次推送后若匿名拉取报未授权（GitHub 文档写新包默认为 private，本仓 2026-12-16 实测为公开），到包的 Package settings 改为 Public。
- **构建记录与摘要**：`docker/build-push-action` 默认在 run 的 Artifacts 中上传 `<owner>~BOM-Ledger~<编号>.dockerbuild`，含构建日志、各步耗时与缓存命中，可在 Docker Desktop 的 Builds 中导入查看，镜像构建出问题时用；run 摘要中的「Docker Build summary」也由它生成，只有英文，不能配置语言。两者都保留（作者 2026-12-23）；不要时设 `DOCKER_BUILD_RECORD_UPLOAD: false`、`DOCKER_BUILD_SUMMARY: false`。
- **版本与清理**：每次 `dev` 推送留下一个 `sha-` 版本，BuildKit 的 provenance 与 attest 的签名在包页面上都显示为 untagged 版本。公开包免费；要清理时只删 untagged 且不被 `sha-` 版本引用的条目，旧的 `sha-` 版本是回退用的。

## 其他 job 与 workflow

- **`🐚 ShellCheck`**：对 `git ls-files '*.sh'` 的全部脚本执行 `shellcheck -x -P SCRIPTDIR`，要求 0 条（含 style 级）；仓库中的脚本都由本仓维护，不排除目录。
- **`🎨 Python 格式与 Lint`**（`ruff`）：运行 `ruff check` 与 `ruff format --check`，配置与版本都在 `pyproject.toml`。只检查、不改文件；不通过时在本机运行根 [`AGENTS.md`](../AGENTS.md)「开发与测试」中的命令后再推送。与 ShellCheck、文档检查一样不影响 `publish-image`（[spec](../docs/superpowers/specs/2026-12-26-ruff-format-design.md) Q4、Q7）。
- **`📝 文档检查`**（`doc-check`）：只稀疏检出 `docs`、`tests`，装 `python3-markdown-it` 后运行 `tests/tools/docs/check-headings.py`（默认的 spec 与 plan，另对 `docs/*.md` 与 `tests/README.md` 运行一次）与 `check-samples.sh`，每次完整运行（用法见 [`docs/superpowers/AGENTS.md`](../docs/superpowers/AGENTS.md)「检查」）。`compare-tokens.py` 要人逐条确认结果，不在 CI 中运行。
- **`📏 检查根 AGENTS.md 的体积`**（`agents-md-size.yml`）：`dev` 的推送与指向 `dev` 的 PR 中改了根 [`AGENTS.md`](../AGENTS.md) 时触发，超过 8,192 字节时失败。它单独成 workflow，因为主 workflow 的 `paths-ignore: '**.md'` 会让只改 `AGENTS.md` 的 `dev` 推送不触发。超限时先按 lvgl 仓的[放置原则](https://github.com/yuangezhizao/luckfox_pico_lvgl_example/blob/11497f3d57d1e74eeade30a07e79a19c0f7f2369/docs/superpowers/specs/2026-11-01-lvgl-example-agents-md-slim-design.md) §3.1 把内容移到子目录说明或代码注释。
- **`🐳 构建 .cursor/Dockerfile（不推送）`**（`cloud-env-image.yml`）：改了 `.cursor/Dockerfile` 或本 workflow 的 PR 与 `dev` 推送、每月 1 日（无缓存）与手动触发时，`docker build --check` 后构建一次、不推送，核对默认用户、`python3 -m venv`、markdown-it-py、Docker、Compose、ShellCheck、Tailscale 与 `sudo -n`。它只证明 Dockerfile 能构建，平台的 `install`、`start` 与快照仍要用草稿 Build 验证（[`.cursor/AGENTS.md`](../.cursor/AGENTS.md)「验证」）。apt 报某个包 `404  Not Found` 多是 Ubuntu 镜像同步中的瞬时不一致，Dockerfile 没改时先重跑（2026-12-16 遇到过一次，重跑即通过）。

## InvenTree App（`inventree-app.yml`）

- **用途**：从源码编译 InvenTree 官方 App，供盘点扫码；与 bom-ledger 的代码无关，不进 PR 的 CI（[盘点 spec](../docs/superpowers/specs/2026-12-22-stocktake-locations-design.md) §3.7）。
- **触发**：手动触发时输入 inventree-app 的 ref（默认 `latest`，即官方最新的 Release，也可以填 tag 或分支名）与 iOS 的 runner；改到本 workflow 或 `scripts/build-inventree-app.sh` 的 PR 上编译 `latest`。产物只上传为 artifact，不发布 Release（盘点 spec Q9）。
- **签名**：正式签名密钥只在 environment `app-signing` 中，它的部署分支规则只允许 `dev`。`android` job 只有在 `dev` 上手动触发时才进入它，这时缺少 secret 会报错；其余情况进入没有 secret 的 `app-test`，编译脚本用临时测试密钥签名，APK 文件名带 `-testkey`，只验证能编译、不能覆盖安装。要装到手机上的 APK，在 Actions 页对 `dev` 手动运行。为什么这样做与剩下的风险见盘点 spec Q10。
- **`resolve`**：编译脚本的 `resolve` 子命令把 ref 解析为提交，tag 与分支同名时取 tag；输出 ref、产物名（tag 即 tag，分支为「分支-短提交号」）与 `.fvmrc` 中的 Flutter 版本，写进 run 摘要的表格，供后两个 job 使用。没有 `.fvmrc` 的早期版本报错。后两个 job 拿到的是 ref 而不是提交号，各自再解析一次：按分支编译时，若期间上游有新提交，两个 job 会编出不同的提交；按 tag 编译不受影响。
- **`android`**：`ubuntu-24.04` 上调用编译脚本，在 `ghcr.io/cirruslabs/flutter:<版本>` 容器中编译，版本取自 App 的 `.fvmrc`。签名密钥是 `app-signing` 中的 secret `INVENTREE_APP_KEYSTORE`（base64 的 keystore，别名 `inventree`）与 `INVENTREE_APP_KEYSTORE_PASSWORD`（经标准输入写入时先去掉末尾换行，如 `tr -d '\n' < 密码文件 | gh secret set --env app-signing …`，否则换行会成为密码的一部分），与作者手机上已装的 APK 同一把，换密钥后要先卸载旧 App；`🧾 摘要` 把每个 APK 的大小与签名证书 SHA-256 写成 run 摘要中的表格，并注明是正式签名还是测试密钥。密钥另备份在作者的 R2 中。
- **`ios`**：默认在 `macos-latest`（arm64）上、可选 `macos-26-intel`，用 `subosito/flutter-action` 装同一版本的 Flutter，`--no-codesign` 编译后打成未签名的 IPA，作者用 AltStore 侧载；`🧾 摘要` 列出大小、Bundle ID、版本与最低 iOS。
- **Artifacts**：GitHub 的 run 页面只显示最新一次 attempt 的产物；只重跑失败的 job 时，之前成功的 job 的产物在前一次 attempt 中，`gh run download <run>` 能取到全部。
- **macOS runner**：GitHub 的 macOS arm64 runner 容量不足时，job 排队约 15 分钟后以「not acquired by Runner」取消（2026-12-22、12-23 多次遇到）。重跑，或手动触发时把 iOS 的 runner 选为 `macos-26-intel`。
  - Intel 机器同样能编出 iOS 的 arm64 产物：Xcode 交叉编译，与编译机的指令集无关。Xcode 26 是最后支持 Intel Mac 的版本，Flutter 3.50 起在 Intel 主机上警告、以后的版本将要求 Apple Silicon，所以 Intel 只是过渡。
  - PR 上的编译不能自动换 runner：GitHub 没有「排不到机器就换一种」的功能。可以加一个在 arm64 失败后才运行的 Intel job，但要多等 15 分钟且难以验证，未采用；PR 上 iOS 编译不是必需的检查。
- **PR 中每次推送都编译**：`pull_request` 的 `paths` 按整个 PR 的改动判断，新增本 workflow 的 PR 每次推送都会触发。
- **保留期**：公开仓库的 run 最多保留 90 天，期满后整次 run 连同摘要与 Artifacts 一起删除（[GitHub 2026-10-01](https://github.blog/changelog/2026-10-01-actions-retention-now-covers-checks-runs-and-statuses/)）；30 天内可以重跑。App 按 tag 与同一把密钥可以随时重编，过期后再手动运行一次即可；要装到手机上的版本另存到作者的 R2（盘点 spec Q9）。
- **`release`**：已注释，不发布；恢复方法写在注释中。

## 在本机运行 workflow 的步骤

`run:` 只用环境变量，可以在本机原样执行；导出步骤、模拟 `GITHUB_ENV` 的命令见 [CI plan](../docs/superpowers/plans/2026-12-16-bom-ledger-github-actions-ci.md) 附录 A.2。官方 compose 写死了 `container_name`，同一台机器上不能同时运行两个一次性实例：在 Cloud Agent 中复现 `test` 前先 `docker compose down` 掉 `~/inventree-dev` 的实例，结束后用 `.cursor/start-inventree.sh` 拉起。
