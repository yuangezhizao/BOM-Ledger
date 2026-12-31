# InvenTree 设置

`bom-ledger setup` 固化哪些系统设置、什么时候运行它，库存历史与报告怎样用，以及怎样查看自己改过的显示偏好。选这些设置的依据见 [spec](superpowers/specs/2026-12-30-inventree-settings-design.md)。

## 1. 固化的系统设置

重新运行 `setup` 时，下表的设置会改回固化的值，并列出改了哪几项；其他设置不动，可以放心在网页上试，试定了再加进 `src/bom_ledger/setup_data.py` 的 `SETTINGS`。

| No. | 设置 | 默认 | 固化为 | 作用 |
| --- | --- | --- | --- | --- |
| 1 | 默认货币 | USD | CNY | 价格按人民币显示 |
| 2 | 归零时删除库存项 | 是 | 否 | 用光的料仍能查到 |
| 3 | 启用报告 | 否 | 是 | 可以把 BOM、采购单等印成 PDF（§3） |
| 4 | 存储条形码结果 | 否 | 是 | 扫错时在「管理中心 → 扫描条码」回查 |
| 5 | 扫码记录条数 | 100 | 5000 | 默认的 100 条，盘点时很快就被挤掉 |
| 6 | 库存历史（启用盘点） | 否 | 是 | 零件页显示库存数量与金额的变化（§5） |
| 7 | 自动盘点周期 | 7 天 | 0（关闭） | 自带的自动记录每次给全部零件各记一条，由插件代替 |
| 8 | 插件的定时任务 | 否 | 是 | 库存历史插件要用 |
| 9 | 地区格式 | 空（按英文） | zh-Hans-CN | 报告中金额写成 `¥1.50`，日期写成 `2026年12月31日` |

单个文件的上传上限另外处理：默认 10 MB，`setup` 调到 30 MB，自己调得更高时不改。

不要改的（设置页显示中文或英文名，键名用来在代码与官方文档中查）：

- **移库时合并库存** `STOCK_MERGE_ON_TRANSFER`（默认否）：几袋并成一条后，批号中的订单编号丢失，扫立创袋子就找不到对应的库存。
- **强制两步验证** `LOGIN_ENFORCE_MFA`（默认否）：没有设两步验证的账号，API 令牌全部失效，导入不能用。
- **收齐后自动完成采购单** `PURCHASEORDER_AUTO_COMPLETE`（默认是）与**允许编辑已完成的采购单** `PURCHASEORDER_EDIT_COMPLETED_ORDERS`（默认否）：导入按默认的行为写。
- **删除旧的操作记录** `AUDIT_LOG_DELETE_OLD_ENTRIES`（默认否）：库存变化的来历会丢。
- **开放注册** `LOGIN_ENABLE_REG`（默认否）：实例在公网上时，任何人都能注册。

时区不在表中：它是启动配置，写在实例目录的 `.env` 中（`docs/deploy.md` §1），`setup` 只检查有没有设。

## 2. 什么时候运行 `setup`

| 场景 | 说明 |
| --- | --- |
| 新建实例 | 部署正式实例或重建空实例，装好插件之后（`docs/deploy.md` §2） |
| 更新 `bom-ledger` 或升级 InvenTree 之后 | 新版的 `setup` 可能多了内容；先重新运行 `scripts/inventree-plugin.sh` |
| 盘点时误把抽屉挪到了别处 | 按名称移回原来的柜下（`docs/stocktake.md` §3） |
| 命令提示「先运行 bom-ledger setup」 | 抽屉缺失或被改名 |
| 插件被停用 | 重新启用 |
| 想把 §1 的设置恢复成固化的值 | |

日常导入订单、图片与 BOM，盘点移库，以及从备份恢复到原来的实例之后，都不需要运行；恢复到新实例时，备份中没有插件文件，要先装插件（`docs/deploy.md` §2），再运行一次。可以重复运行，要用超级管理员的令牌。

## 3. 报告

在对应的页面点打印图标，选模板，生成 PDF。生成后浏览器会下载它：官方的 `Caddyfile` 让上传与生成的文件一律下载。

| 模板 | 在哪里印 | 内容 |
| --- | --- | --- |
| Bill of Materials | 板子的零件页 | 图、编号、用量、位号；没有库位与库存 |
| Purchase Order | 采购单页 | 商品、数量、单价、合计；下单日期是导入那天 |
| Stock Location Report | 库位页 | 编号与数量，包含下级库位，但不写在哪个抽屉；不要对「待分拣区」印，有一百多页 |

