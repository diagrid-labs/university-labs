"""Fixtures and loaders for the durable-agents parity tests.

Every demo app folder is a standalone uv project with its own virtualenv, so the
apps are not importable packages. These helpers import a folder's ``tools.py`` or
``app.py`` straight from the file instead, which means the suite needs no agent
framework installed and no OpenAI key.

``test_tools.py`` owns the list of folders (``APP_DIRS``). The
``pytest_generate_tests`` hook below reads it from the test module and runs every
test that asks for ``app_dir`` or ``tools`` once per folder, so each later
framework task only has to add its folder to that one list.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

# tests/durable-agents/ -> repo root -> the demos.
REPO_ROOT = Path(__file__).resolve().parents[2]
DEMOS_ROOT = REPO_ROOT / "durable-agents"


def load_module(app_dir: str, module_name: str) -> ModuleType:
    """Import ``durable-agents/<app_dir>/<module_name>.py`` by file path.

    Each app folder gets its own entry in ``sys.modules``, so two frameworks'
    ``tools.py`` never shadow each other, and the folder is on ``sys.path`` while
    the module runs so its sibling imports (``from tools import TOOLS``) resolve.
    """
    folder = DEMOS_ROOT / app_dir
    path = folder / f"{module_name}.py"
    if not path.is_file():
        raise FileNotFoundError(f"{path} does not exist")

    unique_name = f"{app_dir.replace('/', '_').replace('-', '_')}__{module_name}"
    spec = importlib.util.spec_from_file_location(unique_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)

    sys.modules[unique_name] = module
    sys.path.insert(0, str(folder))
    try:
        spec.loader.exec_module(module)
    except BaseException:
        # SystemExit included: a half-executed module must not stay importable.
        sys.modules.pop(unique_name, None)
        raise
    finally:
        sys.path.remove(str(folder))
        # app.py does `from tools import TOOLS`, which registers the bare name
        # `tools` in sys.modules. Left there, the next folder's app.py would get
        # this folder's tools. Drop it; the unique key above is the one that stays.
        sys.modules.pop("tools", None)
    return module


def discovered_app_dirs() -> list[str]:
    """Every demo app folder on disk, as paths relative to ``durable-agents/``.

    An app folder is one holding an ``app.py``: that is what makes a directory a demo
    app at all. Keying on ``tools.py`` instead would let the very thing this guards
    against slip through -- a half-built folder with only ``app.py``, or one that named
    its tools file something else, would simply not be discovered, and the parity suite
    would be silently vacuous for it. Found this way, such a folder is discovered and
    then fails loudly on the missing contract, which is the outcome worth having.

    ``test_tools.py`` asserts its hand-written ``APP_DIRS`` matches this, so a
    framework's folders cannot land without being tested.
    """
    return sorted(
        path.parent.relative_to(DEMOS_ROOT).as_posix()
        for path in DEMOS_ROOT.glob("*/demo*/*/app.py")
    )


def import_app(app_dir: str) -> ModuleType:
    """Import an app folder's ``app.py``, fresh every call.

    Fresh matters: the test for the missing API key changes the environment and
    then expects this import to react to it.
    """
    return load_module(app_dir, "app")


def names(app_dir: str) -> list[str]:
    """The tool names an app folder offers its agent, in order.

    ``tools.py`` lists them in ``TOOLS`` and ``app.py`` hands that list to the
    framework unchanged, so this is the order the agent really sees.
    """
    return [tool.__name__ for tool in load_module(app_dir, "tools").TOOLS]


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """Run every test that takes ``app_dir`` once per folder in ``APP_DIRS``."""
    if "app_dir" in metafunc.fixturenames:
        app_dirs = list(getattr(metafunc.module, "APP_DIRS", []))
        metafunc.parametrize("app_dir", app_dirs)


@pytest.fixture
def tools(app_dir: str) -> ModuleType:
    """The ``tools.py`` of the app folder under test."""
    return load_module(app_dir, "tools")
