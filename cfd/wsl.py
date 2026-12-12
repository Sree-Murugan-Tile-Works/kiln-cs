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


# ---- sampling the finished fields -----------------------------------------------------------------------------

SAMPLE_FIELDS = ("p", "U", "k", "nut")


def sample_script_text(dest: str, src: str, planes: dict, fields: tuple, processors: int) -> str:
    """Bash script: cut each plane out of the finished case with `foamPostProcess` and copy the ASCII VTK files to `src/fields`.

    `planes` is {name: ((px, py, pz), (nx, ny, nz))} in metres. The case is read where it was run (`dest`, in the WSL home).
    """
    parallel = f"mpirun --allow-run-as-root --oversubscribe -np {processors} foamPostProcess -parallel" if processors > 1 else "foamPostProcess"
    lines = ["#!/bin/bash", "source /opt/openfoam12/etc/bashrc", f'cd "{dest}" || exit 1', "mkdir -p fields"]
    for name, (point, normal) in planes.items():
        function = (f"cutPlaneSurface(point=({point[0]:g} {point[1]:g} {point[2]:g}),normal=({normal[0]:g} {normal[1]:g} {normal[2]:g}),"
                    f"fields=({' '.join(fields)}))")
        lines += ["rm -rf postProcessing/cutPlaneSurface*",
                  f"{parallel} -latestTime -func '{function}' > log.sample_{name} 2>&1",
                  f"file=$(find postProcessing -path 'postProcessing/cutPlaneSurface*' -type f -name '*.vtk' | head -1)",
                  f'if [ -n "$file" ]; then cp "$file" "fields/{name}.vtk"; else echo "no output for {name}"; fi']
    lines += ["rm -rf postProcessing/cutPlaneSurface*", f'mkdir -p "{src}/fields"', f'cp fields/*.vtk "{src}/fields/"', f'cp log.sample_* "{src}/" 2>/dev/null', "exit 0"]
    return "\n".join(lines) + "\n"


def sample_case(case_dir: Path, planes: dict, *, fields: tuple = SAMPLE_FIELDS, processors: int = 1, timeout_s: float | None = None) -> list[Path]:
    """Sample the planes of a case that was run with `run_case`; returns the VTK files now in `<case>/fields/`."""
    case_dir = Path(case_dir).resolve()
    script = case_dir / "sample_in_wsl.sh"
    script.write_text(sample_script_text(f"{WSL_RUN_DIR}/{case_dir.name}", to_wsl_path(case_dir), planes, fields, processors),
                      encoding="utf-8", newline="\n")
    done = subprocess.run(["wsl", "-d", DISTRO, "-u", "root", "--", "bash", to_wsl_path(script)], capture_output=True, timeout=timeout_s, check=False)
    (case_dir / "log.wsl_sample").write_bytes(done.stdout + done.stderr)
    return [case_dir / "fields" / f"{name}.vtk" for name in planes if (case_dir / "fields" / f"{name}.vtk").is_file()]
