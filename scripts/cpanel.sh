#!/usr/bin/env bash
# Convenience entry point for cPanel Terminal. Run from the application root.
set -euo pipefail

APP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_NAME="$(basename "$APP_ROOT")"
CPANEL_USER="$(basename "$(dirname "$APP_ROOT")")"
VENV_BASE="/home/${CPANEL_USER}/virtualenv/${APP_NAME}"

if [[ -n "${VIRTUAL_ENV:-}" && -f "${VIRTUAL_ENV}/bin/activate" ]]; then
  ACTIVATE="${VIRTUAL_ENV}/bin/activate"
else
  ACTIVATE=""
  for candidate in "${VENV_BASE}"/*/bin/activate; do
    if [[ -f "$candidate" ]]; then
      ACTIVATE="$candidate"
      break
    fi
  done
fi

if [[ -z "$ACTIVATE" ]]; then
  echo "Virtualenv cPanel tidak ditemukan di: ${VENV_BASE}/<versi-python>/bin/activate" >&2
  echo "Pastikan skrip dijalankan dari application root dan aplikasi sudah dibuat di Setup Python App." >&2
  exit 2
fi

# shellcheck disable=SC1090
source "$ACTIVATE"
cd "$APP_ROOT"

case "${1:-shell}" in
  shell)
    echo "Virtualenv aktif: ${VIRTUAL_ENV}"
    echo "Application root: ${APP_ROOT}"
    exec "${SHELL:-/bin/bash}" -i
    ;;
  install)
    python -m pip install -r requirements-cpanel.txt
    ;;
  check)
    python scripts/check_cpanel.py --assets-only
    ;;
  health)
    python -c "import os, urllib.request; base=os.environ.get('BUKU_URL','https://mastercloud.biz.id').rstrip('/'); print(urllib.request.urlopen(base+'/healthz', timeout=15).read().decode())"
    ;;
  *)
    echo "Penggunaan: bash scripts/cpanel.sh [shell|install|check|health]" >&2
    exit 2
    ;;
esac
