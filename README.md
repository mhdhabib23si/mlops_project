# Feedback Analytics · PCRSURVEI

Website admin untuk analisis umpan balik mahasiswa Politeknik Caltex Riau, mengikuti spesifikasi tampilan di `TAMPILAN.docx`.

## Struktur folder

```
feedback-analytics/
├── public/images/          # aset publik (foto kampus)
├── src/
│   ├── components/
│   │   ├── charts/         # donut, bar, tren
│   │   ├── data/           # modal unggah & drawer detail
│   │   ├── layout/         # sidebar & shell
│   │   └── ui/             # ikon, filter, badge
│   ├── context/            # auth, filter, job pemrosesan
│   ├── data/               # taksonomi filter, bukan data umpan balik
│   ├── lib/                # format angka & API client
│   ├── pages/              # login, dashboard, data, proses
│   ├── styles/             # desain sistem
│   └── types/
├── backend/                # Python API backend
│   ├── main.py            # FastAPI server
│   ├── storage.py         # persistensi SQLite
│   ├── preprocessing.py  # Text preprocessing
│   ├── sentiment_model.py # RoBERTa Indonesia untuk sentimen
│   ├── category_model.py  # mDeBERTa untuk kategori layanan
│   ├── facial_expression_model.py # ViT untuk ekspresi wajah
│   └── requirements.txt   # Python dependencies
├── package.json
└── README.md
```

## Menjalankan

### Menjalankan dengan Docker

Untuk RTX 4070 SUPER 12 GB, aktifkan backend CUDA dengan Docker Desktop yang
menggunakan WSL 2.

```powershell
docker compose -f compose.yaml -f compose.gpu.yaml up --build
```

Untuk menjalankan backend dengan CPU, gunakan konfigurasi standar.

```bash
docker compose up --build
```

- Frontend: http://localhost:8081
- Backend API: http://localhost:8001
- Dokumentasi API: http://localhost:8001/docs

Hentikan stack:

```bash
docker compose down
```

Data hasil impor disimpan pada volume Docker `feedback-data`, sehingga tetap ada
setelah container dimulai ulang. Untuk instalasi lokal, database bawaan berada di
`backend/feedback.sqlite3`; atur `FEEDBACK_DB_PATH` untuk mengganti lokasinya.

Volume `feedback-data` berisi database komentar asli. `docker compose down` tidak
menghapus volume tersebut; jangan gunakan `docker compose down -v` kecuali memang
ingin menghapus database dan cache model.

Jika ingin memakai token Hugging Face, buat file `.env` di folder project:

```env
HF_TOKEN=token_anda
```

### Chatbot admin di LM Studio / Bionic

