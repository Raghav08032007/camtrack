"""Build the single-file edge agent executable with PyInstaller (Windows or Linux, build on the target OS).

  python scripts/build_agent_exe.py            -> dist-agent/camtrack-agent(.exe)

Usage on the shop PC:
  camtrack-agent --pair ABC123 --server https://YOUR-CAMTRACK-SERVER
The config (API key, offline queue) is written next to the executable.
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEP = ";" if os.name == "nt" else ":"


def main() -> None:
    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile",
        "--name", "camtrack-agent",
        "--distpath", str(ROOT / "dist-agent"),
        "--workpath", str(ROOT / "build-agent"),
        "--specpath", str(ROOT / "build-agent"),
        "--paths", str(ROOT), "--paths", str(ROOT / "edge-agent"),
        "--add-data", f"{ROOT / 'edge-agent' / 'models' / 'yolox_nano.onnx'}{SEP}models",
        "--collect-binaries", "onnxruntime",
        "--hidden-import", "edge_core.qr_onboarding",
        "--exclude-module", "tkinter", "--exclude-module", "matplotlib", "--exclude-module", "flask",
        str(ROOT / "edge-agent" / "agent_main.py"),
    ]
    subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
