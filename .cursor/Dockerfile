# BOM-Ledger — Cloud Agent 环境镜像（自建 Ubuntu 24.04 方案 / environment.json 引用本文件）
#
# 目标：把开发环境「代码化」，不依赖任何人的个人快照（Personal snapshot）；从使用本配置的 Environment Build 启动的 Cloud Agent（.cursor/AGENTS.md「生效条件」），开机即有装好开发依赖的 .venv 与运行中的一次性 InvenTree 1.7.6（.cursor/install.sh、.cursor/start-inventree.sh）。
#
# 说明：
# - 本文件定义 Cloud Agent 的开发 VM；仓库根目录的 Dockerfile 是 bom-ledger 的运行镜像，两者用途不同（docs/superpowers/specs/2026-12-14-bom-ledger-cloudagent-env-design.md §3.6）。
# - 结构沿用 yuangezhizao/rknn_model_zoo 仓的 .cursor/Dockerfile：去掉 toolkit 层与 Rockchip 专用的包组，加 Docker 层（spec §3.2）。
# - 不要 COPY 项目源码：Cursor 会自行 checkout 正确的 commit 到工作区。构建上下文是仓库根目录（environment.json 的 build.context），根目录 .dockerignore 的白名单同样生效。
# - 平台在 Environment Build 时按镜像内 /usr/local/share/vnc-desktop.Aptfile 自动补装桌面、字体等包（清单见 rknn_model_zoo 仓 .cursor/Dockerfile 开头）；该清单不作为本文件 apt 取舍的依据。
# - FROM 同时锁定 tag 与 digest：tag（24.04）便于人读，digest 保证镜像内容字节级不可变。
#     获取/更新 digest：docker buildx imagetools inspect ubuntu:24.04（取 index digest）。当前对应 24.04.5 LTS，与 Cursor 当前的默认镜像相同（spec §3.2）。
FROM ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391

# DEBIAN_FRONTEND=noninteractive：无人值守安装，避免 tzdata/keyboard 交互卡住构建。仅构建期需要，用 ARG（不持久化到运行期）。
ARG DEBIAN_FRONTEND=noninteractive
# TZ：运行期时区环境变量，影响 date/localtime() 与日志时间戳（不改 /etc/localtime）。
ENV TZ=Asia/Shanghai

