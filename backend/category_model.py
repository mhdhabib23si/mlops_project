import os

import torch
from model_runtime import TextClassifier, inference_device

DEFAULT_MODEL = "MoritzLaurer/mDeBERTa-v3-base-mnli-xnli"
CATEGORY_TOPICS = {
    "Kemahasiswaan": "dukungan dan kegiatan mahasiswa",
    "Keuangan": "layanan pembayaran kuliah",
    "Sistem & TI": "jaringan Wi-Fi dan aplikasi kampus",
    "Perpustakaan": "fasilitas dan koleksi perpustakaan",
    "Kerjasama & Karir": "kesempatan magang dan pekerjaan",
    "BAAK": "dokumen dan administrasi akademik",
    "Sarana & Prasarana": "kondisi fasilitas fisik kampus",
}


class CategoryClassifier(TextClassifier):
    CATEGORIES = list(CATEGORY_TOPICS)

    def __init__(self, model_name: str | None = None):
        device = inference_device("USE_CATEGORY_GPU", os.getenv("USE_LLM_GPU", "true"))
        super().__init__(model_name or os.getenv("CATEGORY_MODEL") or DEFAULT_MODEL, device, 4)
        self.hypotheses = [
            f"Umpan balik ini membahas {topic}." for topic in CATEGORY_TOPICS.values()
        ]

    def _load_checkpoint(self) -> None:
        tokenizer, model = self._read_checkpoint()
        label_ids = {label.casefold(): index for label, index in model.config.label2id.items()}
        entailment_id = label_ids.get("entailment")
        if entailment_id not in range(model.config.num_labels):
            raise ValueError("Checkpoint kategori harus berupa model NLI dengan label entailment.")
        self.tokenizer = tokenizer
        self.entailment_id = entailment_id
        self.model = model.to(self.device).eval()

    def _predict_batch(self, texts: list[str]) -> list[dict]:
        label_count = len(self.hypotheses)
        premises = [text for text in texts for _ in self.hypotheses]
        inputs = self.tokenizer(
            premises,
            self.hypotheses * len(texts),
            return_tensors="pt",
            truncation="only_first",
            max_length=512,
            padding=True,
        ).to(self.device)

        with torch.inference_mode():
            logits = self.model(**inputs).logits[:, self.entailment_id]
            scores = logits.float().reshape(len(texts), label_count).softmax(dim=-1)
            confidence, labels = scores.max(dim=-1)

        return [
            {
                "category": self.CATEGORIES[label],
                "confidence": score,
                "method": "zero-shot-nli",
            }
            for label, score in zip(labels.tolist(), confidence.tolist())
        ]

    def _rule_based(self, text: str) -> dict:
        keywords = {
            'Kemahasiswaan': ['mahasiswa', 'ukm', 'organisasi', 'orientasi', 'beasiswa', 'pendampingan'],
            'Keuangan': ['pembayaran', 'ukt', 'cicilan', 'biaya', 'uang', 'cicilan', 'keuangan'],
            'Sistem & TI': ['portal', 'wifi', 'server', 'password', 'login', 'aplikasi', 'sistem', 'ti', 'jaringan'],
            'Perpustakaan': ['buku', 'perpustakaan', 'jurnal', 'ruang baca', 'pustaka', 'referensi'],
            'Kerjasama & Karir': ['kerja', 'magang', 'industri', 'karir', 'bursa', 'lowongan', 'visit'],
            'BAAK': ['surat', 'transkrip', 'akademik', 'administrasi', 'krs', 'cuti', 'baak'],
            'Sarana & Prasarana': ['fasilitas', 'ruang', 'kelas', 'ac', 'kursi', 'bangunan', 'parkir', 'toilet'],
        }
        text_lower = text.lower()
        scores = {
            category: sum(word in text_lower for word in words)
            for category, words in keywords.items()
        }
        category = max(scores, key=scores.__getitem__)
        matches = scores[category]
        return {
            "category": category,
            "confidence": min(0.6 + matches * 0.05, 0.85) if matches else 0.5,
            "method": "rule-based",
        }


category_classifier = CategoryClassifier()
