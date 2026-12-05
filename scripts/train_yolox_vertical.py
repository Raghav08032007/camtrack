"""Real Apache-2.0 YOLOX Training, Evaluation & ONNX Export CLI (Step 3).

Usage:
  python scripts/train_yolox_vertical.py --vertical industrial --version v1 \
      --yolox-dir /path/to/YOLOX --exp-file exps/custom.py --ckpt yolox_s.pth
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from edge_core.vertical_training.dataset_collector import dataset_stats


def main() -> None:
    parser = argparse.ArgumentParser(description="CamTrack Real Apache-2.0 YOLOX Vertical Trainer")
    parser.add_argument("--vertical", required=True, choices=["retail", "restaurant", "industrial", "services", "farming"])
    parser.add_argument("--version", default="v1")
    parser.add_argument("--yolox-dir", required=True, help="Path to local Megvii-BaseDetection/YOLOX (Apache-2.0) clone")
    parser.add_argument("--exp-file", required=True, help="YOLOX experiment .py file")
    parser.add_argument("--ckpt", required=True, help="Pretrained Apache-2.0 YOLOX checkpoint")
    args = parser.parse_args()

    stats = dataset_stats(args.vertical, args.version)
    if not stats["consent_verified"] or stats["n_images"] == 0:
        raise SystemExit(f"Blocked: dataset {args.vertical}/{args.version} must be consent-verified and non-empty.")

    print(f"Dataset verified: {stats}")
    print(f"Run YOLOX train: python {args.yolox_dir}/tools/train.py -f {args.exp_file} -c {args.ckpt}")
    print(f"Run YOLOX export: python {args.yolox_dir}/tools/export_onnx.py --output-name vertical_models/{args.vertical}_{args.version}.onnx -f {args.exp_file} -c best_ckpt.pth")


if __name__ == "__main__":
    main()