# apt 取舍只看当前 FROM digest 的 dpkg：不在 FROM 则显式安装，已在 FROM 则不写。2026-12-14 对该 digest 执行 dpkg-query -W（amd64，92 个包），下列包均不在 FROM。
# 组名与顺序沿用 rknn_model_zoo 仓；它的构建系统、ARM 交叉工具链、native 验证、32 位运行、preview 工具与 toolkit 运行库六组是 Rockchip 开发专用，本仓不写。每组前一行组名注释，组内按字母序。
# - 基础工具    : git（构建期即需——本文件末尾的 git config 依赖它）、sudo（容器内提权）、ca-certificates（运行期 https）。
# - 平台引导    : curl（Cursor 安装 exec-daemon 时用它拉取 tar.gz，早于平台按 Aptfile 补装，必须镜像内自带）；下一层拉 Docker 与 Tailscale 的公钥也用它。
# - Python      : python3-venv。连带装上系统 Python 3.12（noble），供 install.sh 建 .venv；FROM 没有 python3，缺 python3-venv 时 python3 -m venv 报 ensurepip 不可用。
# - 检查工具    : python3-markdown-it（文档检查脚本 check-headings.py，docs/superpowers/AGENTS.md「检查」）、shellcheck（根 AGENTS.md 要求脚本 0 条）。
# - Docker 依赖 : fuse-overlayfs、iptables。Cloud Agent 中 Docker 用 fuse-overlayfs 存储驱动与 iptables-legacy（官方文档 Running Docker，spec §2.5）。
# - A 类 iproute2 / jq：`ss` 与 JSON 摘要供 .cursor/start.sh 使用。procps 已在 FROM，不重复。
# - B 类 tcpdump / htop / neofetch / tree / iftop / iotop / screen / ncdu / traceroute / nmap / ngrep / conntrack / psmisc / fping / dmidecode：诊断 CLI，与另外 6 个仓相同；本 RUN 带 --no-install-recommends，避免拉上 neofetch 推荐的 chafa、w3m-img 等包。
# - C 类 vim / file / rsync / unzip / wget / xz-utils / openssh-client / openssl / locales：通用 CLI，与另外 6 个仓相同。
# - 绝不写 which：命令由 essential 包 debianutils 提供；写它会解析到虚包 gnu-which。
# - 公开 Dockerfile 层不安装 openssh-server：server 由 .cursor/install.sh 写入私有 Build 快照，避免 host key 进入公开层。
RUN apt-get update && apt-get install -y --no-install-recommends \
      # 基础工具
      ca-certificates git sudo \
      # 平台引导
      curl \
      # Python
      python3-venv \
      # 检查工具
      python3-markdown-it shellcheck \
      # Docker 依赖
      fuse-overlayfs iptables \
      # A 类：start.sh 依赖
      iproute2 jq \
      # B 类：诊断 CLI
      conntrack dmidecode fping htop iftop iotop ncdu neofetch ngrep \
      nmap psmisc screen tcpdump traceroute tree \
      # C 类：通用 CLI
      file locales openssh-client openssl rsync unzip vim wget xz-utils \
    && rm -rf /var/lib/apt/lists/*

# Docker：照 Cursor 官方文档「Running Docker」的推荐写法（spec §2.5、Q5），供一次性 InvenTree 与构建运行镜像使用。
# - docker-ce、docker-ce-cli 锁定官方写法与默认镜像所用的 28.5.2；containerd.io 与两个插件随官方源。升级时改 DOCKER_VERSION，并用草稿 Build 验证（.cursor/AGENTS.md「验证」）。
# - 公钥用 Docker 官方安装文档的 .asc 写法，apt 直接读取，不需要 gnupg。带 --no-install-recommends，不装 rootless 附件。
# - 守护进程不在镜像中运行：install.sh 在 Build 时临时拉起，start-inventree.sh 在每次 Agent 启动时拉起。
# - iptables 必须切到 legacy：VM 的 legacy 表中默认存在 FORWARD 的 DROP 策略（推断为平台写入），Docker 用 nft 后端时自定义网络的放行规则只进 nft，容器之间的转发被 legacy 丢弃（spec §2.6）。
# - ubuntu 加入 docker 组，不用 sudo 即可运行 docker；ubuntu 本就有免密 sudo，不增加权限。
ARG DOCKER_VERSION=5:28.5.2-1~ubuntu.24.04~noble
RUN install -m 0755 -d /etc/apt/keyrings \
    && curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc \
    && chmod a+r /etc/apt/keyrings/docker.asc \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
       > /etc/apt/sources.list.d/docker.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
       containerd.io docker-buildx-plugin docker-ce="${DOCKER_VERSION}" docker-ce-cli="${DOCKER_VERSION}" docker-compose-plugin \
    && rm -rf /var/lib/apt/lists/* \
    && install -d -m 0755 /etc/docker \
    && printf '%s\n' '{' '  "storage-driver": "fuse-overlayfs"' '}' > /etc/docker/daemon.json \
    && update-alternatives --set iptables /usr/sbin/iptables-legacy \
    && update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy \
    && usermod -aG docker ubuntu

# Tailscale 使用官方 Ubuntu 24.04 Noble stable apt 仓库，不锁定版本；节点认证只在 Agent Run 的 start 阶段进行。本层与上方 apt RUN 一样带 --no-install-recommends。
RUN install -d -m 0755 /usr/share/keyrings \
    && curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/noble.noarmor.gpg \
       -o /usr/share/keyrings/tailscale-archive-keyring.gpg \
    && curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/noble.tailscale-keyring.list \
       -o /etc/apt/sources.list.d/tailscale.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends tailscale \
    && rm -rf /var/lib/apt/lists/*

# Cursor 平台在运行时提供 ubuntu 用户；为 OpenSSH 登录后的提权固化免密 sudo，不在此镜像层安装 openssh-server。
RUN printf '%s\n' 'ubuntu ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/ubuntu \
    && chmod 0440 /etc/sudoers.d/ubuntu \
    && visudo -cf /etc/sudoers.d/ubuntu

# 允许对检出的工作区执行 git（避免 "detected dubious ownership" 报错）。
RUN git config --system --add safe.directory '*'

# Cloud Agent 默认运行用户。须写在 docker build 的全部 RUN 之后：USER 会改变后续 RUN 的身份，构建期没有 sudo -n -E；JSON 的 sudo -n -E 只用于镜像建成后的 install/start。
USER ubuntu
