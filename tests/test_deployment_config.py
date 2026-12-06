"""config/deployment.json is the one place a new owner edits to move the project."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from src import deployment_config as dc

ROOT = Path(__file__).resolve().parents[1]
NEW = dc.DeploymentConfig(
    supabase_url="https://abcdefghijklmnopqrst.supabase.co",
    supabase_publishable_key="sb_publishable_TEST",
    site_url="https://ri.acme.workers.dev",
    worker_name="acme-ri",
)


def test_repository_is_consistent_with_deployment_config() -> None:
    config = dc.load(ROOT)
    assert dc.find_drift(config, ROOT) == []


def _mini_repo(tmp_path: Path) -> Path:
    (tmp_path / "config").mkdir()
    shutil.copy(ROOT / dc.CONFIG_PATH, tmp_path / dc.CONFIG_PATH)
    old = dc.load(ROOT)
    files = {
        "web/config.js": f'window.APP_CONFIG = {{ SUPABASE_URL: "{old.supabase_url}" }};\n',
        "web/lib/auth-config.mjs": (
            f'export const SUPABASE_URL = "{old.supabase_url}";\n'
            'export const SUPABASE_PUBLISHABLE_KEY = "";\n'
        ),
        "sites/market-trend-dashboard/dist/tools/restaurant/lib/auth-config.mjs": (
            'export const SUPABASE_PUBLISHABLE_KEY = "";\n'
        ),
        "web/index.html": f"<meta content=\"connect-src 'self' {old.supabase_url}; x\">\n",
        "README.md": (
            f"site <{old.site_url}>\n"
            f"npx supabase link --project-ref {old.supabase_ref}\n"
            "old <https://nyc-old.someone.chatgpt.site>\n"
        ),
        ".github/workflows/smoke.yml": (
            f"SITE_URL: ${{{{ vars.SITE_URL || '{old.site_url}' }}}}\n"
            f"SUPABASE_URL: ${{{{ vars.SUPABASE_URL || '{old.supabase_url}' }}}}\n"
        ),
        "supabase/config.toml": f'site_url = "{old.site_url}"\n',
        "wrangler.jsonc": f'{{\n  "name": "{old.worker_name}",\n  "assets": {{}}\n}}\n',
        "reports/history.md": f"was at {old.site_url}\n",
        "tests/fixture.mjs": 'const x = "https://x.supabase.co";\n',
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


def test_apply_moves_every_copy_to_the_new_accounts(tmp_path: Path) -> None:
    root = _mini_repo(tmp_path)
    old = dc.load(root)
    changed = dc.apply(NEW, root, previous=old)

    assert "reports/history.md" not in changed  # history is left alone
    assert dc.load(root) == NEW
    assert dc.find_drift(NEW, root) == []
    everything = "\n".join((root / name).read_text(encoding="utf-8") for name in changed)
    assert old.supabase_ref not in everything
    assert old.site_url not in everything
    assert "chatgpt.site" not in everything
    assert "--project-ref abcdefghijklmnopqrst" in everything
    assert '"name": "acme-ri"' in (root / "wrangler.jsonc").read_text()
    for name in (
        "web/lib/auth-config.mjs",
        "sites/market-trend-dashboard/dist/tools/restaurant/lib/auth-config.mjs",
    ):
        assert 'SUPABASE_PUBLISHABLE_KEY = "sb_publishable_TEST"' in (root / name).read_text()
    assert (root / "tests/fixture.mjs").read_text() == 'const x = "https://x.supabase.co";\n'


def test_check_reports_a_stray_copy(tmp_path: Path) -> None:
    root = _mini_repo(tmp_path)
    dc.apply(NEW, root, previous=dc.load(root))
    (root / "web/config.js").write_text(
        'SUPABASE_URL: "https://zzzzzzzzzzzzzzzzzzzz.supabase.co"', encoding="utf-8"
    )
    assert dc.find_drift(NEW, root) == ["web/config.js"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("supabase_url", "https://example.com"),
        ("site_url", "http://insecure.example"),
        ("site_url", "https://example.com/path"),
        ("worker_name", "Not A Name"),
        ("supabase_publishable_key", "sb_secret_abc"),
    ],
)
def test_bad_values_are_rejected(field: str, value: str) -> None:
    bad = dc.DeploymentConfig(**{**NEW.__dict__, field: value})
    with pytest.raises(ValueError):
        bad.validate()


def test_service_role_jwt_is_rejected() -> None:
    import base64

    def b64(obj: dict[str, str]) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")

    jwt = f"{b64({'alg': 'HS256'})}.{b64({'role': 'service_role'})}.sig"
    bad = dc.DeploymentConfig(**{**NEW.__dict__, "supabase_publishable_key": jwt})
    with pytest.raises(ValueError):
        bad.validate()
