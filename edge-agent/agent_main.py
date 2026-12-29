"""Entry point for the packaged agent: config lives next to the executable, model inside it."""

import os
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    bundle = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    if (bundle / "setup_server.txt").exists():  # CamTrackSetup.exe: double-click setup for a Windows shop PC
        import win_setup

        code = win_setup.main(sys.argv[1:])
        if code is not None:
            sys.exit(code)

    import yaml

    base = Path(sys.executable).resolve().parent
    # --onefile unpacks to a new temp folder on every start, so refresh the model path each run.
    bundled_model = bundle / "models" / "yolox_nano.onnx"
    cfg_path = base / "config.yaml"
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    cfg = cfg or {}
    cfg.setdefault("agent_name", "Shop Edge Box")
    det = cfg.setdefault("detector", {"type": "onnx", "confidence_threshold": 0.45, "threads": 2})
    det["type"] = "onnx"
    det["onnx_model_path"] = bundled_model.as_posix()
    cfg.setdefault("queue_db_path", (base / "edge_queue.db").as_posix())
    cfg_path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    if "--config" not in sys.argv:
        sys.argv[1:1] = ["--config", str(cfg_path)]
    os.chdir(base)

import agent  # noqa: E402

agent.main()
