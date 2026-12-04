import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import torch
from PIL import Image
from safetensors.torch import save_file

from facial_expression_head import (
    BASE_MODEL,
    BASE_REVISION,
    SENTIMENT_LABELS,
    apply_expression_head,
    facial_sentiment_probabilities,
    load_sentiment_head,
    normalize_low_light,
    sentiment_projection,
)
from facial_expression_model import FacialExpressionAnalyzer


class TrainedExpressionHeadTests(unittest.TestCase):
    def test_loads_checkpoint_with_standard_and_contrast_features(self):
        model = SimpleNamespace(config=SimpleNamespace(
            hidden_size=1, id2label={0: "neutral", 1: "sad", 2: "happy"}
        ))
        weight = torch.tensor([[0.0, 2.0], [0.0, -2.0], [0.0, 0.0]])
        with TemporaryDirectory() as directory:
            checkpoint = Path(directory) / "sentiment.safetensors"
            save_file({"weight": weight, "bias": torch.zeros(3)}, checkpoint, metadata={
                "base_revision": BASE_REVISION,
                "label_order": ",".join(SENTIMENT_LABELS),
                "blend": "1",
                "views": "standard,contrast",
            })
            with patch("facial_expression_head.SENTIMENT_HEAD_PATH", checkpoint):
                head, projection, use_contrast = load_sentiment_head(BASE_MODEL, model, torch.device("cpu"))

        self.assertTrue(use_contrast)
        probabilities = facial_sentiment_probabilities(
            torch.tensor([[0.49, 0.46, 0.05], [0.49, 0.46, 0.05]]),
            torch.tensor([[0.0, 2.0], [0.0, -2.0]]), head, projection,
        )
        self.assertEqual(probabilities.argmax(dim=-1).tolist(), [0, 1])

    def test_three_class_model_can_change_neutral_when_negative_features_are_strong(self):
        projection = sentiment_projection({0: "neutral", 1: "sad", 2: "happy"})
        base = torch.tensor([[0.68, 0.28, 0.04], [0.68, 0.28, 0.04], [0.1, 0.1, 0.8]])
        features = torch.tensor([[2.0], [-2.0], [0.0]])
        head = (torch.tensor([[2.0], [-2.0], [0.0]]), torch.tensor([0.0, 0.0, 2.0]), 0.65)

        probabilities = facial_sentiment_probabilities(base, features, head, projection)

        labels = [SENTIMENT_LABELS[index] for index in probabilities.argmax(dim=-1)]
        self.assertEqual(labels, ["Negatif", "Netral", "Positif"])
        torch.testing.assert_close(probabilities.sum(dim=-1), torch.ones(3))

    def test_lifts_dark_midtone_without_touching_a_well_lit_face(self):
        dark = Image.new("RGB", (10, 10), (65, 65, 65))
        bright = Image.new("RGB", (10, 10), (135, 135, 135))
        self.assertGreater(normalize_low_light(dark).getpixel((0, 0))[0], 65)
        self.assertIs(normalize_low_light(bright), bright)

    def test_can_correct_high_scoring_neutral_when_features_support_sad(self):
        base = torch.tensor([[0.07, 0.89, 0.04]])
        features = torch.tensor([[2.0]])
        head = (torch.tensor([[2.0]]), torch.tensor([0.0]))

        adjusted = apply_expression_head(base, features, head, sad_id=0, neutral_id=1)

        self.assertEqual(adjusted.argmax(dim=-1).item(), 0)
        torch.testing.assert_close(adjusted.sum(dim=-1), base.sum(dim=-1))
        torch.testing.assert_close(adjusted[:, 2], base[:, 2])

    def test_keeps_prediction_for_other_expressions(self):
        base = torch.tensor([[0.05, 0.30, 0.65]])
        features = torch.tensor([[2.0]])
        head = (torch.tensor([[2.0]]), torch.tensor([0.0]))

        adjusted = apply_expression_head(base, features, head, sad_id=0, neutral_id=1)

        torch.testing.assert_close(adjusted, base)


class FacialExpressionSelectionTests(unittest.TestCase):
    def test_selects_sad_when_neutral_leads_by_less_than_margin(self):
        emotion, adjusted = FacialExpressionAnalyzer._select_emotion(
            {"neutral": 0.4296, "sad": 0.3431, "angry": 0.1694}
        )

        self.assertEqual(emotion, "sad")
        self.assertTrue(adjusted)

    def test_keeps_neutral_when_sad_score_is_not_close(self):
        emotion, adjusted = FacialExpressionAnalyzer._select_emotion(
            {"neutral": 0.46, "sad": 0.30, "angry": 0.15}
        )

        self.assertEqual(emotion, "neutral")
        self.assertFalse(adjusted)

    def test_keeps_model_prediction_when_sad_is_top(self):
        emotion, adjusted = FacialExpressionAnalyzer._select_emotion(
            {"sad": 0.43, "neutral": 0.34, "angry": 0.15}
        )

        self.assertEqual(emotion, "sad")
        self.assertFalse(adjusted)


if __name__ == "__main__":
    unittest.main()
