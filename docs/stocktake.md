# 期初盘点

打印抽屉标签、安装扫码用的 App，再用 App 扫抽屉标签与立创袋子，把库存登记到所在的抽屉。条码插件要先装好（`docs/deploy.md` §2），`bom-ledger setup` 已建好抽屉并启用插件。

## 1. 抽屉标签

生成：`bom-ledger labels --small --out labels/`，参数、尺寸与输出见 `docs/cli.md` §7。

- 图片不要裁窄：咕咕机 App 按纸宽缩放图片，裁窄后打出来会被放大。
- 咕咕机 App 中选「图片」打印：打印模式「文字增强」、纸张「官方热敏不干胶」、打印浓度「加深」，不加页眉页脚；作者实测这样打出的标签都能扫出来，「原图打印」与「适中」也可以。剪开即可贴。

## 2. 扫码用的 App

盘点用 InvenTree 官方 App（MIT 许可）扫码。商店版收费（iOS 国区 ¥58、Google Play $8.99）；本仓库的 `InvenTree App` workflow 从源码编译同一个 App，在 Actions 页手动运行，APK 与 IPA 在该次 run 的 Artifacts 中。输入、产物与保留期见 `.github/AGENTS.md`「InvenTree App」。

- 安卓：装 `inventree-app-<版本>-arm64-v8a.apk`。与商店版签名不同，两者不能同时装；升级时装新编的 APK 直接覆盖。只有在 `dev` 上手动运行才用正式密钥签名；PR 与其他分支编出的文件名带 `-testkey`，不能覆盖安装。
- iPhone：IPA 未签名，用 AltStore Classic 侧载（AltServer 装在同一 Wi-Fi 下常开的 Mac 上）；免费 Apple ID 的 App 7 天过期，靠 AltServer 刷新，最多同时装 3 个侧载 App。系统要 iOS 15.6 以上。GitHub 的 arm64 macOS 机器排不到时，手动运行时把 iOS 的 runner 选为 `macos-26-intel`。
- 本地编译：`scripts/build-inventree-app.sh`，用法见脚本开头。
- 连接：服务器地址填 `http://<地址>`，用自己的账号登录，不要用 `admin`，否则操作记录分不清是谁做的（`docs/deploy.md` §3）；App 自带网络库，不要求 HTTPS。

## 3. 盘点

App 跟随手机语言显示中文或英文，下表两种都列出。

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
- 淘宝买的料没有立创二维码，扫不出来。在对应表的「库位」列填抽屉名，导入时直接收货到那个抽屉（`docs/orders.md` §3）；已在「待分拣区」的，在 App 中搜型号再移库。库位只记到抽屉，元件盒中的格子靠手写的型号找。
- 盘完一批后用 `scripts/inventree-backup.sh --keep` 永久保留一份备份（`docs/deploy.md` §4）；平时每小时检查一次，有改动就自动备份。
