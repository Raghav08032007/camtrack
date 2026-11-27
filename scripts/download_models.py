"""Download permissively licensed (Apache-2.0) YOLOX-Nano ONNX weights for edge-agent.

Zero Ultralytics / AGPL code is used.
"""

from pathlib import Path
from urllib import request as urlrequest

MODELS_DIR = Path(__file__).resolve().parent.parent / "edge-agent" / "models"
YOLOX_NANO_URL = "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx"


def main() -> None:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    target = MODELS_DIR / "yolox_nano.onnx"
    if target.exists():
        print(f"Already present: {target} ({target.stat().st_size} bytes)")
        return
    print(f"Downloading Apache-2.0 YOLOX-Nano ONNX from {YOLOX_NANO_URL} ...")
    urlrequest.urlretrieve(YOLOX_NANO_URL, target)
    print(f"Saved: {target} ({target.stat().st_size} bytes)")
    print("Set DETECTOR_TYPE=onnx and ONNX_MODEL_PATH=edge-agent/models/yolox_nano.onnx in your environment.")


if __name__ == "__main__":
    main()
