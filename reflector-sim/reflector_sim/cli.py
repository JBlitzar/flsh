"""One CLI for everything: uv run reflector throw --max-aperture 80."""
import subprocess
import sys
from pathlib import Path

import fire

from . import compare_reflectors as _compare_reflectors
from . import mesh as _mesh
from . import optimize as _optimize
from .core import plots3d as _plots3d
from .parts import fetch_datasheets as _fetch_datasheets
from .parts import khatod as _khatod
from .parts import ledil as _ledil
from .parts import mirella as _mirella
from .parts import reflector as _reflector


def _run(module, *args, **kwargs):
    argv = ["reflector", *args]
    for key, value in kwargs.items():
        if value is False or value is None:
            continue
        argv.append(f"--{key.replace('_', '-')}")
        if value is True:
            continue
        if isinstance(value, (tuple, list)):
            value = ",".join(str(item) for item in value)
        argv.append(str(value))
    sys.argv = argv
    module.main()


def throw(**kwargs):
    """Optimize the revolved (or --freeform) wall for on-axis throw."""
    _run(_optimize, "throw", **kwargs)


def spot(**kwargs):
    """Optimize the wall for a circular spot at 75 mm."""
    _run(_optimize, "spot", **kwargs)


def optimize(goal, **kwargs):
    """Optimize a wall; goal is throw or spot (also --sweep, --aperture-sweep)."""
    _run(_optimize, goal, **kwargs)


def mesh(goal="both", **kwargs):
    """Write printable STLs from saved summaries."""
    _run(_mesh, goal, **kwargs)


def plots(goal, **kwargs):
    """Regenerate figures from a saved summary."""
    _run(_plots3d, goal, **kwargs)


def compare(**kwargs):
    """Re-trace the commercial-reflector table (--check asserts the README values)."""
    _run(_compare_reflectors, **kwargs)


def trace(profile, **kwargs):
    """Trace any revolved profile from a CSV in profiles/."""
    _run(_reflector, profile, **kwargs)


def khatod(**kwargs):
    """Trace the KCLP1859CR two-wall assembly from its drawing."""
    _run(_khatod, **kwargs)


def ledil(*parts, **kwargs):
    """Trace LEDiL walls from their drawings (all parts by default)."""
    _run(_ledil, *parts, **kwargs)


def mirella(drawing=None):
    """Re-check the MIRELLA profile against its mechanical drawing."""
    _run(_mirella, *( [drawing] if drawing else [] ))


def fetch_datasheets(**kwargs):
    """Download and hash-check the manufacturer drawings into datasheets/."""
    _run(_fetch_datasheets, **kwargs)


def test(*names):
    """Run tests/test_*.py scripts (all of them, or just the given stems)."""
    root = Path(__file__).resolve().parents[1]
    targets = [root / f"tests/{n}.py" for n in names] if names else sorted(root.glob("tests/test_*.py"))
    failed = [t.name for t in targets if subprocess.run([sys.executable, t], cwd=root).returncode]
    if failed:
        sys.exit(f"failed: {', '.join(failed)}")


def main():
    fire.Fire({
        "throw": throw,
        "spot": spot,
        "optimize": optimize,
        "mesh": mesh,
        "plots": plots,
        "compare": compare,
        "trace": trace,
        "khatod": khatod,
        "ledil": ledil,
        "mirella": mirella,
        "fetch-datasheets": fetch_datasheets,
        "test": test,
    })
