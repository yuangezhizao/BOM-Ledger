# AGENTS

## 交互约定

- 与本仓库交互时，请始终使用中文回复（代码、路径、命令除外）。
- 进入开发、开发完成后的审查、调用子代理，都先征求作者同意；调用子代理前说明用途、模型与思考等级。
- 待办清单在 `/cursor/stores/self/docs/roadmap.md`，不进仓库；做完或发现新待办时更新。

## 优先级

- 作者在对话中的当次指令优先于本文件，本文件优先于技能中的流程要求。superpowers 等技能的流程只作可选参考，不必为它停下或补做步骤；讨论需求与方案一律用 `grilling`，不用 `brainstorming`；spec 与 plan 仍按 [`docs/superpowers/AGENTS.md`](docs/superpowers/AGENTS.md) 的写法与格式写。
- 因本文件或技能而停下、请求确认或偏离任务时，说明是哪个文件的哪一句。

## 项目

- `bom-ledger` 是 OSHWHub 复刻项目的物料台账命令行工具，把立创商城与淘宝的订单与 BOM 导入 InvenTree；用法见 [`README.md`](README.md)，其「文档」一节是 `docs/` 下各文档的索引。
- InvenTree 是库存账的唯一来源，本工具不保存库存数量，也没有本地状态。
- 真实订单导出与 BOM 不进仓库（导出含收货人），测试只用合成数据；只有归档 `lcsc/`、`taobao/` 进仓库，它们不含收货人、快递单号、发票号、淘宝昵称与私人商品。令牌只经环境变量传入。
- 集成测试会写入数据，只能指向一次性实例，绝不能指向 cn-tx-bj3-c9 上的正式实例。

## 开发与测试

- Python 用系统的 3.12，虚拟环境在仓库根目录的 `.venv`，Cloud Agent 的 `install` 已装好开发依赖；分支改了 `pyproject.toml` 时重跑 `.venv/bin/pip install -e ".[dev]"`。
- 一次性 InvenTree 1.7.6 在 Cloud Agent 启动时自动运行，API 地址 `http://localhost`（[`.cursor/AGENTS.md`](.cursor/AGENTS.md)）；不在 Cloud Agent 中时按 README「开发」自建。
- 运行全部测试（取令牌的 `name` 必须唯一，原因见 [`tests/README.md`](tests/README.md) §1；不设置这三个变量时只跑单元测试）：

```bash
export INVENTREE_API_HOST=http://localhost BOM_LEDGER_TEST_INSTANCE=1
export INVENTREE_API_TOKEN=$(curl -s -u admin:dev-admin-pass "http://localhost/api/user/token/?name=agent-$(date +%s%N)" | python3 -c "import json,sys;print(json.load(sys.stdin)['token'])")
.venv/bin/pytest -q -W error::DeprecationWarning
```

- 测试的目录、分类与新增约定见 [`tests/README.md`](tests/README.md)。一次性实例导入了真实订单后，集成测试会报错停止，改看 CI。
- 提交 Python 改动前运行 `.venv/bin/ruff check --fix . && .venv/bin/ruff format .`；CI 只检查，不代为修改。
- 新增或修改 shell 脚本先跑 `shellcheck -x -P SCRIPTDIR <脚本>`，要求 0 条（含 style 级）。
- 改了 spec 或 plan 跑 `python3 tests/tools/docs/check-headings.py`，改了 `docs/*.md` 或 `tests/README.md` 时把文件作为参数传入（[`docs/superpowers/AGENTS.md`](docs/superpowers/AGENTS.md)「检查」）；改了 `.cursor/` 或 `scripts/inventree-dev.sh` 按 `.cursor/AGENTS.md`「验证」一条验证。plan 另有要求时以 plan 为准。
- CI 运行全部测试，集成测试不能 skipped；`dev` 上通过后发布运行镜像（触发条件见 `.github/AGENTS.md`）。同一 PR 的新推送会取消正在运行的 CI，只改文档的修订尽量攒到一起推送。

## 提交约定

