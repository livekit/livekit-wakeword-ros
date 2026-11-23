#!/bin/sh
set -eu

venv="${1:?usage: install-dependencies.sh VENV_PATH}"
ros_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
uv venv --python /usr/bin/python3 --system-site-packages "$venv"
uv pip install --python "$venv/bin/python3" --reinstall -r "$ros_dir/requirements.txt"
