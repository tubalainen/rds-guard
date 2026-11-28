"""Runs inside a freshly built image (see workflows/image-check.yml), read
from stdin: python3 - satellite|aggregator. Imports every module the image
holds, the way the image runs them, and checks the bundled data files."""

import glob
import importlib
import os
import sys

sys.path.insert(0, "/app")
which = sys.argv[1]

if which == "satellite":
    # Flat in /app: python3 -m dongles, python3 -m gain_tuner …
    mods = sorted(os.path.basename(f)[:-3] for f in glob.glob("/app/*.py"))
    data = []
else:
    mods = sorted("aggregator." + os.path.basename(f)[:-3]
                  for f in glob.glob("/app/aggregator/*.py")
                  if not f.endswith("__init__.py"))
    data = ["/app/aggregator/static/index.html",
            "/app/aggregator/static/shared/app.css",
            "/app/tools/eval_geolocation.py",
            "/app/tools/measure_geolocation.py",
            "/app/tools/geo_corpus.json"]

failed = False
for mod in mods:
    try:
        importlib.import_module(mod)
        print(f"ok      {mod}", file=sys.stderr, flush=True)
    except Exception as e:                       # noqa: BLE001
        failed = True
        print(f"FAILED  {mod}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)

if which == "aggregator":
    from aggregator import gazetteer, roads
    data += [gazetteer.DEFAULT_PATH, gazetteer.JUNCTIONS_PATH, roads.DEFAULT_PATH]

for path in data:
    if os.path.exists(path):
        print(f"ok      {path}", file=sys.stderr, flush=True)
    else:
        failed = True
        print(f"MISSING {path}", file=sys.stderr, flush=True)

if not mods:
    failed = True
    print("no modules found in the image", file=sys.stderr, flush=True)
sys.exit(1 if failed else 0)
