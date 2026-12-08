import json
import os
import re
import runpy
import subprocess
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

FOLDER = Path(__file__).resolve().parent
HASIL = FOLDER / "hasil_slr"
KOSITASI = HASIL / "kositasi"
KUERI_PENGGUNA = HASIL / "kueri_pengguna.json"

# Alamat versi HTML layar penuh (disajikan nginx, lihat nginx/nginx.conf)
URL_HTML_PENUH = "/kositasi/"


# ================= BANTUAN =================
def kueri_bawaan():
    """Membaca kueri dari kueri.py sebagai nilai awal."""
    ns = runpy.run_path(str(FOLDER / "kueri.py"))
    sd = ns.get("SCIENCEDIRECT", [])
    if isinstance(sd, dict):
        sd = [sd]
    return {
        "tahun_mulai": int(ns.get("TAHUN_MULAI", 2021)),
        "tahun_akhir": int(ns.get("TAHUN_AKHIR", 2026)),
        "scopus": ns.get("SCOPUS", ""),
        "wos": ns.get("WOS", ""),
        "sciencedirect": sd,
    }


SINTAKS_WOS = re.compile(r"\b(TS|TI|AB|AK|AU|PY|SO|DO)\s*=", re.IGNORECASE)
SINTAKS_SCOPUS = re.compile(r"\b(TITLE-ABS-KEY|TITLE|ABS|KEY|AUTHKEY|DOCTYPE|PUBYEAR|LANGUAGE)\s*\(",
                            re.IGNORECASE)
OPERATOR = re.compile(r"\b(AND|OR|NOT)\b")


def cek_kueri(kueri, sumber):
    """Memeriksa kesalahan umum sebelum kueri dikirim ke API. Mengembalikan daftar masalah."""
    masalah = []
    if kueri["tahun_mulai"] > kueri["tahun_akhir"]:
        masalah.append("Tahun mulai tidak boleh lebih besar dari tahun akhir.")

    if "scopus" in sumber:
        q = kueri["scopus"]
        if not q:
            masalah.append("Kueri Scopus kosong.")
        elif SINTAKS_WOS.search(q):
            masalah.append("Kueri Scopus memakai sintaks Web of Science (mis. `TS=`). "
                           "Untuk Scopus gunakan `TITLE-ABS-KEY(...)`.")
        if q.count("(") != q.count(")"):
            masalah.append("Jumlah kurung buka dan tutup pada kueri Scopus tidak sama.")

    if "wos" in sumber:
        q = kueri["wos"]
        if not q:
            masalah.append("Kueri Web of Science kosong.")
        elif SINTAKS_SCOPUS.search(q):
            masalah.append("Kueri Web of Science memakai sintaks Scopus (mis. `TITLE-ABS-KEY(`). "
                           "Untuk WoS gunakan `TS=(...)`.")
        if q.count("(") != q.count(")"):
            masalah.append("Jumlah kurung buka dan tutup pada kueri Web of Science tidak sama.")

    if "sciencedirect" in sumber:
        if not kueri["sciencedirect"]:
            masalah.append("Kueri ScienceDirect kosong.")
        for i, baris in enumerate(kueri["sciencedirect"], 1):
            for kolom, isi in baris.items():
                nama = f"ScienceDirect baris {i} kolom `{kolom}`"
                if len(isi) > 250:
                    masalah.append(f"{nama} lebih dari 250 karakter ({len(isi)}).")
                if len(OPERATOR.findall(isi)) > 8:
                    masalah.append(f"{nama} memakai lebih dari 8 operator AND/OR/NOT.")
                if "*" in isi:
                    masalah.append(f"{nama} memakai wildcard `*` yang tidak didukung.")
    return masalah


