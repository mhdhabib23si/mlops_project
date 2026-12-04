"""Train the three-class facial sentiment head with the FER+ annotations."""

import argparse
import csv
import hashlib
import io
import json
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import torch
from PIL import Image, ImageEnhance, ImageOps
from safetensors import safe_open
from safetensors.torch import save_file
from transformers import AutoImageProcessor, AutoModelForImageClassification

from facial_expression_head import (
    BASE_MODEL,
    BASE_REVISION,
    SENTIMENT_HEAD_PATH,
    SENTIMENT_LABELS,
    enhance_face_contrast,
    facial_sentiment_probabilities,
    load_expression_head,
    low_light_expression_probabilities,
    normalize_low_light,
    sentiment_projection,
)
from model_runtime import inference_device


SEED = 2026
LIGHTING = ("normal", "dim", "backlit")
VOTE_COLUMNS = ("anger", "disgust", "fear", "sadness", "contempt", "neutral", "surprise", "happiness")
VOTE_GROUPS = (slice(0, 5), slice(5, 7), slice(7, 8))
SAD = VOTE_COLUMNS.index("sadness")
NEUTRAL_VOTE = VOTE_COLUMNS.index("neutral")
NEGATIVE, NEUTRAL = (SENTIMENT_LABELS.index(label) for label in ("Negatif", "Netral"))


@dataclass
class Photo:
    pixels: np.ndarray
    votes: np.ndarray
    sad: bool


@dataclass
class Features:
    embeddings: torch.Tensor
    probabilities: torch.Tensor
    low_light: torch.Tensor
    votes: torch.Tensor
    sad: torch.Tensor


def read_photos(fer_csv_zip, fer_plus_csv, train_per_class):
    splits = {"Training": [], "PublicTest": [], "PrivateTest": []}
    with ZipFile(fer_csv_zip) as archive, archive.open("fer2013.csv") as photos, fer_plus_csv.open(
        encoding="utf-8-sig", newline=""
    ) as annotations:
        for index, (photo, annotation) in enumerate(zip(
            csv.DictReader(io.TextIOWrapper(photos, encoding="utf-8-sig")),
            csv.DictReader(annotations),
            strict=True,
        )):
            split = photo["Usage"]
            if split != annotation["Usage"]:
                raise ValueError(f"FER2013 and FER+ do not match on row {index}.")
            votes = np.array([int(annotation[column]) for column in VOTE_COLUMNS])
            if votes.sum() < 7:
                continue
            class_votes = np.array([votes[group].sum() for group in VOTE_GROUPS])
            if split != "Training" and (class_votes.max() <= votes.sum() / 2 or class_votes.max() < 5):
                continue
            pixels = np.fromstring(photo["pixels"], dtype=np.uint8, sep=" ").reshape(48, 48)
            sad = bool(votes[SAD] == votes.max() and votes[SAD] > votes[NEUTRAL_VOTE])
            splits[split].append(Photo(pixels, class_votes / votes.sum(), sad))

    rng = np.random.default_rng(SEED)
    seen = set()
    selected = {}
    for split in ("PrivateTest", "PublicTest", "Training"):
        selected[split] = []
        counts = [0] * len(SENTIMENT_LABELS)
        for index in rng.permutation(len(splits[split])):
            photo = splits[split][index]
            category = photo.votes.argmax()
            if split == "Training" and counts[category] >= train_per_class:
                continue
            digest = hashlib.sha256(photo.pixels.tobytes()).digest()
            if digest not in seen:
                seen.add(digest)
                counts[category] += 1
                selected[split].append(photo)
        if not all(counts):
            raise ValueError(f"FER+ split {split} does not contain all three classes.")
    return selected


def simulate_backlight(face, shadow, side):
    # A bright edge and a darker face, with reduced contrast in the shadows.
    x = np.linspace(-1, 1, face.width)[None, :]
    y = np.linspace(-1, 1, face.height)[:, None]
    light = np.clip(shadow + 0.12 * side * x + 0.10 * y**2, 0.18, 1)
    glare = np.clip((side * x - 0.47) * 2, 0, 1) * 0.33
    pixels = np.asarray(face) * light[:, :, None] + 7 + glare[:, :, None] * 255
    return Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8))


