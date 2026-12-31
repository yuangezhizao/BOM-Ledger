# 测试

`tests/` 是 pytest 测试：单元测试不连 InvenTree，默认运行；集成测试连一次性 InvenTree 实例，设置环境变量后才运行。夹具只用合成数据，真实订单导出含收货人等个人信息，不进仓库；`lcsc/`、`taobao/`、`bom/` 下的归档不作夹具。

## 1. 运行

在本仓根目录，按根目录 `README.md`「开发」装好开发依赖并建好一次性实例后：

```bash
.venv/bin/pytest -q
export INVENTREE_API_HOST=http://localhost
export INVENTREE_API_TOKEN=$(.venv/bin/python scripts/inventree-token.py)
export BOM_LEDGER_TEST_INSTANCE=1
.venv/bin/pytest -q
```

- 第一次运行只跑单元测试，集成测试显示为 skipped；设置三个环境变量后，同一条命令连同集成测试一起运行。
- CI 在 runner 上用 `scripts/inventree-dev.sh` 起一次性实例运行同一条命令，集成测试有一个 skipped 即失败（`.github/AGENTS.md`）。
- 取令牌用 `scripts/inventree-token.py`，它以开发用的管理员登录 `INVENTREE_API_HOST`，令牌一年后到期。名称每次不同：再次请求同一名称时旧的令牌立即失效，两边同时测试会互相顶掉。1.8.0 的新实例不能再用 `curl -u` 取令牌。
- Cursor Cloud Agent 中实例已自动运行，地址同上（根目录的 `AGENTS.md`）；自建实例时 Docker 的 iptables 要用 legacy 后端，否则 compose 的自定义网络可能不通（PR1 plan 附录 A.3）。
- 只跑一个文件：`.venv/bin/pytest tests/unit/test_lcsc_orders.py`；按名字筛选：加 `-k cancel`；只列出不运行：加 `--collect-only -q`。
- 依赖：pytest 9.2.0 与 xlwt 1.3.0（在测试中生成 `.xls`），都在 `pyproject.toml` 的 `dev` 依赖中；其中的 ruff 用于格式化与 Lint，不参与测试。

## 2. 目录与分类

| 文件 | 对应源码（`src/bom_ledger/`） |
|---|---|
| `unit/test_lcsc_orders.py` | `lcsc_orders.py` |
| `unit/test_archive.py` | `archive.py` |
| `unit/test_sheets.py` | `sheets.py` |
| `unit/test_taobao_orders.py` | `taobao_orders.py` |
| `unit/test_taobao_map.py` | `taobao_map.py` |
| `unit/test_taobao_sync.py` | `taobao_sync.py` |
| `unit/test_taobao_archive.py` | `taobao_archive.py` |
| `unit/test_eda_search.py` | `eda_search.py` |
| `unit/test_image_sources.py` | `image_sources.py` |
| `unit/test_image_sync.py` | `image_sync.py` |
| `unit/test_bom_sheet.py` | `bom_sheet.py` |
| `unit/test_boards.py` | `boards.py` |
| `unit/test_bom_values.py` | `bom_values.py` |
| `unit/test_bom_archive.py` | `bom_archive.py`、`cli.py` 的 `archive-bom` |
| `unit/test_bom_lines.py` | `bom_lines.py` |
| `unit/test_bom_shortage.py` | `bom_shortage.py` |
| `unit/test_bom_sync.py` | `bom_sync.py` |
| `unit/test_accounts.py` | `accounts.py` |
| `unit/test_order_states.py` | `orders_sync.py` 的 `lcsc_state` |
| `unit/test_orders_sync.py` | `orders_sync.py` 的 `sync_orders`、`receive_outstanding` |
| `unit/test_config.py` | `config.py` |
| `unit/test_token_script.py` | 仓库根目录的 `scripts/inventree-token.py` |
| `unit/test_inventree_client.py` | `inventree_client.py` |
| `unit/test_cli.py` | `cli.py` |
| `unit/test_barcode_plugin.py` | 仓库根目录的 `inventree_plugins/bom_ledger_barcodes.py` |
| `unit/test_stock_history_plugin.py` | 仓库根目录的 `inventree_plugins/bom_ledger_stock_history.py` |
| `unit/test_setup_data.py` | `setup_data.py` 的抽屉布局、系统设置与时区检查 |
| `unit/test_labels.py` | `labels.py` |
| `integration/test_setup.py` | `setup_data.py` |
| `integration/test_barcodes.py` | 条码插件（在实例中）、`setup_data.py` 的归零不删与 `labels` 命令 |
| `integration/test_stock_history.py` | 库存历史插件（在实例中） |
| `integration/test_orders.py` | `orders_sync.py` |
| `integration/test_bom.py` | `bom_sync.py` |
| `integration/test_images.py` | `image_sync.py`、`inventree_client.py` 的 `upload` |
| `integration/test_taobao.py` | `taobao_sync.py`、`accounts.py` |

