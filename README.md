# BOM-Ledger

OSHWHub（立创开源硬件平台）复刻项目的物料台账。当前版本把立创商城订单导入 InvenTree 作为库存账的起点，并支持用手机扫码做期初盘点、登记元件柜的抽屉；BOM 齐套、项目预留与 Jira 写回在后续版本实现。InvenTree 是库存账的唯一来源，本工具不保存库存数量。

部署与开发都由两部分组成：

| 部分 | 部署 | 开发 |
| --- | --- | --- |
| InvenTree | cn-tx-bj3-c9 上的容器 | 本机的一次性容器实例 |
| bom-ledger | Ubuntu 24.04 的系统 Python 3.12；运行镜像见「部署 → bom-ledger」 | Ubuntu 24.04 的系统 Python 3.12 |

## 部署

### InvenTree

在 cn-tx-bj3-c9 上执行：

```bash
mkdir -p ~/inventree && cd ~/inventree
for f in docker-compose.yml .env Caddyfile; do curl -fsSL -o "$f" "https://raw.githubusercontent.com/inventree/InvenTree/1.7.6/contrib/container/$f"; done
# 编辑 .env：INVENTREE_SITE_URL="http://<公网 IP>:<端口>"，INVENTREE_HTTP_PORT=<端口>，INVENTREE_DB_PASSWORD 改成随机值，INVENTREE_TAG=1.7.6
cat > docker-compose.override.yml <<'YAML'
services:
  inventree-proxy:
    environment:
      INVENTREE_SITE_URL: "http://"
YAML
docker compose run --rm inventree-server invoke update
docker compose run --rm inventree-server invoke superuser
docker compose up -d
```

- 镜像（`INVENTREE_TAG`）与下载的 compose 文件都锁定为开发时验证过的 1.7.6，升级前先在一次性实例上跑集成测试。
- `invoke superuser` 交互式创建管理员账号；官方 `.env` 里的 `INVENTREE_ADMIN_*` 默认是注释掉的，不建账号就无法登录，也取不到 API 令牌。
- 服务器：cn-tx-bj3-c9 是腾讯云轻量应用服务器（CentOS Stream 9），已装 Docker 29.9.2。
- 数据库：用 compose 自带的 Postgres 17 容器；云数据库 MySQL 5.6 低于 InvenTree 要求的 8.0.11，不能用。
- 对外访问：公网 IP 加非标准端口，不启用 HTTPS；令牌与密码经 HTTP 明文传输。
- 防火墙：只对该端口放行并限制来源 IP，不要放行 443 与 8000；家里宽带 IP 变化后要更新来源 IP。
- Caddy（compose 自带的反向代理容器 inventree-proxy）在容器内监听的端口取自 `INVENTREE_SITE_URL`：直接写成带端口的地址会与 `INVENTREE_HTTP_PORT` 的映射对不上，所以上面的 override 把代理容器单独覆盖为 `http://`。这个覆盖在桥接网络下尚未实测，部署后先确认能从公网端口打开界面。
- 保持 compose 默认的容器网络，不要改成 host 网络。
- 国内拉取 Docker Hub 镜像不稳定时，给 Docker 守护进程配内网 Windows 机器上的 HTTP 代理，或配置镜像加速。
- 容器访问不了 PyPI 时 `invoke update` 会失败，改用 `docker compose run --rm inventree-server invoke migrate`，再执行 `docker compose run --rm inventree-server invoke static`。
- 界面要经 Caddy 访问；直连 8000 端口会出现 INVE-E1 空白页。
- 实测内存约 1.9 GB，镜像约 2.9 GB。
- 备份：见下文「备份与恢复」，外加服务器快照。
- 迁移：服务器到期（2027-09-23）与 CentOS Stream 9 停止维护（2027-05-31）前，用 InvenTree 备份迁到新机器。

装条码插件：在服务器上克隆本仓库，运行 `bash scripts/inventree-plugin.sh ~/inventree`，再运行 `bom-ledger setup` 启用。插件让 App 扫立创袋子时直接打开对应的库存、扫立创送货单时打开对应的采购单；脚本做什么见其开头的注释。升级 InvenTree 或更新本仓库后重新运行。