- 标题按 [cz-conventional-emoji v1.1.8](https://github.com/gaoac/cz-conventional-emoji/blob/v1.1.8/engine.js#L21) 的格式 `<type>(<scope>): <emoji> <描述>`：先选与改动相符的 gitmoji，type 由 emoji 决定（取该文件的 `GITMOJI_TYPE_MAP`，未列出的取 gitmoji 名称），如 ✨ `feat`、🐛 `fix`、📝 `docs`、✅ `test`、👷 `ci`、🔧 `chore`、🔨 `hammer`、💡 `comments`；scope 必填，取改动所在的模块，常用的见 `git log`；描述用一句动宾短语，不加句号。例外：`.cursor/Dockerfile` 的提交沿用各仓惯用的 `chore(cloud-env): 🐳`，根目录 `Dockerfile` 用 `chore(docker): 🐳`。
- 一个提交只做一件事，一句话说不清就拆开；功能的测试与说明文档放进该功能的提交，不属于任何功能的文档才单独提交。
- 正文写 diff 看不出的内容：要解决的问题与根因、为什么选这个做法（必要时写被否决的替代）、副作用与合并后须知；不复述改了哪些文件，不写过程；每个提交都写正文，简单改动写一条原因即可。
- 正文写成「- 」开头的要点，每条只讲一件事。
- 关联的 spec 写成文末脚注 `Refs: docs/superpowers/specs/<文件>.md §X`，它不能代替正文中的原因。
- spec 与 plan 放在 PR 的最后一个提交。

## 去向表

| 要做的事 | 先读 |
|---|---|
| 改 Cloud Agent 环境：`.cursor/` 下的文件 | [`.cursor/AGENTS.md`](.cursor/AGENTS.md) |
| 改 workflow、排查 CI 失败 | [`.github/AGENTS.md`](.github/AGENTS.md) |
| 推进 PR，写或改 `docs/superpowers/` 下的 spec、plan | [`docs/superpowers/AGENTS.md`](docs/superpowers/AGENTS.md) |
| 写或改测试 | [`tests/README.md`](tests/README.md) |
| 了解设计决策与 InvenTree 的实测行为 | `docs/superpowers/specs/` 中对应主题的 spec |
| 改命令的参数、输出或报错，或导入、盘点、部署的做法 | 同步 `docs/` 下对应的文档，索引在 README「文档」 |
| 写或改说明文档 | 一件事只在一处写正文，其他地方写一句指针；例外是安全警告与本文件中的常用命令。`docs/*.md` 与 `tests/README.md` 的标题编号、新节加在末尾，引用写 §N；README 与各 `AGENTS.md` 不编号，引用写「节名」 |
| 推送报 `Invalid username or token`、整理提交、并行审查、草稿 Build 等以前用过的做法 | [`docs/superpowers/AGENTS.md`](docs/superpowers/AGENTS.md)「可沿用的做法」 |
| 新增给 agent 的约定 | 本文件只写几乎每个任务都用得到、读代码推不出来的内容，其余写进对应目录的 `AGENTS.md`；本文件不超过 8 KiB |

## Cursor Cloud specific instructions

只适用于 Cursor Cloud Agent 的 VM。

- **身份**：提交身份为仓库配置的 `Cursor Agent <cursoragent@cursor.com>`，带 SSH 签名。环境注入了 `GIT_AUTHOR_*`、`GIT_COMMITTER_*` 时，提交、rebase 前要加 `env -u GIT_AUTHOR_NAME -u GIT_AUTHOR_EMAIL -u GIT_COMMITTER_NAME -u GIT_COMMITTER_EMAIL`。
- **`Co-authored-by` 尾注**：`.git/config` 的 `core.hooksPath` 指向 `~/.cursor/agent-hooks/<id>/`，其中的 `commit-msg` 与 `prepare-commit-msg` 由 Cursor 生成，会把发起本次 Run 的 Cursor 账户追加为 `Co-authored-by`（`prepare-commit-msg` 在 `--no-verify` 时也运行）。用 pi 开发时不带该尾注，只以 Cursor 用户为作者；在 Cursor 中开发时允许带，地址只能是 `远哥制造 <yuangezhizao@users.noreply.github.com>`。
  - 提交前查看两个 `*.cursor.co-author` 文件中的 `CO_AUTHORS`：用 pi 时清空，在 Cursor 中不是该地址就改成它。Cursor 会在 Run 中途重新生成这两个文件，每次提交前都要查看。
  - 不要用 `--no-verify`（`pre-commit` 做密钥扫描）；推送前用 `git log --format=%B origin/dev..HEAD | grep -i co-authored-by` 确认符合上面的约定。
- **保留作者时间**：rebase（含 fixup、reword）和 `--amend` 都要保留 author time，committer time 可以变化。不要用 `--reset-author`、`--ignore-date`、`--date`，也不用 `--committer-date-is-author-date`。
- **PR 与 GitHub 账户**：git 操作默认用自带的 `cursor` 凭据，即直接 `git push origin`。只有它不可用（过期，或 `gh` 返回 403 `Resource not accessible by integration`）和评论 PR 时，才用作者账户（`gh auth token --user yuangezhizao`）；没有登录时请作者 `gh auth login`，登录随时可能被环境刷新覆盖。创建、更新 PR 用 Cursor 的 PR 管理工具，没有时用作者账户。
- **打码**：`git remote -v`、push 报错可能显示带令牌的地址，输出前要先打码。
