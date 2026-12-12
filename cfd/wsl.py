"""Run a written OpenFOAM case inside WSL and bring the samples and logs back.

Dev-machine only (Windows with WSL 2 and the distribution from `project/nozzle-cfd.md` section 4). The case is copied into the WSL
home (much faster than working on /mnt/c), its `Allrun` is executed there, then `postProcessing/` and the `log.*` files are copied
back into the Windows case folder. The mesh and fields stay in WSL (`/root/kiln-cfd/<case>`) because they are large.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

DISTRO = "Ubuntu-24.04"
WSL_RUN_DIR = "/root/kiln-cfd"


def to_wsl_path(path: Path) -> str:
    """C:\\a\\b -> /mnt/c/a/b"""
    path = Path(path).resolve()
    drive = path.drive.rstrip(":").lower()
    if not drive:
        raise ValueError(f"not a Windows drive path: {path}")
    return "/mnt/" + drive + "/" + "/".join(path.parts[1:])


def run_script_text(src: str, dest: str) -> str:
    return f"""#!/bin/bash
set -u
rm -rf "{dest}"
mkdir -p "{WSL_RUN_DIR}"
cp -r "{src}" "{dest}"
cd "{dest}"
bash ./Allrun
rc=$?
rm -rf "{src}/postProcessing"
cp -r postProcessing "{src}/" 2>/dev/null
cp log.* "{src}/" 2>/dev/null
echo "allrun exit code $rc"
exit $rc
"""


def run_case(case_dir: Path, timeout_s: float | None = None) -> int:
    """Run the case's Allrun in WSL; returns its exit code. Output goes to `<case>/log.wsl`."""
    case_dir = Path(case_dir).resolve()
    src = to_wsl_path(case_dir)
    dest = f"{WSL_RUN_DIR}/{case_dir.name}"
    script = case_dir / "run_in_wsl.sh"
    script.write_text(run_script_text(src, dest), encoding="utf-8", newline="\n")
    done = subprocess.run(["wsl", "-d", DISTRO, "-u", "root", "--", "bash", to_wsl_path(script)], capture_output=True,
                          timeout=timeout_s, check=False)
    (case_dir / "log.wsl").write_bytes(done.stdout + done.stderr)
    return done.returncode
