#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if ! command -v conda >/dev/null 2>&1; then
  echo "conda not found"
  exit 1
fi

if ! conda env list | awk '{print $1}' | grep -qx 'wechat-checkin'; then
  conda env create -f "$PROJECT_ROOT/environment.yml"
fi

conda run -n wechat-checkin pip install -e "$PROJECT_ROOT[dev]"

echo "Environment ready: wechat-checkin"
