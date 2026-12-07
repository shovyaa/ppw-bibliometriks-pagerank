# =============================================================================
# kueri.py — Kueri pencarian SLR (dibaca otomatis oleh slr_fetch.py)
# Tulis kueri seperti biasa: tanda kutip ganda di dalam kueri TIDAK perlu di-escape.
# Setiap baris diapit tanda kutip tunggal '...', dan baris-baris itu otomatis tersambung.
# Jangan lupa spasi di akhir baris (sebelum tanda kutip penutup) agar kata tidak menempel.
#
# Topik: Fine-tuning IndoBERT untuk Aspect-Based Sentiment Analysis (ABSA)
#        ulasan rumah sakit dengan pendekatan label powerset
#
# Struktur kueri (3 kelompok, digabung AND):
#   K1 = tugas   : aspect-based sentiment analysis / multi-label sentiment / label powerset
#   K2 = model   : IndoBERT / BERT / transformer / pre-trained language model
#   K3 = konteks : layanan kesehatan ATAU bahasa Indonesia
#   K3 sengaja digabung OR agar paper ABSA berbahasa Indonesia di domain lain
#   (e-commerce, aplikasi, hotel) dan paper ABSA kesehatan berbahasa lain sama-sama masuk.
# =============================================================================

TAHUN_MULAI = 2021   
TAHUN_AKHIR = 2026

# --- Scopus (LIMIT-TO tidak berlaku di API; pakai DOCTYPE() dan LANGUAGE()) ---
SCOPUS = (
    'TITLE-ABS-KEY(("aspect-based sentiment" OR "aspect based sentiment" '
    'OR "aspect-level sentiment" OR "aspect category sentiment" OR "multi-label sentiment" '
    'OR "multilabel sentiment" OR "label powerset") '
    'AND (IndoBERT OR BERT OR "pre-trained language model" OR "pretrained language model" '
    'OR transformer OR "fine-tuning") '
    'AND (hospital OR healthcare OR "health care" OR patient OR medical '
    'OR Indonesian OR "Bahasa Indonesia")) '
    'AND (DOCTYPE(ar) OR DOCTYPE(cp)) AND LANGUAGE(english)'
)

# --- Web of Science (TS = Topic) ---
WOS = (
    'TS=("aspect-based sentiment" OR "aspect based sentiment" OR "aspect-level sentiment" '
    'OR "aspect category sentiment" OR "multi-label sentiment" OR "multilabel sentiment" '
    'OR "label powerset") '
    'AND TS=(IndoBERT OR BERT OR "pre-trained language model" OR "pretrained language model" '
    'OR transformer OR "fine-tuning") '
    'AND TS=(hospital OR healthcare OR "health care" OR patient OR medical '
    'OR Indonesian OR "Bahasa Indonesia")'
)

# --- ScienceDirect: field "title" (judul) AND "qs" (isi lengkap), masing-masing maks 250 karakter
#     dan maks 8 operator Boolean per field. Wildcard (*) tidak didukung.
#     Dipecah menjadi 2 pencarian:
#       1) ABSA / label powerset (judul) + model & konteks kesehatan/Indonesia (isi)
#       2) IndoBERT (judul) + ABSA/multi-label/label powerset (isi)
#     Laporkan pemecahan ini di bagian Metode.
SCIENCEDIRECT = [
    {
        "title": (
            '"aspect-based sentiment" OR "aspect based sentiment" OR "aspect-level sentiment" '
            'OR "aspect category sentiment" OR "label powerset"'
        ),
        "qs": (
            '(IndoBERT OR BERT OR transformer) AND (hospital OR healthcare OR patient '
            'OR Indonesian)'
        ),
    },
    {
        "title": (
            'IndoBERT OR "Indonesian BERT"'
        ),
        "qs": (
            '"aspect-based sentiment" OR "multi-label" OR "label powerset"'
        ),
    },
]