- 其余的内置模板用于测试、生产单、销售、退货与调拨，目前用不到。
- 自己写模板：「管理中心 → 报告模板」，用 HTML 写，可以边写边预览（[官方文档](https://docs.inventree.org/en/stable/report/)）。
- 只想要数据时，用各表格右上角的下载按钮导出。

## 4. 自己改过的显示偏好

显示方面的选择分两处存放，`setup` 都不管：

| | 个人设置 | 浏览器中的显示偏好 |
| --- | --- | --- |
| 内容 | 日期格式、搜索范围、表格是否显示完整库位等，以及语言 | 主题、每页行数、排序、列的显示与顺序、保存的筛选、列表或参数视图 |
| 存在哪里 | 服务器，跟着账号 | 浏览器的 localStorage，跟着浏览器与网址 |
| 在哪里改 | 右上角头像 →「用户设置」 | 直接在各页面上操作 |
| 换账号 | 要重新设 | 不变 |
| 换浏览器或换网址（如 IP 换成域名） | 不变 | 要重新设 |

浏览器中的各项：

| 内容 | localStorage 的键 | 默认 |
| --- | --- | --- |
| 主题颜色、圆角、加载动画、仪表盘组件 | `session-settings` | `indigo`、`xs`、`oval`、没有组件 |
| 深色或浅色 | `scheme` | 没有这个键 |
| 每页行数、排序 | `inventree-table-state` | 25 行、不排序 |
| 各表格的列显示、顺序、宽度 | `tbl-<表名>-columns-*` | 每列自带默认的显示状态 |
| 自己保存的筛选 | `inventree-filtersets-*` | 空 |
| 列表、日历或参数视图 | `*-view` | `table` |

打开页面时 InvenTree 会把很多默认值写进去，有某个键不代表改过。要看改过哪些，在 InvenTree 的页面按 F12，在 Console 中粘贴下面的脚本；它只读取，不输出登录信息：

```js
(() => {
  const J = k => JSON.parse(localStorage.getItem(k) ?? 'null'), out = [];
  const add = (item, now, def) => JSON.stringify(now) !== JSON.stringify(def) && out.push({ 项目: item, 当前: JSON.stringify(now), 默认: JSON.stringify(def) });
  const s = J('session-settings')?.state ?? {}, t = J('inventree-table-state')?.state ?? {};
  const theme = { primaryColor: 'indigo', whiteColor: '#fff', blackColor: '#000', radius: 'xs', loader: 'oval' };
  for (const k in theme) add('主题 ' + k, s.userTheme?.[k] ?? theme[k], theme[k]);
  add('深浅色', localStorage.getItem('scheme') ?? '未改', '未改');
  add('仪表盘组件', s.widgets ?? [], []);
  add('每页行数', t.pageSize ?? 25, 25);
  add('表格排序', t.tableSorting ?? {}, {});
  for (const k of Object.keys(localStorage).sort()) {
    if (k.endsWith('-view')) add(k, J(k), 'table');
    if (k.startsWith('inventree-filtersets-')) add('保存的筛选 ' + k.slice(21), J(k), []);
    if (k.endsWith('-columns-toggle')) {
      const c = J(k), n = k.slice(4, -15);
      for (const x of c) add(`列 ${n}.${x.accessor}`, x.toggled ? '显示' : '隐藏', x.defaultToggle ? '显示' : '隐藏');
      const o = J(k.replace('-toggle', '-order'));
      const data = a => a.filter(x => x !== '--actions--');
      if (o) add(`列顺序 ${n}`, data(o), data(c.map(x => x.accessor)));
    }
  }
  console.table(out);
  return out.length ? `${out.length} 项与默认不同` : '全部是默认值';
})()
```

- Chrome 第一次粘贴时要先输入 `allow pasting`。
- 不检查列宽与当前生效的筛选；没有打开过的表格不会出现。
- 「操作」列不参与列顺序的比较：参数视图的列是后来才加载的，InvenTree 会自动把它移到最后。
- 默认值写在脚本中，在 1.7.6 与 1.8.0 的全新浏览器中核对过；升级 InvenTree 后要重新核对。
- 采购单不要按完成日期排：批量导入的都是导入那天，想按真实的下单时间排，用「开始日期」。

## 5. 库存历史

在零件页左侧的「库存历史记录」中看表格与曲线。由本仓库的插件记录：每小时比较一次，只给在库数量有变化的零件记一条，不管是导入、App 还是网页上改的。

- **库存数量本身是实时的**，收货或盘点改了数量马上生效；每小时一次的只是历史记录。
- **存在 InvenTree 自己的数据库中**，与官方的库存历史是同一张表，随数据库备份一起保存，不另建文件。
- **每次比较留下的痕迹**：后台任务的运行记录每次一条，InvenTree 默认 30 天后清理，最多约 720 条；不写进「历史记录」，正常时不写日志，也不会引起多余的备份。
- **每种料一般每天最多一条**，是当天最后一次比较时的数量；当天再变时更新这一条。
  - 插件正在记录时恰好点了「+」或批量生成，会多出一条；当天数量再变时合成一条，否则一直留着。它不影响库存数量，可以手动删去。
- **日期是比较那天，不一定是操作那天**：一天中最后一次比较之后（最多一小时）改的，第二天才记下。确切的时间看库存项的「历史记录」。
- **两次比较之间改了又改回**：数量没有变，不会记下。
- **第一次运行**给有库存的零件各记一条，作为起点；以前的历史补不回来，因为日期只能是当天。
- **曲线是斜线**：两点之间看起来在慢慢变，实际是在后一个点之前不久才变的，记下的日期看表格。
- **只看总数**：移库、改价格不记；外部库位与没有库位的都算在内，不受「排除外部库位」`STOCKTAKE_EXCLUDE_EXTERNAL`（默认否）影响。
- **期初盘点完成前**，库存是「买过多少」，用掉的没有扣，曲线不代表实际剩余。
- **不想等一小时**：点「+」立即生成；当天已有记录时要先删去它。
- **要看谁在什么时候改的**：在「用户设置 → 显示选项」打开「显示变更历史」（Show Change History），库存项页左侧会多出「历史记录」。
- **没有记录时**：在「管理中心 → 后台任务」看 `plugin.bom-ledger-stock-history.record` 有没有失败；列表中没有这个任务时，重新运行 `scripts/inventree-plugin.sh`，它会重启实例、重新登记任务，再运行一次 `setup`。