本表即登记处，新增测试文件时同步更新。`tools/docs/` 下是文档检查脚本（`docs/superpowers/AGENTS.md`「检查」），文件名不以 `test_` 开头，pytest 不收集。

公共代码：

- `conftest.py`：`order_row()` 按立创导出的列生成一行，其余列以列名作关键字参数补上，已签收的默认带发票号；`fee_row()` 生成一行运费。
  - 夹具 `order_file`：完整的导出，含合计行、SO-T1 之后 3 元的运费行与一张已取消的订单。
  - 夹具 `make_order_file`：按给定的行写一份最简导出。
  - `bom_row()` 与夹具 `make_bom`：按给定的行写一份嘉立创 EDA 导出的 BOM 或整理表。
- `taobao.py`：`item()`、`order()` 与 `write_har()` 生成合成的淘宝订单 HAR，字段的位置与实际返回相同。
- `integration/conftest.py`：未设置 `BOM_LEDGER_TEST_INSTANCE=1` 时把集成测试标为 skipped；夹具 `client`、`basics` 连接实例并建好基础数据，实例中有真实订单时 `client` 报错（§5）。
- `unit/test_orders_sync.py` 的 `FakeInvenTree`：内存中的 InvenTree，只实现两种订单导入用到的接口，状态流转与实测一致（spec §2.3）。

### 2.1 单元测试覆盖的内容

- `test_lcsc_orders.py`：订单明细解析。
  - 跳过合计行，费用行不产出商品行；保留已取消的行，读出签收日期。
  - 短行缺失的单元格按空值处理；`.xls` 与 `.xlsx` 读出的结果相同。
  - 多份导出重叠时，整张订单取进度最高的一份（含取消），都已签收时取有发票号的，没有发票号的不如已取消的，进度相同取后读的文件；新导出的数量变小或少几行时，不留下旧导出的行。
  - 同一份导出中内容相同的多行都保留。
  - 只取消了部分商品的订单，进度看没取消的商品，全部取消才算已取消。
  - 同一订单只有一部分商品签收时报错，指出文件与订单；已取消的行不算。
  - 缺表头、缺列或明细行缺订单编号、订单状态时报错并指出文件。
  - 订购数量不是正整数或单价不是非负数时报错，指出文件与商品编号；0 元单价放行。
  - 运费行归属到紧邻其前的订单，多行相加，有「实付金额」列时取它；第一个商品行之前的、没有金额的或不认识的费用行报错。
  - 物流、发票、bom标识等其余列按文本读出；重叠导出的运费取被选中的那份。
- `test_sheets.py`：
  - 读取 `.xls` 的第一个工作表；读取 `.xlsx` 后关闭工作簿；空值判断。
  - 不是工作簿或已损坏的文件（截断的 `.xls`、普通 zip、缺工作簿的 OOXML、工作表 XML 截断）报错并指出文件。
  - 文件不存在时照常抛出 `FileNotFoundError`。
