# bom-ledger 的运行镜像：只含命令行工具及其运行依赖，连接 InvenTree 执行 setup、import-orders 等命令。
# 用法见 README「部署 → bom-ledger」；Cloud Agent 的开发环境是 .cursor/Dockerfile，与本文件无关（docs/superpowers/specs/2026-12-14-bom-ledger-cloudagent-env-design.md §3.6）。
# FROM 同时锁定 tag 与 digest；获取/更新 digest：docker buildx imagetools inspect python:3.12-slim（取 index digest）。
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

# 依赖版本由 pyproject.toml 锁定；构建后端 hatchling 由 pip 的构建隔离按 [build-system] 下载。不用 WORKDIR，删掉构建目录后不留空目录。
COPY pyproject.toml /tmp/build/
COPY src /tmp/build/src
RUN pip install /tmp/build && rm -rf /tmp/build

RUN useradd --create-home --uid 1000 bom-ledger
USER bom-ledger
WORKDIR /work
ENTRYPOINT ["bom-ledger"]
