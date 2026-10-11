"""Guard against Settings / .env drift (duplicate or incomplete Settings classes)."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core import config as config_mod
from app.core.config import Settings

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = BACKEND_ROOT / ".env"
ENV_EXAMPLE_PATH = BACKEND_ROOT / ".env.example"
CORE_INIT_PATH = BACKEND_ROOT / "app" / "core" / "__init__.py"


_ENV_KEY_RE = re.compile(r"^([A-Z][A-Z0-9_]*)=", re.MULTILINE)


def _env_keys(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    text = path.read_text(encoding="utf-8")
    keys: set[str] = set()
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _ENV_KEY_RE.match(stripped)
        if match:
            keys.add(match.group(1))
    return keys


def test_core_init_does_not_define_its_own_settings_class():
    """Regression: a second Settings in __init__.py caused Extra inputs crashes."""
    source = CORE_INIT_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    class_names = {
        node.name
        for node in tree.body
        if isinstance(node, ast.ClassDef)
    }
    assert "Settings" not in class_names, (
        "app.core.__init__ must not define Settings; use app.core.config only"
    )


def test_settings_instantiates_from_env_example():
    """Every key in .env.example must be accepted by the canonical Settings class."""
    keys = _env_keys(ENV_EXAMPLE_PATH)
    assert keys, ".env.example should declare at least one setting"
    known = set(Settings.model_fields)
    unknown = sorted(keys - known)
    assert not unknown, (
        "Keys in .env.example missing from Settings "
        f"(app.core.config): {unknown}"
    )
    # Fresh instance reading the example file (no reliance on process env alone)
    instance = Settings(_env_file=str(ENV_EXAMPLE_PATH), _env_file_encoding="utf-8")
    assert instance.DATABASE_URL


def test_settings_instantiates_from_local_env_if_present():
    """If backend/.env exists, Settings must load it without ValidationError."""
    if not ENV_PATH.is_file():
        pytest.skip("backend/.env not present in this environment")

    keys = _env_keys(ENV_PATH)
    known = set(Settings.model_fields)
    unknown = sorted(keys - known)
    assert not unknown, (
        "Keys in backend/.env missing from Settings "
        f"(app.core.config): {unknown}"
    )

    try:
        Settings(_env_file=str(ENV_PATH), _env_file_encoding="utf-8")
    except ValidationError as exc:
        pytest.fail(f"Settings failed to load backend/.env: {exc}")


def test_module_level_settings_singleton_is_canonical():
    assert isinstance(config_mod.settings, Settings)
    # Package re-export must be the same object (no second Settings instance)
    from app.core import settings as package_settings

    assert package_settings is config_mod.settings