- `test_order_states.py`：立创状态文字到自定义状态名的换算：已签收且有发票号的不设状态，没有发票号的记为「已签收（待开票）」，已发货未签收的记为「已发货（未签收）」，其余沿用状态文字。
- `test_orders_sync.py`：导入的编排。
  - 新建、幂等、旧导出不写入、自定义状态之间的转换。
  - 同一订单中 C 编号相同的两行建为两条采购单行，共用一个零件；替身与 InvenTree 一样，默认把同一零件的行合并。
  - IPN 改过的零件在新订单中不重复建。
  - 待下单的采购单使导入在写入前报错。
  - 立创取消时只取消一次已下单的采购单。
  - 在途时商品行随导出更新：退款或缺货后只收实发的数量；换过的商品先建零件；内容没变时不写入，单价超过 6 位小数时也是；币种被改过时改回；已收过货的行与导出不同时报错。
  - 手工收过货的：几行内容相同时先保留收过的；多收，或订单已取消时报错。
  - 剩下的商品都已手工收过时完成采购单；收货前发现商品行被另一个导入改过，或期间手工多收时报错、不收货。
  - 更新商品行时，在每一次写入的前后各中断一次，再导入的结果与不中断时相同。
  - 已签收但没有发票号时不收货并列出订单，开票后写参数、收货一次；一行有发票号即算整单已开票，只有开票时间的不算。等待期间手工收过货的不重复收。
  - 采购单上已有签收日期时，单独导入以前未签收的导出不改这张订单、不建零件，状态没写成或被改过时也是；手工多收时仍报错。
  - 收货数量的精度、分类名截断。
  - 新零件建制造商零件与「封装」参数；已有零件补供应商零件时沿用已有的制造商零件。
  - 订单级信息写成采购单参数与 `start_date`，收货批号为订单编号；已完成的采购单不再写参数，列出缺的，其他订单照常导入；InvenTree 中已取消的不写。
  - 运费附加行在下单前写入，发货后补快递单号，退回运费时删去，收货后不再改；带运费与参数的重复导入不写入。
- `test_token_script.py`：`scripts/inventree-token.py` 只打印令牌，不用环境变量中的旧令牌；默认每次用不同的名称，也可以指定；取到的不可用时说明原因，不泄露响应。
- `test_config.py`：环境变量校验；令牌含可见 ASCII 以外的字符时报错，报错不含令牌；`Settings` 的 repr 不含令牌。
- `test_inventree_client.py`：
  - 请求失败时错误信息不含令牌。
  - 建连失败（拒绝连接、认证失败、超时、地址格式）时只报一行错误。
  - 请求阶段断网、超时或响应不是 JSON 时只报一行错误。
  - 官方库返回 None 时报错；DELETE 不是 204 时报错。
  - 分页结果取到最后一页。
  - `find_one` 不把 None 当成字符串比较。
  - 403 时提示该用哪个账号的令牌。
- `test_cli.py`：版本号；`setup` 列出改动的设置，时区与插件在写入之前检查，缺插件时什么都不写；坏文件在连接 InvenTree 之前报错；`import-orders`、`import-taobao` 只在改过在途采购单时多输出一行；`import-orders` 列出等发票的订单；两者都列出已完成的采购单没有写入的参数；错误只输出一行提示；文件参数拒绝目录；`labels` 批量打印时抽屉重名、所在的柜不存在或不在它的柜下就报错（替身客户端）；`match-taobao` 与 `archive-taobao` 不连 InvenTree，`--account` 不接受昵称；`import-taobao` 提示还没核对完的商品；`import-images` 用 `--images` 下的两个图片目录，可以不给 HAR，列出没有图与没取到的零件，坏 HAR 在连接之前报错；`prepare-bom` 不连 InvenTree，列出带不回来的内容；`import-bom` 逐字核对输出，按索引的顺序导入，全部核对完才连接 InvenTree。
- `test_bom_sheet.py`：读原始导出与整理表；空表、同名的列、缺「选用」「备注」时报错，编号与值对不上的当作没有编号，行尾省略空单元格的也能读。
  - 按列名读，列的位置可以挪动；「选用」接受几种分隔符，`none` 之类的不当作编号；数字读成文字。
  - 「选用」写了别的内容、数量不是正整数、认不出是什么料、缺列时报错，指出文件与行号。
  - 生成整理表时其余单元格不变，封装存成文本，不覆盖已有的文件；按位号带回填过的内容，料换过或对应不上的逐条列出，手工加的行保留。
  - `docs/` 中的导出配置与代码读的 15 列一致。
