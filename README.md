# BOM-Ledger

OSHWHub（立创开源硬件平台）复刻项目的物料台账。当前版本把立创商城与淘宝的订单导入 InvenTree 作为库存账的起点，支持用手机扫码做期初盘点、登记元件柜的抽屉，并导入 BOM、列出缺料；自动找替代料、项目预留与 Jira 写回在后续版本实现。InvenTree 是库存账的唯一来源，本工具不保存库存数量。

部署与开发都由两部分组成：

| 部分 | 部署 | 开发 |
| --- | --- | --- |
| InvenTree | cn-tx-bj3-c9 上的容器 | 本机的一次性容器实例 |
| bom-ledger | Ubuntu 24.04 的系统 Python 3.12；运行镜像见 `docs/deploy.md` §5 | Ubuntu 24.04 的系统 Python 3.12 |

## 安装

目前在 Ubuntu 24.04 上用系统自带的 Python 3.12 运行，经公网端口访问 cn-tx-bj3-c9 上的 InvenTree。服务器的 CentOS Stream 9 自带 Python 3.9，低于本工具要求的 3.12，所以在服务器上要用运行镜像（`docs/deploy.md` §5）。

```bash
sudo apt install -y python3-venv
git clone git@github.com:yuangezhizao/BOM-Ledger.git && cd BOM-Ledger
python3 -m venv .venv && .venv/bin/pip install -e .
. .venv/bin/activate
export INVENTREE_API_HOST=http://<公网 IP>:<端口>
export INVENTREE_API_TOKEN=<InvenTree 令牌>
```

- Ubuntu 24.04 默认没有 `python3-venv`，缺少时 `python3 -m venv` 报 ensurepip 不可用。
- `bom-ledger` 的命令都在激活虚拟环境后的同一个终端里执行；新开终端要重新 `. .venv/bin/activate` 并设置两个环境变量。
- InvenTree 的部署、账号与 API 令牌见 `docs/deploy.md`。

## 日常流程

| 场景 | 操作 | 详见 |
| --- | --- | --- |
| 首次使用 | `bom-ledger setup`，再 `bom-ledger accounts --user <用户名>` | [命令参考](docs/cli.md) |
| 期初建账 | 按季度导出全部历史订单，`bom-ledger import-orders *.xls` | [采购订单](docs/orders.md) |
| 新订单与状态更新 | 重新导出最近一季，`bom-ledger import-orders <文件>` | [采购订单](docs/orders.md) |
| 归档已签收的订单 | 同一份导出，`bom-ledger archive-orders <文件> --out lcsc/`，提交 `lcsc/` 的改动 | [采购订单](docs/orders.md) |
| 打印抽屉标签 | `bom-ledger labels --small --out labels/`，在咕咕机 App 中打印 PNG，剪开贴到抽屉把手上 | [期初盘点](docs/stocktake.md) |
| 期初盘点 | 用 App 扫抽屉标签、再连续扫袋子 | [期初盘点](docs/stocktake.md) |
| 补商品图片 | 导入新订单后，`bom-ledger import-images --images <目录>` | [采购订单](docs/orders.md) |
| 归档 BOM | PCB 下单后在 `bom/boards.csv` 加一行，`bom-ledger archive-bom <原始导出>`，提交 `bom/` 的改动 | [BOM](docs/bom.md) |
| 导入 BOM、看缺料 | `bom-ledger prepare-bom` 生成整理表，填好后 `bom-ledger import-bom <整理表…>`；买到新料后再运行一次 | [BOM](docs/bom.md) |
| 淘宝采购 | 导出订单，`bom-ledger match-taobao` 生成对应表，核对后 `import-taobao`、`archive-taobao` | [采购订单](docs/orders.md) |

## 文档

| 文档 | 什么时候看 |
| --- | --- |
| [`docs/deploy.md`](docs/deploy.md) | 在服务器上部署与升级 InvenTree、装插件、建账号与 API 令牌、备份与恢复、用运行镜像运行 `bom-ledger` |
| [`docs/orders.md`](docs/orders.md) | 导出与导入立创订单、归档、淘宝采购、补商品图片，以及导入后在 InvenTree 中怎么看 |
| [`docs/bom.md`](docs/bom.md) | 导出、整理、归档与导入 BOM，看缺哪些料 |
| [`docs/stocktake.md`](docs/stocktake.md) | 打印抽屉标签、安装扫码用的 App、用 App 盘点 |
| [`docs/settings.md`](docs/settings.md) | `setup` 固化哪些设置、什么时候运行，库存历史、报告与显示偏好 |
| [`docs/cli.md`](docs/cli.md) | 查命令的参数、环境变量、输出与报错 |
| [`tests/README.md`](tests/README.md) | 运行测试、测试的目录与新增约定 |

## 开发

集成测试会写入数据，只能指向一次性实例，绝不能指向 cn-tx-bj3-c9 上的正式实例。

按「安装」克隆本仓库、建好虚拟环境后，在本仓根目录安装开发依赖并准备一次性 InvenTree 实例：

```bash
.venv/bin/pip install -e ".[dev]"
bash scripts/inventree-dev.sh ~/inventree-dev
(cd ~/inventree-dev && docker compose up -d)
```

- 脚本做什么见脚本中的注释，可以重复运行；Cloud Agent 的 `install` 与 CI 用的是同一个脚本。
- 官方 `.env` 的站点地址是 `http://localhost`，由 Caddy 监听 80 端口，所以 API 地址就是 `http://localhost`。
- 开发实例在 `.env` 里直接写管理员账号 `admin` / `dev-admin-pass`，启动时自动创建；部署时不要这样做，改用 `invoke superuser`。
- 让本机的 `git blame` 跳过只改格式的提交（GitHub 上自动生效），每个克隆运行一次：`git config blame.ignoreRevsFile .git-blame-ignore-revs`。
- 换成全新实例：`docker compose down` 后删除数据目录（`.env` 中 `INVENTREE_EXT_VOLUME` 指向的目录），再运行脚本。

运行测试、测试的目录与新增约定见 `tests/README.md`。Cursor Cloud Agent 中 `.venv` 与一次性实例已就绪，运行测试的命令见根目录的 `AGENTS.md`。GitHub Actions 在每个指向 `dev` 的 PR 上用同样的一次性实例运行全部测试（`.github/AGENTS.md`）。
