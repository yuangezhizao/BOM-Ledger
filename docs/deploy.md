# 部署

在 cn-tx-bj3-c9 上部署 InvenTree、装插件、备份，以及在服务器上用运行镜像运行 `bom-ledger`。在自己的电脑上安装 `bom-ledger` 见 README「安装」。

## 1. InvenTree

在 cn-tx-bj3-c9 上执行：

```bash
mkdir -p ~/inventree && cd ~/inventree
for f in docker-compose.yml .env Caddyfile; do curl -fsSL -o "$f" "https://raw.githubusercontent.com/inventree/InvenTree/1.8.0/contrib/container/$f"; done
# 编辑 .env：INVENTREE_SITE_URL="http://<公网 IP>:<端口>"，INVENTREE_HTTP_PORT=<端口>，INVENTREE_DB_PASSWORD 改成随机值，INVENTREE_TAG=1.8.0
# 另加两行：INVENTREE_TIMEZONE=Asia/Shanghai
#           INVENTREE_ALLOWED_HOSTS=<公网 IP>,localhost,127.0.0.1,inventree-server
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

- 镜像（`INVENTREE_TAG`）与下载的 compose 文件都锁定为开发时验证过的 1.8.0，升级见 §6。
- 时区要在盘点之前设好：InvenTree 默认用 UTC，北京时间 0–8 点盘点时，盘点日期会记成前一天。已有的实例在 `.env` 中加上这一行，再运行 `docker compose up -d`。
- `invoke superuser` 交互式创建第一个超级管理员，用户名直接填自己的，如 `yuangezhizao`；不需要名为 `admin` 的账号（§3）。官方 `.env` 里的 `INVENTREE_ADMIN_*` 保持注释掉，否则启动时会另建一个管理员。
- `INVENTREE_ALLOWED_HOSTS` 是允许访问的主机名，不写端口；其他主机名返回 400。`127.0.0.1` 给代理的健康检查用，缺少时代理一直是 unhealthy；`inventree-server` 给运行镜像用（§5）。换了公网 IP 或加了域名时同步修改，不要写 `*`。
- 服务器：cn-tx-bj3-c9 是腾讯云轻量应用服务器（CentOS Stream 9），已装 Docker 29.9.2。
- 数据库：用 compose 自带的 Postgres 17 容器；云数据库 MySQL 5.6 低于 InvenTree 要求的 8.0.11，不能用。
- 对外访问：公网 IP 加非标准端口，不启用 HTTPS；令牌与密码经 HTTP 明文传输。
- 防火墙：只对该端口放行并限制来源 IP，不要放行 443 与 8000；家里宽带 IP 变化后要更新来源 IP。
- Caddy（compose 自带的反向代理容器 inventree-proxy）在容器内监听的端口取自 `INVENTREE_SITE_URL`：直接写成带端口的地址会与 `INVENTREE_HTTP_PORT` 的映射对不上，所以上面的 override 把代理容器单独覆盖为 `http://`，在容器内的 80 端口接受任意主机名。这个覆盖已在一次性实例上实测，一次性实例同样用 compose 默认的桥接网络（`docs/superpowers/specs/2026-12-21-lcsc-order-fields-design.md` §2.9）；部署后仍先确认能从公网端口打开界面。
- 保持 compose 默认的容器网络，不要改成 host 网络。
- 国内拉取 Docker Hub 镜像不稳定时，给 Docker 守护进程配内网 Windows 机器上的 HTTP 代理，或配置镜像加速。
- 容器访问不了 PyPI 时 `invoke update` 会失败，改用 `docker compose run --rm inventree-server invoke migrate`，再执行 `docker compose run --rm inventree-server invoke static`。
- 界面要经 Caddy 访问；直连 8000 端口会出现 INVE-E1 空白页。
- 实测内存约 1.9 GB，镜像约 2.9 GB。
- 备份：见 §4，外加服务器快照。
- 迁移：服务器到期（2027-09-23）与 CentOS Stream 9 停止维护（2027-05-31）前，用 InvenTree 备份迁到新机器。

## 2. 插件

在服务器上克隆本仓库，运行 `bash scripts/inventree-plugin.sh ~/inventree`，再运行 `bom-ledger setup` 启用。条码插件让 App 扫立创袋子时直接打开对应的库存、扫立创送货单时打开对应的采购单；库存历史插件每小时给数量有变化的零件记一条历史（`docs/settings.md` §5）；脚本做什么见其开头的注释。升级 InvenTree 或更新本仓库后重新运行。

## 3. 账号与 API 令牌

自己与导入命令分开用账号，InvenTree 的操作记录中才分得清是谁做的；操作记录不能修改，所以在导入与盘点之前建好。

