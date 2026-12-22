"""One CLI for everything: uv run reflector throw --max-aperture 80."""
import subprocess
import sys

import fire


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
    from . import optimize
    _run(optimize, "throw", **kwargs)


def spot(**kwargs):
    """Optimize the wall for a circular spot at 75 mm."""
    from . import optimize
    _run(optimize, "spot", **kwargs)


def optimize(goal, **kwargs):
    """Optimize a wall; goal is throw or spot (also --sweep, --aperture-sweep)."""
    from . import optimize
    _run(optimize, goal, **kwargs)


def mesh(goal="both", **kwargs):
    """Write printable STLs from saved summaries."""
    from . import mesh
    _run(mesh, goal, **kwargs)


def plots(goal, **kwargs):
    """Regenerate figures from a saved summary."""
    from .core import plots3d
    _run(plots3d, goal, **kwargs)


def compare(**kwargs):
    """Re-trace the commercial-reflector table and write the comparison figure."""
    from . import compare_reflectors
    _run(compare_reflectors, **kwargs)


def trace(profile, **kwargs):
    """Trace any revolved profile from a CSV in profiles/."""
    from .parts import reflector
    _run(reflector, profile, **kwargs)


def parts():
    """Refresh every commercial part output (summaries, figures, profile checks)."""
    from .parts import khatod, khatod1858, ledil, ledil_image, mirella
    for module in (ledil, ledil_image, mirella, khatod, khatod1858):
        _run(module)


def khatod(**kwargs):
    """Trace the KCLP1859CR two-wall assembly from its drawing."""
    from .parts import khatod
    _run(khatod, **kwargs)


def khatod1858(**kwargs):
    """Trace the KCLP1858CR two-wall assembly from its drawing."""
    from .parts import khatod1858
    _run(khatod1858, **kwargs)


def ledil(*parts, **kwargs):
    """Trace LEDiL walls from their drawings (all parts by default)."""
    from .parts import ledil
    _run(ledil, *parts, **kwargs)


def ledil_image(*parts, **kwargs):
    """Trace LEDiL walls digitized from rasterized drawing views (all parts by default)."""
    from .parts import ledil_image
    _run(ledil_image, *parts, **kwargs)


def mirella(drawing=None):
    """Re-check the MIRELLA profile against its mechanical drawing."""
    from .parts import mirella
    _run(mirella, *( [drawing] if drawing else [] ))


def fetch_datasheets(**kwargs):
    """Download and hash-check the manufacturer drawings into datasheets/."""
    from .parts import fetch_datasheets
    _run(fetch_datasheets, **kwargs)


def test(*names):
    """Run tests/test_*.py scripts (all of them, or just the given stems)."""
    from . import ROOT
    root = ROOT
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
        "parts": parts,
        "trace": trace,
        "khatod": khatod,
        "khatod1858": khatod1858,
        "ledil": ledil,
        "ledil-image": ledil_image,
        "mirella": mirella,
        "fetch-datasheets": fetch_datasheets,
        "test": test,
    })
