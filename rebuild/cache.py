"""
The cache: every stage saves its result here, so nothing slow runs twice by accident and any
intermediate table can be looked at from the notebook.

    save("hotels/train", table)       ->  cache/hotels/train.joblib
    load("hotels/train")              ->  the table
    exists("hotels/train")            ->  True / False
    cached("hotels/train", make)      ->  load it if it is on disk, otherwise run make(), save and return it
    show()                            ->  a table of everything in the cache, with sizes and dates

A name may contain "/" to group results by stage (one sub-folder per stage).
Nothing is ever recomputed unless you ask: cached(..., force=True), or delete the file.
"""
from datetime import datetime

import joblib
import pandas as pd

from config import CACHE_DIR


def path_of(name):
    """The file a cached result lives in."""
    return CACHE_DIR / f"{name}.joblib"


def exists(name):
    return path_of(name).exists()


def save(name, obj):
    """Save any Python object (table, model, dict) under this name."""
    path = path_of(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(obj, path)
    return path


def load(name):
    """Load a saved result. Fails with a clear message if it is not there."""
    path = path_of(name)
    if not path.exists():
        raise FileNotFoundError(f"Nothing cached under '{name}' (expected {path}). Run the stage that makes it first.")
    return joblib.load(path)


def cached(name, make, force=False):
    """
    The pattern every stage uses.

    name:   where the result is stored
    make:   a function with no arguments that computes the result (only called when needed)
    force:  True = compute again even if the result is already cached
    """
    if exists(name) and not force:
        print(f"[cache] loaded   {name}")
        return load(name)

    print(f"[cache] building {name} ...")
    start = datetime.now()
    result = make()
    save(name, result)
    seconds = (datetime.now() - start).total_seconds()
    print(f"[cache] saved    {name} ({seconds:.0f} s)")
    return result


def show():
    """Everything in the cache: name, size in MB, when it was saved."""
    rows = []
    for path in sorted(CACHE_DIR.rglob("*.joblib")):
        name = str(path.relative_to(CACHE_DIR).with_suffix(""))
        size_mb = path.stat().st_size / 1e6
        saved = datetime.fromtimestamp(path.stat().st_mtime)
        rows.append({"name": name, "size MB": round(size_mb, 2), "saved": saved.strftime("%Y-%m-%d %H:%M")})
    return pd.DataFrame(rows, columns=["name", "size MB", "saved"])
