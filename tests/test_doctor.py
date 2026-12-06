"""Keep the secrets inventory, the workflows and docs/HANDOFF.md in step."""

from __future__ import annotations

import re
from pathlib import Path

from src.doctor import SETTINGS

ROOT = Path(__file__).resolve().parents[1]
# Provided by GitHub itself; nobody has to create it.
BUILT_IN = {"GITHUB_TOKEN"}


def test_every_workflow_secret_and_variable_is_inventoried() -> None:
    known = {(s.where, s.name) for s in SETTINGS}
    for workflow in (ROOT / ".github/workflows").glob("*.yml"):
        text = workflow.read_text(encoding="utf-8")
        for kind, name in re.findall(r"\b(secrets|vars)\.([A-Z0-9_]+)", text):
            if name in BUILT_IN:
                continue
            where = "github-secret" if kind == "secrets" else "github-variable"
            assert (where, name) in known, f"{workflow.name}: add {kind}.{name} to src/doctor.py"


def test_every_edge_function_env_var_is_inventoried() -> None:
    known = {s.name for s in SETTINGS if s.where == "supabase-function-secret"}
    auto = {"SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_ANON_KEY"}
    for source in (ROOT / "supabase/functions").rglob("*.ts"):
        text = source.read_text(encoding="utf-8")
        names = set(re.findall(r'Deno\.env\.get\("([A-Z0-9_]+)"\)', text))
        names |= set(re.findall(r'envNumber\("([A-Z0-9_]+)"', text))
        assert names - auto <= known, f"{source}: add {sorted(names - auto - known)}"


def test_env_example_lists_every_local_setting() -> None:
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    for setting in SETTINGS:
        if setting.where == "local-env":
            assert re.search(rf"^{setting.name}=", example, re.M), setting.name


def test_handoff_guide_mentions_every_setting() -> None:
    guide = (ROOT / "docs/HANDOFF.md").read_text(encoding="utf-8")
    for setting in SETTINGS:
        assert f"`{setting.name}`" in guide, f"docs/HANDOFF.md: document {setting.name}"