def jalankan_skrip(argumen):
    """Menjalankan skrip Python dan menampilkan log-nya secara langsung."""
    tempat_log = st.empty()
    baris = []

    proses = subprocess.Popen(
        [sys.executable, "-u", *argumen],
        cwd=FOLDER,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    for line in proses.stdout:
        baris.append(line.rstrip())
        tempat_log.code("\n".join(baris[-200:]), language="text")

    proses.wait()
    return proses.returncode


def langkah(judul, argumen):
    """Menjalankan satu skrip di dalam kotak status. Mengembalikan True jika berhasil."""
    with st.status(f"{judul}...", expanded=True) as status:
        kode = jalankan_skrip(argumen)
        if kode == 0:
            status.update(label=f"{judul}: selesai", state="complete", expanded=False)
            return True
        status.update(label=f"{judul}: gagal (kode {kode})", state="error", expanded=True)
        return False


def tombol_unduh(path, label):
    if path.exists():
        st.download_button(label, path.read_bytes(), file_name=path.name,
                           icon=":material/download:")


# ================= TAMPILAN =================
st.set_page_config(page_title="Analisis bibliometrik", layout="wide")
st.title("Analisis bibliometrik artikel ilmiah")
st.caption("Cari artikel di database ilmiah, lalu lihat jaringan referensinya "
           "(kositasi, sitasi, dan kopling bibliografis) di bagian bawah.")

email = os.getenv("OPENALEX_EMAIL", "")
bawaan = kueri_bawaan()


# ================= 1. PENCARIAN =================
st.header("1. Pencarian artikel", divider="gray")

mode = st.segmented_control(
    "Kueri yang dipakai",
    ["Kueri bawaan (kueri.py)", "Kueri sendiri"],
    default="Kueri bawaan (kueri.py)",
    required=True,
)

if mode == "Kueri bawaan (kueri.py)":
    st.caption(f"Tahun {bawaan['tahun_mulai']}–{bawaan['tahun_akhir']}")
    with st.expander("Lihat kueri bawaan"):
        st.markdown("**Scopus**")
        st.code(bawaan["scopus"], language="text", wrap_lines=True)
        st.markdown("**Web of Science**")
        st.code(bawaan["wos"], language="text", wrap_lines=True)
        st.markdown("**ScienceDirect**")
        st.dataframe(pd.DataFrame(bawaan["sciencedirect"]), hide_index=True)
    kueri = bawaan
else:
    st.caption("Isian awal diambil dari kueri bawaan; ubah sesuai kebutuhan. "
               "File `kueri.py` tidak diubah.")
    c1, c2 = st.columns(2)
    tahun_mulai = c1.number_input("Tahun mulai", 1950, 2100, bawaan["tahun_mulai"])
    tahun_akhir = c2.number_input("Tahun akhir", 1950, 2100, bawaan["tahun_akhir"])
    scopus = st.text_area("Kueri Scopus", bawaan["scopus"], height=150,
                          help="Sintaks Scopus Advanced Search, mis. TITLE-ABS-KEY(...)")
    wos = st.text_area("Kueri Web of Science", bawaan["wos"], height=150,
                       help="Sintaks WoS, mis. TS=(...)")
    st.markdown("**Kueri ScienceDirect**")
    st.caption("Satu baris = satu pencarian. `title` = kata di judul, `qs` = kata di isi. "
               "Masing-masing maks 250 karakter dan 8 operator Boolean.")
    sd = st.data_editor(
        pd.DataFrame(bawaan["sciencedirect"], columns=["title", "qs"]),
        num_rows="dynamic",
        hide_index=True,
        column_config={
            "title": st.column_config.TextColumn("title (judul)", width="large"),
            "qs": st.column_config.TextColumn("qs (isi)", width="large"),
        },
    )
    kueri = {
        "tahun_mulai": int(tahun_mulai),
        "tahun_akhir": int(tahun_akhir),
        "scopus": scopus.strip(),
        "wos": wos.strip(),
        "sciencedirect": [
            {k: str(v).strip() for k, v in baris.items() if pd.notna(v) and str(v).strip()}
            for baris in sd.to_dict("records")
        ],
    }
    kueri["sciencedirect"] = [q for q in kueri["sciencedirect"] if q]

sumber = st.pills(
    "Database",
    ["scopus", "wos", "sciencedirect"],
    default=["scopus"],
    selection_mode="multi",
)
st.caption("ScienceDirect hanya bisa diakses dari jaringan kampus yang berlangganan "
           "atau dengan `SCOPUS_INSTTOKEN`; di luar itu akan gagal (HTTP 401).")
lengkapi = st.checkbox("Lengkapi abstrak dari OpenAlex & Semantic Scholar", value=True)

with st.expander("Pengaturan analisis kositasi"):
    c1, c2, c3 = st.columns(3)
    min_sitasi = c1.number_input(
        "Min. sitasi", 1, 20, 2,
        help="Referensi baru masuk peta kositasi jika dikutip minimal sekian paper korpus.")
    top_ref = c2.number_input(
        "Top referensi", 10, 500, 120,
        help="Jumlah maksimum referensi (paling sering dikutip) yang digambar di peta kositasi.")
    min_kositasi = c3.number_input(
        "Min. kositasi", 1, 20, 2,
        help="Garis antar dua referensi digambar jika dikutip bersama minimal sekian paper.")

if not os.getenv("SCOPUS_API_KEY") and {"scopus", "sciencedirect"} & set(sumber):
    st.warning("SCOPUS_API_KEY belum diisi di `.env`; Scopus & ScienceDirect akan gagal.")
if "wos" in sumber and not os.getenv("WOS_API_KEY"):
    st.warning("WOS_API_KEY belum diisi di `.env`; Web of Science akan gagal.")

with st.container(horizontal=True):
    cari = st.button("Cari & analisis", type="primary", disabled=not sumber,
                     icon=":material/search:")
    ulang = st.button("Analisis ulang saja", icon=":material/refresh:",
                      help="Hitung ulang kositasi dari hasil pencarian terakhir "
                           "(mis. setelah mengubah pengaturan analisis), tanpa mencari ulang.")
st.caption("Menjalankan pencarian akan menimpa hasil sebelumnya.")

argumen_analisis = ["referensi_kositasi.py",
                    "--min-sitasi", str(min_sitasi),
                    "--top-ref", str(top_ref),
                    "--min-kositasi", str(min_kositasi)]
if email:
    argumen_analisis += ["--email", email]

if cari:
    masalah = cek_kueri(kueri, sumber)
    if masalah:
        st.error("Kueri belum benar:\n\n" + "\n".join(f"- {m}" for m in masalah),
                 title="Pencarian dibatalkan")
    else:
        if mode == "Kueri sendiri":
            HASIL.mkdir(exist_ok=True)
            KUERI_PENGGUNA.write_text(json.dumps(kueri, indent=2, ensure_ascii=False),
                                      encoding="utf-8")
            config = str(KUERI_PENGGUNA.relative_to(FOLDER))
        else:
            config = "kueri.py"

        argumen_cari = ["slr_fetch.py", "--sources", *sumber,
                        "--config", config, "--out", "hasil_slr"]
        if email:
            argumen_cari += ["--email", email]
        if not lengkapi:
            argumen_cari.append("--no-enrich")

        if langkah("Mencari artikel", argumen_cari):
            langkah("Menganalisis referensi & kositasi", argumen_analisis)

if ulang:
    if not (HASIL / "hasil_gabungan.csv").exists():
        st.error("Belum ada hasil pencarian. Klik **Cari & analisis** terlebih dahulu.")
    else:
        langkah("Menganalisis referensi & kositasi", argumen_analisis)


# ================= 2. ANALISIS KOSITASI =================
st.header("2. Analisis kositasi", divider="gray")

html = KOSITASI / "tampilan_kositasi.html"
if not html.exists():
    st.info("Belum ada analisis kositasi. Klik **Cari & analisis** di atas.")
    st.stop()

with st.container(horizontal=True, vertical_alignment="center"):
    st.caption("Gunakan tab di dalam tampilan (Peta kositasi, Jaringan sitasi, "
               "Kopling bibliografis) untuk melihat graph.")
    st.link_button("Buka layar penuh", URL_HTML_PENUH, icon=":material/open_in_new:")

with st.expander("Penjelasan istilah (klik untuk membuka)", icon=":material/help:"):
    st.markdown("""
| Istilah | Arti |
|---|---|
| **Paper korpus** | Artikel hasil pencarian (kueri) yang dianalisis. |
| **Referensi** | Artikel yang tercantum di daftar pustaka paper korpus. |
| **Paper dengan daftar referensi** | Paper korpus yang daftar pustakanya berhasil diambil dari OpenAlex / Semantic Scholar. |
| **Total sitasi keluar** | Jumlah seluruh referensi yang dikutip semua paper korpus (referensi yang sama dihitung berkali-kali). |
| **Referensi unik** | Jumlah referensi yang berbeda setelah referensi yang sama digabung. |
| **Referensi dikutip ≥ 2×** | Referensi yang dikutip oleh minimal 2 paper korpus. Hanya referensi ini yang masuk peta kositasi. |
| **Kositasi (co-citation)** | Dua referensi yang **dikutip bersama** oleh paper yang sama. Kekuatannya = jumlah paper korpus yang mengutip keduanya. Makin besar, makin dekat topiknya. |
| **Pasangan kositasi** | Banyaknya pasangan referensi yang pernah dikutip bersama. |
| **Sitasi antar paper korpus** | Paper korpus yang mengutip paper korpus lain (sitasi langsung). |
| **Kopling bibliografis** | Dua paper korpus yang **memakai referensi yang sama**. Kekuatannya = jumlah referensi bersama. Kebalikan dari kositasi. |
| **Matriks kositasi** | Tabel silang kekuatan kositasi 15 referensi teratas. Diagonal = berapa kali referensi itu dikutip. |
| **Klaster (Louvain)** | Kelompok referensi yang sering dikutip bersama, biasanya mewakili satu aliran/tema penelitian. Warna node pada graph = klaster. |

**Membaca graph** (tab *Peta kositasi*, *Jaringan sitasi*, *Kopling bibliografis*):
node = paper/referensi, garis = hubungan, node makin besar = makin sering dikutip,
garis makin tebal = hubungan makin kuat. Gulir untuk zoom, seret untuk geser,
klik node untuk melihat detail, klik ganda untuk kembali pas layar.
""")

# html/body di file aslinya bertinggi 100%; diubah ke auto agar tinggi bingkai
# mengikuti isi tampilan.
isi = html.read_text(encoding="utf-8").replace(
    "</head>", "<style>html, body { height: auto !important; }</style></head>", 1)
st.iframe(isi, height="content", alt="Analisis referensi, jaringan sitasi, dan kositasi")

st.subheader("Unduh file jaringan (Gephi / VOSviewer)")
with st.container(horizontal=True):
    for nama in ["kositasi", "sitasi", "kopling"]:
        tombol_unduh(KOSITASI / f"jaringan_{nama}.gexf", f"jaringan_{nama}.gexf")
