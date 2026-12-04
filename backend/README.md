# Backend API - Feedback Analytics

Backend FastAPI untuk analisis umpan balik mahasiswa PCR.

| Tugas | Checkpoint bawaan | Cara kerja |
| --- | --- | --- |
| Sentimen teks | [RoBERTa Indonesia](https://huggingface.co/w11wo/indonesian-roberta-base-sentiment-classifier) | Fine-tuned pada IndoNLU SmSA, menghasilkan Positif, Netral, atau Negatif |
| Kategori layanan | [mDeBERTa-v3-base-mnli-xnli](https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-mnli-xnli) | Zero-shot NLI dengan deskripsi tujuh layanan kampus berbahasa Indonesia |
| Ekspresi wajah | [ViT ekspresi wajah](https://huggingface.co/dima806/facial_emotions_image_detection) | Lapisan tiga kelas dilatih dengan anotasi FER+ dan variasi pencahayaan |
| Chatbot admin | [Qwen2.5-7B-Instruct GGUF](https://huggingface.co/lmstudio-community/Qwen2.5-7B-Instruct-GGUF) | LM Studio / Bionic menjalankan `Q4_K_M` dengan konteks 4.096 token |

## Setup Windows dengan RTX 4070 SUPER

Jalankan dari folder `backend` dengan Python 3.12.

```powershell
py -3.12 -m venv venv
.\venv\Scripts\python.exe -m pip install torch==2.6.0+cu124 --index-url https://download.pytorch.org/whl/cu124
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -c "import torch; print(torch.__version__, torch.cuda.is_available())"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\venv\Scripts\python.exe main.py
```

Jika `.env` sudah ada, pertahankan pengaturan lokal dan cocokkan variabel model
dengan `.env.example`. Untuk instalasi CPU, gunakan `pip install -r requirements.txt`
di virtual environment. Lihat [README proyek](../README.md) untuk Docker dan LM Studio.

Jika unduhan Hugging Face pada perangkat ini gagal dengan
`CERTIFICATE_VERIFY_FAILED`, instal `pip-system-certs` di virtual environment
agar Python memakai sertifikat tepercaya Windows.

## Konfigurasi inferensi

Model backend diunduh saat pertama diminta. Semua checkpoint bawaan dapat
diakses tanpa token Hugging Face. CUDA dipilih otomatis jika wheel PyTorch
mendukungnya. Atur `USE_SENTIMENT_GPU=false`, `USE_CATEGORY_GPU=false`, atau
`USE_FACE_GPU=false` untuk memindahkan model terkait ke CPU. Sentimen memakai
batch maksimal 16 komentar dan kategori 4 komentar, masing-masing hingga 512 token.

`SENTIMENT_MODEL` menerima checkpoint dengan tiga label sentimen yang jelas di
`id2label`. `CATEGORY_MODEL` menerima checkpoint NLI dengan label `entailment`.
Checkpoint teks dan wajah menggunakan bobot SafeTensors. Jika model teks gagal
dimuat, backend beralih ke aturan kata kunci sampai proses dimulai ulang.

Backend lokal berjalan di http://localhost:8000.

## API Documentation

Buka http://localhost:8000/docs untuk melihat dokumentasi API interaktif (Swagger UI).

## Endpoints

### GET /
Health check dan informasi API

### GET /health
Melaporkan status API, model yang dikonfigurasi, dan perangkat CPU/CUDA yang
dipilih. Model menampilkan `pending` sebelum dipakai, `ready` setelah berhasil
dimuat, atau `rule-based` jika model teks gagal dimuat. Status chatbot
menampilkan ID model yang dikirim ke LM Studio.

### POST /api/chat

Chatbot meminta jawaban dari LM Studio dengan konteks statistik SQLite.
Setiap jawaban dibatasi hingga 384 token.

### POST /api/analyze
Analisis satu komentar untuk sentimen dan kategori

**Request:**
```json
{
  "text": "Wi-Fi kampus sering terputus"
}
```

**Response:**
```json
{
  "text": "Wi-Fi kampus sering terputus",
  "sentiment": "Negatif",
  "category": "Sistem & TI",
  "confidence": 0.85
}
```

### POST /api/upload
Upload file CSV/Excel untuk validasi

### POST /api/batch
Menganalisis file CSV/Excel dan menyimpan hasilnya di SQLite. Kolom wajib: `Komentar`
dan `Tahun` (nama kolom tidak peka kapitalisasi; `komentar` dan `tahun` juga diterima).
Kolom `label_sentimen` dan `kategori_layanan` yang tersedia akan dipertahankan sebagai
label sumber dan tidak diklasifikasikan ulang. Metadata keyakinan, metode, dan status
verifikasi sumber ikut disimpan; keyakinan kategoris tidak diubah menjadi angka.
Model hanya digunakan untuk label yang tidak disediakan. Baris komentar berulang
dipertahankan. Impor ulang file dengan isi yang sama tidak menggandakan hasil.

### GET /api/stats
Mengembalikan statistik agregat yang dihitung dari record SQLite.

### GET /api/comments
Mengembalikan record tersimpan dengan pagination (`limit`, `offset`) dan filter
opsional (`year`, `category`, `sentiment`, `search`).

## Penyimpanan

Database lokal default berada di `backend/feedback.sqlite3` dan dibuat otomatis saat
backend dijalankan. Ubah lokasi dengan `FEEDBACK_DB_PATH`. Docker Compose menyimpan
database pada volume persisten `feedback-data`. File database berisi komentar asli,
jadi jangan membagikan atau memasukkannya ke version control.

### POST /api/analyze-face
Menganalisis foto asli dan mengembalikan kelas ekspresi **Negatif**, **Netral**,
atau **Positif** pada kolom `sentiment`. Gunakan JPEG, PNG, atau WEBP hingga
8 MB. Model bawaan menyertakan skor ketiga kelas pada `probabilities` dan
prediksi ekspresi dasar ViT pada `model_emotion`. Pantau status pemuatan
melalui `models.facial_expression.facial_sentiment` di `GET /health`.

### Pelatihan ulang ekspresi wajah

Lapisan tiga kelas memakai distribusi suara penilai FER+ pada 19.500 foto FER2013.
Suara untuk marah, jijik, takut, sedih, dan meremehkan dikelompokkan sebagai
Negatif, netral dan terkejut sebagai Netral, serta gembira sebagai Positif.
Pelatihan mencakup pantulan horizontal, redup merata, dan cahaya dari belakang
yang membuat bagian tengah wajah lebih gelap. ViT mengekstrak fitur dari dua
versi potongan wajah, yaitu masukan standar dan masukan dengan pencahayaan
lokal yang diperbaiki. Bobot dipilih pada `PublicTest`, kemudian dievaluasi
pada `PrivateTest`. Pemilihan bobot memberi penalti pada kesalahan `sad`
yang terbaca Netral dan penurunan pengenalan masing-masing kelas.
[Anotasi FER+](https://github.com/microsoft/FERPlus) dan
[Barsoum, Zhang, Canton Ferrer, dan Zhang](https://arxiv.org/abs/1608.01041).

| Uji FER+ `PrivateTest` pada 3.315 foto | Model sebelumnya | Model baru |
| --- | ---: | ---: |
| Akurasi tiga kelas pada pencahayaan asli | 76,05% | 79,85% |
| Akurasi tiga kelas pada simulasi redup | 73,24% | 81,03% |
| Akurasi tiga kelas pada simulasi cahaya dari belakang | 70,11% | 79,34% |
| Foto `sad` yang terbaca Netral pada pencahayaan asli | 7,80% | 5,73% |
| Foto `sad` yang terbaca Netral pada simulasi redup | 6,42% | 4,82% |
| Foto `sad` yang terbaca Netral pada simulasi cahaya dari belakang | 7,11% | 4,13% |

Pada simulasi cahaya dari belakang, ketepatan pengenalan kelas Negatif naik
dari 89,46% ke 90,94%, Netral dari 45,86% ke 64,38%, dan Positif dari 90,12% ke
92,05%. Pada simulasi redup merata, ketepatan Negatif turun dari 92,52% ke
90,83%. Metrik `sad` dihitung pada 436 foto dengan suara `sadness` tertinggi
dan lebih banyak daripada suara `neutral`.

Pada uji terpisah JAFFE melalui deteksi wajah dan klasifikasi backend, model
mengenali 18 dari 31 foto `sad` sebagai Negatif pada simulasi cahaya dari
belakang, naik dari 4. Pada simulasi redup merata, hasilnya naik dari 8 ke 11.
Pada pencahayaan asli, kedua model mengenali 11 foto. Di kondisi cahaya dari
belakang, skor satu foto beralih dari Netral 49,53% ke Negatif 65,43%.
Foto JAFFE menunjukkan ekspresi yang diperagakan.
[Dataset JAFFE](https://doi.org/10.5281/zenodo.14974867)

Jalankan dari folder `backend` untuk menghasilkan checkpoint kandidat.

```powershell
$archive = Join-Path $env:TEMP 'fer2013-csv.zip'
$annotations = Join-Path $env:TEMP 'fer2013new.csv'
$candidate = Join-Path $env:TEMP 'facial_expression_candidate.safetensors'
curl.exe -fL -o $archive https://www.kaggle.com/api/v1/datasets/download/deadskull7/fer2013
curl.exe -fL -o $annotations https://raw.githubusercontent.com/microsoft/FERPlus/master/fer2013new.csv
.\venv\Scripts\python.exe train_facial_expression.py $archive $annotations --output $candidate
```

Checkpoint bawaan berada di `checkpoints/facial_expression_sentiment.safetensors`.
Opsi `--baseline` menerima checkpoint pembanding. Secara default, skrip memakai
checkpoint bawaan. Backend Windows membaca checkpoint saat memuat model.
Bangun ulang image backend untuk membawa bobot baru ke Docker.
[Arsip CSV FER2013](https://www.kaggle.com/datasets/deadskull7/fer2013)

## Pipeline

Teks dibersihkan dari URL, email, dan spasi berlebih. Kata negasi seperti
`tidak` dipertahankan saat model memprediksi sentimen dan kategori. Label
sumber dari dataset tetap dipakai ketika tersedia.
