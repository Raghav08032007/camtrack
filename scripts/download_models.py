"""Download permissively licensed (Apache-2.0) YOLOX-Nano & YOLOX-S ONNX weights for edge-agent.

Zero Ultralytics / AGPL code is used.

    python scripts/download_models.py              the shop PC's detection models
    python scripts/download_models.py --pictures   the server's models for searching in alert photos (420 MB)
"""

import hashlib
import os
import sys
from pathlib import Path
from urllib import request as urlrequest

MODELS_DIR = Path(__file__).resolve().parent.parent / "edge-agent" / "models"
MODELS = {
    "yolox_nano.onnx": "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx",
    "yolox_s.onnx": "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx",
}


def main() -> None:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for filename, url in MODELS.items():
        target = MODELS_DIR / filename
        if target.exists():
            print(f"Already present: {target} ({target.stat().st_size} bytes)")
            continue
        print(f"Downloading Apache-2.0 {filename} from {url} ...")
        urlrequest.urlretrieve(url, target)
        print(f"Saved: {target} ({target.stat().st_size} bytes)")


def _sha256(path: Path) -> str:
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def pictures(folder: Path) -> None:
    """Each file is checked against the checksum in the code, and gets its name only when it is complete and right."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from edge_core.picture_index import FILES

    folder.mkdir(parents=True, exist_ok=True)
    for name, (url, sha) in FILES.items():
        target = folder / name
        if target.is_file() and _sha256(target) == sha:
            print(f"Already there: {name}")
            continue
        print(f"Downloading {name} ...", flush=True)
        part = target.with_name(name + ".part")
        try:
            for attempt in (1, 2, 3):
                try:
                    with urlrequest.urlopen(url, timeout=60) as res, open(part, "wb") as out:
                        while block := res.read(1 << 20):
                            out.write(block)
                    break
                except OSError as exc:
                    if attempt == 3:
                        sys.exit(f"Could not download {name}: {exc}. Run this again when the internet works.")
            if _sha256(part) != sha:
                sys.exit(f"{name} is not the file CamTrack was tested with, so it was not used. Try again; if it stays, tell support.")
            os.replace(part, target)
        finally:
            part.unlink(missing_ok=True)
    print(f"Searching in alert photos is ready: {folder}")


if __name__ == "__main__":
    if "--pictures" in sys.argv[1:]:
        pictures(Path(os.getenv("PICTURE_MODELS_DIR") or Path(__file__).resolve().parent.parent / "picture_models"))
    else:
        main()
