"""The repo layout matches what the two Dockerfiles copy: satellite/*.py flat
into /app, the aggregator package into /app/aggregator. A module that ends up
somewhere else, or an import that only works in the repo, fails here instead
of in the image."""

import ast
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SATELLITE = os.path.join(ROOT, "satellite")
AGGREGATOR = os.path.join(ROOT, "aggregator")


def _modules(folder):
    return {f[:-3] for f in os.listdir(folder) if f.endswith(".py")}


def _top_level_imports(path):
    """Absolute imports in a file: the first part of each module name."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read(), path)
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def _dockerfile(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return f.read()


def test_no_python_modules_in_the_repo_root():
    loose = [f for f in os.listdir(ROOT) if f.endswith(".py")]
    assert loose == [], f"put these in satellite/ or aggregator/: {loose}"


def test_the_dockerfiles_copy_the_folders_whole():
    assert "COPY satellite/*.py /app/" in _dockerfile("Dockerfile")
    agg = _dockerfile("aggregator/Dockerfile")
    for line in ("COPY aggregator/*.py /app/aggregator/",
                 "COPY aggregator/static/ /app/aggregator/static/",
                 "COPY aggregator/geodata/ /app/aggregator/geodata/"):
        assert line in agg


def test_satellite_modules_only_import_each_other():
    """Flat in /app: a satellite module can import another satellite module,
    the standard library or a package from requirements.txt, nothing else
    from this repo."""
    own = _modules(SATELLITE)
    repo = _modules(AGGREGATOR) | {"aggregator", "tools", "tests"}
    for mod in sorted(own):
        bad = (_top_level_imports(os.path.join(SATELLITE, mod + ".py")) & repo) - own
        assert not bad, f"satellite/{mod}.py imports {bad}, which is not in the satellite image"


def test_tools_import_aggregator_modules_through_the_package():
    """The measuring tools run as /app/tools/… in the aggregator image, where
    the modules are only reachable as aggregator.geolocate and so on."""
    agg = _modules(AGGREGATOR) - {"__init__"} - set(sys.stdlib_module_names)
    tools = os.path.join(ROOT, "tools")
    for name in sorted(f for f in os.listdir(tools) if f.endswith(".py")):
        bad = _top_level_imports(os.path.join(tools, name)) & agg
        assert not bad, f"tools/{name}: use from aggregator import {bad}"


def test_aggregator_imports_its_own_modules_relatively():
    """`import geolocate` would work in the repo (pytest's path) but not in
    /app/aggregator: modules of the package are imported with `from . import`."""
    own = _modules(AGGREGATOR) - {"__init__"}
    satellite = _modules(SATELLITE)
    stdlib = set(sys.stdlib_module_names)
    for mod in sorted(own | {"__init__"}):
        names = _top_level_imports(os.path.join(AGGREGATOR, mod + ".py"))
        assert not (names & own - stdlib), f"aggregator/{mod}.py: use from . import {names & own}"
        assert not (names & satellite - stdlib), \
            f"aggregator/{mod}.py imports satellite modules {names & satellite}"
