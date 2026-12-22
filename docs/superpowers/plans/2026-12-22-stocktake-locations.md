# BOM-Ledger — 期初盘点与元件柜格位实施计划

> **For agentic workers:** 作者同意本仓不必严格遵循 superpowers 的执行流程（根 `AGENTS.md`「优先级」）。已实施，PR 已改为 ready、未合并；Task 1–9 已完成，合并前审查的结果见 §5.4，合并后待办见 §7。本 plan 已精简：已完成的 Task 只留落地指针，提交的组织以 `git log` 为准，这里只留 git 中看不到的验证证据、偏离、未入库的事项与可沿用的命令。

**Goal:** 让作者用官方 App 扫抽屉标签与立创袋子完成期初盘点：服务器插件把袋码解析成库存项，`setup` 建 45 个抽屉库位并改设置，`labels` 生成咕咕机标签，App 由本仓库的 workflow 编译，实例定时备份到 R2。

**Architecture:** 插件是放进 InvenTree 数据目录的单文件（`inventree_plugins/`），由脚本复制、由 `setup` 经 API 启用；`setup_data.py` 增加抽屉布局与设置；`labels.py` 只做图片，库位由 `cli.py` 经 API 取得；备份与 App 编译是独立的脚本与 workflow，不进 bom-ledger 的包。

**Tech Stack:** Python 3.12、inventree 0.25.1、click、qrcode 8.3.1、Pillow 13.0.0、pytest；InvenTree 1.7.6（`BarcodeMixin`）；Flutter 3.41.6（inventree-app 1.1.0 的 `.fvmrc`）；rclone 1.76.1；GitHub Actions。

**Spec:** [`docs/superpowers/specs/2026-12-22-stocktake-locations-design.md`](../specs/2026-12-22-stocktake-locations-design.md)（下称 spec）

---

## 1. Global Constraints

