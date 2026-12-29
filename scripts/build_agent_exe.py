"""Build the single-file edge agent with PyInstaller (Windows or Linux, build on the target OS).

  python scripts/build_agent_exe.py                                  -> dist-agent/camtrack-agent(.exe), command line
  python scripts/build_agent_exe.py --setup --server https://YOUR-SERVER
                                                                     -> dist-agent/CamTrackSetup.exe, double-click setup

CamTrackSetup.exe asks the shop owner only for the pairing code; the server address is built in. Put the file on a
public https address and set WINDOWS_INSTALLER_URL on the server: the Add cameras page then shows a download button.
The file is not code-signed, so Windows SmartScreen warns about it until you sign it with your own certificate.

Command line: camtrack-agent --pair ABC123 --server https://YOUR-CAMTRACK-SERVER
The config (API key, offline queue) is written next to the executable.
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
SEP = ";" if os.name == "nt" else ":"
FACE_FILE = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
WORK = ROOT / "build-agent"
AGENT_PARTS = [
    "--add-data", f"{ROOT / 'edge-agent' / 'models' / 'yolox_nano.onnx'}{SEP}models",
    # Without this file the agent cannot find faces, so it blurs the whole of every picture it sends
    "--add-data", f"{FACE_FILE}{SEP}cv2/data",
    "--collect-binaries", "onnxruntime",
    "--hidden-import", "edge_core.qr_onboarding",
    "--exclude-module", "matplotlib", "--exclude-module", "flask",
]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--setup", action="store_true", help="Build the double-click Windows setup")
    p.add_argument("--server", default="", help="Server address built into the setup; without it the setup asks for one")
    args = p.parse_args()
    if args.setup and os.name != "nt":
        p.error("--setup builds a Windows program and must run on Windows")
    if args.server and not args.setup:
        p.error("--server goes with --setup")
    WORK.mkdir(exist_ok=True)
    if not args.setup:
        build("camtrack-agent", "agent_main.py", ROOT / "dist-agent", *AGENT_PARTS, "--exclude-module", "tkinter")
        return
    sys.path.insert(0, str(ROOT / "edge-agent"))
    from win_setup import EXE_NAME, clean_server

    server_file = WORK / "setup_server.txt"
    server_file.write_text(clean_server(args.server) if args.server else "", encoding="utf-8")
    window = ["--noconsole", "--add-data", f"{server_file}{SEP}."]
    # The program that stays on the shop PC, then the small setup that carries it as one file
    build(Path(EXE_NAME).stem, "agent_main.py", WORK / "program", *AGENT_PARTS, *window, "--hidden-import", "win_setup")
    build("CamTrackSetup", "setup_main.py", ROOT / "dist-agent", *window, "--add-data", f"{WORK / 'program' / EXE_NAME}{SEP}.")


def build(name: str, entry: str, dist: Path, *extra: str) -> None:
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--name", name,
        "--distpath", str(dist), "--workpath", str(WORK), "--specpath", str(WORK),
        "--paths", str(ROOT), "--paths", str(ROOT / "edge-agent"),
        *extra, str(ROOT / "edge-agent" / entry),
    ], check=True)


if __name__ == "__main__":
    main()