- `test_boards.py`：按文件名找到板，几个版本时取最新的；编号、版本、片数、工艺、实付、日期与网址写错，先后不对，或有重复时报错并指出行号。
- `test_bom_values.py`：读出文字中的阻值、容值、感值；编号的描述与值不符，或同一编号用在不同的值上时，说明理由；名称不同而料相同的不误报。
- `test_bom_archive.py`：原始导出转成 CSV，`603` 这样的封装补成四位，淘宝链接去掉追踪参数；内容相同不改，变了就覆盖；给了整理表或缺列时报错，任何一份有错，或两份是同一块板时都不写入。
- `test_bom_lines.py`：设计料买过时作主料，没买过时用选用中第一个买过的；主料相同的行合并，替代料不同时报错；没买过的与没有编号的分开列出，编号为空时显示 Comment 而不是型号；备注保留各行的写法，去掉 InvenTree 不接受的尖括号；手册只跟着设计料。
- `test_bom_shortage.py`：先用库存再算在途；替代料计入；几行共用的料只算一次，先分只有一行能用的；够做几套。
- `test_bom_sync.py`：写入 InvenTree 的编排，替身 `FakeInvenTree` 的行为与实测一致；后台任务没做完、每一步中断后立即再运行时，验证状态都不标错。
  - 装配件的字段、参数与备注；重复导入不写入；已有的装配件沿用；改版时新建并指向上一版。
  - 立创的编号以供应商零件的 SKU 为准；一个零件的两个编号共用库存，提示买的仍是整理表中的编号。
  - 行与替代料随整理表增减；作者自己的备注不动；买齐才标为已验证，不会被晚完成的后台任务盖掉；只补空着的链接与图片。
  - InvenTree 没有保存某个字段时报错；在每一次写入的前后各中断一次，再导入的结果与不中断时相同。
- `test_accounts.py`：导入用的账号不能设为超级管理员。
- `test_barcode_plugin.py`：条码插件。它在 InvenTree 进程中运行，测试在 `sys.modules` 中放 `plugin`、`stock.models`、`order.models` 的替身后按路径导入。
  - 立创袋码解析出订单编号与 C 编号；缺这两项、InvenTree 自带的库位码与袋子上的一维码不认。
  - 送货单码去掉发货仓后缀；小写后缀、没有后缀的不认。
  - 恰好一条记录时返回对象，没有时返回 None，多于一条时返回 error；不认识的码不查询。
- `test_stock_history_plugin.py`：库存历史插件的编排，数据库的表与 InvenTree 的函数用照 1.8.0 源码写的替身。没有变化的不记，新的一天另记、当天再变就换掉，用光的记 0，从来没有库存的不记；写入时过了午夜、有日期在未来的记录、InvenTree 没有写下时，已有的记录都不丢；当天有两条时合成一条；锁住前变回的不写也不计数；一种料出错不影响其他料；先锁住零件再比较；动作的每个请求只运行一次，返回自己的个数。锁只核对次序，真正的并发要在实例上试。接口不能写过去的日期，跨天的情况只在这里覆盖。
- `test_setup_data.py`：两个元件柜共 45 个抽屉，名称与描述照布局常量；逐项核对系统设置的目标值，自带的自动记录先于库存历史写入，相同的不写入，不同的改回并列出改动前后的值；时区不是由 `.env` 设置时报错。
- `test_labels.py`：标签码与 InvenTree 自带的库位码写法相同；只印描述中 ASCII 的最后一段；图片宽 384、每张高 200，逐个模块核对每张的二维码；小标签每张高 112、每个模块 4 点，只印库位名。
- `test_archive.py`：索引按下单时间升序；只归档已签收的订单，列名与对账单相同；收货人、快递单号、发票号与开票时间不进归档；重复运行不改文件，新订单补进索引；内容不同时报错且不写入；小计金额不是数字时只报一行错误；`archive-orders` 不连 InvenTree。
- `test_taobao_orders.py`：读出订单与商品，含 skuId、退款状态、平台与优惠前的价格；同一订单在一份或多份 HAR 中重复时取进度更高的一份，不认识的状态留给导入时报错；数量或金额无效时报错并指出订单，不是订单列表的文件报错；缺字段或没有商品时报错并指出文件与订单，可以为空的字段为 null 时当作空；空页可以有，整份文件没有订单时报错。
- `test_eda_search.py`：结果写进本机缓存；请求失败时不缓存，连续失败 3 次后不再请求。
- `test_taobao_map.py`：从标题与款式提取型号与每件个数；只有型号完全一致且唯一时预填编号，标题像板子时只认立创分类也是板子的；再次运行不改作者填过的列，查询失败后重查也只填空着的列、不查跳过的；`TB` 换成的编号（`SKU-`、`SUB-` 或没有后缀）只由商品与款式决定，与行的顺序无关；商品 ID 与 skuId 以链接中的为准，GBK 编码也能读，单元格中的换行读成空格，表头或链接损坏时报错。
- `test_taobao_sync.py`：各行金额与运费之和恒等于实付，不出现负数；数量为实际个数；跳过与退款的行不入账；淘宝与天猫各是一个供应商；没核对完的订单整单不导入；已有零件不改；同一商品的两行不合并，各自保留单价；收货到对应表的抽屉；在途、收货、关闭之间的转换；在途时退款或对应表改动后先改商品行再收货，中断后能接着改完，全部退款时取消，已手工收过货的改动或取消时报错，收货前发现商品行被另一个导入改过时不收货；同一编号的空列取其他行的值；重复导入不写入；未知状态与库位在写入订单前报错；已完成的采购单不再写参数，列出缺的，其他订单照常导入；InvenTree 中已取消的不动。
- `test_taobao_archive.py`：只归档交易成功且核对完的订单，每个账号一个文件，按时间升序，列以淘宝导出的列开头、顺序不变；整单的金额只写在第一行，金额都是两位小数；`parts.csv` 每个编号一行，各账号合并统计，列出买过的店铺，型号等空列取其他行的值；不出现跳过的商品、快递单号与 `mi_id`；重复运行不改文件；内容不同，或已归档的订单不再有入账的商品时报错，较旧的导出不影响。
- `test_image_sources.py`：网络请求用替身。
  - 立创先查国内站的手机版接口，没有时查网页用的接口，都明确没有时才用国际站，文件名标明来自哪个站；返回别的编号时不采用；国内站连不上或接口返回 404 时不换国际站；被限流时等两分钟再查，等几次仍不行就不再查。
  - 失败时重试，连续 5 个零件失败后不再请求该网站，图片服务器单独计数；两次查询至少隔 1 秒；不是完整的图片时不保存；已保存的不再请求。返回的样子不认识时算没取到；重试也守间隔。
  - 淘宝按 SKU 取已存的图；新商品取用时才下载原图并写进 `index.csv`，其余商品不下载；同一款式有几个地址时依次试；索引中文件丢失的那一行改成新下载的；中断留下的编号不再使用；连不上时算没取到。
