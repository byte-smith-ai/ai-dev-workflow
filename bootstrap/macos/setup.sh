#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ "$(uname -s)" != Darwin ]; then echo "仅适用于 macOS" >&2; exit 1; fi
command -v brew >/dev/null || { echo '请先安装 Homebrew' >&2; exit 1; }
case "${1:-}" in
  --install) brew bundle install --file=Brewfile --no-upgrade ;;
  "") cat Brewfile; echo '核对后用 --install 安装。不会清理其他软件。' ;;
  *) echo '用法 setup.sh [--install]' >&2; exit 1 ;;
esac
