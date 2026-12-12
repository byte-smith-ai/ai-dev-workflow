#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
for py in "${WT_PYTHON:-python3}" python3.14 python3.13 python3.12 python3.11; do
  if "$py" -I -c 'import tomllib' 2>/dev/null; then
    exec "$py" -IB bin/setup_workspace.py "$@"
  fi
done
echo '需要 Python 3.11+，可用 WT_PYTHON 选择解释器。' >&2
exit 1