- 分支 `pi/stocktake-locations`，PR [#5](https://github.com/yuangezhizao/BOM-Ledger/pull/5) 指向 `dev`；执行者不合并。
- 真实订单编号、送货单与袋子照片不进仓库；spec、plan 与提交说明中真实订单编号写成 `SO…`。测试只用合成数据：订单编号以 `SO-` 开头，C 编号 11 位（PR4 spec §3.7）。
- 本 VM 的实例是作者盘点用的实例，有真实数据：只在上面运行 `scripts/inventree-plugin.sh`、`bom-ledger setup`、`labels` 与备份；不运行集成测试，不删数据。集成测试由 CI 验证。
- 不改 `.cursor/`（spec §3.3）。
- 密钥只在本 VM 的 `~/.config/rclone/rclone.conf`、`~/inventree-app-signing/` 与 GitHub environment `app-signing` 的 secret 中，不进仓库、不出现在输出中。

## 2. Review Focus

- **插件不抢别人的码**：InvenTree 自带的库位码、库存码与其他格式的码返回 None；只有恰好一个匹配时返回对象，多于一个时返回 `error`。
- **送货单后缀**：只去掉最后一个 `-` 加大写字母的后缀，订单编号中间的字符不动。
- **`setup` 的幂等与移回**：再执行时不新建、不移动、不再 PATCH 库存项；被挪走的抽屉只改上级，主键不变。
- **归零不删**：计数为 0 后库存项仍在，数量为 0，不在「在库」列表中。
- **标签的二维码**：内容与 InvenTree 自带的库位码完全相同；纠错等级 M 下主键 5 位以内都是 25×25 格。
- **编译脚本的 ref 解析**：tag 与分支同名时取 tag，按提交号取源码。

## 3. Tasks

### Task 1：spec 与 plan，推送并开草稿 PR，grilling ✅

落地：spec §2 的调研与原型验证、QA；README 字段表的移动是第一个提交。

### Task 2：条码插件与安装脚本 ✅

落地：`inventree_plugins/bom_ledger_barcodes.py`、`scripts/inventree-plugin.sh`、`tests/unit/test_barcode_plugin.py`（spec §3.3）。

### Task 3：`setup` 建抽屉、移回、启用插件、归零不删 ✅

落地：`setup_data.py` 的 `drawer_specs`、`ensure_drawers`、`ensure_plugin`、`keep_depleted_stock`；CI 的 `test` job 装插件；`tests/integration/test_setup.py`、`test_barcodes.py`（spec §3.4）。

### Task 4：`labels` 命令 ✅

落地：`src/bom_ledger/labels.py`、`cli.py` 的 `labels`（含 `--small`）、`tests/unit/test_labels.py`、`test_cli.py`（spec §3.5）。

### Task 5：实例备份到 R2 ✅

落地：`scripts/inventree-backup.sh`；本 VM 的 crontab 每小时第 17 分运行（spec §3.6）。

### Task 6：编译官方 App 的 workflow ✅

落地：`.github/workflows/inventree-app.yml`、`scripts/build-inventree-app.sh`；environment `app-signing`（只允许 `dev`，含 secret `INVENTREE_APP_KEYSTORE`、`INVENTREE_APP_KEYSTORE_PASSWORD`）与 `app-test`（spec §3.7、Q10）。

### Task 7：本 VM 实例上的真实数据检查点 ✅

落地：§5。

### Task 8：整理提交、精简 plan ✅

落地：`git log origin/dev..`；附录 A.1。

### Task 9：合并前审查，改为 ready ✅

落地：§5.4。

## 4. 可沿用的命令

推送与获取、逐个提交跑单元测试、独立进程审查沿用 PR4 plan 附录 A.1、A.4、A.5；本 PR 新增的见附录 A。

## 5. 验证证据

CI 以 PR 的最新检查为准（run 90 天后连同摘要一起删除，不在这里留链接）。以下是 git 与 CI 中看不到的、在本 VM 实例与作者手机上的结果。

### 5.1 本 VM 实例（真实数据）

- 插件：安装约 9 秒，启用后不重启即生效。作者拍的真实袋码打开 `PO-0042` 收货的那条库存，真实送货单码打开对应的采购单，InvenTree 自带的库位码照旧由 `InvenTreeBarcode` 识别，袋子上的一维码不认。
- `setup`：第一次建出 45 个抽屉、改动 2878 条库存项，约 5 分钟（当时还没有「移回」）；加上移回后再执行，新建、移回、改动三个计数都是 0，约 2 秒。
- `labels`：默认与 `--small` 各 45 张，二维码 `zbarimg` 都能解出，提交到 `barcode/` 打开对应的抽屉。
- 备份：`--force` 一次约 8 秒，R2 中有数据库（1.7 MB）与上传文件两份；紧接着再运行时跳过。

### 5.2 App

- 签名密钥还是仓库级 secret 时，本地与 workflow 编出的 arm64-v8a APK 都是 40.4 MB，签名证书 SHA-256 相同（`5c67858c…`）；R2 `app/` 中的 APK 就是这一版，可以覆盖安装。
- `ios` job 多次因 GitHub 的 macOS arm64 runner 容量不足，15 分钟后以「not acquired by Runner」取消（2026-12-23 有一次连续三次），重跑后通过；IPA 18.7 MB，`com.inventree.inventree` 1.1.0，最低 iOS 15.6。
- 改为 environment 后：不给 keystore 时本地编译用临时测试密钥签名，产物 `inventree-app-1.1.0-arm64-v8a-testkey.apk`，证书 `CN=throwaway test key`，与正式证书不同；PR 上的 `android` job 进入 `app-test`，日志中有「没有正式签名密钥」的提示，产物同样带 `-testkey`。进入 `app-signing` 的路径要合并后才能运行（§7）。
- 摘要中的签名证书：作者在 PR 的 CI 摘要中看到这一列只有空的反引号。摘要步骤在 runner 上运行，用的是 runner 预装的最新 build-tools 37.0.0，它的 `apksigner verify --print-certs` 输出「V2 Signer: certificate SHA-256 digest: …」，本地容器中的 36.0.0 输出「Signer #1 certificate SHA-256 digest: …」，原来只认后者，匹配为空且不报错。
  - 第一次修复只按猜测放宽到「Signer…」开头，同样匹配不到；下载 CI 产出的测试密钥 APK，在容器中装上 37.0.0 复现后才找到原因。以后修 runner 上的问题先用 runner 上的版本复现。
  - 现改为只认「certificate SHA-256 digest:」，日志中打印 apksigner 的版本与原始输出，取不到时写「未取得，见日志」；用 36.0.0 与 37.0.0 核对，测试密钥与正式签名的 APK 都取得到证书。
- 编译脚本的 `resolve`：`latest` 与 `1.1.0` 都解析为 tag `1.1.0`，`master` 为分支并带短提交号，`v0.5.0` 因没有 `.fvmrc` 报错，不存在的名称报错。

### 5.3 作者实测（2026-12-23）

- 安卓 App 与 AltStore 侧载的 iOS App 都能经 Tailscale 用 `http://` 登录，扫得出 48×25 mm 的抽屉标签。
- 在 A-L01 的「扫描库存项」中扫一个 LoRa 模块（C2848399）的袋子：库存移入 `元件柜/A/A-L01`，数量 1，盘点日期为空。
- 扫 C277902 的空袋，「盘点库存」填 0：数量 0、库存项保留、盘点日期 2026-12-23，App 中显示「不可用」，不在「在库」列表中。
- 扫一张送货单：打开 PO-0164（已完成，行 2/2，附加行 1，总价 2.27 元），与送货单一致。
- 咕咕机打印两种标签各 3 张（原图打印、官方热敏不干胶、浓度适中）：预览宽 4.8 cm，按原尺寸打印；纸放置较久，第一张偏淡、第三张的大二维码有糊块，小标签清晰；6 张都扫得出来。
- 把手是曲面，展开约 15 mm，第一版小标签实测约 10 mm 高。试打三种更大的样式（二维码每模块 4 点；文字增强、加深）都扫得出来，作者选 14 mm、只印库位名的一种（spec Q4）。

### 5.4 合并前审查

三个独立的 `pi -p` 进程（`github-copilot/gemini-4-neon:high`）并行审查全量改动（PR4 plan 附录 A.5），分工为 A 代码与构建、B 事实与复现、C 规范与表述；执行者逐条核实后汇总，按作者确认处理。

- 第 1 轮全量审查（head `2e7f014`，约 6 分钟）：1 条 Important、14 条 Minor，都属实并已修复。
  - Important：`labels --small` 的帮助文本还写着第一版的「内容宽 25 mm」（A、B、C 都报了）。
  - Minor 涉及代码与构建：编译脚本早期失败时以空镜像名调用 docker；keystore 挂载整个目录、workflow 失败时不删 keystore；`ensure_drawers` 在写入循环中才检查重名；运行镜像的冒烟没有跑 `labels`。
  - Minor 涉及事实：spec 中默认标签的二维码写成 168 点（实为 150 点）；README 开头仍说盘点在后续版本；`.github/AGENTS.md` 仍写三个 workflow；「生成 API 令牌」落在「扫码用的 App」小节下；plan 中 `setup` 的输出是旧格式；测试中的一维码取自真实照片的 `pdi`。
  - Minor 涉及表述：spec 与 plan 中有对话里的说法、一句三处引用、夹用英文词、术语首次出现没有解释；README 重复了脚本开头的说明。
- 接受、不修改：分支编译时两个 job 各自解析 ref，期间上游有新提交会编出不同的提交，写进 `.github/AGENTS.md`；报错分支没有单独的测试。
- GitGuardian 在 PR 上报的「Keystore Password」是误报：被标出的是环境变量的引用，真实密码不在任何提交中（含整理前的备份分支）；作者在 GitGuardian 中标为误报。
- 提交说明同时复核：最后一个提交补了正文，`docs(agents)` 改为写原因而非经过，另有 4 个提交随修改补充说明。
- 第 2 轮增量复审（head `bc016c0`，约 3 分钟）：只看第 1 轮之后的改动与改写后的提交说明，三人都认为满足合并门槛；另报 2 条 Minor，都已修复。
  - 编译脚本改为只挂载 keystore 文件后，路径拼错时 docker 会在宿主机建一个空目录挂进去，改为先检查文件存在。
  - 本节的两处措辞。
- Codex 的安全审查（`9aeca00`）：1 条，行内评论标为 P1、摘要中记为 High，属实并已修复（spec Q10）。PR 上的安卓编译会把签名密钥交给 PR 中的脚本；改为把密钥放进只允许 `dev` 的 environment，PR 与其他分支用测试密钥。
- 第 3 轮增量复审（`03dc7de`，约 4 分钟）：看签名环境、iOS runner 选项与 14 mm 小标签的改动，三人都认为满足合并门槛，并逐一核对了 environment 表达式在 PR、`dev` 上手动触发、其他分支手动触发三种情况下的取值；另报 6 条 Minor（去重后），都已修复。
  - 在 `dev` 上手动触发而缺少 secret 时，原先会悄悄改用测试密钥并显示成功，改为报错。
  - 注释中小标签的每格点数、README 中 iPhone 一条的括号位置、`.github/AGENTS.md` 与 spec Q10 的重复、spec 中两处「第一版」的指代、本节 Codex 级别的写法。
- 第 4 轮增量复审（`e1fe362`，约 4 分钟）：看第 3 轮的修复与之后补齐的 spec 表头、正式签名说明与本节以外的 plan 更新。A 未发现问题，并核对了缺少 secret 时报错的分支在五种触发情况下的行为；B、C 指出 spec 表头的「状态」写死了审查轮数、与本节不符（C 定为 Important），对 §5.1–§5.3 的概括也不准确；改为不写轮数、按内容指向本节。
- Codex 的代码审查（`5a1e809`）：1 条（P2），属实并已修复。不带库位名批量打印 `labels` 时，按名称收集抽屉会让后遍历到的同名库位覆盖前一个，如 `元件柜/B` 下误建的 `A-L01` 会让 A 柜那张标签指向错误的库位且不报错；改为与 `setup` 一样在全部库位中查找，重名或不在它的柜下时报错，加了替身客户端的单元测试。
- 第 5 轮增量复审（`3c7073c`，约 4 分钟，A 与 B）：只看上一条的修复。A 报 1 条 Important：`元件柜` 下缺 A 或 B 柜、抽屉又在顶层时，抽屉的上级与「不存在的柜」都是 None，检查被放过（B 也发现，定为 Minor）；改为先判断柜是否存在，并补了缺柜、挪到另一个柜的单元测试。另有 4 条 Minor 已修复：重名报错列出路径、去掉不用的导入、测试注释中的主键与断言范围、本节的顺序与 spec 表头的措辞。
- Codex 的安全审查（`8173875`）：1 条（P2），正式签名时被篡改的上游源码、依赖或 Flutter 镜像可以读取并外传 keystore。属实，作者决定不在本 PR 处理，理由与以后加强的做法见 spec Q10；在 PR 中回复，讨论不标为已解决。之后作者触发的 Codex 代码审查（`0d10178`）未发现问题。

## 6. 与计划的偏离及原因

1. **启用插件不必重启**：原型验证时启用后扫码不生效，当时以为要重启 server；实为原型插件调用 `format_matched_response()` 少传了 `user`，抛异常后被 InvenTree 跳过（spec §2.5）。排查插件「匹配不到」时先看 server 日志中的异常。
2. **作者扫码后追加的设计**：
   - App 的「扫描库存项」会把扫到的库位挪走，`setup` 加了移回（spec §3.4）。
   - 把手要小标签，加了 `--small`，又改为占满纸宽（spec Q4）。
   - App 的 workflow 改为输入 ref、不发布 Release（spec Q9）。
   - 备份由每天 03:00 改为每小时检查（spec Q8）。
   - 把手的小标签再改为 14 mm、二维码每模块 4 点、只印库位名（spec Q4）。
   - 签名密钥移进只允许 `dev` 的 environment，PR 上用测试密钥（spec Q10）；iOS 可在手动触发时改用 Intel runner。

## 7. 未入库的事项

- 合并后在 Actions 页对 `dev` 手动运行 `InvenTree App`：核对 `android` 进入 `app-signing`、APK 不带 `-testkey`、摘要中的证书为 `5c67858c…`，即正式签名的路径（spec Q10）。
- `dev` 没有分支保护，能直接推送 `dev` 的人仍能拿到签名密钥；是否加保护另议（spec Q10）。
- 正式签名时 keystore 挂进联网的编译容器，上游源码、依赖或 Flutter 镜像被攻破时可被读取；作者决定不在本 PR 处理，要加强时按 spec Q10 拆出隔离的签名步骤，PR 中的讨论保留为未解决。
- PR 上的 iOS 编译不能在 arm64 排不到时自动换 Intel，只能重跑或手动触发时选 `macos-26-intel`（`.github/AGENTS.md`「InvenTree App」）。
- 较早订单与编带上的立创标签未实测，盘点时遇到扫不出的袋子先核对二维码内容。
- 淘宝买的料的导入与建档规则（spec Q6）。
- Cloud Agent 的 `start` 不装插件，新 Agent 的空实例跑集成测试前要手动运行 `scripts/inventree-plugin.sh`（spec §3.3）。
- cn-tx-bj3-c9 的正式实例：盘点流程跑通后再定（spec Q8）。
- 文档去重，本 PR 合并后另开只改文档的 PR：
  - 在根 `AGENTS.md` 的去向表中加规则：一件事只在一处写正文，其他地方写一句指针；例外是安全警告与根 `AGENTS.md` 中的常用命令。
  - 「集成测试只能指向一次性实例」在根 `AGENTS.md`、README「开发」、`tests/README.md` §5 各有一份：安全警告，按例外保留。
  - 运行全部测试的命令与「取令牌带唯一 `name`」在根 `AGENTS.md` 与 `tests/README.md` §1：命令按例外留在根 `AGENTS.md`，说明只在 `tests/README.md`。
  - `scripts/inventree-dev.sh` 做什么，在 README「开发」、`.cursor/AGENTS.md` 与脚本开头各写一遍：只留脚本开头的注释，另两处写指针。
  - 拆分 README：本 PR 后 README 有 267 行、21 KB，「命令参考」57 行已超过一屏，满足 PR1 spec §3.5 拆出 `docs/cli.md` 的条件；「部署」96 行混着服务器部署、插件、备份恢复与 App 的安装，拆成 `docs/deploy.md`。README 只留简介、日常流程与盘点，其余写指针。与去重一起做，避免两个 PR 都大改 README。
  - 本 PR 自己的重复已去掉：App workflow 的输入、产物与保留期只在 `.github/AGENTS.md`；「条码插件不随实例安装」只在 `tests/README.md`；插件与备份脚本的做法只在脚本开头的注释，README 只写用法。

## 附录 A

### A.1 把 spec 与 plan 的提交连同 fixup 移到最后

开发中 spec 与 plan 的修订以 `git commit --fixup=<spec 提交>` 提交，功能提交的修订同样以 fixup 提交；整理时一次 autosquash，并把 spec 提交及其 fixup 整块移到最后。author time 保留，committer time 改变。

```bash
git branch -f backup/<分支>-pre-rebase HEAD
cat > /tmp/seq.py <<'PY'
import sys
p = sys.argv[1]
lines = open(p).read().splitlines()
todo = [l for l in lines if l and not l.startswith('#')]
out, block, i = [], [], 0
while i < len(todo):
    if todo[i].startswith('pick ') and 'docs(superpowers)' in todo[i]:
        block.append(todo[i]); i += 1
        while i < len(todo) and todo[i].startswith(('fixup ', 'squash ')):
            block.append(todo[i]); i += 1
        continue
    out.append(todo[i]); i += 1
open(p, 'w').write('\n'.join(out + block) + '\n')
PY
GIT_SEQUENCE_EDITOR="python3 /tmp/seq.py" git rebase -i --autosquash origin/dev
git diff backup/<分支>-pre-rebase HEAD --stat   # 应为空：整理不改文件树
```

- 冲突的来源：在后面的提交改过某行之后，才给前面的提交做修订，fixup 就带上了后面提交的内容。解决时只取属于当前提交的那部分，后面提交的内容留给它自己；本 PR 在 `tests/README.md` 与 README「盘点」遇到四次。
- 解决冲突后用 `GIT_EDITOR=true git rebase --continue`，不打开编辑器。
- 要改某个提交的说明时，在 `/tmp/seq.py` 中把对应的 `pick` 换成 `reword`，再用 `GIT_EDITOR` 指向一个替换说明的脚本。