@torch.inference_mode()
def encode(photos, processor, model, device, batch_size, lighting):
    rng = np.random.default_rng(SEED)
    embeddings, probabilities, low_light = [], [], []
    for start in range(0, len(photos), batch_size):
        original_views, contrast_views = [], []
        for photo in photos[start : start + batch_size]:
            face = Image.fromarray(photo.pixels).convert("RGB")
            if lighting == "dim":
                face = ImageEnhance.Brightness(face).enhance(0.60)
            elif lighting == "backlit":
                face = simulate_backlight(face, 0.38, rng.choice((-1, 1)))
            elif lighting == "train":
                if rng.random() < 0.50:
                    face = simulate_backlight(face, rng.uniform(0.25, 0.75), rng.choice((-1, 1)))
                else:
                    face = ImageEnhance.Brightness(face).enhance(rng.uniform(0.48, 1.18))
                if rng.random() < 0.50:
                    face = ImageOps.mirror(face)
            prepared = normalize_low_light(face)
            low_light.append(prepared is not face)
            original_views.append(prepared)
            contrast_views.append(enhance_face_contrast(prepared))
        inputs = processor(images=original_views + contrast_views, return_tensors="pt").to(device)
        with torch.autocast(device_type=device.type, enabled=device.type == "cuda"):
            normal, contrast = model.vit(**inputs).last_hidden_state[:, 0].chunk(2)
            logits = model.classifier(normal)
        embeddings.append(torch.cat((normal, contrast), dim=-1).float().cpu())
        probabilities.append(logits.float().softmax(dim=-1).cpu())
        if start // batch_size % 100 == 0:
            print(f"{lighting}: {start + len(original_views)}/{len(photos)}", flush=True)
    return Features(
        torch.cat(embeddings),
        torch.cat(probabilities),
        torch.tensor(low_light),
        torch.tensor(np.stack([photo.votes for photo in photos]), dtype=torch.float32),
        torch.tensor([photo.sad for photo in photos]),
    )


def measure(predicted, data):
    target = data.votes.argmax(dim=-1)
    sad_count = data.sad.sum().item()
    negative = target.eq(NEGATIVE)
    return {
        "samples": len(target),
        "sad_samples": sad_count,
        "accuracy": predicted.eq(target).float().mean().item(),
        "recall": dict(zip(SENTIMENT_LABELS, [
            predicted[target.eq(index)].eq(index).float().mean().item()
            for index in range(len(SENTIMENT_LABELS))
        ])),
        "negative_as_neutral": predicted[negative].eq(NEUTRAL).float().mean().item(),
        "sad_as_neutral": predicted[data.sad].eq(NEUTRAL).float().mean().item(),
        "sad_as_negative": predicted[data.sad].eq(NEGATIVE).float().mean().item(),
    }


def fit_head(data, regularization, sad_weight, neutral_id, device):
    embeddings = data.embeddings.to(device)
    votes = data.votes.to(device)
    difficult_sad = data.sad & data.probabilities[:, neutral_id].ge(0.25)
    weights = (1 + sad_weight * (data.sad.float() + difficult_sad.float())).to(device)
    head = torch.nn.Linear(embeddings.shape[1], len(SENTIMENT_LABELS), device=device)
    torch.nn.init.zeros_(head.weight)
    torch.nn.init.zeros_(head.bias)
    optimizer = torch.optim.LBFGS(head.parameters(), max_iter=100, line_search_fn="strong_wolfe")

    def loss():
        optimizer.zero_grad()
        cross_entropy = torch.nn.functional.cross_entropy(head(embeddings), votes, reduction="none")
        objective = (cross_entropy * weights).sum() / weights.sum() + regularization * head.weight.square().sum()
        objective.backward()
        return objective

    optimizer.step(loss)
    return head.weight.detach().cpu(), head.bias.detach().cpu()


def evaluate_head(data, prior, head, projection):
    features = data.embeddings[:, :head[0].shape[1]]
    return measure(facial_sentiment_probabilities(prior, features, head, projection).argmax(dim=-1), data)


