# BOM-Ledger — 期初盘点与元件柜格位设计规格

- **日期**：2026-12-22
- **状态**：已合并（PR [#5](https://github.com/yuangezhizao/BOM-Ledger/pull/5)，合并提交 `ea3c02a`）；Q1–Q10 均已定；本 VM 实例、App 编译与作者扫码打印的验证见 plan §5.1–§5.3；合并前审查与 Codex 的审查除一条作者决定不处理的上游供应链风险（Q10）外无遗留问题，结果见 plan §5.4；正式签名的 APK 已由作者在 `dev` 上手动运行 `InvenTree App` 核对（plan §7）
- **分支**：`pi/stocktake-locations`，起点 `origin/dev` `7318534`（PR [#4](https://github.com/yuangezhizao/BOM-Ledger/pull/4) 合入），PR [#5](https://github.com/yuangezhizao/BOM-Ledger/pull/5)
- **范围来源**：
  - PR1 spec [`2026-11-30-lcsc-order-import-design.md`](2026-11-30-lcsc-order-import-design.md) §3.5「穿插进行」的第 1 项「期初实物盘点与元件柜格位登记，可能要开发扫码 App」与 Q2。
  - 作者 2026-12-22 要求：第一次库存摸底耗时长，要先定扫码方式，排在 BOM 导入之前（§3.8）；README 的「导入写入的全部字段」表移出 README。
- **参考实现**：
  - 条码插件参照 InvenTree 1.7.6 自带的 `LCSCPlugin`（`plugin/builtin/suppliers/lcsc.py`）解析立创二维码，改为返回库存项（§2.3、§2.5）。
  - App 的编译参照 inventree-app 自己的 CI（`.github/workflows/android.yaml`、`ios.yaml`）与社区的 [apk-builder](https://github.com/laurensramandt/inventree-mobile-app-apk-builder)。
- **关联计划**：[`../plans/2026-12-22-stocktake-locations.md`](../plans/2026-12-22-stocktake-locations.md)

---

## 1. 背景与目标

导入立创订单后，InvenTree 中每条库存的数量是累计购买量，全部在「待分拣区」；已被各项目用掉多少、每颗料放在哪个抽屉都不知道（PR1 spec Q2）。作者有两个元件柜共 45 个抽屉，用光的元件袋没有扔，已完成项目的元件贴有项目标签。

目标：

1. **格位**：两个元件柜的 45 个抽屉在 InvenTree 中各是一个库位，贴上咕咕机打的二维码标签（§3.4、§3.5）。
2. **归位**：用官方 App 逐袋扫立创标签，把对应的库存从「待分拣区」移到所在抽屉，数量先不清点（§3.2、Q1）。
3. **用尽**：扫空袋，把对应的库存记为用尽，库存项保留、不被删除（Q1、Q7）。
4. **App**：官方 App 的安卓与 iOS 版由本仓库的 workflow 编译；正式签名的 APK 只在 `dev` 上手动触发时产出（§3.7、Q10）。
5. **备份**：实例定时备份到 Cloudflare 的对象存储 R2（§2.11、§3.6）。
6. **文档**：README 的「导入写入的全部字段」表移到 PR4 spec §3.2.3。README 给使用者看，逐字段的去向是设计记录，放在 PR4 spec 逐列与文字字段的两张表后面便于对照。

**不在本规格范围**：

- BOM 导入、等效料与电容介质补全：下一个 PR（§3.8）。
- 项目预留、取料与完工扣减：`项目袋` 本 PR 不动（Q5）。
- 正式实例的部署：盘点先用本 VM 的一次性实例，流程跑通后再定是否部署 cn-tx-bj3-c9（Q8）。
- 淘宝买的料：不导入，盘点时也不手工建库存（Q6）。

## 2. 调研与实测

### 2.1 元件柜

两个柜子都是外购的抽屉式收纳柜（宽 55 cm、深 34 cm、高 87 cm），每柜左右两列；抽屉可加隔板，抽屉面上方有宽约 25 cm 的把手，把手是曲面，展开约 15 mm 高。

| 柜 | 左列 | 右列 | 合计 |
| --- | --- | --- | --- |
| 第一个 | 18 个，高 4 cm | 9 个，高 8 cm | 27 |
| 第二个 | 9 个，高 8 cm | 9 个，高 8 cm | 18 |

作者的放料现状：一部分按项目放在某个抽屉的几个隔板里；一部分按类别放，如 0603 电阻、0402 电阻、0603 MLCC、0402 MLCC、二极管、三极管各占一个 8 cm 抽屉。

### 2.2 立创标签的二维码

立创包装袋与编带标签上的二维码是花括号包着的「键:值」列表，如 `{pbn:PICK…,on:SO…,pc:C312270,pm:…,qty:2,mc:,cc:1,pdi:…}`（[InvenTree PR #5509](https://github.com/inventree/InvenTree/pull/5509) 的测试样例）。

- `on` 是订单编号，`pc` 是 C 编号，`qty` 是这一袋的数量，`pm` 是制造商型号，`pbn` 是拣货单号。
- 订单编号与 C 编号恰好是导入时库存项的批号与供应商零件的 SKU（PR4 spec Q3），一袋对应 InvenTree 中唯一的一条库存。
- 立创商城（szlcsc.com）国内订单的袋子同样如此。作者拍的一袋 2025-03 订单的 0402 电容，从照片解出 `{pbn:PICK…,on:SO…,pc:C7503518,pm:CGA0402X5R224K100GT,qty:100,mc:null,cc:1,pdi:…,hp:12,wc:JS}`：
  - 比 LCSC 国际站的示例多 `hp`、`wc` 两项，`mc` 写成字符串 `null`；按「键:值」逐项拆即可。
  - 标签下方的一维码是 `X` 加 `pdi`，与库存无关；标签上另有拣货号、「04/8」这样的袋序，二维码中没有。
  - 袋子上贴着作者手写的项目标签（如 P14、P7、P5），一袋料先后供多个项目使用。

### 2.3 InvenTree 自带的扫码

InvenTree 1.7.6 自带「Supplier Integration - LCSC」插件（`lcscplugin`），默认未启用。

- 启用并把它的「Supplier」设为「立创商城」后，`POST /api/barcode/` 提交上面格式的二维码，返回匹配到的采购单与供应商零件。
- 返回中没有库存项：供应商条码插件只为「按采购单收货」设计，扫已收货的袋子只会跳到供应商零件或采购单（[Discussion #9110](https://github.com/inventree/InvenTree/discussions/9110)）。
- 库位、库存项、零件都有 InvenTree 自己的二维码，App 与网页扫到后直接打开对应页面（[Barcodes 文档](https://docs.inventree.org/en/stable/barcodes/)）。
- 扫码时服务器按顺序问每个条码插件，取第一个匹配的结果（`plugin/base/barcodes/api.py` 的 `scan_barcode`）。

### 2.4 官方 App

官方 App 用 Flutter 编写、MIT 许可（[inventree-app](https://github.com/inventree/inventree-app)），2026-11-17 发布 1.1.0。商店版与自编版是同一份源码，功能相同，区别只在安装、升级与费用；没有更小的开源替代，它是唯一维护中的 InvenTree 移动客户端。

| 项 | 安卓商店版 | 安卓自编 APK | iOS 商店版 | iOS 自编 IPA |
| --- | --- | --- | --- | --- |
| 费用 | $8.99 | 免费 | 国区 ¥58 | 免费 |
| 安装 | Google Play | 直接装 APK | App Store | AltStore Classic 侧载 |
| 编译环境 | — | Linux + Docker | — | macOS + Xcode |
| 有效期 | 长期 | 长期 | 长期 | 7 天，到期前要刷新 |
| 升级 | 商店 | 同一密钥重编后覆盖 | 商店 | 重编后经 AltStore 覆盖 |

- **价格**：取自 Google Play 页面与 App Store 的 lookup 接口；官方另在 Polar 上提供 APK（[inventree.org](https://inventree.org/extend/app/)）。
- **安卓自编**：`ghcr.io/cirruslabs/flutter:<版本>` 镜像中编译，版本取自 App 仓库的 `.fvmrc`（FVM 即 Flutter 版本管理工具的配置文件，1.1.0 为 3.41.6），约 8 分钟。
  - 不拆分时 101.7 MB，含 arm64-v8a、armeabi-v7a、x86_64；`--split-per-abi` 后 arm64-v8a 版 40.4 MB，现今的安卓手机装它即可。其中 App 代码 13.8 MB、Flutter 引擎 11.3 MB、ML Kit 的条码识别库 4.9 MB。最低安卓 7.0（API 24）。
  - 包名与商店版相同、签名不同，两者不能同时安装；同一把密钥签名的新版可以覆盖安装。
- **iOS 自编**：要在 macOS 上用 Xcode 编译，Intel 与 Apple Silicon 的 Mac 都能交叉编译出 iPhone 用的 arm64 产物。官方 CI 在 `macos-latest` 上跑 `flutter build ios --release --no-codesign`，把 `Runner.app` 打成 `Payload/` 的 zip 即是不签名的 IPA。
  - App 只有一个 target、没有 entitlements（iOS App 向系统申请的特殊权限，如推送、App Group），适合用免费 Apple ID 侧载；编出的 `Info.plist` 中最低 iOS 为 15.6（Xcode 工程中 `Runner` 写的 17.0 不是最终值）。
  - AltStore Classic 用免费 Apple ID 重签：7 天后过期，要靠同一 Wi-Fi 下运行 AltServer 的电脑刷新；同时只能有 3 个侧载 App（含 AltStore 自己），每周最多注册 10 个 App ID（[AltStore 文档](https://faq.altstore.io/)）。SideStore 是它的开源分支，只有首次安装要电脑，限制相同。
- **HTTP**：App 用 Dart 自己的 `HttpClient`，不受安卓与 iOS 对明文 HTTP 的系统限制（[flutter#183185](https://github.com/flutter/flutter/issues/183185)）；「严格 HTTPS」只管是否接受自签证书。作者经 Tailscale 用 `http://` 地址登录成功。
- **库位页的按钮**（`lib/widget/stock/location_display.dart`）：
  - 「扫描库存项」（Scan stock item）：服务器返回 `stockitem` 时把该库存移入此库位，返回供应商零件时不认（`lib/barcode/stock.dart`）。扫到的是另一个库位的码时，**把那个库位挪成当前库位的子库位**（`StockLocationScanInItemsHandler.onStockLocationScanned`）。
  - 「扫描收货」（Scan Received Parts）：按采购单收货；「转移库存地点」：把当前库位挪到别处；「分配条形码」：给库位另绑一个码。盘点都用不到。
- **网页的 Scan 页**也能用摄像头批量扫码，但手机浏览器只在 HTTPS 或 localhost 下允许网页打开摄像头。

### 2.5 立创袋码到库存项的插件

自写一个条码插件，按二维码中的 `on` 与 `pc` 找库存项（批号等于订单编号、供应商零件的 SKU 等于 C 编号），App 与网页就能直接把立创袋子当作库存项扫。它在服务器上，换 App 或网页都不用改。

- 单文件插件放进数据目录的 `plugins/`，经 API 启用后立即生效，不必重启 server。
- `scan` 中查到模型后用 `format_matched_response(user)` 生成返回值；不传 `user` 会抛异常，InvenTree 记日志后跳过该插件，表现为「匹配不到」。
- 实例中 2878 条库存的「批号 + SKU」没有重复；作者拍的真实袋子匹配到唯一的那条库存。

### 2.6 库存归零

InvenTree 默认在库存数量减到 0 时删掉库存项（`stock/models.py` 的 `updateQuantity`，条件是 `delete_on_deplete` 为真）。

- 新库存项的 `delete_on_deplete` 取自全局设置 `STOCK_DELETE_DEPLETED_DEFAULT`，默认为真；字段可以经 API 改，但库存列表不能按它过滤。
- 删掉后库存列表中不再有它，只剩采购单上的收货数量。
- 计数（Count Stock）会写 `stocktake_date`；只移库位不写。

### 2.7 实例所在的机器

盘点用的实例在 Cursor Cloud Agent 的 VM 上（Q8）。

- 实例数据在 `~/inventree-dev/inventree-data`；新的 Cloud Agent 从快照启动，实例是空的（PR4 spec Q10）；本 VM 回收后数据随之丢失。
- Agent 不活跃时 VM 休眠：App 连不上实例，cron 也不运行。
- VM 在海外。作者的手机经 Tailscale 与它直连，下载仍只有每秒几十 KB，瓶颈在跨境线路，换 Taildrop 或 rsync 也一样；交付文件改经 R2（§2.11）。

### 2.8 抽屉标签的打印

作者有咕咕机 GT1 与公司的 A4 打印机。

- **咕咕机 GT1**：口袋式热敏打印机，57 mm 宽的纸卷，打印宽度 384 点（48 mm，每 mm 8 点）；经蓝牙连手机，只能用咕咕机 App 打印文字与图片，没有电脑驱动。作者有普通与不干胶两种热敏纸。
- **缩放**：咕咕机 App 按纸宽缩放图片，社区的蓝牙直连驱动也是如此（[memobird-gt1-mcp](https://github.com/5uX1a0ma0/memobird-gt1-mcp)）。384 点宽的图按原尺寸打印：第一版小标签（每张 12 mm）18 张的图在预览中为宽 4.8 cm、长 21.51 cm，计算值 21.6 cm；比纸窄的图会被放大。
- **A4**：公司的纸是普通纸，要剪开后用透明胶带贴。
- **热敏纸会褪色**：受光照与时间影响，一两年后可能变淡；标签可以随时重打。放置较久的纸打出来会偏淡、有糊块（§3.5）。
- **抽屉面**：左列抽屉高 4 cm，48×25 mm 的标签放得下；贴在把手上要 14 mm 高的小标签（Q4）。

### 2.9 在途与归零

- 还没签收的订单只有采购单，没有库存项；零件页的「在途」（`ordering`）计入这些数量，收货后才生成库存项。
- 库存数量变成 0 的途径：计数为 0、出库到 0，以后还有项目完工扣减。在途的数量与库存项无关，不会被删。

### 2.10 送货单

立创每个包裹附一张纸质送货单，内容都在对账单里，导入不需要它。

- 列：商品编号、类别与型号、商品名称、封装与品牌、实付单价、发货数量、实付金额、发货仓；另有实付货款、运费与实收金额。
- 顶部一维码（Code 128）是订单编号加发货仓后缀，如 `SO…-ZH`（珠海仓）；同一订单分仓发货时有多张。
- 有收货地址与客户编号，照片与内容都不进仓库。

### 2.11 R2

作者的 Cloudflare R2 私有桶 `static` 用于交付与备份。

- 客户端用 rclone（[Cloudflare 文档](https://developers.cloudflare.com/r2/examples/rclone/)要求 1.59 以上）。Ubuntu 24.04 的 rclone 1.60.1 上传时先报 501 NotImplemented、重试才成功；官方的 1.76.1 一次成功。
- 配置由作者写在本 VM 的 `~/.config/rclone/rclone.conf`（权限 600），密钥不经对话、不进仓库。
- 交付：APK、IPA 与标签 PNG 放在 `static/bom-ledger/` 的 `app/`、`labels/`、`labels-small/`（试打的样张用完即删），作者在 Cloudflare 的网页上下载。
- 备份：实例备份在 `bom-ledger/backup/inventree/`；App 的签名密钥与原始对账单在 `bom-ledger/backup/` 下。

## 3. 设计

### 3.1 架构

服务器上的条码插件把立创袋子与送货单解析成 InvenTree 对象，盘点用官方 App 完成（Q2）。`bom-ledger` 负责建库位、改设置、打标签，备份与 App 的编译各有一个脚本。

```mermaid
flowchart LR
    subgraph 仓库
      PL[inventree_plugins/<br/>bom_ledger_barcodes.py]
      CLI[bom-ledger<br/>setup / labels]
      BK[scripts/inventree-backup.sh]
      WF[inventree-app workflow]
    end
    PL -->|scripts/inventree-plugin.sh 复制| IT[(InvenTree<br/>本 VM 实例)]
    CLI -->|REST API| IT
    CLI --> PNG[标签 PNG] --> GT1[咕咕机 GT1]
    APP[官方 App<br/>自编 APK / IPA] -->|扫码| IT
    WF --> APP
    BK -->|rclone| R2[(R2 static/bom-ledger/backup)]
```

### 3.2 盘点流程

```mermaid
flowchart LR
    A[App 扫抽屉标签<br/>打开库位] --> B[扫描库存项]
    B -->|立创袋，有料| C[该库存移入抽屉<br/>数量照旧]
    B -->|淘宝料，系统中没有| E[暂不处理<br/>Q6]
    C --> B
    F[App 首页扫码] -->|立创空袋| D[打开库存页<br/>盘点库存记为 0]
    F -->|送货单| G[打开采购单]
```

- 有料的袋子在库位页的「扫描库存项」中连续扫；空袋要从首页扫码打开库存页再计数，在「扫描库存项」中扫空袋只会把它移进抽屉。
- 在「扫描库存项」中不要扫别的抽屉标签：App 会把那个抽屉挪成当前抽屉的子库位（§2.4），`setup` 能移回（§3.4）。
- 「未清点」即 `stocktake_date` 为空，不另设字段（Q1）；归零的库存保留，数量为 0（Q7）。
- App 中各按钮的中英文名称与用法写在 `docs/stocktake.md` §3。

### 3.3 条码插件

单文件插件 `inventree_plugins/bom_ledger_barcodes.py`，类 `BomLedgerBarcodes`，slug `bom-ledger-barcodes`，只实现 `BarcodeMixin.scan`（§2.5）。

| 扫到的内容 | 识别 | 查找 | 返回 |
| --- | --- | --- | --- |
| 立创袋子二维码 | 花括号包着的「键:值」列表，有 `on` 与 `pc` | 库存项：`batch` 等于 `on`，供应商零件的 `SKU` 等于 `pc` | `stockitem` |
| 送货单一维码 | `SO` 开头、以 `-` 加大写字母结尾 | 采购单：`supplier_reference` 等于去掉后缀的部分 | `purchaseorder` |

- 恰好一个时返回该对象；一个都没有时返回 None，交给其他插件；多于一个时返回 `error`，说明订单编号、C 编号与条数。
- 不认识的格式返回 None，不影响 InvenTree 自带的库位码与库存码。
- 送货单：导入不用它，扫码打开采购单供开箱核对；分仓发货的多张送货单都打开同一张采购单（§2.10）。
- **安装**：`scripts/inventree-plugin.sh <实例目录>` 借 inventree-server 的镜像把文件复制到数据目录的 `plugins/`（数据目录属于容器中的 root，这样不需要宿主机的 sudo），实例在运行时重启 server。启用由 `setup` 经 API 完成（§3.4）。
- **CI**：`test` job 在 `scripts/inventree-dev.sh` 之后、`compose up` 之前运行它。
- **Cloud Agent**：不改 `.cursor/`，改了要做草稿 Build 核对；新 Agent 的空实例跑集成测试前手动运行该脚本（`tests/README.md`）。

### 3.4 `setup` 新增的内容

`setup` 仍可重复执行，在原有的库位、供应商与分类之外：

- **元件柜**：`元件柜` 下建 `A`、`B`，其下按 §2.1 建 45 个抽屉，名称如 `A-L01`，描述如「左列第 1 抽 · 4 cm」；布局写成 `setup_data.py` 中的常量（Q3）。
- **移回**：抽屉按名称在全部库位中查找；被 App 挪到别处的抽屉（§2.4），把上级改回原来的柜。只改上级，主键不变，已贴的标签仍有效（§3.5）。同名的库位多于一个时报错，不猜。
- **项目格**：不由 `setup` 建；作者在 App 或网页中于抽屉下新建，名称带项目号，如 `A-R03-P29`，再用 `labels` 打标签（Q5）。
- **插件**：启用 `bom-ledger-barcodes`；插件文件没装时报错，提示先运行 `scripts/inventree-plugin.sh`。
- **归零不删**：全局设置 `STOCK_DELETE_DEPLETED_DEFAULT` 设为否；`delete_on_deplete` 为真的库存项逐条改为否（Q7）。第一次在真实数据上改 2878 条，约 5 分钟。
- **输出**：原来一行之后加一行计数，如「抽屉 45（新建 45，移回 0），条码插件已启用，归零不删 改动库存项 2878」；再执行时三个计数都是 0。

### 3.5 `labels` 命令

`bom-ledger labels [库位名…] --out <目录> [--small]` 生成咕咕机 GT1 打印用的 PNG（Q4）。

- 不给库位名时为 `元件柜` 下的全部抽屉，每列一个文件（`A-L.png`、`A-R.png`、`B-L.png`、`B-R.png`）；给库位名时（如 `A-R03-P29`）这些库位放在一个 `labels.png` 中。库位名找不到或不唯一时报错；批量打印时与 `setup` 一样按名称在全部库位中查找，抽屉重名或不在它的柜下时报错，不静默选中其中一个。
- 图宽 384 点，与 GT1 的打印宽度相同，多张从上往下排、之间画虚线供剪开（§2.8）：

| 版本 | 每张 | 二维码 | 文字 | 贴在 |
| --- | --- | --- | --- | --- |
| 默认 | 384×200 点（48×25 mm） | 150 点（约 18.8 mm），每模块 6 点 | 库位名，下方高度 | 抽屉面 |
| `--small` | 384×112 点（48×14 mm） | 100 点（12.5 mm），每模块 4 点 | 只印库位名，在二维码右侧居中、尽量大 | 展开约 15 mm 高的把手 |

- **二维码内容**：InvenTree 自带的库位码 `{"stocklocation": <主键>}`，App 与网页直接识别，不经插件。主键在库位删掉重建后会变，旧标签失效；`setup` 因此移回被挪走的抽屉，而不是重建（§3.4）。
- **纠错等级 M**（约可容忍 15% 的污损）：主键在 5 位以内时都是版本 2，即 25×25 格。Q 在主键两位起、H 在任何主键下都要版本 3，即 29×29 格，小标签每模块从 4 点降到 3 点，在热敏纸上更易糊。
- **文字只用 ASCII**：标签在 `bom-ledger` 运行的环境中生成，运行镜像（`python:3.12-slim`）没有中文字体，要印中文就得在每个运行环境装字体（如 `fonts-wqy-microhei`，约 5 MB）；库位名已说明柜、列与序号，描述只印最后一段的高度，如 `4cm`。字体用 Pillow 自带的。
- **打印设置**：写在 `docs/stocktake.md` §1。作者实测「文字增强」加「加深」与「原图打印」加「适中」都能扫出来；起初担心「文字增强」会再处理图片、让二维码的模块变形，实测没有。
- **实测**：
  - 第一次用放置较久的不干胶热敏纸，「原图打印」加「适中」，打印默认标签与第一版小标签（12 mm、每模块 3 点）各 3 张：第一张偏淡、第三张的大二维码有糊块，小标签清晰，6 张都能用安卓与 iOS 的 App 扫出来。
  - 第二次比较三种更大的小标签（14 mm 带高度、14 mm 只印库位名、15 mm 带高度，二维码都是每模块 4 点），「文字增强」加「加深」，都能扫出来；作者选只印库位名的那种（Q4）。
- 新依赖：`qrcode` 与 `Pillow`。命令变为 4 个，不拆 `docs/cli.md`（PR1 spec §3.5 定的是超过 5 个才拆）。

### 3.6 备份

`scripts/inventree-backup.sh [--force] <实例目录> <rclone 目标>` 把实例备份到 R2（Q8）。

- 在 `inventree-server` 中运行 `invoke backup --clean --compress`（数据库与上传文件，写到数据目录的 `backup/`），再 `rclone copy` 到目标，如 `r2:static/bom-ledger/backup/inventree/`；目标中 30 天以前的文件删去。
- **定时**：VM 休眠时固定时刻的 cron 会错过，而休眠时 App 也连不上实例，数据只在 VM 醒着时变化（§2.7）。所以 cron 每小时运行一次，目标中 6 小时内已有备份文件就跳过；`--force` 不跳过，盘完一批后手动运行。
- 是否跳过看目标中的文件时间，不在本机留状态文件：数据目录属于容器中的 root，换机器后也不会误判。
- 本 VM 原来没有 cron，装 `cron` 后写进作者的 crontab；VM 重启后要 `sudo service cron start`。
- 恢复用 `invoke restore`，步骤写在 `docs/deploy.md` §4。

### 3.7 App 的编译

`.github/workflows/inventree-app.yml` 编译官方 App，不进 PR 的 CI（Q9）。

- **触发**：手动，输入官方 App 的 ref，默认 `latest`；另在改到本 workflow 或编译脚本的 PR 上编译 `latest`。
- **`resolve`**：`scripts/build-inventree-app.sh resolve <ref>` 把 ref 解析成提交。`latest` 是官方最新的 Release；tag 与分支同名时取 tag；按提交号取源码，不依赖 `git clone --branch` 在同名时的选择。产物名中 tag 写 tag，分支写「分支-短提交号」；没有 `.fvmrc` 的早期版本报错。
- **`android`**：在 Flutter 容器中 `flutter build apk --release --split-per-abi`。只有在 `dev` 上手动触发时才用正式密钥签名，与作者手机上已装的 APK 同一把；PR 与其他分支用临时生成的测试密钥，产物名带 `-testkey`（Q10）。摘要中列出各 APK 的大小与签名证书。
- **`ios`**：默认 `macos-latest`（arm64），手动触发时可选 `macos-26-intel`，GitHub 的 arm64 机器排不到时改用；不签名编译，打成 IPA，作者用 AltStore Classic 侧载，AltServer 运行在 Mac mini M1 上。
- **产物**：只上传为 artifact，不发布 Release；发布的 job 注释保留，恢复方法写在注释中。
- **本地编译**：同一脚本，安卓在 Docker 中，iOS 在作者的 M5 Pro MacBook 上（Mac mini M4 硬盘不够）。

### 3.8 后续 PR

本 PR 合并后另开 BOM 导入、等效料与电容介质补全的 PR；项目预留、Jira 写回、腾讯文档照 PR1 spec §3.5 的顺序在其后。

```mermaid
flowchart LR
    P[本 PR<br/>盘点与格位] --> S[实物盘点<br/>数周]
    P --> B[BOM 导入<br/>等效料、电容介质]
    S -. 盘点后缺料检查才可信 .-> B
    B --> R[项目预留、取料、扣减]
    R --> J[Jira 写回] --> T[腾讯文档]
```

- 等效料不是 PR4 漏做：PR4 spec §1 把它列为不在范围内，它是 PR1 spec §3.5 的第 3 项；电容介质补全只为等效料服务，随它一起做。
- 盘点排在 BOM 导入之前：实物盘点耗时数周，扫码方式要先定；盘点期间可以开发 BOM 导入，它的代码不依赖盘点，但缺料检查要等盘点后才可信。
- BOM 导入不与本 PR 同时写代码：两者都改 `cli.py`、`setup_data.py` 与 README「命令参考」；本机只有一个一次性实例，且已导入真实数据；`.venv` 是指向主工作区 `src` 的可编辑安装，worktree 中要另设 `PYTHONPATH`（PR4 plan 附录 A.4）。
- 项目预留 PR 要按 Q5 改写 PR1 时期草稿中「每个已完成项目一个项目袋」的设想。

## 4. 验证

- 单元测试：插件的识别与查找（不依赖 InvenTree，用替身模型）；抽屉布局常量；标签图片的尺寸、二维码内容与格数；批量打印时抽屉的查找（替身客户端）。
- 集成测试（一次性实例，CI）：`setup` 建出 45 个抽屉、移回被挪走的抽屉、启用插件、改设置，再执行时计数为 0；导入合成订单后，合成的立创二维码返回该库存项，`SO-…-ZH` 返回该采购单，标签码返回对应库位；计数为 0 后库存项仍在；`labels` 写出文件。
- workflow：PR 上编出用测试密钥签名的 APK（摘要中是测试密钥的证书）与未签名的 IPA；正式签名（进入 `app-signing`）要合并后在 `dev` 上手动运行才能核对。
- 本 VM 实例（真实数据）与作者实测：见 plan §5。

## 5. QA（grilling 记录）

只保留对后续仍有约束或借鉴意义的决策。每条先写结论，再写备选、理由与作者的答复。

**Q1. 第一次盘点的清点精度**

结论：第一次只登记位置，数量沿用累计购买量，记为「未清点」；某颗料真正要用时再精确清点。用光的空袋扫一下，把对应库存记为用尽。

- 理由：几百个一袋的 0603 阻容逐个数不现实，而找料只要知道位置；空袋能直接确认哪些库存已经没有了。
- 「未清点」即库存项的 `stocktake_date` 为空：计数时 InvenTree 写入，只移库位不写（§2.6）。
- 答：按推荐；作者补充空袋都保留着。

**Q2. 扫码方式**

结论：服务器装自写的条码插件，把立创袋子解析成库存项（§2.5）；盘点用官方 App 的自编版，安卓直接装 APK，iOS 用 AltStore 侧载。

- 备选：
  - A：只用官方 App。扫已收货的袋子只跳到供应商零件，要再点进库存（§2.3）。
  - B：网页的 Scan 页。同 A，且手机浏览器要 HTTPS 才能开摄像头。
  - C：给 `bom-ledger` 加交互命令，电脑接扫码枪或用手机当扫码枪。
  - D：自己开发手机 App 或网页。
- 插件之前的推荐是 C；插件让 A、B 也能直接扫入库位，C、D 不再需要。
- 商店版收费，自编与商店版功能相同（§2.4）；作者有 AltStore 的使用经验。
- 答：作者问了商店版与自编版的区别、App 是否要 HTTPS、服务器插件与 App 各承担哪部分，看过调研后按推荐。

**Q3. 格位的粒度**

结论：每个抽屉一个库位，按「柜-列-从上往下的序号」命名，如 `A-L01`；隔板不登记，只给真正用隔板分开放了不同项目料的抽屉按需建子库位。工具只记录每袋料在哪个抽屉，不建议放在哪。

- 细分到隔板要给每个隔板贴标签，扫码才分得清；隔板可以随时挪，标签数成倍增加。
- 放料规则由作者自己定（§2.1）。
- 答：按推荐。

**Q4. 标签：纸、码制与尺寸**

结论：用咕咕机 GT1 打在不干胶热敏纸上，印 InvenTree 的库位二维码；把手用 48×14 mm 的小标签，二维码每模块 4 点，只印库位名（§3.5）。

- 纸：
  - A：咕咕机不干胶热敏纸。贴上即用；会褪色，可重打。
  - B：公司 A4 普通纸激光打印，剪开后用透明胶带贴。不褪色；45 张要逐张剪贴。
  - 推荐 A，B 备用。
- 码制：不用一维码。库位码印成 Code 128 比把手还宽，要短就得给每个抽屉另绑一个短码；一维码还要横向对准，二维码任意角度都能扫。
- 小标签：48×14 mm，二维码每模块 4 点（12.5 mm），只印库位名。
  - 依据：作者原先把手写贴纸贴在把手上；把手是曲面，展开约 15 mm。二维码每模块只能取整数个点，5 点为 15.6 mm 会超出把手；14 mm 比把手略小，贴在曲面上不易翘边。
  - 被否决：只印左边 25 mm、右侧画剪裁线。打印 App 按纸宽缩放图片，图不能裁窄（§2.8）；把手宽约 25 cm，整张宽度放得下，右侧留白反而要多剪一刀。
  - 被否决：12 mm、每模块 3 点（二维码 9.4 mm）。作者实测约 10 mm 高，比把手小得多。
  - 被否决：印高度（如 4cm）的 14 mm 与 15 mm 两种。作者试打后选不印，库位名更醒目。
- 纠错等级不调高：M 是让全部抽屉都保持 25×25 格的最高等级（§3.5）。
- 答：作者给出手上的纸与把手尺寸，执行者按推荐实现；作者发现把手是曲面后，试打三种更大的样式，选只印库位名的一种。

**Q5. 已完成项目的料**

结论：库位只表示实物在哪里。已完成项目专用的少量料放在抽屉里的项目格中，项目格建为抽屉的子库位，名称带项目号，如 `A-R03-P29`；通用料与多个项目共用的袋子放类别抽屉。`项目袋` 只留给正在备料的项目，随项目预留 PR 使用；本 PR 不建 `袋-<P编号>`。

- 备选：
  - A：全部并入类别抽屉。找某个项目的料要在整类中翻。
  - B：每个已完成项目一个库位。同一种料散在很多项目里；多个项目共用的袋子只能归一处。
  - C：A 与 B 混合，即本结论。
- 推荐 C：作者的料共用得多（§2.2 的那袋电容供过三个项目）；以后 BOM 导入生成按库位排序的取料单，「在整类中找型号」主要靠它解决。项目格中的余料照样计入可用库存，返修要留的备件以后用「备件」预留表达。
- 作者的现状：多数项目袋已不用，料已放进抽屉；完成的项目的余料以前都留在最后一个项目袋里。
- PR1 时期的全量草稿（Cursor 持久存储 `component-inventory/backlog/`，已复制到 R2 的 `static/cursor-stores/`）设想每个已完成项目一个项目袋、余料默认可用、取料时按最近完工的项目袋优先，与作者现在的做法不同。
- 答：作者先确认已完成项目的料放回抽屉，又提出项目的料少、在整类中找型号不便，重新讨论后选 C。

**Q6. 淘宝买的料**

结论：本 PR 不处理：不导入，盘点时也不手工建库存，扫不到的袋子原样放着；导入与建档的规则另开 PR 定。

- 规模：几十种，主要是立创价格高的芯片与模组，集中在两个抽屉里。
- 被否决：盘点时在 App 中手工新建库存。作者要先定好规则（编号、供应商、价格）再录入，免得以后返工。
- 立创的料多次购买后各自分袋，一袋对应一条库存，插件的前提成立；淘宝料以后导入时也要考虑同一颗料多次购买合袋的情况。
- 答：作者先选手工新建，后改为暂不处理。

**Q7. 库存归零**

结论：`setup` 把全局设置 `STOCK_DELETE_DEPLETED_DEFAULT` 设为否，并把已有库存项的 `delete_on_deplete` 改为否；归零的库存保留，数量为 0，不出现在「在库」列表中（§2.6）。

- 理由：删掉后只剩采购单上的收货记录，看不到这批料用到了 0。
- 在途的料没有库存项，不受影响（§2.9）。
- 被否决：重建实例后重新导入。逐条改即可，不必丢掉实例中已做的操作。
- 答：作者要求关闭默认设置，并问到在途的料，看过 §2.9 后按推荐。

**Q8. 盘点用的实例与备份**

结论：盘点先用本 VM 的一次性实例，经 Tailscale 访问，流程跑通后再定是否部署 cn-tx-bj3-c9；实例每小时检查一次、6 小时内已有备份就跳过，备份到作者的私有 R2 桶，保留 30 天（§3.6）。

- 代价：VM 回收后数据丢失，所以要备份；VM 休眠时 App 连不上实例，盘点前要先唤醒 Agent（§2.7）。
- 定时：起初定为每天 03:00，作者指出 VM 会休眠、固定时刻可能不运行，改为每小时检查。
- 不在 Cursor 的持久存储中另放一份。
- 答：作者决定先用本 VM 的实例，确认桶是私有的。

**Q9. App 的编译：放在哪、编译哪个版本、产物放哪**

结论：workflow 放在本仓库，编译时按输入的 ref 检出官方源码，默认 `latest`；产物只放在 run 的 Artifacts 中，不发布 Release；要装到手机上的版本由执行者传到 R2（§2.11、§3.7）。

- 放在哪：fork 官方仓库适合要改 App 源码时，本 PR 不改；放在本仓库，签名密钥与盘点的说明在一处。
- 版本的备选：
  - A：默认 `latest`，可填 tag。
  - B：A 之外也可填分支，分支编译只出 artifact。
  - C：在 workflow 中写死 tag 的下拉列表。GitHub 手动触发的下拉选项不能动态列出 tag，官方每次发版都要改文件。
  - 选 B；`latest` 只作关键字，官方仓库没有名为 latest 的分支或 tag。
- 产物：
  - run 期满后连同 Artifacts 一起删除，保留期见 `.github/AGENTS.md`「InvenTree App」。
  - 被否决：本仓库发布 Release（作者认为本仓库放 InvenTree 的 App 不合适）；workflow 自动传到 R2（R2 的密钥要交给 GitHub，令牌只能按桶限权）；另建仓库放 Release（多维护一个仓库）。
  - App 按 tag 与同一把密钥随时可以重编，签名密钥在 Actions 的 environment 与 R2 中都有，过期不丢东西。
- 答：按推荐，并决定一律不发布 Release，发布的 job 注释保留。

**Q10. 签名密钥的保护**

结论：正式签名密钥放在 GitHub 的 environment `app-signing` 中，它的部署分支规则只允许 `dev`；`android` job 只有在 `dev` 上手动触发时才进入它，PR 与其他分支进入没有 secret 的 `app-test`，用临时生成的测试密钥签名（§3.7）。

- 问题：Codex 的安全审查指出，`pull_request` 触发的编译会把 keystore 与密码交给 PR 中的编译脚本；能从本仓库的分支开 PR 的人改一下脚本就能把密钥传出去，再签一个能覆盖作者手机上 App 的 APK。
- 核实：属实。来自仓库内分支的 PR 能拿到仓库级 secret。协作者只有作者，但 Cursor 的 Cloud Agent、pi 与 Orca 的 bot 等 AI 工具都能推分支、开 PR，被提示注入时可能走这条路。仓库级 secret 对任何分支的 workflow 都可见，另写一个 workflow 同样能读到。
- environment 与 secret 的区别：secret 是加密存放的值；仓库级 secret 对仓库中任何 workflow 可见，environment 是仓库设置中的「部署环境」，可以有自己的 secret，并用部署分支规则、审批等限制哪些 job 能用。
- 后果有限：攻击者还得让作者手动装上他的 APK。
- 未处理：有权直接推送到 `dev` 的人仍能拿到密钥；要堵住需要给 `dev` 加分支保护（必须经 PR 合入），会改变作者的工作方式，另议。
- 不处理：正式签名时，keystore 挂进联网的编译容器、密码写进上游源码目录中的 `key.properties`，被篡改的上游源码、依赖或 Flutter 镜像可以读取并外传（Codex 安全审查，P2）。
  - 前提是 `inventree/inventree-app` 所选 ref、它拉取的 pub 与 Gradle 依赖或 `ghcr.io/cirruslabs/flutter` 镜像已被攻破，且作者正好在 `dev` 上手动运行正式签名；是供应链被攻破的情形，不是本仓库代码或 PR 能触发的路径。
  - 上游真被攻破时编出的 App 本身已不可信，分离签名挡不住恶意代码进入 APK；密钥只签作者自用的 App。
  - 要加强时：无 secret 的作业编未签名 APK，经 artifact 传给隔离、无网络、不挂载源码的步骤，用 `zipalign` 与 `apksigner` 签名；产物与签名证书不变。
- 答：作者问了 environment 与 secret 的区别，确认按此修复；Codex 后来指出的上游供应链风险，作者决定不在本 PR 处理。
- 被否决：PR 上不编译安卓。那样改了编译脚本的 PR 无法验证。

