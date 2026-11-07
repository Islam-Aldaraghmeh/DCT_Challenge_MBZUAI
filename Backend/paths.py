"""
Backend - where the modelling code lives. `src/` keeps its own flat imports (`from stage2_flights import ...`,
`import cache`), so this file puts it on sys.path once; every Backend module imports this first.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]      # the repo root
SRC = ROOT / "src"                              # the modelling code (stages, Simulator, cache, config)
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