Gunakan Qwen2.5-7B-Instruct versi GGUF `Q4_K_M` dengan konteks 4.096 token.
Bobotnya sekitar 4,68 GB dan pengaturan ini menyisakan ruang untuk cache konteks
serta model backend di VRAM 12 GB. Unduh varian `Q4_K_M` dari
[repositori model LM Studio](https://huggingface.co/lmstudio-community/Qwen2.5-7B-Instruct-GGUF).

Aktifkan server lokal pada port 1234 dan gunakan ID API `qwen2.5-7b-instruct`.
Jika `lms` tersedia, jalankan perintah berikut setelah model diunduh.

```powershell
lms ls
lms load qwen2.5-7b-instruct --identifier qwen2.5-7b-instruct --context-length 4096 --gpu max
lms server start --port 1234 --bind 127.0.0.1
```

Jika CLI menawarkan beberapa model, pilih `qwen2.5-7b-instruct` (4,36 GiB).
Jika ID API berbeda, set `LM_STUDIO_MODEL` di `.env` root untuk Docker atau di
`backend/.env` untuk Python lokal. Compose menghubungi server melalui
`http://host.docker.internal:1234/v1`. Python lokal menggunakan
`http://localhost:1234/v1`.

### Alur umpan balik pengguna dan chatbot admin

Pengguna umum wajib mengambil foto melalui kamera sebelum dapat mengirim umpan balik. Foto
digabungkan dengan frame twibbon PCRSURVEI berasio 4:3, lalu dikirim sementara ke backend
untuk analisis ekspresi wajah. Komentar dianalisis untuk sentimen teks dan kategori layanan.
Foto tidak disimpan permanen. Pengguna tidak menggunakan chatbot; chatbot analisis hanya
tersedia di area admin. Hasil analisis dari form publik saat ini hanya ditampilkan dan belum
disimpan sebagai data umpan balik.

Twibbon `public/images/pcr-survei-twibbon.png` ditampilkan di atas pratinjau kamera dan
digabungkan ke foto saat diambil; bagian tengah transparan agar wajah terlihat. Foto
ditampilkan bersama label ekspresi Negatif, Netral, atau Positif.
Setelah **Analisis Umpan Balik**, browser menyesuaikan ekspresi pada pratinjau dengan
sentimen teks dan menambahkan efek transparan sehingga latar foto masih terlihat.
Tombol **Lihat Foto Asli** mengembalikan foto bertwibbon tanpa efek ekspresi. Browser
membuat pratinjau dengan MediaPipe Face Landmarker, Canvas, dan CSS.
Bobot Face Landmarker disajikan dari `public/models/face_landmarker.task` dengan
lisensi [Apache 2.0](public/models/LICENSE.txt).
[MediaPipe Face Landmarker](https://huggingface.co/litert-community/MediaPipe-FaceLandmarker)

### 1. Install Frontend Dependencies

```bash
npm install
```

### 2. Setup Backend Python di Windows dengan CUDA

```powershell
cd backend
py -3.12 -m venv venv
.\venv\Scripts\python.exe -m pip install torch==2.6.0+cu124 --index-url https://download.pytorch.org/whl/cu124
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -c "import torch; print(torch.version.cuda, torch.cuda.is_available())"
```

CUDA siap jika perintah terakhir menampilkan `12.4 True`. Lihat
[setup backend](backend/README.md) untuk konfigurasi CPU dan model.

### 3. Start Backend Server

**Windows:**
```bash
cd backend
start.bat
```

**Linux/Mac:**
```bash
cd backend
chmod +x start.sh
./start.sh
```

Atau langsung:
```bash
cd backend
venv\Scripts\python main.py  # Windows
# venv/bin/python main.py  # Linux/Mac
```

Backend akan berjalan di: http://localhost:8000

### 4. Start Frontend Server

```bash
npm run dev
```

Buka `http://localhost:5173`.

Login administrator masih memakai kredensial pengembangan yang ditetapkan pada frontend;
ganti dengan autentikasi backend sebelum deployment produksi.

## Halaman

- Chatbot publik: `/user/ef99d130-afc1-475d-9fd3-0120f69f6bdd` (tanpa login; foto kamera diambil sebelum chat dimulai)
- Login administrator: `/admin/login/4fd4f326-2efa-489e-96f5-ba824cb6ed0f`
- Dashboard admin: `/admin/dashboard/8984f7d0-62ed-47a4-b501-51bdb17cf452`
- Data umpan balik: `/admin/data/69626d18-f31e-46bf-9520-f28ab8a3fe23`
- Proses data: `/admin/proses/08997c15-cd26-41bc-8d96-aa18bad3b5a0`
- Chatbot admin: `/admin/chatbot/d38228c1-843a-4f1c-b7d0-df9e70009315`
- UUID rute bersifat tetap per halaman dan didefinisikan di `src/lib/routes.ts`. URL lama tetap diarahkan ke URL baru.
- Middleware frontend mengarahkan UUID yang tidak valid ke URL resmi halaman; area admin tetap memerlukan login.
- Dashboard (KPI, grafik, insight, komentar terbaru dari data SQLite)
- Data umpan balik (cari, filter, pagination, detail, unggah)
- Proses data (antrean, validasi, progres, selesai, gagal)

## Pipeline ML

Label sentimen/kategori dari dataset dipertahankan jika tersedia; model hanya
memprediksi label yang tidak disertakan.

| Tugas | Model bawaan |
| --- | --- |
| Sentimen teks | `w11wo/indonesian-roberta-base-sentiment-classifier`, dilatih untuk sentimen bahasa Indonesia |
| Kategori layanan | `MoritzLaurer/mDeBERTa-v3-base-mnli-xnli`, memilih satu dari tujuh kategori dengan zero-shot NLI |
| Ekspresi wajah | ViT `dima806/facial_emotions_image_detection` dengan lapisan tiga kelas Negatif, Netral, dan Positif yang dilatih dengan anotasi FER+ |
| Chatbot admin | `Qwen2.5-7B-Instruct Q4_K_M` melalui LM Studio / Bionic |

Ketiga model backend dimuat saat pertama dibutuhkan dan memakai CUDA jika
tersedia. Cek status dan perangkat masing-masing di `GET /health`. Model teks
memakai FP16 di CUDA dan FP32 di CPU. Prediksi sentimen dan kategori masih
perlu divalidasi terhadap komentar PCR yang sudah diperiksa oleh manusia.

### Backend API Endpoints

- `GET /` - API info
- `GET /health` - Health check
- `POST /api/analyze` - Analisis satu komentar
- `POST /api/upload` - Upload dan validasi file
- `POST /api/batch` - Analisis dan penyimpanan dataset ke SQLite
- `GET /api/stats` - Statistik dari dataset yang tersimpan
- `GET /api/comments` - Data komentar dengan pagination dan filter

API Documentation: http://localhost:8000/docs

## Notes

- Dashboard dan chatbot statistik hanya menggunakan hasil impor yang tersimpan; sebelum impor, tampilan data kosong.
- File CSV/Excel memerlukan kolom komentar dan tahun (nama kolom tidak peka kapitalisasi, termasuk `komentar`/`tahun`). Label `label_sentimen` dan `kategori_layanan` yang tersedia dipertahankan, bersama metadata metode dan status verifikasinya; label tersebut tidak diklasifikasikan ulang.
- Mengimpor file dengan isi yang sama tidak menggandakan record.
- Data komentar bersifat sensitif dan disimpan pada SQLite lokal; lindungi file database serta volume backup.
- API data belum memiliki autentikasi backend. Jangan mengekspos backend ke jaringan publik sebelum autentikasi server diterapkan.
