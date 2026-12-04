import os

import torch
from model_runtime import TextClassifier, inference_device

DEFAULT_MODEL = "w11wo/indonesian-roberta-base-sentiment-classifier"
SENTIMENT_LABELS = {
    "negative": "Negatif",
    "neutral": "Netral",
    "positive": "Positif",
    "negatif": "Negatif",
    "netral": "Netral",
    "positif": "Positif",
}


class SentimentAnalyzer(TextClassifier):
    def __init__(self, model_name: str | None = None):
        device = inference_device("USE_SENTIMENT_GPU")
        super().__init__(model_name or os.getenv("SENTIMENT_MODEL") or DEFAULT_MODEL, device, 16)

    def _load_checkpoint(self) -> None:
        tokenizer, model = self._read_checkpoint()
        labels = [
            SENTIMENT_LABELS.get(model.config.id2label.get(index, "").strip().casefold())
            for index in range(model.config.num_labels)
        ]
        if len(labels) != 3 or set(labels) != {"Positif", "Netral", "Negatif"}:
            raise ValueError("Checkpoint sentimen harus memiliki tiga label sentimen yang dikenal.")
        self.tokenizer = tokenizer
        self.labels = labels
        self.model = model.to(self.device).eval()

    def _predict_batch(self, texts: list[str]) -> list[dict]:
        inputs = self.tokenizer(
            texts, return_tensors="pt", truncation=True, max_length=512, padding=True
        ).to(self.device)

        with torch.inference_mode():
            logits = self.model(**inputs).logits
            probabilities = logits.float().softmax(dim=-1).tolist()

        results = []
        for row in probabilities:
            scores = dict(zip(self.labels, row))
            label = max(scores, key=scores.__getitem__)
            results.append({
                "sentiment": label,
                "confidence": scores[label],
                "probabilities": scores,
            })
        return results

    def _rule_based(self, text: str) -> dict:
        positive_words = ['bagus', 'baik', 'puas', 'senang', 'terima kasih', 'membantu', 'lengkap', 'nyaman', 'ramah']
        negative_words = ['buruk', 'jelek', 'kecewa', 'sulit', 'lambat', 'rusak', 'panas', 'sempit', 'terputus']

        text_lower = text.lower()
        pos_count = sum(1 for word in positive_words if word in text_lower)
        neg_count = sum(1 for word in negative_words if word in text_lower)

        if pos_count > neg_count:
            sentiment = "Positif"
            confidence = 0.6 + (pos_count * 0.05)
            probabilities = {"Positif": 0.7, "Netral": 0.2, "Negatif": 0.1}
        elif neg_count > pos_count:
            sentiment = "Negatif"
            confidence = 0.6 + (neg_count * 0.05)
            probabilities = {"Positif": 0.1, "Netral": 0.2, "Negatif": 0.7}
        else:
            sentiment = "Netral"
            confidence = 0.5
            probabilities = {"Positif": 0.33, "Netral": 0.33, "Negatif": 0.33}

        return {
            "sentiment": sentiment,
            "confidence": min(confidence, 0.95),
            "probabilities": probabilities,
        }


sentiment_analyzer = SentimentAnalyzer()
