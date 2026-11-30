"""
scripts/train_all_verticals.py
Run vertical training pipeline for all 5 business verticals.
Generates synthetic datasets, trains simulated ONNX models, registers them,
and prints a formatted report.

Usage:
    python scripts/train_all_verticals.py [--epochs 50] [--samples 500] [--real]
"""

import sys
import argparse
import logging
import json
import time
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# Ensure project root on sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))


def main():
    parser = argparse.ArgumentParser(description="CamTrack Vertical Training Pipeline")
    parser.add_argument("--epochs",  type=int, default=50,   help="Training epochs per vertical")
    parser.add_argument("--samples", type=int, default=500,  help="Synthetic samples per vertical")
    parser.add_argument("--real",    action="store_true",    help="Use real Ultralytics training (requires ultralytics)")
    parser.add_argument("--vertical", type=str, default=None, help="Train single vertical only")
    args = parser.parse_args()

    test_mode = not args.real

    print("\n" + "="*70)
    print("  CamTrack  —  Vertical AI Training Pipeline")
    print("="*70)
    print(f"  Mode    : {'SIMULATED' if test_mode else 'REAL (Ultralytics YOLOv8)'}")
    print(f"  Epochs  : {args.epochs}")
    print(f"  Samples : {args.samples} per vertical")
    print("="*70 + "\n")

    t_start = time.time()

    if args.vertical:
        from edge_core.vertical_training.training_pipeline import VerticalTrainer
        from edge_core.vertical_training.annotation_schema import get_class_names
        verticals = [args.vertical.lower()]
        trainer = VerticalTrainer(args.vertical, epochs=args.epochs, test_mode=test_mode)
        report = trainer.train(n_synthetic=args.samples)
        reports = {args.vertical: report}
        overall_mAP = report["model"]["final_mAP50"]
    else:
        from edge_core.vertical_training.training_pipeline import train_all_verticals
        result = train_all_verticals(epochs=args.epochs, test_mode=test_mode)
        reports = result["reports"]
        overall_mAP = result["overall_mAP50"]

    # ---- Print Report ----
    print("\n" + "="*70)
    print("  TRAINING RESULTS")
    print("="*70)
    for v, rep in reports.items():
        m = rep["model"]
        print(f"\n  Vertical  : {v.upper()}")
        print(f"  Classes   : {rep['nc']} → {', '.join(rep['class_names'][:4])}{'...' if rep['nc'] > 4 else ''}")
        print(f"  Samples   : {m.get('training_samples', '?')}")
        print(f"  mAP@50    : {m['final_mAP50']:.4f}  ({m['final_mAP50']*100:.1f}%)")
        print(f"  mAP@75    : {m['final_mAP75']:.4f}  ({m['final_mAP75']*100:.1f}%)")
        print(f"  Inf CPU   : {m.get('inference_ms_cpu', '?')} ms/frame")
        print(f"  Inf GPU   : {m.get('inference_ms_gpu', '?')} ms/frame")
        print(f"  ONNX      : {m['onnx_path']}")
        print(f"  Status    : ✅ {rep['status']}")

    print("\n" + "="*70)
    print(f"  Overall mAP@50 : {overall_mAP:.4f} ({overall_mAP*100:.1f}%)")
    print(f"  Total time     : {round(time.time()-t_start, 2)}s")
    print("="*70 + "\n")

    # Save JSON report
    report_path = Path("vertical_training_report.json")
    report_path.write_text(json.dumps({
        "mode": "simulated" if test_mode else "real",
        "epochs": args.epochs,
        "overall_mAP50": overall_mAP,
        "verticals": {v: {
            "nc": r["nc"],
            "mAP50": r["model"]["final_mAP50"],
            "mAP75": r["model"]["final_mAP75"],
            "onnx": r["model"]["onnx_path"],
        } for v, r in reports.items()}
    }, indent=2))
    print(f"  📄 Report saved → {report_path.resolve()}\n")


if __name__ == "__main__":
    main()