- `test_image_sync.py`：只给没有图的零件上传，运行期间补拍的图也不覆盖；C 编号先看立创的供应商零件；立创没有时才用淘宝的，文件名含编号与来源；没取到时不改用别的图；淘宝取最早购买的商品。

### 2.2 集成测试覆盖的内容

- `test_setup.py`：基础数据可重复创建，供应商与分类根节点的属性正确；45 个抽屉建在 `元件柜/A`、`元件柜/B` 下，再执行不新建；被挪到另一个抽屉下的抽屉由 `setup` 移回；两个插件都已启用；固化的系统设置改掉后都能改回，再执行不改动，其他设置不变；已有库存项都改为归零不删；时区由 `.env` 设置；上传上限只调高不调低。
- `test_stock_history.py`：库存历史插件，用它的动作立即运行，不等每小时的定时任务；定时任务可能抢先记下，所以有变化时核对历史，不核对动作返回的个数。收货后记一条，没有变化不再记，当天再变与归零时换成最新的数量；金额按采购价；移库与停用的零件不记，「隔离」的不算在库；打开「排除外部库位」时，外部库位与没有库位的仍算在内、不反复重写；库存历史关掉时不丢当天已有的一条；定时任务已注册，自带的自动记录已关掉。
- `test_barcodes.py`：导入一张合成的已签收订单后，合成的立创袋码打开该库存项，`<订单编号>-ZH` 打开该采购单，InvenTree 自带的库位码照旧可用；计数为 0 后库存项仍在、写了 `stocktake_date`，不在「在库」列表中；标签的二维码打开对应库位；`labels` 写出单个库位与全部抽屉的文件，库位不存在时报错。
- `test_orders.py`：
  - 导入可重复执行，已取消的订单不建采购单。
  - 未签收订单带自定义状态且不收货；签收后收货到待分拣区；签收后没有发票号的等开票后再收货。
  - 重新导入旧导出不改动已完成的采购单。
  - 同一零件的两行不合并，各自保留单价。
  - 在途时缺货：数量变小、少一行，签收后库存等于实发的数量。
  - 手工多收，或收过货的订单已取消时报错，库存与采购单不变。
  - 一件手工收过、另一件退款后，采购单完成；单价多于 6 位小数时重复导入不改商品行。
  - 遗留的待下单采购单使导入报错。
  - 自定义状态随立创状态变化；立创取消后采购单为已取消，且只取消一次。
  - 制造商零件、封装参数、采购单参数、运费附加行与收货批号；运费随导出变化直到收货，收货后多出的参数不写入，只列出来。
