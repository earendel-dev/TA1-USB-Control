#!/bin/sh
set -eu
project_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
python="$project_dir/runtime/linux/python/bin/python3"
if [ ! -x "$python" ]; then
    python=python3
fi
exec "$python" "$project_dir/main.py" "$@"
