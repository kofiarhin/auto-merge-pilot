"""Isolated synthetic proof of one routine lint repair; never edits repo source."""
import pathlib
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory(prefix="repair-demo-") as directory:
    p = pathlib.Path(directory) / "sample.py"
    p.write_text("import math\n\ndef twice(n):\n    return n * 2\n")
    cmd = [sys.executable, "-m", "ruff", "check", "--isolated", "--select", "F401"]
    first = subprocess.run(cmd + [str(p)], capture_output=True, text=True)
    assert first.returncode == 1 and "F401" in first.stdout, first.stdout + first.stderr
    print("Observed expected unused-import failure")
    subprocess.run(cmd + ["--fix", str(p)], check=True)
    assert p.read_text().strip() == "def twice(n):\n    return n * 2"
    subprocess.run(cmd + [str(p)], check=True)
    subprocess.run([sys.executable, "-c", "from sample import twice; assert twice(3)==6; assert twice(-2)==-4"], cwd=directory, check=True)
    print("Repaired within scope; lint and behaviour verified; no repository writes")