| 账号 | 用途 | 权限 |
| --- | --- | --- |
| 自己的账号（`invoke superuser` 建的，§1） | App 与网页中的全部操作，含运维；运行 `setup` 与 `accounts` | 超级管理员 |
| `bom-ledger` | `import-orders`、`import-taobao`、`import-images`、`import-bom` | 组「导入」，另有「管理员」标记（新建参数模板与订单状态需要），不能管理账号 |

第一次部署时，令牌只需要在网页上手工生成一次：

1. 用自己的账号登录网页，在用户设置的「安全 → 访问令牌」中生成一个临时令牌，只显示一次。
2. 在运行 `bom-ledger` 的机器上读入它，不留在 shell 的历史中，再初始化并建导入账号：

   ```bash
   read -rs INVENTREE_API_TOKEN && export INVENTREE_API_TOKEN   # 粘贴后回车，屏幕上不显示
   bom-ledger setup
   bom-ledger accounts --user <自己的用户名>
   ```

3. `accounts` 输出 `bom-ledger` 的令牌，同样只显示一次。存成只有自己能读的文件：

   ```bash
   mkdir -p ~/.config/bom-ledger && (umask 077 && cat > ~/.config/bom-ledger/token)   # 粘贴后回车，再按 Ctrl-D
   ```

4. 回到网页的同一处，吊销第 1 步的临时令牌。

以后导入都用 `bom-ledger` 的令牌。命令只读环境变量，不读这个文件，每次打开终端后运行：

```bash
export INVENTREE_API_TOKEN=$(cat ~/.config/bom-ledger/token)
```

- 再运行 `setup` 或 `accounts` 时，照第 1、2 步重新生成临时令牌，用完吊销。
- `bom-ledger` 的令牌丢失或到期时，运行 `bom-ledger accounts --user <自己的用户名> --new-token` 换一个，旧的在网页中吊销。令牌默认一年到期。
- 用运行镜像时，把上面的 `bom-ledger` 换成 §5 的 `docker run …`。
- 1.8.0 的新实例不能再用 `curl -u` 取令牌，不要为此打开 `auth_methods` 中的 `basic`。
- 忘记自己的密码、又没有别的超级管理员时，在服务器上运行 `docker compose run --rm inventree-server invoke superuser` 另建一个。
- 已经有 `admin` 的实例，确认自己的账号能登录后，可以在管理中心的用户页停用它。

## 4. 备份与恢复

