# Analisis Bibliometrik & PageRank (Docker)

Dua aplikasi web Streamlit yang dijalankan dengan Docker Compose di belakang satu nginx, port **9010**:

| Alamat | Aplikasi |
|---|---|
| `http://<ip-server>:9010/bibliography/` | Analisis bibliometrik: pencarian artikel (Scopus) + analisis kositasi |
| `http://<ip-server>:9010/pagerank/` | Web crawler & PageRank |
| `http://<ip-server>:9010/kositasi/` | Tampilan kositasi layar penuh |

## Kebutuhan

- Docker Engine + Docker Compose v2 (perintah `docker compose`)
- Port **9010** belum dipakai aplikasi lain
- Server bisa mengakses internet (untuk build image dan untuk fitur pencarian)

## Deploy pertama kali

```bash
git clone https://github.com/shovyaa/ppw-bibliometriks-pagerank.git
cd ppw-bibliometriks-pagerank

# Opsional: API key untuk fitur pencarian artikel baru.
# Tanpa file ini aplikasi tetap jalan dan menampilkan hasil analisis yang sudah ada.
cp .env.example .env
nano .env        # isi SCOPUS_API_KEY dan OPENALEX_EMAIL

docker compose up -d --build
```

Build pertama memakan waktu beberapa menit (mengunduh image Python dan library).

## Cek apakah berjalan

```bash
docker compose ps                                          # 3 container berstatus "running"
curl -I http://localhost:9010/bibliography/                # HTTP 200
curl -I http://localhost:9010/pagerank/                    # HTTP 200
```

## Memperbarui ke versi terbaru

```bash
cd ppw-bibliometriks-pagerank
git pull
docker compose up -d --build
```

File `.env` dan hasil pencarian di server tidak hilang saat memperbarui.

## Perintah lain

| Keperluan | Perintah |
|---|---|
| Melihat log | `docker compose logs -f` |
| Restart | `docker compose restart` |
| Menghentikan | `docker compose down` |

Container memakai `restart: unless-stopped`, jadi otomatis menyala lagi setelah server reboot.

## Catatan

- Port **9010** adalah port yang ditetapkan untuk project ini; jangan diganti.
- **Pencarian ke Scopus/ScienceDirect** butuh API key Elsevier di `.env`.
  ScienceDirect hanya bisa diakses dari jaringan kampus yang berlangganan.
- Hasil pencarian dan analisis disimpan di `bibliography/Code/1_skrip_python/hasil_slr/`.
