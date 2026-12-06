#!/usr/bin/env bash
# One-command setup for a fresh checkout (macOS or Linux): `make setup`.
#
#   - Node dev tools from package-lock.json (Supabase CLI, Playwright)
#   - Python virtual environment in .venv with requirements-dev.txt
#   - .env copied from .env.example (only if missing; fill in what you need)
#   - pre-commit hooks
#   - GitHub CLI: the system `gh` if installed; on macOS ARM64 a pinned copy goes to .tools/bin
#   - finishes with `python -m src.doctor`
#
# Optional: WITH_BROWSERS=1 also installs the Playwright Chromium used by `npm run test:e2e`.
set -euo pipefail

readonly GH_VERSION="2.103.3"
readonly GH_ARCHIVE="gh_${GH_VERSION}_macOS_arm64.zip"
readonly GH_SHA256="d700207eae9ae98fe2b89535c2c087c07823d4628c56364695a5a07ef311c062"
readonly SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
readonly TOOLS_BIN="${PROJECT_ROOT}/.tools/bin"

need() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Missing $1. $2" >&2
    exit 1
  fi
}

need node "Install Node.js 22 or newer (https://nodejs.org)."
need npm "Install Node.js 22 or newer (https://nodejs.org)."

PYTHON_BIN="${PYTHON_BIN:-}"
if [[ -z "${PYTHON_BIN}" ]]; then
  for candidate in python3.12 python3.13 python3; do
    if command -v "${candidate}" >/dev/null 2>&1; then
      PYTHON_BIN="${candidate}"
      break
    fi
  done
fi
[[ -n "${PYTHON_BIN}" ]] || need python3 "Install Python 3.12 (https://www.python.org)."
"${PYTHON_BIN}" -c 'import sys; sys.exit(sys.version_info < (3, 12))' \
  || { echo "Python 3.12+ required (found $(${PYTHON_BIN} --version))." >&2; exit 1; }

cd "${PROJECT_ROOT}"

# GitHub CLI: optional, used for secrets checks and manual workflow runs.
if [[ "$(uname -s)" == "Darwin" && "$(uname -m)" == "arm64" ]]; then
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
elif ! command -v gh >/dev/null 2>&1; then
  echo "Note: GitHub CLI not found (optional). See https://cli.github.com to install it."
fi

if [[ -f package-lock.json ]]; then
  npm ci
else
  npm install
fi
if [[ "${WITH_BROWSERS:-0}" == "1" ]]; then
  npx playwright install chromium
fi

if [[ ! -x .venv/bin/python ]]; then
  "${PYTHON_BIN}" -m venv .venv
fi
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/python -m pip install -r requirements-dev.txt

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example (all values optional for the site and tests)."
fi

if [[ -d .git ]]; then
  .venv/bin/python -m pre_commit install >/dev/null || true
fi

.venv/bin/python -m src.doctor || true
