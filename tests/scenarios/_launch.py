"""Run one scenario in this process with the test guards in place.

Usage: ``python tests/scenarios/_launch.py SCENARIO.py``. The scenario patches globals freely
(it owns the process); the guards stop it from opening the private window, a browser or an app.
"""

import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from support import guards

guards.install()
script = sys.argv[1]
sys.argv = sys.argv[1:]
runpy.run_path(script, run_name="__main__")
