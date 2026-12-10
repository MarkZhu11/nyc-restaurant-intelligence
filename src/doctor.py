"""Health check for a fresh checkout or a new owner: tools, settings and secrets.

    python -m src.doctor            # local tools, config/deployment.json, .env
    python -m src.doctor --github   # also list which GitHub Actions secrets/variables are set

Never prints a secret value, only whether it is set. Exit code 1 only when something that is
required for the basic site and tests is missing.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from src import deployment_config

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Setting:
    name: str
    where: str  # github-secret | github-variable | local-env | supabase-function-secret
    used_by: str
    required: bool = False


# Every secret / variable the project reads. docs/HANDOFF.md documents the same list and
# tests/test_doctor.py keeps the two (and the workflows) in step.
SETTINGS: tuple[Setting, ...] = (
    # GitHub Actions (Settings -> Secrets and variables -> Actions)
    Setting("SUPABASE_ACCESS_TOKEN", "github-secret", "supabase-deploy.yml: link the project"),
    Setting("SUPABASE_DB_PASSWORD", "github-secret", "supabase-deploy.yml: push migrations"),
    Setting(
        "SUPABASE_SERVICE_ROLE_KEY",
        "github-secret",
        "market-trend-board.yml: store headlines for signed-in download",
    ),
    Setting("SUPABASE_DB_URL", "github-secret", "weekly-market-trends.yml (manual run)"),
    Setting("LLM_API_KEY", "github-secret", "market-trend-board.yml: AI weekly summary"),
    Setting("NYC_COUNCIL_LEGISTAR_TOKEN", "github-secret", "market-trend-board.yml: Council bills"),
    Setting("OPEN_SOURCE_LLM_BASE_URL", "github-secret", "weekly-market-trends.yml"),
    Setting("SITE_URL", "github-variable", "live-smoke.yml (defaults to config/deployment.json)"),
    Setting("SUPABASE_URL", "github-variable", "market-trend-board.yml news store (has default)"),
    Setting("NEWS_KEEP_DAYS", "github-variable", "market-trend-board.yml news retention (90)"),
    Setting("LLM_BASE_URL", "github-variable", "market-trend-board.yml: AI weekly summary"),
    Setting("LLM_MODEL", "github-variable", "market-trend-board.yml: AI weekly summary"),
    Setting("OPEN_SOURCE_LLM_MODEL", "github-variable", "weekly-market-trends.yml"),
    # Local .env (copied from .env.example)
    Setting("SUPABASE_DB_URL", "local-env", "publish_* scripts that load Supabase"),
    Setting("SUPABASE_SERVICE_ROLE_KEY", "local-env", "src.trend_news_store run by hand"),
    Setting("SUPABASE_PROJECT_URL", "local-env", "check_supabase / publish scripts"),
    Setting("SUPABASE_PUBLISHABLE_KEY", "local-env", "check_supabase"),
    Setting("CENSUS_API_KEY", "local-env", "make enrichment (ACS demographics)"),
    Setting("NYC_OPEN_DATA_APP_TOKEN", "local-env", "higher NYC Open Data rate limits"),
    Setting("NYC_COUNCIL_LEGISTAR_TOKEN", "local-env", "make public-context"),
    Setting("YOUTUBE_API_KEY", "local-env", "optional YouTube attention adapter"),
    Setting("OPEN_SOURCE_LLM_BASE_URL", "local-env", "optional local LLM"),
    Setting("OPEN_SOURCE_LLM_MODEL", "local-env", "optional local LLM"),
    # Supabase Edge Function secrets (supabase secrets set ...)
    Setting("LLM_API_KEY", "supabase-function-secret", "analytics-assistant answers"),
    Setting("LLM_BASE_URL", "supabase-function-secret", "analytics-assistant provider"),
    Setting("LLM_MODEL", "supabase-function-secret", "analytics-assistant model"),
    Setting("LLM_FALLBACK_MODEL", "supabase-function-secret", "analytics-assistant fallback"),
    Setting("LLM_REASONING_EFFORT", "supabase-function-secret", "analytics-assistant"),
    Setting("LLM_MAX_TOKENS", "supabase-function-secret", "analytics-assistant"),
    Setting("ASSISTANT_PER_IP_PER_MINUTE", "supabase-function-secret", "assistant rate limit (4)"),
    Setting("ASSISTANT_PER_IP_PER_DAY", "supabase-function-secret", "assistant rate limit (40)"),
    Setting("ASSISTANT_GLOBAL_PER_DAY", "supabase-function-secret", "assistant daily cap (400)"),
    Setting("MEMBERS_ONLY", "supabase-function-secret", "false opens sign-in-only features to all"),
)


def _version(command: list[str]) -> str | None:
    if not shutil.which(command[0]) and not Path(command[0]).exists():
        return None
    try:
        out = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (out.stdout or out.stderr).strip().splitlines()
    return text[0] if text else None


def _major_minor(text: str | None) -> tuple[int, int]:
    match = re.search(r"(\d+)\.(\d+)", text or "")
    return (int(match.group(1)), int(match.group(2))) if match else (0, 0)


def check_tools() -> list[tuple[str, bool, str, bool]]:
    """Return (name, ok, detail, required) rows."""

    rows = []
    py = sys.version.split()[0]
    rows.append(("python >= 3.12", sys.version_info >= (3, 12), py, True))
    node = _version(["node", "--version"])
    rows.append(("node >= 22", _major_minor(node)[0] >= 22, node or "missing", True))
    supabase = _version([str(ROOT / "node_modules/.bin/supabase"), "--version"])
    rows.append(("supabase CLI (npm ci)", bool(supabase), supabase or "run make setup", True))
    gh_path = str(ROOT / ".tools/bin/gh") if (ROOT / ".tools/bin/gh").exists() else "gh"
    gh = _version([gh_path, "--version"])
    rows.append(("GitHub CLI (optional)", bool(gh), gh or "not installed", False))
    deno = _version(["deno", "--version"])
    rows.append(("deno (optional, Edge Function type-check)", bool(deno), deno or "-", False))
    return rows


def check_deployment() -> tuple[bool, str]:
    try:
        config = deployment_config.load(ROOT)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        return False, f"config/deployment.json invalid: {error}"
    drift = deployment_config.find_drift(config, ROOT)
    if drift:
        return False, f"{len(drift)} file(s) out of step: run python -m src.deployment_config apply"
    key = "set" if config.supabase_publishable_key else "EMPTY (sign-in switched off)"
    return True, f"{config.site_url} · Supabase {config.supabase_ref} · publishable key {key}"


def check_env() -> list[tuple[str, bool, str]]:
    path = ROOT / ".env"
    values = {**dotenv_values(path)} if path.exists() else {}
    rows = []
    for setting in SETTINGS:
        if setting.where != "local-env":
            continue
        present = bool(values.get(setting.name) or os.getenv(setting.name))
        rows.append((setting.name, present, setting.used_by))
    return rows


def check_github() -> list[tuple[str, bool, str]] | str:
    gh = str(ROOT / ".tools/bin/gh") if (ROOT / ".tools/bin/gh").exists() else "gh"
    names: set[str] = set()
    for kind in ("secret", "variable"):
        out = subprocess.run(
            [gh, kind, "list", "--json", "name"], capture_output=True, text=True, check=False
        )
        if out.returncode != 0:
            return f"gh {kind} list failed: {out.stderr.strip() or out.stdout.strip()}"
        names |= {f"{kind}:{row['name']}" for row in json.loads(out.stdout or "[]")}
    rows = []
    for setting in SETTINGS:
        if not setting.where.startswith("github-"):
            continue
        kind = "secret" if setting.where == "github-secret" else "variable"
        rows.append((f"{kind} {setting.name}", f"{kind}:{setting.name}" in names, setting.used_by))
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check tools, settings and secrets.")
    parser.add_argument("--github", action="store_true", help="also list GitHub secrets")
    args = parser.parse_args(argv)

    failed = False
    print("Tools")
    for name, ok, detail, required in check_tools():
        mark = "ok " if ok else ("!! " if required else "-- ")
        failed |= required and not ok
        print(f"  {mark}{name}: {detail}")

    ok, detail = check_deployment()
    failed |= not ok
    print("Deployment settings (config/deployment.json)")
    print(f"  {'ok ' if ok else '!! '}{detail}")

    print(".env (values never printed; all optional for the static site and tests)")
    if not (ROOT / ".env").exists():
        print("  -- no .env yet: cp .env.example .env")
    for name, present, used_by in check_env():
        print(f"  {'ok ' if present else '-- '}{name}: {used_by}")

    if args.github:
        print("GitHub Actions secrets and variables (this repository)")
        result = check_github()
        if isinstance(result, str):
            print(f"  -- {result}")
        else:
            for name, present, used_by in result:
                print(f"  {'ok ' if present else '-- '}{name}: {used_by}")

    print("\nSee docs/HANDOFF.md for what each item unlocks and where to get it.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
