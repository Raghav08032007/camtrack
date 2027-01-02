"""What is in a photo, worked out on this computer: a description vector to search by words, and the text that can be read.

Models (all Apache-2.0, run with ONNX Runtime; nothing is sent anywhere). scripts/download_models.py --pictures gets them:
- SigLIP 2 base (Google), 8-bit: turns a photo and a sentence into vectors that are close when they fit together. It was
  trained on many languages, so questions work in English, Tamil and Hindi.
- PP-OCR (Baidu): finds lines of text (detector v3) and reads them (English letters and digits).

A camera picture is wide and the things in it are small, so a photo gets several vectors: the whole picture and three
overlapping squares and eight smaller ones. A question is compared with the best fitting one.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

MODEL_NAME = "siglip2-base-224-uint8/2"  # vectors of different models cannot be compared: change this with the model
_SIGLIP = "https://huggingface.co/onnx-community/siglip2-base-patch16-224-ONNX/resolve/dedd1e35000301332db9d8d769b3c0f9d5af72ad/"
_OCR = "https://huggingface.co/monkt/paddleocr-onnx/resolve/7b02d0a30a07ba2b92ad1ff5a8941ae2c633de65/"
FILES = {  # name: (where it comes from, sha256)
    "vision_uint8.onnx": (_SIGLIP + "onnx/vision_model_uint8.onnx", "5f2b401c1a4fc095702a5d45348e17ad46c4f87064085365b43c6e8eaa5c0070"),
    "text_uint8.onnx": (_SIGLIP + "onnx/text_model_uint8.onnx", "07c4ce795c05b533774a0ca2dc9b73771ecb835e85ffbc025066e3a851d9b242"),
    "tokenizer.json": (_SIGLIP + "tokenizer.json", "cb9140fae3ac5122c972d37adf83e1248471a38147ad76f8215c8872c6fd8322"),
    "text_find.onnx": (_OCR + "detection/v3/det.onnx", "ee40e80071ba3a320d4efda75f3e22047a7d049e9bf7bcaaf9daea23fc21b935"),
    "text_read_en.onnx": (_OCR + "languages/english/rec.onnx", "4e16deb22c4da6468bdca539b2cd3c8687825538b67109177c47d359ab994cd7"),
    "text_read_en.txt": (_OCR + "languages/english/dict.txt", "e025a66d31f327ba0c232e03f407ae8d105e1e709e7ccb3f408aa778c24e70d6"),
}
DIM = 768
TOKENS = 64
SIDE = 224
MAX_PARTS = 24
READ_SIDE = 960  # longest side of the picture when looking for text
READ_MIN = 0.80  # average letter confidence below which a line is not kept


def installed(folder: Path) -> bool:
    return all((Path(folder) / f).is_file() for f in FILES)


def _session(path: Path, threads: int):
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = threads
    opts.inter_op_num_threads = 1
    # Threads that wait by spinning starve each other on a busy computer: a photo took 7 s instead of 1.5
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    opts.enable_cpu_mem_arena = False  # give memory back between photos; the server is small
    return ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])


def full_speed() -> bool:
    """Windows slows down programs without a window in front, such as this server (about 2 times here). Ask it not to."""
    if sys.platform != "win32":
        return False
    import ctypes

    class State(ctypes.Structure):  # PROCESS_POWER_THROTTLING_STATE: control execution speed, and throttling off
        _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]

    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    state = State(1, 1, 0)
    try:
        return bool(kernel.SetProcessInformation(ctypes.c_void_p(kernel.GetCurrentProcess()), 4, ctypes.byref(state), ctypes.sizeof(state)))
    except AttributeError:  # older Windows, which does not slow programs down this way
        return False


def _unit(v: np.ndarray) -> np.ndarray:
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def parts(img: np.ndarray) -> list[np.ndarray]:
    """The whole picture, squares along its longer side when it is wide or tall, and smaller squares in two rows, so that
    someone far from the camera still fills enough of one part. A 16:9 picture gives 1 + 3 + 8 parts."""
    h, w = img.shape[:2]
    out, side = [img], min(h, w)

    def along(length: int, size: int) -> list[int]:
        n = 1 if length <= size else max(2, round((length - size) / (size * 0.75)) + 1)
        return [int(round(x)) for x in np.linspace(0, length - size, n)]

    if max(h, w) >= 1.2 * side:
        out += [img[y:y + side, x:x + side] for y in ((0, (h - side) // 2, h - side) if h > w else (0,))
                for x in ((0, (w - side) // 2, w - side) if w > h else (0,))]
    half = side // 2
    if half >= 100:  # smaller than that there is nothing more to see
        out += [img[y:y + half, x:x + half] for y in along(h, half) for x in along(w, half)][:MAX_PARTS - len(out)]
    return out


class PictureModel:
    """Loaded on first use. Safe to call from several threads."""

    def __init__(self, folder: Path, threads: int = 2) -> None:
        self.folder, self.threads = Path(folder), threads
        self._lock = threading.Lock()
        self._sessions: dict = {}
        self._tokenizer = None
        full_speed()

    def _get(self, name: str):
        with self._lock:
            if name not in self._sessions:
                self._sessions[name] = _session(self.folder / name, self.threads)
            return self._sessions[name]

    # -- pictures and words as vectors -------------------------------------------------------------------------------
    def picture_vectors(self, img: np.ndarray) -> np.ndarray:
        """(n, 768) unit vectors of a BGR picture: the whole first, then its parts."""
        batch = np.stack([cv2.resize(cv2.cvtColor(p, cv2.COLOR_BGR2RGB), (SIDE, SIDE), interpolation=cv2.INTER_AREA) for p in parts(img)])
        x = (batch.astype(np.float32) / 127.5 - 1.0).transpose(0, 3, 1, 2)
        s = self._get("vision_uint8.onnx")
        # four at a time: less memory than all together
        return _unit(np.concatenate([s.run(["pooler_output"], {"pixel_values": x[i:i + 4]})[0] for i in range(0, len(x), 4)]).astype(np.float32))

    def words_vector(self, words: str) -> np.ndarray:
        with self._lock:
            if self._tokenizer is None:
                from tokenizers import Tokenizer

                self._tokenizer = Tokenizer.from_file(str(self.folder / "tokenizer.json"))
                self._tokenizer.enable_truncation(TOKENS)
                self._tokenizer.enable_padding(length=TOKENS, pad_id=0)
        ids = np.array([self._tokenizer.encode(words.lower().strip()).ids], dtype=np.int64)
        s = self._get("text_uint8.onnx")
        return _unit(s.run(["pooler_output"], {"input_ids": ids})[0].astype(np.float32))[0]

    # -- reading text ------------------------------------------------------------------------------------------------
    def read_text(self, img: np.ndarray) -> list[dict]:
        """Lines of text as {"text", "score", "box"}, top to bottom. The box is the four corners in picture pixels."""
        out = []
        for box in self._find_lines(img):
            line = _straighten(img, box)
            if line is None:
                continue
            text, score = self._read_line(line)
            if score >= READ_MIN and len(text.strip()) >= 2:
                out.append({"text": text.strip(), "score": round(score, 3), "box": box.round().astype(int).tolist()})
        return sorted(out, key=lambda r: (min(p[1] for p in r["box"]), min(p[0] for p in r["box"])))

    def _find_lines(self, img: np.ndarray) -> list[np.ndarray]:
        h, w = img.shape[:2]
        k = min(2.0, READ_SIDE / max(h, w))  # small camera pictures are enlarged, which finds more text
        nw, nh = max(32, int(round(w * k / 32)) * 32), max(32, int(round(h * k / 32)) * 32)
        x = cv2.resize(img, (nw, nh)).astype(np.float32) / 255.0
        x = ((x - (0.485, 0.456, 0.406)) / (0.229, 0.224, 0.225)).astype(np.float32).transpose(2, 0, 1)[None]
        s = self._get("text_find.onnx")
        prob = s.run(None, {s.get_inputs()[0].name: x})[0][0, 0]
        contours, _ = cv2.findContours((prob > 0.3).astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        boxes = []
        for c in sorted(contours, key=cv2.contourArea, reverse=True)[:60]:
            (cx, cy), (bw, bh), angle = cv2.minAreaRect(c)
            if min(bw, bh) < 3:
                continue
            mask = np.zeros(prob.shape, np.uint8)
            cv2.drawContours(mask, [c], -1, 1, -1)
            if float(prob[mask == 1].mean()) < 0.6:
                continue
            grow = 1.6 * bw * bh / (2 * (bw + bh)) * 2  # the detector marks the middle of a line; this gives back its edges
            box = cv2.boxPoints(((cx, cy), (bw + grow, bh + grow), angle))
            boxes.append(box * np.array([w / nw, h / nh], np.float32))
        return boxes

    def _read_line(self, line: np.ndarray) -> tuple[str, float]:
        letters = self._letters()
        h, w = line.shape[:2]
        nw = int(np.clip(np.ceil(48 * w / h), 48, 1600))
        x = (cv2.resize(line, (nw, 48)).astype(np.float32) / 127.5 - 1.0).transpose(2, 0, 1)[None]
        s = self._get("text_read_en.onnx")
        p = s.run(None, {s.get_inputs()[0].name: x})[0][0]
        best, conf = p.argmax(1), p.max(1)
        keep = [i for i in range(len(best)) if best[i] != 0 and (i == 0 or best[i] != best[i - 1])]
        if not keep:
            return "", 0.0
        return "".join(letters[best[i]] for i in keep), float(np.mean(conf[keep]))

    def _letters(self) -> list[str]:
        if "letters" not in self._sessions:
            rows = (self.folder / "text_read_en.txt").read_text(encoding="utf-8").split("\n")
            rows = rows[:-1] if rows and rows[-1] == "" else rows
            self._sessions["letters"] = ["", *(r.rstrip("\r") for r in rows), " "]
        return self._sessions["letters"]


def _straighten(img: np.ndarray, box: np.ndarray) -> Optional[np.ndarray]:
    """The line cut out and turned level. Lines much taller than wide are upright text and are turned on their side."""
    s, d = box.sum(1), np.diff(box, axis=1)[:, 0]
    quad = np.array([box[s.argmin()], box[d.argmin()], box[s.argmax()], box[d.argmax()]], np.float32)
    w = int(max(np.linalg.norm(quad[0] - quad[1]), np.linalg.norm(quad[3] - quad[2])))
    h = int(max(np.linalg.norm(quad[0] - quad[3]), np.linalg.norm(quad[1] - quad[2])))
    if w < 4 or h < 4:
        return None
    m = cv2.getPerspectiveTransform(quad, np.array([[0, 0], [w, 0], [w, h], [0, h]], np.float32))
    line = cv2.warpPerspective(img, m, (w, h), borderMode=cv2.BORDER_REPLICATE, flags=cv2.INTER_CUBIC)
    return np.rot90(line) if h >= 1.5 * w else line
