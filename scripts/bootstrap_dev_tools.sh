#!/usr/bin/env bash
set -euo pipefail

readonly GH_VERSION="2.103.3"
readonly GH_ARCHIVE="gh_${GH_VERSION}_macOS_arm64.zip"
readonly GH_SHA256="d700207eae9ae98fe2b89535c2c087c07823d4628c56364695a5a07ef311c062"
readonly SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
readonly TOOLS_BIN="${PROJECT_ROOT}/.tools/bin"

if [[ "$(uname -s)" != "Darwin" || "$(uname -m)" != "arm64" ]]; then
  echo "This bootstrap currently supports macOS ARM64 only." >&2
  exit 1
fi

mkdir -p "${TOOLS_BIN}"

if [[ ! -x "${TOOLS_BIN}/gh" ]] || ! "${TOOLS_BIN}/gh" --version | head -n 1 | grep -q "${GH_VERSION}"; then
  temporary_dir="$(mktemp -d)"
  trap 'rm -rf "${temporary_dir}"' EXIT
  curl -fsSL \
    "https://github.com/cli/cli/releases/download/v${GH_VERSION}/${GH_ARCHIVE}" \
    -o "${temporary_dir}/${GH_ARCHIVE}"
  printf '%s  %s\n' "${GH_SHA256}" "${temporary_dir}/${GH_ARCHIVE}" | shasum -a 256 -c -
  unzip -q "${temporary_dir}/${GH_ARCHIVE}" -d "${temporary_dir}"
  install -m 0755 \
    "${temporary_dir}/gh_${GH_VERSION}_macOS_arm64/bin/gh" \
    "${TOOLS_BIN}/gh"
fi

cd "${PROJECT_ROOT}"
if [[ -f package-lock.json ]]; then
  npm ci
else
  npm install
fi

if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv .venv
fi
.venv/bin/python -m pip install -r requirements-dev.txt

"${TOOLS_BIN}/gh" --version | head -n 1
./node_modules/.bin/supabase --version
.venv/bin/python --version
