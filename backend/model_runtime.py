import logging
import os
import threading
from pathlib import Path

import torch
from dotenv import load_dotenv
from transformers import AutoModelForSequenceClassification, AutoTokenizer

load_dotenv(Path(__file__).with_name(".env"))

logger = logging.getLogger(__name__)


def inference_device(gpu_flag: str, default: str = "true") -> torch.device:
    use_gpu = os.getenv(gpu_flag, default).strip().lower() == "true"
    return torch.device("cuda" if use_gpu and torch.cuda.is_available() else "cpu")


class TextClassifier:
    def __init__(self, model_name: str, device: torch.device, batch_size: int):
        self.model_name = model_name
        self.device = device
        self.batch_size = batch_size
        self.model = None
        self._load_failed = False
        self._lock = threading.Lock()

    def _load(self) -> None:
        if self.model is not None or self._load_failed:
            return

        try:
            logger.info("Loading %s on %s", self.model_name, self.device)
            self._load_checkpoint()
            logger.info("Loaded %s on %s", self.model_name, self.device)
        except Exception:
            self._load_failed = True
            logger.exception("Could not load %s; using rule-based inference", self.model_name)

    def _load_checkpoint(self) -> None:
        raise NotImplementedError

    def _read_checkpoint(self):
        tokenizer = AutoTokenizer.from_pretrained(self.model_name)
        model, loading_info = AutoModelForSequenceClassification.from_pretrained(
            self.model_name,
            torch_dtype=torch.float16 if self.device.type == "cuda" else torch.float32,
            use_safetensors=True,
            output_loading_info=True,
        )
        if loading_info["missing_keys"]:
            raise ValueError(f"Bobot checkpoint tidak lengkap: {loading_info['missing_keys']}")
        return tokenizer, model

    def _predict_batch(self, texts: list[str]) -> list[dict]:
        raise NotImplementedError

    def _rule_based(self, text: str) -> dict:
        raise NotImplementedError

    def predict(self, text: str) -> dict:
        return self.batch_predict([text])[0]

    def batch_predict(self, texts: list[str]) -> list[dict]:
        results = []
        for start in range(0, len(texts), self.batch_size):
            batch = texts[start : start + self.batch_size]
            with self._lock:
                self._load()
                if self.model is not None:
                    try:
                        results.extend(self._predict_batch(batch))
                        continue
                    except Exception:
                        logger.exception("Inference failed for %s; using rules", self.model_name)
            results.extend(self._rule_based(text) for text in batch)
        return results

    def status(self) -> dict[str, str]:
        state = "pending"
        if self.model is not None:
            state = "ready"
        elif self._load_failed:
            state = "rule-based"
        return {"model": self.model_name, "device": self.device.type, "state": state}
