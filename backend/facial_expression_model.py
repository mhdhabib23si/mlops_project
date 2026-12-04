import io
import logging
import os
import threading
from typing import Dict

import cv2
import numpy as np
import torch
from PIL import Image, UnidentifiedImageError
from facial_expression_head import (
    BASE_MODEL,
    BASE_REVISION,
    EMOTION_SENTIMENTS,
    SENTIMENT_LABELS,
    apply_expression_head,
    enhance_face_contrast,
    facial_sentiment_probabilities,
    load_expression_head,
    load_sentiment_head,
    normalize_low_light,
)
from model_runtime import inference_device
from transformers import AutoImageProcessor, AutoModelForImageClassification

logger = logging.getLogger(__name__)

SAD_NEUTRAL_MARGIN = 0.10


class FacialExpressionAnalyzer:
    def __init__(self, model_name: str = BASE_MODEL):
        self.model_name = os.getenv("FACIAL_EXPRESSION_MODEL") or model_name
        self.processor = None
        self.model = None
        self.expression_head = None
        self.sentiment_head = None
        self.device = inference_device("USE_FACE_GPU")
        self._lock = threading.Lock()
        self._face_detector = cv2.CascadeClassifier(
            os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
        )
        if self._face_detector.empty():
            raise RuntimeError("Model deteksi wajah OpenCV tidak dapat dimuat.")

    def _load_model(self) -> None:
        if self.model is not None:
            return

        logger.info("Loading facial expression model %s on %s", self.model_name, self.device)
        revision = BASE_REVISION if self.model_name == BASE_MODEL else None
        processor = AutoImageProcessor.from_pretrained(self.model_name, revision=revision)
        model = AutoModelForImageClassification.from_pretrained(
            self.model_name, revision=revision, use_safetensors=True
        )
        model = model.to(self.device).eval()
        self.sentiment_head = load_sentiment_head(self.model_name, model, self.device)
        self.expression_head = load_expression_head(self.model_name, model, self.device)
        self.processor = processor
        self.model = model
        logger.info("Loaded facial expression model %s on %s", self.model_name, self.device)

    def status(self) -> dict[str, str]:
        return {
            "model": self.model_name,
            "device": self.device.type,
            "state": "ready" if self.model is not None else "pending",
            "facial_sentiment": "trained" if self.sentiment_head is not None else "base",
            "sad_neutral": "trained" if self.expression_head is not None else "base",
        }

    def predict(self, image_bytes: bytes) -> Dict[str, object]:
        with self._lock:
            image = self._decode_image(image_bytes)
            face = self._extract_face(image)
            self._load_model()
            prepared_face = face
            if self.sentiment_head is not None or self.expression_head is not None:
                prepared_face = normalize_low_light(face)
            use_legacy_head = self.expression_head is not None and prepared_face is not face

            views = [prepared_face]
            if self.sentiment_head is not None:
                head, projection, use_contrast = self.sentiment_head
                if use_contrast:
                    views.append(enhance_face_contrast(prepared_face))
            inputs = self.processor(images=views, return_tensors="pt").to(self.device)
            category_scores = None
            with torch.inference_mode():
                if self.sentiment_head is not None or use_legacy_head:
                    features = self.model.vit(**inputs).last_hidden_state[:, 0]
                    logits = self.model.classifier(features[:1])
                else:
                    logits = self.model(**inputs).logits
                probabilities = logits.softmax(dim=-1)
                final_probabilities = probabilities
                if use_legacy_head:
                    final_probabilities = apply_expression_head(
                        probabilities,
                        features[:1],
                        self.expression_head,
                        self.model.config.label2id["sad"],
                        self.model.config.label2id["neutral"],
                    )
                if self.sentiment_head is not None:
                    class_probabilities = facial_sentiment_probabilities(
                        final_probabilities, features.flatten().unsqueeze(0), head, projection
                    )
                    category_scores = dict(zip(SENTIMENT_LABELS, class_probabilities[0].tolist()))

            labels = [
                label.strip().lower()
                for _, label in sorted(self.model.config.id2label.items())
            ]
            raw_scores = dict(zip(labels, probabilities[0].tolist()))
            model_emotion = max(raw_scores, key=raw_scores.__getitem__)
            if category_scores is not None:
                sentiment = max(category_scores, key=category_scores.__getitem__)
                emotion = max(
                    (label for label in labels if self._map_sentiment(label) == sentiment),
                    key=raw_scores.__getitem__,
                )
                confidence = category_scores[sentiment]
            else:
                scores = dict(zip(labels, final_probabilities[0].tolist()))
                emotion = max(scores, key=scores.__getitem__) if use_legacy_head else self._select_emotion(scores)[0]
                sentiment = self._map_sentiment(emotion)
                confidence = scores[emotion]

            result = {
                "emotion": emotion,
                "sentiment": sentiment,
                "confidence": round(confidence, 4),
                "model_emotion": model_emotion,
                "model_confidence": round(raw_scores[model_emotion], 4),
                "adjusted_for_sad": emotion == "sad" and model_emotion == "neutral",
            }
            if category_scores is not None:
                result["probabilities"] = {label: round(score, 4) for label, score in category_scores.items()}
            return result

    @staticmethod
    def _select_emotion(scores: Dict[str, float]) -> tuple[str, bool]:
        model_emotion, model_confidence = max(scores.items(), key=lambda item: item[1])
        sad_confidence = scores.get("sad", 0.0)
        if model_emotion == "neutral" and model_confidence - sad_confidence <= SAD_NEUTRAL_MARGIN:
            return "sad", True
        return model_emotion, False

    @staticmethod
    def _decode_image(image_bytes: bytes) -> Image.Image:
        try:
            image = Image.open(io.BytesIO(image_bytes))
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Format foto tidak didukung. Gunakan JPEG, PNG, atau WEBP.")
            if image.width > 4096 or image.height > 4096:
                raise ValueError("Ukuran foto terlalu besar. Batas maksimum 4096 x 4096 piksel.")
            image.load()
            return image.convert("RGB")
        except UnidentifiedImageError as exc:
            raise ValueError("File yang dikirim bukan gambar yang valid.") from exc
        except OSError as exc:
            raise ValueError("Foto tidak dapat dibaca. Coba ambil foto lagi.") from exc

    def _extract_face(self, image: Image.Image) -> Image.Image:
        image_array = np.asarray(image)
        grayscale = cv2.cvtColor(image_array, cv2.COLOR_RGB2GRAY)
        faces = self._face_detector.detectMultiScale(
            grayscale,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(80, 80),
        )
        if len(faces) == 0:
            raise ValueError("Wajah tidak terdeteksi. Posisikan wajah di tengah dengan pencahayaan cukup.")

        x, y, width, height = max(faces, key=lambda face: face[2] * face[3])
        padding_x = int(width * 0.2)
        padding_y = int(height * 0.2)
        left = max(0, x - padding_x)
        top = max(0, y - padding_y)
        right = min(image.width, x + width + padding_x)
        bottom = min(image.height, y + height + padding_y)
        return image.crop((left, top, right, bottom))

    @staticmethod
    def _map_sentiment(emotion: str) -> str:
        try:
            return EMOTION_SENTIMENTS[emotion]
        except KeyError as exc:
            raise RuntimeError(f"Label ekspresi dari model tidak dikenal: {emotion}") from exc


facial_expression_analyzer = FacialExpressionAnalyzer()
