import logging
import math
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image, ImageStat
from safetensors import safe_open
from torch.nn.functional import linear

logger = logging.getLogger(__name__)

BASE_MODEL = "dima806/facial_emotions_image_detection"
BASE_REVISION = "747cf16692eea925b54b7b543cf436848128b68d"
HEAD_PATH = Path(__file__).with_name("checkpoints") / "facial_expression_sad_neutral.safetensors"
SENTIMENT_HEAD_PATH = HEAD_PATH.with_name("facial_expression_sentiment.safetensors")
SENTIMENT_LABELS = ("Negatif", "Netral", "Positif")
EMOTION_SENTIMENTS = {
    "angry": "Negatif",
    "disgust": "Negatif",
    "fear": "Negatif",
    "sad": "Negatif",
    "neutral": "Netral",
    "surprise": "Netral",
    "happy": "Positif",
}


def sentiment_projection(id2label):
    sentiment_ids = [
        SENTIMENT_LABELS.index(EMOTION_SENTIMENTS[label.strip().lower()])
        for _, label in sorted(id2label.items())
    ]
    return torch.nn.functional.one_hot(torch.tensor(sentiment_ids), len(SENTIMENT_LABELS)).float()


def load_sentiment_head(model_name, model, device):
    if model_name != BASE_MODEL or not SENTIMENT_HEAD_PATH.is_file():
        return None

    with safe_open(SENTIMENT_HEAD_PATH, framework="pt") as checkpoint:
        metadata = checkpoint.metadata() or {}
        if (
            metadata.get("base_revision") != BASE_REVISION
            or metadata.get("label_order") != ",".join(SENTIMENT_LABELS)
        ):
            logger.warning("Facial sentiment checkpoint has an incompatible base model or label order")
            return None
        weight = checkpoint.get_tensor("weight")
        bias = checkpoint.get_tensor("bias")
        blend = float(metadata["blend"])
        views = metadata.get("views", "standard")

    class_count = len(SENTIMENT_LABELS)
    if views not in {"standard", "standard,contrast"}:
        raise ValueError("Jenis masukan model sentimen wajah tidak didukung.")
    use_contrast = views == "standard,contrast"
    feature_count = (1 + use_contrast) * model.config.hidden_size
    if weight.shape != (class_count, feature_count) or bias.shape != (class_count,):
        raise ValueError("Ukuran bobot model sentimen wajah tidak sesuai.")
    if not 0 <= blend <= 1:
        raise ValueError("Bobot gabungan model sentimen wajah harus berada antara 0 dan 1.")
    return (
        (weight.to(device), bias.to(device), blend),
        sentiment_projection(model.config.id2label).to(device),
        use_contrast,
    )


def facial_sentiment_probabilities(probabilities, features, head, projection):
    weight, bias, blend = head
    grouped_probabilities = probabilities.float() @ projection
    learned_probabilities = linear(features.float(), weight, bias).softmax(dim=-1)
    return grouped_probabilities.lerp(learned_probabilities, blend)


def normalize_low_light(face):
    median = ImageStat.Stat(face.convert("L")).median[0]
    if median >= 92:
        return face

    # Lift midtones while keeping the limits for black and white unchanged.
    gamma = max(0.55, math.log(104 / 255) / math.log(max(median, 1) / 255))
    curve = [round(255 * (value / 255) ** gamma) for value in range(256)]
    return face.point(curve * 3)


def enhance_face_contrast(face):
    pixels = np.asarray(face.resize((224, 224), Image.Resampling.BILINEAR))
    lab = cv2.cvtColor(pixels, cv2.COLOR_RGB2LAB)
    lightness = lab[:, :, 0]
    equalized = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(lightness)
    lab[:, :, 0] = cv2.addWeighted(lightness, 0.30, equalized, 0.70, 0)
    return Image.fromarray(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB))


def load_expression_head(model_name, model, device):
    if model_name != BASE_MODEL or not HEAD_PATH.is_file():
        return None

    with safe_open(HEAD_PATH, framework="pt") as checkpoint:
        metadata = checkpoint.metadata()
        if metadata.get("base_revision") != BASE_REVISION:
            logger.warning("Sad/neutral head was trained with a different base revision")
            return None
        weight = checkpoint.get_tensor("weight")
        bias = checkpoint.get_tensor("bias")

    if weight.shape != (1, model.config.hidden_size) or bias.shape != (1,):
        raise ValueError("Ukuran bobot model ekspresi tidak sesuai.")
    return weight.to(device), bias.to(device)


def apply_expression_head(probabilities, features, head, sad_id, neutral_id):
    weight, bias = head
    sad_fraction = linear(features.float(), weight, bias).sigmoid().squeeze(-1)
    pair_mass = probabilities[:, sad_id] + probabilities[:, neutral_id]
    adjusted = probabilities.clone()
    adjusted[:, sad_id] = pair_mass * sad_fraction
    adjusted[:, neutral_id] = pair_mass * (1 - sad_fraction)

    original_top = probabilities.argmax(dim=-1)
    adjusted_top = adjusted.argmax(dim=-1)
    original_in_pair = original_top.eq(sad_id) | original_top.eq(neutral_id)
    adjusted_in_pair = adjusted_top.eq(sad_id) | adjusted_top.eq(neutral_id)
    return torch.where((original_in_pair & adjusted_in_pair).unsqueeze(-1), adjusted, probabilities)


def low_light_expression_probabilities(probabilities, features, head, sad_id, neutral_id, low_light):
    if head is None:
        return probabilities
    corrected = apply_expression_head(probabilities, features, head, sad_id, neutral_id)
    return torch.where(low_light.unsqueeze(-1), corrected, probabilities)
