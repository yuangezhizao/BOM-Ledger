# BOM

把嘉立创 EDA 导出的 BOM 整理好、导入 InvenTree，并看还缺哪些料。只处理 PCB 已经下单的板。命令的参数与输出见 `docs/cli.md`，为什么这样做见 [BOM 导入的 spec](superpowers/specs/2026-12-28-bom-import-design.md)。

## 1. 导出

每块板导出一个文件，文件名用编号，即 `<项目号>-<板名>.xlsx`，如 `P29-V1.3.1.xlsx`；板名照抄嘉立创 EDA，其中的 `\ / : * ? " < > |` 换成 `_`。

在嘉立创 EDA 中打开原理图，在「导出BOM」对话框中点「导入配置」，选仓库中的 [`Config_BOM_2026-12-30.json`](Config_BOM_2026-12-30.json)，再导出。配置中是 15 列：

- 官方默认的 10 列：No.、Quantity、Comment、Designator、Footprint、Value、Manufacturer Part、Manufacturer、Supplier Part、Supplier。
- 另加 5 列：Secondary Category（二级分类）、Datasheet、Description、LCSC Part Name、Supplier Footprint。
- 配置会随账号同步，只需导入一次；为什么是这些列、以前用过哪些，见 spec §2.5.1。

工程中有的板只画了 PCB、没有原理图，打开 PCB 用同样的对话框导出。

让 agent 批量导出时，在打开的网页中直接调官方接口更快，做法与限制见 spec §2.5。

## 2. 填写整理表

```bash
bom-ledger prepare-bom P29-V1.3.1.xlsx --out 整理表/P29-V1.3.1.xlsx
```

整理表比原始导出多两列，在 Excel 中填，或上传到腾讯文档填好再导出。文件名不要改。

- **选用**：打算用的料，填 C 编号或淘宝料的 `TB-` 编号。
  - 可以填多个，每行一个，也可以用逗号、顿号、分号或空格分开；缺料时提示买第一个。
  - 不填就用设计料。
  - 测试点、安装孔这类不需要料的行填 `不需要`。
- **备注**：随意写，导入后在 InvenTree 的 BOM 行中能看到。
- **原理图中没有的料**：如电池、喇叭，在末尾加一行，只填 Quantity 与「选用」。

设计改版后重新导出时，用 `--from` 带回以前填的内容；位号没有了或料换过了的不带，逐条列出来：

```bash
bom-ledger prepare-bom P29-V1.3.1.xlsx --out 新整理表/P29-V1.3.1.xlsx --from 整理表/P29-V1.3.1.xlsx
```