`scripts/inventree-backup.sh` 把实例的数据库与上传文件备份到 rclone 的目标；做法见脚本开头的注释。rclone 要 1.59 以上（Ubuntu 24.04 自带的 1.60.1 连 R2 会先报 501，用[官方二进制](https://rclone.org/install/)），远端写在 `~/.config/rclone/rclone.conf`，权限 600。

```bash
bash scripts/inventree-backup.sh --force ~/inventree r2:<桶>/bom-ledger/backup/inventree
# crontab：每小时检查一次
17 * * * * cd <本仓库> && PATH=/usr/local/bin:/usr/bin:/bin bash scripts/inventree-backup.sh ~/inventree r2:<桶>/bom-ledger/backup/inventree >> ~/inventree-backup.log 2>&1
```

- 每次运行先比较数据库的内容，与上次备份时相同就跳过，只补上目标中缺少的图片；后台任务、登录会话与汇率的变化不算。`--force` 不比较，立即备份。
- 重要的时刻（如导入完成、盘完一批料）把 `--force` 换成 `--keep`：立即备份，另存一份到目标的 `keep/`，永不自动删除。
- 数据库备份保留 30 天，最近的 10 份不论多久都保留。图片等上传文件在目标的 `media/` 中只有一份，每次只传新增与改动的；在 InvenTree 中删去的图仍留在那里。
- 升级 InvenTree 后，没有人操作却每小时都备份：多半是新增了会自己变的表。取两份相邻的备份，各用 `gunzip -c <备份> | pg_restore -a -f <文件>` 导出成文本（`pg_restore` 不能直接读 `.gz`，主机上没有时在 `inventree-db` 容器中运行），按 `COPY` 段把行排序后逐表比较，再把找出的表加进脚本的排除项。
- 恢复：
  1. 停掉 server 与 worker：`docker compose stop inventree-server inventree-worker`。
  2. 把目标的 `media/` 复制到数据目录的 `media/`，把要用的 `InvenTree-db-*.psql.bin.gz` 与同名的 `.metadata` 复制到数据目录的 `backup/`。这两个目录属于容器中的 root，宿主机上要 `sudo`。
  3. `docker compose run --rm inventree-server invoke restore --skip-media --db-file <文件名>`。不给 `--db-file` 时取最新的一份。
  4. `docker compose up -d`，再 `docker compose restart inventree-proxy`：`media/` 目录重建过时，不重启它，图片会报 404。

## 5. 运行镜像

仓库根目录的 `Dockerfile` 构建只含 `bom-ledger` 的运行镜像。CI 在 `dev` 上测试通过后把它推到 GHCR 的公开包 `ghcr.io/yuangezhizao/bom-ledger`，匿名即可拉取：tag `dev` 随 `dev` 分支更新，`sha-<7 位提交号>` 对应一个提交，正常只在首次发布时写入。

```bash
docker pull ghcr.io/yuangezhizao/bom-ledger:dev
cd <订单导出所在目录>
docker run --rm --network inventree_default -e INVENTREE_API_HOST=http://inventree-server:8000 -e INVENTREE_API_TOKEN -v "$PWD:/work:ro" ghcr.io/yuangezhizao/bom-ledger:dev import-orders *.xls
```

- 回退或固定版本：拉取 `:sha-<7 位提交号>`，或按 CI run 摘要中的 digest 拉取 `@sha256:…`。在同一提交上重跑发布会用同一份源码的新构建覆盖 `sha-` tag，需要逐字节固定时按 digest 拉取。
- 核对镜像由本仓 `dev` 上的 CI 构建（可选，要装 `gh` 并登录）：先取拉取到的镜像的 digest，核对与运行都用它。不要核对 `:dev` 再运行 `:dev`：核对时 `gh` 会重新查询这个 tag，它可能已指向另一个镜像，核对通过的就不是要运行的那个。

```bash
docker pull ghcr.io/yuangezhizao/bom-ledger:dev
image=$(docker image inspect --format '{{index .RepoDigests 0}}' ghcr.io/yuangezhizao/bom-ledger:dev)
gh attestation verify "oci://${image}" --repo yuangezhizao/BOM-Ledger --source-ref refs/heads/dev --signer-workflow yuangezhizao/BOM-Ledger/.github/workflows/bom-ledger-ci.yml@refs/heads/dev
```

- 核对通过后，把上面 `docker run` 中的 `ghcr.io/yuangezhizao/bom-ledger:dev` 换成 `"${image}"`；核对失败时不要运行。
- 本地构建（开发用）：`docker build -t bom-ledger .`，运行时把镜像名换成 `bom-ledger`。
- 在 InvenTree 所在的机器上运行：容器加入 InvenTree compose 的默认网络 `inventree_default`，直连 server，令牌不经公网传输。
- 先在宿主机设置环境变量 `INVENTREE_API_TOKEN`；`-e` 只写变量名，令牌不出现在命令行中。
- 导出文件以只读方式挂到容器的 `/work`，`*.xls` 由宿主机的 shell 展开为文件名，所以要在导出所在目录运行。
- 运行 `setup`、`--version` 时把最后的 `import-orders *.xls` 换掉即可。

## 6. 升级 InvenTree

数据库迁移后不能直接换回旧版，要退回只能从备份恢复，所以先演练再升级。

1. 看新版本的[变更日志](https://github.com/inventree/InvenTree/blob/master/CHANGELOG.md)，改 `scripts/inventree-dev.sh` 中的版本，在一次性实例上跑全部测试；变更日志不一定写全。
2. 把最近的备份恢复到另一个旧版本的实例（§4），照下面的步骤升级一次，核对各类数据、图片与常用页面；怎样证明数据没有变见 [PR12 plan](superpowers/plans/2026-12-29-inventree-1.8.0-upgrade.md) 附录 A.2。
3. 正式升级，在实例目录中运行；`<本仓库>` 是克隆下来的目录：

   ```bash
   bash <本仓库>/scripts/inventree-backup.sh --keep . r2:<桶>/bom-ledger/backup/inventree
   docker compose down
   # 编辑 .env：INVENTREE_TAG=<新版本>；对照官方新版的 docker-compose.yml、.env、Caddyfile，有改动的一并更新
   docker compose pull
   docker compose run --rm inventree-server invoke update
   docker compose up -d --wait
   bash <本仓库>/scripts/inventree-plugin.sh .
   ```

4. 用自己账号的令牌重新运行 `bom-ledger setup`（§3），再核对第 2 步的几项。

从 1.7 升到 1.8.0 时：

- compose 文件与 `Caddyfile` 没有变化，`.env` 只改了注释。
- 在 `.env` 中加上 `INVENTREE_ALLOWED_HOSTS`（§1）。旧的 `config.yaml` 中允许任意主机名，升级不会改它，环境变量优先。
- 采购单完成后不能再写参数，导入的做法随之改变（`docs/orders.md` §1）。
