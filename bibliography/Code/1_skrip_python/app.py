import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

FOLDER = Path(__file__).resolve().parent
HASIL = FOLDER / "hasil_slr"
KOSITASI = HASIL / "kositasi"


# ================= BANTUAN =================
def baca_csv(path):
    """Membaca CSV hasil skrip (UTF-8 dengan BOM). Mengembalikan None jika belum ada."""
    if not path.exists():
        return None
    return pd.read_csv(path, encoding="utf-8-sig")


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


def tombol_unduh(path, label):
    if path.exists():
        st.download_button(label, path.read_bytes(), file_name=path.name)


# ================= TAMPILAN =================
st.set_page_config(page_title="Bibliography SLR", layout="wide")
st.title("Bibliography — Systematic Literature Review")

menu = st.sidebar.radio(
    "Menu",
    ["Hasil Pencarian", "Analisis Kositasi", "Jalankan Pencarian"],
)


# ================= HASIL PENCARIAN =================
if menu == "Hasil Pencarian":
    df = baca_csv(HASIL / "hasil_gabungan.csv")

    if df is None:
        st.info("Belum ada hasil. Buka menu **Jalankan Pencarian** terlebih dahulu.")
        st.stop()

    kosong = baca_csv(HASIL / "abstrak_kosong.csv")

    m1, m2, m3 = st.columns(3)
    m1.metric("Jumlah artikel", len(df))
    m2.metric("Tanpa abstrak", 0 if kosong is None else len(kosong))
    m3.metric("Rentang tahun", f"{int(df['year'].min())}–{int(df['year'].max())}"
              if df["year"].notna().any() else "-")

    st.subheader("Jumlah Artikel per Tahun")
    st.bar_chart(df["year"].dropna().astype(int).value_counts().sort_index())

    st.subheader("Daftar Artikel")
    cari = st.text_input("Cari judul / penulis")
    tampil = df[["title", "authors", "year", "journal", "doi", "source"]]
    if cari:
        cocok = (
            df["title"].fillna("").str.contains(cari, case=False, regex=False)
            | df["authors"].fillna("").str.contains(cari, case=False, regex=False)
        )
        tampil = tampil[cocok]
    st.dataframe(tampil, hide_index=True)

    log = baca_csv(HASIL / "log_pencarian.csv")
    if log is not None:
        st.subheader("Log Pencarian (untuk PRISMA)")
        st.dataframe(log, hide_index=True)

    st.subheader("Unduh File")
    c1, c2, c3 = st.columns(3)
    with c1:
        tombol_unduh(HASIL / "hasil_rayyan.ris", "hasil_rayyan.ris (Rayyan)")
    with c2:
        tombol_unduh(HASIL / "hasil_gabungan.csv", "hasil_gabungan.csv")
    with c3:
        tombol_unduh(HASIL / "abstrak_kosong.csv", "abstrak_kosong.csv")


# ================= ANALISIS KOSITASI =================
elif menu == "Analisis Kositasi":
    html = KOSITASI / "tampilan_kositasi.html"

    if not html.exists():
        st.info("Belum ada analisis kositasi. Jalankan langkah 2 di menu **Jalankan Pencarian**.")
        st.stop()

    st.iframe(html.read_text(encoding="utf-8"), height=900)

    st.subheader("Referensi Paling Sering Dikutip")
    ref = baca_csv(KOSITASI / "referensi_unik.csv")
    if ref is not None:
        st.dataframe(ref.head(50), hide_index=True)

    st.subheader("Unduh File Jaringan (Gephi / VOSviewer)")
    kolom = st.columns(3)
    for k, nama in zip(kolom, ["kositasi", "sitasi", "kopling"]):
        with k:
            tombol_unduh(KOSITASI / f"jaringan_{nama}.gexf", f"jaringan_{nama}.gexf")


# ================= JALANKAN PENCARIAN =================
else:
    st.caption("API key dibaca dari file `.env` (lihat `.env.example`). "
               "Kueri diatur di file `kueri.py`.")

    with st.expander("Lihat kueri.py"):
        st.code((FOLDER / "kueri.py").read_text(encoding="utf-8"), language="python")

    email = os.getenv("OPENALEX_EMAIL", "")

    # ---------- Langkah 1 ----------
    st.subheader("1. Cari Artikel (Scopus / WoS / ScienceDirect)")

    sumber = st.multiselect(
        "Database",
        ["scopus", "wos", "sciencedirect"],
        default=["scopus", "sciencedirect"],
    )
    lengkapi = st.checkbox("Lengkapi abstrak dari OpenAlex & Semantic Scholar", value=True)

    if not os.getenv("SCOPUS_API_KEY"):
        st.warning("SCOPUS_API_KEY belum diisi di `.env`; Scopus & ScienceDirect akan gagal.")

    if st.button("Mulai Pencarian", disabled=not sumber):
        argumen = ["slr_fetch.py", "--sources", *sumber,
                   "--config", "kueri.py", "--out", "hasil_slr"]
        if email:
            argumen += ["--email", email]
        if not lengkapi:
            argumen.append("--no-enrich")

        with st.spinner("Sedang mencari artikel..."):
            kode = jalankan_skrip(argumen)
        if kode == 0:
            st.success("Pencarian selesai. Lihat menu **Hasil Pencarian**.")
        else:
            st.error(f"Skrip berhenti dengan kode {kode}.")

    # ---------- Langkah 2 ----------
    st.subheader("2. Analisis Referensi & Kositasi")

    c1, c2, c3 = st.columns(3)
    min_sitasi = c1.number_input("Min. sitasi", 1, 20, 2)
    top_ref = c2.number_input("Top referensi", 10, 500, 120)
    min_kositasi = c3.number_input("Min. kositasi", 1, 20, 2)

    if st.button("Mulai Analisis Kositasi"):
        if not (HASIL / "hasil_gabungan.csv").exists():
            st.error("Jalankan langkah 1 terlebih dahulu.")
            st.stop()

        argumen = ["referensi_kositasi.py",
                   "--min-sitasi", str(min_sitasi),
                   "--top-ref", str(top_ref),
                   "--min-kositasi", str(min_kositasi)]
        if email:
            argumen += ["--email", email]

        with st.spinner("Sedang menganalisis referensi..."):
            kode = jalankan_skrip(argumen)
        if kode == 0:
            st.success("Analisis selesai. Lihat menu **Analisis Kositasi**.")
        else:
            st.error(f"Skrip berhenti dengan kode {kode}.")