- `test_taobao.py`：用 `bom-ledger` 账号的令牌导入淘宝与立创的订单，采购单的创建者是它；在途时退款的商品不收货，全部退款的采购单取消；两个账号可重复创建；`bom-ledger` 能改 BOM，不能管理账号，也不能删库位。
- `test_bom.py`：用 `bom-ledger` 账号从首次导入到买齐：装配件、参数、备注、替代料与缺料，再导入时各对象不变，买齐后标为已验证，改数量后重新标记，改版后旧的不动；「项目号」按数值排序；主图与附件能上传，再导入不重复上传；中断后立即再运行时验证状态正确；两个编号的零件与没有下单的采购单不使缺料少报；作者写的备注与链接不改。
- `test_images.py`：用 `bom-ledger` 账号上传 jpg 与 webp，文件名含编号；再运行不改已有的图；不是图片的内容被拒绝。

## 3. 命名

- 文件 `test_<被测模块>.py`，按是否连 InvenTree 放在 `unit/` 或 `integration/`。
- 测试函数名描述行为，如 `test_reimport_writes_nothing`。
- 集成测试文件开头写 `pytestmark = pytest.mark.integration`；标记 `integration` 在 `pyproject.toml` 中注册。

## 4. 新增测试

1. 解析与纯逻辑：在 `unit/` 中用 `make_order_file` 生成导出，不读真实文件。
2. 导入的编排：先在 `unit/test_orders_sync.py` 中用 `FakeInvenTree` 写；它缺的接口按 InvenTree 的实测行为补上，不凭猜测。
3. 依赖 InvenTree 真实行为（状态码、过滤、取消）的：在 `integration/` 中写，订单编号与 C 编号带每次运行的随机数，写法同 `test_orders.py` 中的 `uuid`。
4. 更新 §2 的表与对应的覆盖清单。

## 5. 注意

- 集成测试会写入数据，只能指向一次性实例，绝不能指向 cn-tx-bj3-c9 上的正式实例。
- 本仓库的插件不随实例自动安装：CI 与 Cloud Agent 的 `install` 都运行 `scripts/inventree-plugin.sh`；自建的实例，或改了插件之后，跑集成测试前先运行 `bash scripts/inventree-plugin.sh <实例目录>`。
- 实例中有真实的立创订单（订单编号为 `SO` 加数字）时，`integration/conftest.py` 的 `client` 使整组集成测试报错，不写入任何对象：这样的实例是留给作者检查真实数据的。改看 CI，或换成全新实例（根目录 `README.md`「开发」）；每个新的 Cloud Agent 启动时实例都是空的。
- 只有 `test_orders_import_is_idempotent` 用固定的 SO-T1 至 SO-T3，它只验证幂等；其余集成测试的编号每次运行都不同，所以可以在同一个实例上反复运行。
- 先写测试再实现时，新测试会在尚未修改的代码上真实写入；留下的对象要手工清理，或换成全新实例。
- 测试的订单编号都以 `SO-` 开头，C 编号都在 10 位以上，不会与真实订单、真实商品编号相同。
- 空实例上越跑越慢、个别测试像卡住时，是积累了几百张测试订单（有的测试每看一个参数就取一次全部采购单）。重置后全部测试约 45 秒：先 `docker compose down`，用 `sudo` 删去实例目录下的 `inventree-data`，再启动并装插件。
- 要确认测试真能发现错误时，逐处破坏代码再运行。在 `/tmp` 的副本中做，`PYTHONPATH` 指向副本的 `src`，改文件用绝对路径；用相对路径时容易改到工作区，测的却是副本，得出错误的结论。改坏后马上改回、文件大小又相同时，Python 会继续用旧的编译缓存，改回的代码仍显示失败；运行时加 `PYTHONDONTWRITEBYTECODE=1`，或先删去 `__pycache__`。

## 6. 备份脚本

`scripts/inventree-backup.sh` 没有自动测试，改了之后用空实例手工核对，rclone 目标用本机目录，绝不用真实的 R2。

- **不在工作区中边改边试**：开发实例的 cron 每小时直接运行工作区中的脚本，写入真实的 R2。在 `/tmp` 的副本上改好、测好，再一次替换进来。
- **要核对的**：没有变化时跳过，但补上目标中缺少的图片，有变化时备份；没有生成备份文件、上传或取清单失败时报错、不多删；两个同时运行时依次完成，等得太久时报错；以前失败时留在本地的备份不会传上去；至少留 10 份；不清理 `media/` 与 `keep/`；删去零件与图片后能恢复。
- **测清理时**：源与目标中的图都要改成 40 天前，只改目标的会被 `rclone copy` 改回来。
