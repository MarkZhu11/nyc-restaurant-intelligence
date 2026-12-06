"""One place for the values that tie this repository to one owner's accounts.

``config/deployment.json`` holds the public, per-deployment settings: the Supabase project URL,
the Supabase publishable key (public by design; RLS decides what it can read), the published site
URL and the Cloudflare Worker name. Copies of these values also have to live inside the static
site, the CSP headers, the GitHub workflows and the docs, because the site is buildless.

This module keeps all those copies in step:

    python -m src.deployment_config show
    python -m src.deployment_config check      # fails if any file disagrees (runs in CI)
    python -m src.deployment_config apply --supabase-url https://<ref>.supabase.co \\
        --publishable-key sb_publishable_... --site-url https://<name>.<account>.workers.dev \\
        --worker-name <name>

``apply`` rewrites ``config/deployment.json`` and every managed file, including the committed
``dist/`` copies, so a new owner moves the whole project to their own accounts with one command.
Secrets (service-role key, DB password, API tokens) never go here; see docs/HANDOFF.md.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from urllib.parse import urlsplit

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = Path("config/deployment.json")

# Files that may carry a copy of a deployment value. Historical reports under reports/ are left
# alone on purpose: they record where things lived at the time.
MANAGED_GLOBS: tuple[str, ...] = (
    "README.md",
    ".env.example",
    "wrangler.jsonc",
    "playwright*.mjs",
    "docs/**/*.md",
    ".github/workflows/*.yml",
    "src/**/*.py",
    "scripts/**/*.mjs",
    "scripts/**/*.py",
    "scripts/**/*.sh",
    "supabase/config.toml",
    "supabase/functions/**/*.ts",
    "supabase/functions/**/*.json",
    "web/**/*.js",
    "web/**/*.mjs",
    "web/**/*.html",
    "sites/market-trend-dashboard/**/*.js",
    "sites/market-trend-dashboard/**/*.mjs",
    "sites/market-trend-dashboard/**/*.html",
)
SKIP_PARTS = {"node_modules", "vendor", "data", "__pycache__"}
SKIP_FILES = {"src/deployment_config.py"}

# A real Supabase project ref is 20 lowercase letters.
SUPABASE_REF = re.compile(r"\b([a-z]{20})\.supabase\.co\b")
SUPABASE_LINK_REF = re.compile(r"--project-ref\s+([a-z]{20})\b")
WORKERS_URL = re.compile(r"https://[a-z0-9-]+\.[a-z0-9-]+\.workers\.dev")
LEGACY_HOST = re.compile(r"https://[a-z0-9-]+\.[a-z0-9-]+\.chatgpt\.site")
PUBLISHABLE_KEY_LINE = re.compile(r'(export const SUPABASE_PUBLISHABLE_KEY = )"([^"]*)"')
WORKER_NAME_LINE = re.compile(r'("name":\s*)"([^"]*)"')


@dataclass(frozen=True)
class DeploymentConfig:
    supabase_url: str
    supabase_publishable_key: str
    site_url: str
    worker_name: str

    @property
    def supabase_ref(self) -> str:
        match = SUPABASE_REF.search(self.supabase_url)
        if not match:
            raise ValueError(
                f"supabase_url must look like https://<20-letter-ref>.supabase.co, got "
                f"{self.supabase_url!r}"
            )
        return match.group(1)

    def validate(self) -> None:
        _ = self.supabase_ref
        if self.supabase_url != f"https://{self.supabase_ref}.supabase.co":
            raise ValueError("supabase_url must be exactly https://<ref>.supabase.co")
        parts = urlsplit(self.site_url)
        if parts.scheme != "https" or not parts.netloc or parts.path not in ("", "/"):
            raise ValueError(f"site_url must be an https origin, got {self.site_url!r}")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", self.worker_name):
            raise ValueError(f"worker_name is not a valid Worker name: {self.worker_name!r}")
        key = self.supabase_publishable_key
        if key.startswith(("sb_secret_", "service_role")) or _is_service_role_jwt(key):
            raise ValueError("Never put the secret / service-role key in config/deployment.json")


def _is_service_role_jwt(value: str) -> bool:
    if not value.startswith("eyJ") or value.count(".") != 2:
        return False
    import base64

    payload = value.split(".")[1]
    try:
        decoded = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode()
    except (ValueError, UnicodeDecodeError):
        return False
    return '"service_role"' in decoded


def load(root: Path = PROJECT_ROOT) -> DeploymentConfig:
    data = json.loads((root / CONFIG_PATH).read_text(encoding="utf-8"))
    config = DeploymentConfig(
        supabase_url=str(data["supabase_url"]).rstrip("/"),
        supabase_publishable_key=str(data.get("supabase_publishable_key", "")),
        site_url=str(data["site_url"]).rstrip("/"),
        worker_name=str(data["worker_name"]),
    )
    config.validate()
    return config


def save(config: DeploymentConfig, root: Path = PROJECT_ROOT) -> None:
    config.validate()
    (root / CONFIG_PATH).write_text(json.dumps(asdict(config), indent=2) + "\n", encoding="utf-8")


def managed_files(root: Path = PROJECT_ROOT) -> list[Path]:
    seen: set[Path] = set()
    for pattern in MANAGED_GLOBS:
        for path in root.glob(pattern):
            relative = path.relative_to(root)
            if not path.is_file() or SKIP_PARTS.intersection(relative.parts):
                continue
            if relative.as_posix() in SKIP_FILES:
                continue
            seen.add(path)
    return sorted(seen)


def _rewrite(text: str, path: Path, config: DeploymentConfig, old_site: str | None) -> str:
    ref = config.supabase_ref
    text = SUPABASE_REF.sub(f"{ref}.supabase.co", text)
    text = SUPABASE_LINK_REF.sub(f"--project-ref {ref}", text)
    text = WORKERS_URL.sub(config.site_url, text)
    if old_site and old_site != config.site_url:
        text = text.replace(old_site, config.site_url)
    text = LEGACY_HOST.sub(config.site_url, text)
    if path.name == "auth-config.mjs":
        key = json.dumps(config.supabase_publishable_key)[1:-1]
        text = PUBLISHABLE_KEY_LINE.sub(lambda m: f'{m.group(1)}"{key}"', text)
    if path.name == "wrangler.jsonc":
        text = WORKER_NAME_LINE.sub(lambda m: f'{m.group(1)}"{config.worker_name}"', text, count=1)
    return text


def find_drift(
    config: DeploymentConfig, root: Path = PROJECT_ROOT, files: Iterable[Path] | None = None
) -> list[str]:
    """Return one line per file whose deployment values disagree with the config."""

    problems: list[str] = []
    for path in files if files is not None else managed_files(root):
        text = path.read_text(encoding="utf-8")
        if _rewrite(text, path, config, None) != text:
            problems.append(str(path.relative_to(root)))
    return problems


def apply(
    config: DeploymentConfig, root: Path = PROJECT_ROOT, previous: DeploymentConfig | None = None
) -> list[str]:
    """Write config/deployment.json and bring every managed file in line with it."""

    save(config, root)
    old_site = previous.site_url if previous else None
    changed: list[str] = []
    for path in managed_files(root):
        text = path.read_text(encoding="utf-8")
        updated = _rewrite(text, path, config, old_site)
        if updated != text:
            path.write_text(updated, encoding="utf-8")
            changed.append(str(path.relative_to(root)))
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("show", help="Print the current deployment settings")
    sub.add_parser("check", help="Fail if any managed file disagrees with the config")
    apply_parser = sub.add_parser("apply", help="Update the config and every managed file")
    apply_parser.add_argument("--supabase-url")
    apply_parser.add_argument("--publishable-key")
    apply_parser.add_argument("--site-url")
    apply_parser.add_argument("--worker-name")
    args = parser.parse_args(argv)

    current = load()
    if args.command == "show":
        print(json.dumps({**asdict(current), "supabase_ref": current.supabase_ref}, indent=2))
        return 0
    if args.command == "check":
        drift = find_drift(current)
        if drift:
            print("These files disagree with config/deployment.json:", file=sys.stderr)
            for line in drift:
                print(f"  {line}", file=sys.stderr)
            print("Fix: python -m src.deployment_config apply", file=sys.stderr)
            return 1
        print(f"Deployment settings consistent across {len(managed_files())} files.")
        return 0

    target = replace(
        current,
        supabase_url=(args.supabase_url or current.supabase_url).rstrip("/"),
        supabase_publishable_key=(
            current.supabase_publishable_key
            if args.publishable_key is None
            else args.publishable_key.strip()
        ),
        site_url=(args.site_url or current.site_url).rstrip("/"),
        worker_name=args.worker_name or current.worker_name,
    )
    changed = apply(target, previous=current)
    print(f"Updated {CONFIG_PATH} and {len(changed)} file(s):")
    for line in changed:
        print(f"  {line}")
    print("Next: run the tests, commit, and push. Cloudflare redeploys from main.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
