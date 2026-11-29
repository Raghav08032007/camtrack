"""Download permissively licensed (Apache-2.0) YOLOX-Nano & YOLOX-S ONNX weights for edge-agent.

Zero Ultralytics / AGPL code is used.
"""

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


if __name__ == "__main__":
    main()
