#!/bin/bash
set -euo pipefail

# 从源码编译 InvenTree 官方 App（MIT，github.com/inventree/inventree-app），不改源码
# （docs/superpowers/specs/2026-12-22-stocktake-locations-design.md §2.4、§3.7）。
# 用法：bash scripts/build-inventree-app.sh android|ios <ref> <输出目录>
#       bash scripts/build-inventree-app.sh resolve <ref>   只打印解析结果（kind、ref、sha、label、flutter），供 workflow 使用
# <ref>：latest（官方最新的 Release）、tag 或分支名；tag 与分支同名时取 tag。产物文件名中，tag 写 tag，分支写「分支-短提交号」。
# - android：在 ghcr.io/cirruslabs/flutter 容器中按 CPU 架构拆分编译，需要 Docker；签名密钥由环境变量
#   INVENTREE_APP_KEYSTORE（keystore 文件路径，别名 inventree）与 INVENTREE_APP_KEYSTORE_PASSWORD 传入，同一把密钥才能覆盖安装。
#   不设 INVENTREE_APP_KEYSTORE 时用临时生成的测试密钥签名，只验证能编译，产物文件名带 -testkey，不能覆盖安装已有的 App。
# - ios：在 macOS 上用 PATH 中的 flutter（版本取自 App 的 .fvmrc）编译，不签名，打成 IPA 供 AltStore 侧载。
# Gradle 与 pub 的缓存放在 ${XDG_CACHE_HOME:-~/.cache}/bom-ledger-flutter。
repo=https://github.com/inventree/inventree-app.git
usage() {
  printf '%s\n' 'usage: bash scripts/build-inventree-app.sh android|ios <ref> <output directory>' \
    '       bash scripts/build-inventree-app.sh resolve <ref>' >&2
  exit 2
}
[[ $# -ge 2 ]] || usage
platform=$1 input=$2
case $platform in
  android | ios) [[ $# -eq 3 ]] || usage ;;
  resolve) [[ $# -eq 2 ]] || usage ;;
  *) usage ;;
esac

# 把 <ref> 解析成提交：tag 不可变，与分支同名时取 tag，按提交号取源码，不受 git clone --branch 在同名时的选择影响。
ref=$input
if [[ $ref == latest ]]; then
  ref=$(curl -fsSL https://api.github.com/repos/inventree/inventree-app/releases/latest | python3 -c 'import json,sys; print(json.load(sys.stdin)["tag_name"])')
fi
refs=$(git ls-remote "$repo" "refs/tags/${ref}" "refs/tags/${ref}^{}" "refs/heads/${ref}")
# 附注 tag 的提交在 ^{} 一行，轻量 tag 只有一行。
sha=$(awk -v t="refs/tags/${ref}^{}" '$2 == t {print $1}' <<< "$refs")
[[ -n $sha ]] || sha=$(awk -v t="refs/tags/${ref}" '$2 == t {print $1}' <<< "$refs")
if [[ -n $sha ]]; then
  kind=tag label=${ref//\//-}
else
  sha=$(awk -v t="refs/heads/${ref}" '$2 == t {print $1}' <<< "$refs")
  if [[ -z $sha ]]; then
    printf '%s\n' "build-inventree-app: ${input} is neither a tag nor a branch of inventree-app" >&2
    exit 1
  fi
  kind=branch label="${ref//\//-}-${sha:0:7}"
fi
# 较早的版本没有 .fvmrc，不知道该用哪个 Flutter，不支持。
if ! fvmrc=$(curl -fsSL "https://raw.githubusercontent.com/inventree/inventree-app/${sha}/.fvmrc" 2>/dev/null); then
  printf '%s\n' "build-inventree-app: inventree-app ${ref} has no .fvmrc; only versions pinned with FVM are supported" >&2
  exit 1
fi
flutter_version=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["flutter"])' <<< "$fvmrc")
if [[ $platform == resolve ]]; then
  printf '%s\n' "kind=${kind}" "ref=${ref}" "sha=${sha}" "label=${label}" "flutter=${flutter_version}"
  exit 0
fi
printf '%s\n' "build-inventree-app: inventree-app ${input} -> ${kind} ${ref} ${sha:0:7}, Flutter ${flutter_version}"

mkdir -p "$3"
out=$(cd "$3" && pwd)
work=$(mktemp -d)
image=
cleanup() {
  # android 的编译产物属于容器中的 root，交回当前用户后才能删除。
  if [[ $platform == android && -n $image && -d $work/app ]]; then
    docker run --rm -v "$work:/work" --entrypoint chown "$image" -R "$(id -u):$(id -g)" /work || true
  fi
  rm -rf "$work"
}
trap cleanup EXIT

git init --quiet "$work/app"
git -C "$work/app" fetch --quiet --depth 1 "$repo" "$sha"
git -C "$work/app" -c advice.detachedHead=false checkout --quiet FETCH_HEAD

if [[ $platform == android ]]; then
  image="ghcr.io/cirruslabs/flutter:${flutter_version}"
  suffix=
  if [[ -n ${INVENTREE_APP_KEYSTORE:-} ]]; then
    : "${INVENTREE_APP_KEYSTORE_PASSWORD:?set INVENTREE_APP_KEYSTORE_PASSWORD}"
    # 只挂载 keystore 一个文件：它所在的目录里可能还有密码文件。路径拼错时 docker 会在宿主机建一个空目录挂进去，所以先检查
    if [[ ! -f $INVENTREE_APP_KEYSTORE ]]; then
      printf '%s\n' "build-inventree-app: keystore not found: ${INVENTREE_APP_KEYSTORE}" >&2
      exit 1
    fi
    keystore="$(cd "$(dirname "$INVENTREE_APP_KEYSTORE")" && pwd)/$(basename "$INVENTREE_APP_KEYSTORE")"
  else
    # PR 与非 dev 分支上拿不到正式密钥（.github/AGENTS.md「InvenTree App」），用一次性的测试密钥只验证能编译
    printf '%s\n' 'build-inventree-app: INVENTREE_APP_KEYSTORE not set, signing with a throwaway test key; the APK cannot update an installed app' >&2
    INVENTREE_APP_KEYSTORE_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_hex(16))')
    mkdir "$work/testkey"
    docker run --rm -v "$work/testkey:/keys" -e PW="$INVENTREE_APP_KEYSTORE_PASSWORD" --entrypoint bash "$image" -c \
      'keytool -genkeypair -keystore /keys/release.jks -alias inventree -keyalg RSA -keysize 2048 -validity 365 -storepass "$PW" -keypass "$PW" -dname "CN=throwaway test key" >/dev/null 2>&1'
    keystore="$work/testkey/release.jks"
    suffix=-testkey
  fi
  # key.properties 在克隆目录中，随 cleanup 删除；密码不出现在命令行中。
  printf '%s\n' "storePassword=${INVENTREE_APP_KEYSTORE_PASSWORD}" "keyPassword=${INVENTREE_APP_KEYSTORE_PASSWORD}" \
    'keyAlias=inventree' "storeFile=/keys/release.jks" > "$work/app/android/key.properties"
  cache="${XDG_CACHE_HOME:-$HOME/.cache}/bom-ledger-flutter"
  mkdir -p "$cache/gradle" "$cache/pub"
  docker run --rm -v "$work/app:/app" -v "$keystore:/keys/release.jks:ro" -v "$cache/gradle:/root/.gradle" -v "$cache/pub:/root/.pub-cache" \
    -w /app "$image" bash -c '
      set -euo pipefail
      (cd lib/l10n && python3 collect_translations.py >/dev/null)
      flutter pub get >/dev/null
      flutter build apk --release --split-per-abi'
  for abi in arm64-v8a armeabi-v7a; do
    cp "$work/app/build/app/outputs/flutter-apk/app-${abi}-release.apk" "$out/inventree-app-${label}-${abi}${suffix}.apk"
  done
else
  if [[ $(uname) != Darwin ]]; then
    printf '%s\n' 'build-inventree-app: ios needs macOS with Xcode' >&2
    exit 1
  fi
  have=$(flutter --version --machine | python3 -c 'import json,sys; print(json.load(sys.stdin)["frameworkVersion"])')
  if [[ $have != "$flutter_version" ]]; then
    printf '%s\n' "build-inventree-app: flutter in PATH is ${have}, inventree-app ${ref} needs ${flutter_version}" >&2
    exit 1
  fi
  (
    cd "$work/app"
    (cd lib/l10n && python3 collect_translations.py >/dev/null)
    flutter pub get >/dev/null
    flutter build ios --release --no-codesign
    mkdir Payload
    cp -R build/ios/iphoneos/Runner.app Payload/
    zip -qry "$out/inventree-app-${label}-unsigned.ipa" Payload
  )
fi
ls -l "$out"
printf '%s\n' 'build-inventree-app: complete'