def choose_head(train_data, validation, priors, baseline, projection, neutral_id, device):
    best_score = float("-inf")
    offsets = (0.0, 0.15, 0.3, 0.45, 0.6, 0.75, 0.9, 1.05, 1.2, 1.35, 1.5)
    for sad_weight, regularization in product((0.0, 0.75, 2.0, 4.0, 6.0), (0.003, 0.015, 0.06)):
        weight, bias = fit_head(train_data, regularization, sad_weight, neutral_id, device)
        for blend, offset in product((0.30, 0.55, 0.8, 1.0), offsets):
            shifted_bias = bias.clone()
            shifted_bias[NEGATIVE] += offset
            candidate = (weight, shifted_bias, blend)
            score = 0.0
            for light, data in validation.items():
                summary = evaluate_head(data, priors[light], candidate, projection)
                old = baseline[light]
                negative_drop = max(0, old["recall"]["Negatif"] - summary["recall"]["Negatif"])
                neutral_drop = max(0, old["recall"]["Netral"] - summary["recall"]["Netral"])
                positive_drop = max(0, old["recall"]["Positif"] - summary["recall"]["Positif"])
                missed_sad = max(0, summary["sad_as_neutral"] - old["sad_as_neutral"])
                score += (
                    summary["accuracy"]
                    + 0.50 * summary["sad_as_negative"]
                    - 0.50 * summary["sad_as_neutral"]
                    - 7.0 * missed_sad
                    - negative_drop
                    - 2.0 * max(0, neutral_drop - 0.01)
                    - 2.0 * max(0, positive_drop - 0.01)
                )
            if score > best_score:
                best_score, head = score, candidate
    return head


def train(args):
    device = inference_device("USE_FACE_GPU")
    print(f"Training on {device}", flush=True)
    model = AutoModelForImageClassification.from_pretrained(
        BASE_MODEL, revision=BASE_REVISION, use_safetensors=True
    ).to(device).eval()
    processor = AutoImageProcessor.from_pretrained(BASE_MODEL, revision=BASE_REVISION)
    projection = sentiment_projection(model.config.id2label)
    sad_id = model.config.label2id["sad"]
    neutral_id = model.config.label2id["neutral"]
    legacy = load_expression_head(BASE_MODEL, model, torch.device("cpu"))
    with safe_open(args.baseline, framework="pt") as reader:
        previous = (reader.get_tensor("weight"), reader.get_tensor("bias"), float(reader.metadata()["blend"]))

    photos = read_photos(args.fer2013_csv_zip, args.fer_plus_csv, args.train_per_class)
    options = (processor, model, device, args.batch_size)
    train_data = encode(photos["Training"], *options, "train")
    evaluation = {
        split: {light: encode(photos[split], *options, light) for light in LIGHTING}
        for split in ("PublicTest", "PrivateTest")
    }
    priors = {
        split: {
            light: low_light_expression_probabilities(
                data.probabilities, data.embeddings[:, :model.config.hidden_size],
                legacy, sad_id, neutral_id, data.low_light,
            )
            for light, data in conditions.items()
        }
        for split, conditions in evaluation.items()
    }
    baseline = {
        split: {
            light: evaluate_head(data, priors[split][light], previous, projection)
            for light, data in conditions.items()
        }
        for split, conditions in evaluation.items()
    }
    head = choose_head(
        train_data, evaluation["PublicTest"], priors["PublicTest"], baseline["PublicTest"],
        projection, neutral_id, device,
    )
    results = {
        light: {
            "previous": baseline["PrivateTest"][light],
            "trained": evaluate_head(data, priors["PrivateTest"][light], head, projection),
        }
        for light, data in evaluation["PrivateTest"].items()
    }
    print(json.dumps(results, indent=2), flush=True)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(".tmp")
    save_file(
        {"weight": head[0], "bias": head[1]},
        temporary,
        metadata={
            "base_revision": BASE_REVISION,
            "dataset": "https://github.com/microsoft/FERPlus",
            "label_order": ",".join(SENTIMENT_LABELS),
            "blend": str(head[2]),
            "views": "standard,contrast",
            "training_samples": str(len(train_data.votes)),
            "private_test": json.dumps(results),
        },
    )
    temporary.replace(args.output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fer2013_csv_zip", type=Path)
    parser.add_argument("fer_plus_csv", type=Path)
    parser.add_argument("--baseline", type=Path, default=SENTIMENT_HEAD_PATH)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--train-per-class", type=int, default=6500)
    parser.add_argument("--batch-size", type=int, default=20)
    train(parser.parse_args())