生成 API 令牌：SSH 登录 cn-tx-bj3-c9，在服务器本机请求 `/api/user/token/`，返回 JSON 中的 `token` 即是。不要从外部经公网发送用户名与密码；具体命令部署时实测后补充。

#### 备份与恢复

`scripts/inventree-backup.sh` 把实例的数据库与上传文件备份到 rclone 的目标，保留 30 天；做法与跳过的规则见脚本开头的注释。rclone 要 1.59 以上（Ubuntu 24.04 自带的 1.60.1 连 R2 会先报 501，用[官方二进制](https://rclone.org/install/)），远端写在 `~/.config/rclone/rclone.conf`，权限 600。

```bash
bash scripts/inventree-backup.sh --force ~/inventree r2:<桶>/bom-ledger/backup/inventree
# crontab：每小时检查一次
17 * * * * cd <本仓库> && PATH=/usr/local/bin:/usr/bin:/bin bash scripts/inventree-backup.sh ~/inventree r2:<桶>/bom-ledger/backup/inventree >> ~/inventree-backup.log 2>&1
```

- 不带 `--force` 时，目标中 6 小时内已有备份就跳过；盘完一批料后带 `--force` 手动运行一次。
- 恢复：把要用的 `InvenTree-db-*.psql.bin.gz` 与 `InvenTree-media-*.tar.gz` 复制回数据目录的 `backup/`（该目录属于容器中的 root，宿主机上要 `sudo`），再 `docker compose run --rm inventree-server invoke restore`，默认取最新的一份；指定文件用 `--db-file`、`--media-file`。恢复前先停掉 server 与 worker。

#### 扫码用的 App

盘点用 InvenTree 官方 App（MIT 许可）扫码。商店版收费（iOS 国区 ¥58、Google Play $8.99）；本仓库的 `InvenTree App` workflow 从源码编译同一个 App，在 Actions 页手动运行，APK 与 IPA 在该次 run 的 Artifacts 中。输入、产物与保留期见 `.github/AGENTS.md`「InvenTree App」。

- 安卓：装 `inventree-app-<版本>-arm64-v8a.apk`。与商店版签名不同，两者不能同时装；升级时装新编的 APK 直接覆盖。只有在 `dev` 上手动运行才用正式密钥签名；PR 与其他分支编出的文件名带 `-testkey`，不能覆盖安装。
- iPhone：IPA 未签名，用 AltStore Classic 侧载（AltServer 装在同一 Wi-Fi 下常开的 Mac 上）；免费 Apple ID 的 App 7 天过期，靠 AltServer 刷新，最多同时装 3 个侧载 App。系统要 iOS 15.6 以上。GitHub 的 arm64 macOS 机器排不到时，手动运行时把 iOS 的 runner 选为 `macos-26-intel`。
- 本地编译：`scripts/build-inventree-app.sh`，用法见脚本开头。
- 连接：服务器地址填 `http://<地址>`，用户名与密码同网页；App 自带网络库，不要求 HTTPS。

### bom-ledger

目前在 Ubuntu 24.04 上用系统自带的 Python 3.12 运行，经公网端口访问 cn-tx-bj3-c9 上的 InvenTree。服务器的 CentOS Stream 9 自带 Python 3.9，低于本工具要求的 3.12，所以在服务器上要用运行镜像（见下文「运行镜像」）。

```bash
sudo apt install -y python3-venv
git clone git@github.com:yuangezhizao/BOM-Ledger.git && cd BOM-Ledger
python3 -m venv .venv && .venv/bin/pip install -e .
. .venv/bin/activate
export INVENTREE_API_HOST=http://<公网 IP>:<端口>
export INVENTREE_API_TOKEN=<InvenTree 令牌>
```

- Ubuntu 24.04 默认没有 `python3-venv`，缺少时 `python3 -m venv` 报 ensurepip 不可用。
- 以下命令都在激活虚拟环境后的同一个终端里执行；新开终端要重新 `. .venv/bin/activate` 并设置两个环境变量。

#### 运行镜像

仓库根目录的 `Dockerfile` 构建只含 `bom-ledger` 的运行镜像。CI 在 `dev` 上测试通过后把它推到 GHCR 的公开包 `ghcr.io/yuangezhizao/bom-ledger`，匿名即可拉取：tag `dev` 随 `dev` 分支更新，`sha-<7 位提交号>` 对应一个提交，正常只在首次发布时写入。

```bash
docker pull ghcr.io/yuangezhizao/bom-ledger:dev
cd <订单导出所在目录>
docker run --rm --network inventree_default -e INVENTREE_API_HOST=http://inventree-server:8000 -e INVENTREE_API_TOKEN -v "$PWD:/work:ro" ghcr.io/yuangezhizao/bom-ledger:dev import-orders *.xls
```

- 回退或固定版本：拉取 `:sha-<7 位提交号>`，或按 CI run 摘要中的 digest 拉取 `@sha256:…`。在同一提交上重跑发布会用同一份源码的新构建覆盖 `sha-` tag，需要逐字节固定时按 digest 拉取。
- 核对镜像由本仓 `dev` 上的 CI 构建（可选，要装 `gh` 并登录）：`gh attestation verify oci://ghcr.io/yuangezhizao/bom-ledger:dev --repo yuangezhizao/BOM-Ledger --source-ref refs/heads/dev --signer-workflow yuangezhizao/BOM-Ledger/.github/workflows/bom-ledger-ci.yml@refs/heads/dev`。
- 本地构建（开发用）：`docker build -t bom-ledger .`，运行时把镜像名换成 `bom-ledger`。
- 在 InvenTree 所在的机器上运行：容器加入 InvenTree compose 的默认网络 `inventree_default`，直连 server，令牌不经公网传输。
- 先在宿主机设置环境变量 `INVENTREE_API_TOKEN`；`-e` 只写变量名，令牌不出现在命令行中。
- 导出文件以只读方式挂到容器的 `/work`，`*.xls` 由宿主机的 shell 展开为文件名，所以要在导出所在目录运行。
- 运行 `setup`、`--version` 时把最后的 `import-orders *.xls` 换掉即可。

## 日常流程

| 场景 | 操作 |
| --- | --- |
| 首次使用 | `bom-ledger setup` |
| 期初建账 | 按季度导出全部历史订单，`bom-ledger import-orders *.xls` |
| 新订单与状态更新 | 重新导出最近一季，`bom-ledger import-orders <文件>` |
| 归档已签收的订单 | 同一份导出，`bom-ledger archive-orders <文件> --out lcsc/`，提交 `lcsc/` 的改动 |
| 打印抽屉标签 | `bom-ledger labels --small --out labels/`，在咕咕机 App 中打印 PNG，剪开贴到抽屉把手上 |
| 期初盘点 | 用 App 扫抽屉标签、再连续扫袋子，见下文「盘点」 |
| 淘宝采购 | 在 InvenTree 界面录入 |

- 导出入口：立创商城「我的订单 → 导出物料明细」，单次最多 3 个月。
- 导入后的数量是累计购买量，不是实际在库量；盘点时只登记位置，数量在要用这颗料时再清点（见下文「盘点」）。
- 缺货时立创只发一部分或不发，导出的「订购数量」已是实发数量，金额已扣除退款，按它收货即可。
- 导入时品牌与型号建为制造商零件，封装写成零件参数「封装」；下单、发货、签收时间与快递、发票信息写成采购单参数；运费写成采购单的附加行「运费」，描述带快递单号；收货的库存批号为订单编号。
- 合并发货的运费只记在立创记账的那张订单上，合并后退回的运费在重新导入时从附加行删去；采购单收货后不再改动附加行。
- 归档只写已签收的订单，每张订单一个 `lcsc/orders/<订单编号>.csv`，另有索引 `lcsc/orders.csv`；不含收货人、快递单号、发票号与开票时间。已归档的订单内容变了时报错，不覆盖。
- 重复导入时，未签收的订单更新状态、参数与运费，有签收日期后才收货到「待分拣区」；已收货的采购单只补缺的参数。
- 导入后才在立创商城取消的订单，重新导出导入后对应的采购单会被取消；已收货完成的采购单不动，要退货时在 InvenTree 里手工处理。
- 淘宝采购：建「淘宝-店铺名」供应商与采购单，行备注写渠道、券、项目；立创有售的料用 C 编号（立创商城的商品编号，如 C2907002）作零件编号。

### 盘点

用 InvenTree 官方 App 扫码（App 的安装见「部署 → 扫码用的 App」）。插件要先装好，`setup` 已建好抽屉并启用插件。App 跟随手机语言显示中文或英文，下表两种都列出。

| 要做的事 | 在哪里 | 中文界面 | 英文界面 |
| --- | --- | --- | --- |
| 打开抽屉 | 底栏的扫码图标，扫抽屉标签 | 扫描条形码 | Scan Barcode |
| 把有料的袋子移进抽屉 | 抽屉的库位页，右下角「⋯」，再逐个扫袋子 | 扫描库存项 | Scan stock item |
| 空袋记为 0 | 底栏扫码扫空袋，打开库存项页，右下角「⋯」，数量填 0 | 盘点库存 | Count Stock |
| 开箱核对一张订单 | 底栏扫码扫送货单顶部的一维码，打开采购单 | 扫描条形码 | Scan Barcode |

- 移进抽屉时数量不变，也不算清点；库存项页的「最近库存盘点」（Last Stocktake）为空即未清点。
- 计数为 0 后库存项显示「不可用」（Unavailable），仍在原库位，不再出现在「在库」列表中。
- **在「扫描库存项」中不要扫别的抽屉标签**：App 会把那个抽屉整个挪成当前抽屉的子库位。扫错了运行一次 `bom-ledger setup` 即可移回。空袋也不要在这里扫，否则只会被移进抽屉。
- 抽屉库位页的其他按钮不用：「扫描收货」（Scan Received Parts）按采购单收货，导入时已收过货；「转移库存地点」（Transfer Stock Location）把整个抽屉挪到别的库位下；「分配条形码」（Assign Barcode）给抽屉另绑一个码。
- 已完成项目的料放在抽屉的项目格中时，在 App 或网页中于该抽屉下新建子库位，名称带项目号，如 `A-R03-P29`，再 `bom-ledger labels A-R03-P29 --out labels/` 打它的标签。
- 淘宝买的料没有导入，袋子上也没有立创二维码，盘点时先不处理。

## 在 InvenTree 中查看

导入后的一张立创订单在 InvenTree 中的样子：

```mermaid
flowchart TD
    PO["采购单 PO-0173<br/>供应商：立创商城<br/>供应商订单号：SO…"] --> L["商品行 ×N"]
    PO --> X["附加行：运费"]
    PO --> PP["参数：下单时间、快递单号、签收日期…"]
    L --> SP["供应商零件<br/>SKU = C 编号"]
    SP --> P["零件<br/>IPN = C 编号"]
    SP --> MP["制造商零件<br/>品牌 + 型号"]
    MP --> P
    P --> C["分类：元件 / 贴片电阻"]
    P --> PA["参数：封装"]
    L -->|收货| S["库存项<br/>库位：待分拣区<br/>批号：SO…"]
    S --> P
```

| InvenTree 中的名称 | 是什么 | 在本工具中对应 |
| --- | --- | --- |
| Part（零件） | 一种料，不论在哪买、买了几次 | 一个 C 编号，如 C2907015 |
| Category（分类） | 零件的目录 | 「元件 / 贴片电阻」，按立创的商品类型建 |
| Manufacturer Part（制造商零件） | 某个品牌的某个型号 | FOJAN(富捷) FRC0603F2202TS |
| Supplier Part（供应商零件） | 在某家店的商品，带店铺的编号与链接 | 立创商城的 C 编号，链接到立创搜索 |
| Purchase Order（采购单） | 一次购买 | 一张立创订单；运费在附加行，快递单号等在参数 |
| Stock Item（库存项） | 一批实物，有数量、库位与批号 | 收货后的一包料，批号即订单编号 |
| Location（库位） | 实物放在哪 | 「待分拣区」，以后分到「元件柜」的格位或「项目袋」 |
| Parameter（参数） | 挂在零件或采购单上的「名称：值」 | 零件的「封装」；采购单的下单时间、快递单号等 |

- 采购单编号 `PO-0173` 是 InvenTree 自己的流水号；立创的订单编号在「供应商订单号」与库存项的批号中。
- 采购单的下单日期（Issue Date）与完成日期（Completion Date）由 InvenTree 在导入时写成当天，不能修改；立创的下单、发货与签收时间看采购单的参数。
- 全局搜索零件时会查名称、描述、IPN、关键词、分类、制造商型号与 SKU，不查品牌与参数，所以零件的关键词仍写「品牌 封装」。
- 想看一张订单收进来的料：在库存列表中按批号筛选订单编号。
- 采购单的总价可能出现 `9.999995` 这样的尾差：立创导出的单价是小计除以数量，除不尽时有 10 位小数，InvenTree 只存 6 位，乘回数量后与小计最多差 0.0001 元。

## 命令参考

完整选项以 `bom-ledger --help` 与 `bom-ledger <命令> --help` 为准。

| 命令 | 参数 | 作用 |
| --- | --- | --- |
| `bom-ledger setup` | 无 | 建库位树与元件柜的 45 个抽屉、立创商城供应商与「元件」分类，启用条码插件，库存归零时不删库存项；可重复执行 |
| `bom-ledger import-orders <文件…>` | 一个或多个 `.xls`、`.xlsx` 文件，不接受目录 | 导入立创商城的订单明细导出 |
| `bom-ledger archive-orders <文件…> --out <目录>` | 同上；`--out` 为归档目录 | 把已签收的订单写成 CSV，不连接 InvenTree |
| `bom-ledger labels [库位名…] --out <目录> [--small]` | 库位名可省；`--out` 为输出目录；`--small` 为把手用的小标签 | 生成咕咕机 GT1 打印的库位标签 PNG |
| `bom-ledger --version` | 无 | 显示版本号 |

`setup`、`import-orders` 与 `labels` 都从环境变量读取 InvenTree 的连接信息（`archive-orders` 不需要）：

- `INVENTREE_API_HOST`：InvenTree 地址，带 `http://`，如 `http://<公网 IP>:<端口>`。
- `INVENTREE_API_TOKEN`：API 令牌，生成方式见「部署」中的 InvenTree 一节。只能含可见的 ASCII 字符，混入空格或换行时报错。

`setup` 输出两行：

- `待分拣区=<pk> 元件柜=<pk> 项目袋=<pk> 立创商城=<pk>`：三个库位与立创商城供应商在 InvenTree 中的主键。
- `抽屉 45（新建 N，移回 K），条码插件已启用，归零不删 改动库存项 M`：抽屉 `A-L01`…`B-R09` 建在 `元件柜/A`、`元件柜/B` 下；InvenTree 默认在库存数量减到 0 时删掉库存项，`setup` 关掉这个默认值并逐条改掉已有的库存项，用光的料仍能查到。再执行时 N、K、M 都是 0。
- 移回：抽屉被挪到别的库位下时（如在 App 的「扫描库存项」中扫了另一个抽屉的标签），`setup` 按名称找到它并移回原来的柜下，不会再建一个同名的抽屉。
- 实例中没有条码插件时报错，先按「部署」装插件。

`import-orders` 输出一行计数：

| 计数 | 含义 |
| --- | --- |
| 订单行 | 解析出的未取消订单的商品行数，多份导出中重复的行只算一次 |
| 新建零件 | 本次新建的零件数；立创商城供应商零件随之新建，不单独计数 |
| 新建采购单 | 本次新建并下单的采购单数 |
| 收货 | 本次收货到「待分拣区」的采购单数 |
| 更新状态 | 本次设置或改变自定义状态的采购单数 |
| 取消 | 本次随立创取消的采购单数 |
| 写入参数 | 本次新建或改动的采购单参数数 |
| 写入运费 | 本次新建、改动或删去的运费附加行数 |

再导入同一批文件时，除订单行外都是 0。

`labels` 每写一个文件输出一行，如 `A-L.png 18 张`：

- 不给库位名时为元件柜的全部抽屉，每列一个文件：`A-L.png`、`A-R.png`、`B-L.png`、`B-R.png`；给库位名时这些库位写在一个 `labels.png` 中，库位名不存在或有重名时报错。
- 每张 48×25 mm（384×200 点），左边是 InvenTree 的库位二维码，右边是库位名与描述最后一段的高度（如 `4cm`）；只印英文与数字，不需要中文字体。张与张之间有虚线。
- `--small`：每张 48×14 mm（384×112 点），贴在抽屉把手上（展开约 15 mm 高）；二维码约 12.5 mm 见方，只印库位名，在二维码右侧居中、尽量大，只沿横虚线剪开。图片不要裁窄：咕咕机 App 按纸宽缩放图片，裁窄后打出来会被放大。
- 咕咕机 App 中选「图片」打印：打印模式「文字增强」、纸张「官方热敏不干胶」、打印浓度「加深」，不加页眉页脚；作者实测这样打出的标签都能扫出来，「原图打印」与「适中」也可以。剪开即可贴。

`archive-orders` 输出「已签收订单 N，新写入 N，已存在且相同 N」。

出错时：

- 配置、连接、InvenTree 请求与文件格式的错误不打印 traceback，最后输出一行 `Error: …`，退出码为 1。
  - 连接或请求失败时，官方库自己的诊断日志会先写到 stderr。
  - 导入中途断网或超时，检查网络后重新执行同一命令；已写入的不会重复。
  - 重新执行时若提示采购单停在待下单状态，按提示在 InvenTree 删除该采购单后再导入。
- 命令或参数用错（如没有给文件、传了目录）时提示用法，退出码为 2。
- 全部文件解析完才连接 InvenTree，任何一份文件有错都不会写入。

## 开发

### 一次性 InvenTree 实例

集成测试会写入数据，只能指向一次性实例，绝不能指向 cn-tx-bj3-c9 上的正式实例。

在本仓根目录运行（克隆见下一节）：

```bash
bash scripts/inventree-dev.sh ~/inventree-dev
(cd ~/inventree-dev && docker compose up -d)
```

- 脚本从 InvenTree 的 1.7.6 标签下载官方的 `docker-compose.yml`、`.env`、`Caddyfile`，`.env` 锁定 `INVENTREE_TAG=1.7.6` 并写入开发用管理员账号，再拉取镜像、`invoke update` 初始化数据库；可以重复运行。Cloud Agent 的 `install` 与 CI 用的是同一个脚本。
- 官方 `.env` 的站点地址是 `http://localhost`，由 Caddy 监听 80 端口，所以 API 地址就是 `http://localhost`。
- 开发实例在 `.env` 里直接写管理员账号 `admin` / `dev-admin-pass`，启动时自动创建；部署时不要这样做，改用 `invoke superuser`。
- 换成全新实例：`docker compose down` 后删除数据目录（`.env` 中 `INVENTREE_EXT_VOLUME` 指向的目录），再运行脚本。

### bom-ledger

```bash
sudo apt install -y python3-venv
git clone git@github.com:yuangezhizao/BOM-Ledger.git && cd BOM-Ledger
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
```

运行测试、测试的目录与新增约定见 `tests/README.md`。Cursor Cloud Agent 中 `.venv` 与一次性实例已就绪，运行测试的命令见根目录的 `AGENTS.md`。GitHub Actions 在每个指向 `dev` 的 PR 上用同样的一次性实例运行全部测试（`.github/AGENTS.md`）。
