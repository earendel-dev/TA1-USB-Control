#!/bin/sh
set -eu
project_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
source="$project_dir/vendor/sdk/ta1usblin0109m/include/ltmk.c"
output="$project_dir/native/linux/libta1usb.so"

if [ ! -f "$source" ]; then
    printf '%s\n' 'Extract the Elcus ta1usblin0109m.zip archive into vendor/sdk/ta1usblin0109m first.' >&2
    exit 1
fi

mkdir -p "$(dirname -- "$output")"
cc -shared -fPIC -O2 -D_GNU_SOURCE -DUSE_TMK_ERROR -pthread -Wl,-z,noexecstack -Wl,--no-undefined \
    "$source" -o "$output"
printf 'Built %s\n' "$output"
