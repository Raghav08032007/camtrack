"""Swappable detector interface: detect(frame) -> list[{label, confidence, bbox}].

No Ultralytics/YOLO code is used. Provides OnnxDetector for permissively licensed ONNX models (e.g., RF-DETR or YOLOX Apache-2.0).
"""

from abc import ABC, abstractmethod
from typing import Any
import cv2
import numpy as np


class BaseDetector(ABC):
    @abstractmethod
    def detect(self, frame: np.ndarray) -> list[dict[str, Any]]:
        """Return detections with normalized [x1, y1, x2, y2] bbox in [0..1]."""


class OnnxDetector(BaseDetector):
    """ONNX Runtime adapter for permissively licensed person/vehicle models (YOLOX / RF-DETR Apache-2.0)."""

    LABELS = {0: "person", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}

    PREFERRED_PROVIDERS = (
        "TensorrtExecutionProvider",
        "CUDAExecutionProvider",
        "OpenVINOExecutionProvider",
        "CPUExecutionProvider",
    )

    def __init__(
        self,
        model_path: str,
        input_size: tuple[int, int] | None = None,
        conf_threshold: float = 0.45,
        model_variant: str = "auto",
        intra_op_threads: int = 2,
    ) -> None:
        import onnxruntime as ort

        avail = set(ort.get_available_providers())
        providers = [p for p in self.PREFERRED_PROVIDERS if p in avail] or ["CPUExecutionProvider"]
        opts = ort.SessionOptions()
        # Default would use every core for one camera; cap it so several cameras share the box.
        if intra_op_threads and intra_op_threads > 0:
            opts.intra_op_num_threads = int(intra_op_threads)
        self.session = ort.InferenceSession(model_path, sess_options=opts, providers=providers)
        self.active_providers = self.session.get_providers()
        self.model_variant = model_variant
        self.is_yolox = "yolox" in str(model_path).lower() or model_variant in {"nano", "s", "yolox"}
        self.decode_raw = self.is_yolox  # shipped YOLOX exports use grid/stride encoded predictions
        inp = self.session.get_inputs()[0]
        self.input_name = inp.name
        if input_size is not None:
            self.input_size = input_size
        else:
            shape = inp.shape
            if len(shape) == 4 and isinstance(shape[2], int) and isinstance(shape[3], int):
                self.input_size = (int(shape[3]), int(shape[2]))
            else:
                self.input_size = (416, 416)
        self.conf_threshold = conf_threshold

    def detect(self, frame: np.ndarray) -> list[dict[str, Any]]:
        iw, ih = self.input_size
        h, w = frame.shape[:2]
        if self.is_yolox:
            scale = min(iw / w, ih / h)
            resized = cv2.resize(frame, (max(1, int(w * scale)), max(1, int(h * scale))))
            canvas = np.full((ih, iw, 3), 114, dtype=np.uint8)
            canvas[:resized.shape[0], :resized.shape[1]] = resized
            chw = np.ascontiguousarray(canvas.transpose(2, 0, 1)[None], dtype=np.float32)
            norm_w, norm_h = w * scale, h * scale
        else:
            rgb = cv2.cvtColor(cv2.resize(frame, (iw, ih)), cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
            chw = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None])
            norm_w, norm_h = iw, ih
        preds = np.asarray(self.session.run(None, {self.input_name: chw})[0])
        if preds.ndim == 3:
            preds = preds[0]
        if preds.ndim != 2:
            raise ValueError("Unsupported ONNX detection output; use a validated adapter")
        if self.is_yolox:
            preds = preds.copy()
            grids, strides = [], []
            for stride in (8, 16, 32):
                y, x = np.meshgrid(np.arange(ih // stride), np.arange(iw // stride), indexing="ij")
                grids.append(np.stack((x, y), axis=-1).reshape(-1, 2))
                strides.append(np.full((x.size, 1), stride))
            grid, stride = np.concatenate(grids), np.concatenate(strides)
            if preds.shape != (len(grid), 85):
                raise ValueError("Unsupported YOLOX export shape; expected raw COCO-80 grid output")
            preds[:, :2] = (preds[:, :2] + grid) * stride
            preds[:, 2:4] = np.exp(np.clip(preds[:, 2:4], -20, 20)) * stride
        if self.is_yolox:
            preds = preds[(preds[:,4] * np.max(preds[:,5:85],axis=1)) >= self.conf_threshold]
        elif preds.shape[1] == 6:
            preds = preds[preds[:,4] >= self.conf_threshold]
        else:
            raise ValueError("Unsupported ONNX detection format")
        candidates = []
        for row in preds:
            if len(row) == 85 and self.is_yolox:
                cx, cy, bw, bh, obj_conf = row[:5]
                scores = row[5:85]
                cls_id = int(np.argmax(scores))
                conf = float(obj_conf) * float(scores[cls_id])
                x1, y1, x2, y2 = cx - bw/2, cy - bh/2, cx + bw/2, cy + bh/2
            elif len(row) == 6 and not self.is_yolox:
                x1, y1, x2, y2, conf, cls_id = row
            else:
                raise ValueError("Unsupported ONNX detection format")
            if not np.isfinite([x1,y1,x2,y2,conf,cls_id]).all() or not self.conf_threshold <= float(conf) <= 1:
                continue
            box = np.clip([x1/norm_w, y1/norm_h, x2/norm_w, y2/norm_h], 0, 1).tolist()
            if box[2] <= box[0] or box[3] <= box[1]:
                continue
            candidates.append((int(cls_id), float(conf), box))
        # Suppress overlapping duplicate predictions separately per object class.
        detections = []
        for cls in sorted({c[0] for c in candidates}):
            rows = [c for c in candidates if c[0] == cls]
            boxes = [[b[0],b[1],b[2]-b[0],b[3]-b[1]] for _,_,b in rows]
            indices = cv2.dnn.NMSBoxes(boxes, [c[1] for c in rows], 0.0, 0.45)
            for i in np.asarray(indices).reshape(-1):
                _, confidence, box = rows[int(i)]
                detections.append({"label": self.LABELS.get(cls,"object"), "confidence":round(confidence,2), "bbox":[round(x,4) for x in box]})
        return detections

    def measure_capacity(self, frames: list[np.ndarray], target_fps_per_stream: float = 5.0) -> dict[str, Any]:
        """Measure actual inference latency, throughput FPS, and estimated streams on this machine."""
        import time

        if not frames:
            return {"frames": 0, "avg_ms": 0.0, "measured_fps": 0.0, "estimated_streams": 0}
        t0 = time.perf_counter()
        for fr in frames:
            self.detect(fr)
        elapsed = max(1e-6, time.perf_counter() - t0)
        fps = len(frames) / elapsed
        avg_ms = (elapsed / len(frames)) * 1000.0
        streams = int(fps // max(0.5, target_fps_per_stream))
        return {
            "frames": len(frames),
            "avg_ms": round(avg_ms, 2),
            "measured_fps": round(fps, 2),
            "target_fps_per_stream": target_fps_per_stream,
            "estimated_streams": streams,
            "providers": self.active_providers,
        }
