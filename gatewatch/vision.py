"""CPU-only CLIP caption retrieval on decoded pixels."""
import hashlib
import json
from pathlib import Path

from .model import Frame

DIGEST = "40d365715913c9da98579312b702a82c18be219cc2a73407c4526f58eba950af"
PROMPTS = (
    ("truck", "a photograph of a pickup truck", "A pickup truck is visible."),
    ("person", "a photograph of a person", "A person is visible."),
    ("clear", "a photograph of empty grass or ground", "Open ground is visible."),
)
MIN_SCORE = 0.65
MIN_MARGIN = 0.15


class Captioner:
    def __init__(self, weights):
        import clip
        import torch

        with Path(weights).open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != DIGEST:
                raise ValueError("unexpected checkpoint digest; run python -m scripts.fetch_weights")
        torch.set_num_threads(min(4, torch.get_num_threads()))
        self.model, self.preprocess = clip.load(str(weights), device="cpu", jit=False)
        self.model.eval()
        with torch.inference_mode():
            text = self.model.encode_text(clip.tokenize([p[1] for p in PROMPTS])).float()
            self.text = text / text.norm(dim=-1, keepdim=True)

    def predict(self, image):
        import numpy as np
        import torch

        gray = np.asarray(image.convert("L"))
        if float(gray.std()) < 4:
            return ("unknown",), "Insufficient image detail for a caption.", None
        with torch.inference_mode():
            vector = self.model.encode_image(self.preprocess(image).unsqueeze(0)).float()
            sim = (vector / vector.norm(dim=-1, keepdim=True)) @ self.text.T
            probs = (sim * self.model.logit_scale.exp()).softmax(dim=-1)[0]
            top, ids = probs.topk(2)
        score = round(float(top[0]), 4)
        if score < MIN_SCORE or float(top[0] - top[1]) < MIN_MARGIN:
            return ("unknown",), "Ambiguous scene; review this frame.", score
        label, _, caption = PROMPTS[int(ids[0])]
        return (() if label == "clear" else (label,)), caption, score


def video_frames(video, telemetry, weights):
    import cv2
    from PIL import Image

    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise ValueError(f"cannot open video {video}")
    try:
        captioner = Captioner(weights)
        with Path(telemetry).open(encoding="utf-8") as file:
            for seq, line in enumerate(file, 1):
                row = json.loads(line)
                ok, bgr = capture.read()
                if not ok or row["seq"] != seq:
                    raise ValueError(f"video/telemetry alignment failed at frame {seq}")
                image = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
                labels, caption, score = captioner.predict(image)
                yield Frame(**row, labels=labels, caption=caption, score=score, source="clip-vit-b32",
                            video_s=round(capture.get(cv2.CAP_PROP_POS_MSEC) / 1000, 4))
            if capture.read()[0]:
                raise ValueError("video has additional frames without telemetry")
    finally:
        capture.release()
