#!/usr/bin/env python3
"""Unduh PDF open-access dari DOI pada hasil_gabungan.csv."""

import argparse
import csv
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

try:
    import requests
except ImportError:
    sys.exit("Modul 'requests' belum terpasang. Jalankan: pip install requests")


OPENALEX_URL = "https://api.openalex.org/works"
SCRIPT_DIR = Path(__file__).resolve().parent
INPUT_DEFAULT = SCRIPT_DIR / "hasil_slr" / "hasil_gabungan.csv"
OUTPUT_DEFAULT = SCRIPT_DIR / "pdf_referensi"
REPORT_FIELDS = [
    "source", "title", "authors", "year", "journal", "doi", "pdf_url", "status",
]


def parse_args():
    parser = argparse.ArgumentParser(
        description="Unduh PDF open-access dari DOI di hasil_gabungan.csv."
    )
    parser.add_argument(
        "--input", type=Path, default=INPUT_DEFAULT,
        help="Path CSV hasil gabungan (default: hasil_slr/hasil_gabungan.csv).",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=OUTPUT_DEFAULT,
        help="Folder utama hasil (default: pdf_referensi di samping skrip).",
    )
    parser.add_argument(
        "--email", default="",
        help="Email opsional untuk permintaan OpenAlex.",
    )
    return parser.parse_args()


def normalize_doi(value):
    doi = (value or "").strip()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi, flags=re.IGNORECASE)
    doi = re.sub(r"^doi:\s*", "", doi, flags=re.IGNORECASE)
    return doi.strip().lower()


def find_pdf_urls(session, doi, email):
    params = {
        "filter": f"doi:{doi}",
        "per-page": 1,
        "select": "doi,best_oa_location,locations",
    }
    if email:
        params["mailto"] = email

    response = session.get(OPENALEX_URL, params=params, timeout=(15, 30))
    response.raise_for_status()
    results = response.json().get("results", [])
    if not results:
        return []

    work = results[0]
    locations = [work.get("best_oa_location")] + (work.get("locations") or [])
    urls = []
    for location in locations:
        if not location:
            continue
        pdf_url = location.get("pdf_url")
        if pdf_url and pdf_url not in urls:
            urls.append(pdf_url)
    return urls


def safe_filename(value, max_length=100):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value or "")
    name = re.sub(r"\s+", " ", name).strip(" .")
    return (name[:max_length].rstrip(" .") or "referensi")


def download_pdf(session, url, destination):
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL PDF tidak valid")

    temporary_path = destination.with_suffix(".part")
    try:
        with session.get(url, stream=True, timeout=(15, 60)) as response:
            response.raise_for_status()
            first_chunk = b""
            with temporary_path.open("wb") as file:
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    if not chunk:
                        continue
                    if not first_chunk:
                        first_chunk = chunk
                        if not first_chunk.lstrip().startswith(b"%PDF-"):
                            raise ValueError("Respons bukan file PDF")
                    file.write(chunk)
            if not first_chunk:
                raise ValueError("File PDF kosong")
        temporary_path.replace(destination)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def write_report(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=REPORT_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def main():
    args = parse_args()
    input_path = args.input.expanduser().resolve()
    output_dir = args.output_dir.expanduser().resolve()
    success_dir = output_dir / "referensi_terunduh"
    failed_dir = output_dir / "referensi_tidak_terunduh"

    if not input_path.is_file():
        sys.exit(f"File input tidak ditemukan: {input_path}")

    success_dir.mkdir(parents=True, exist_ok=True)
    failed_dir.mkdir(parents=True, exist_ok=True)

    with input_path.open("r", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if not reader.fieldnames or "doi" not in {
            field.strip().lower() for field in reader.fieldnames if field
        }:
            sys.exit("CSV harus memiliki kolom 'doi'.")
        records = list(reader)

    downloaded = []
    failed = []
    with requests.Session() as session:
        session.headers.update({"User-Agent": "SLR-PDF-Downloader/1.0"})
        for index, record in enumerate(records, start=1):
            normalized = {key.strip().lower(): value for key, value in record.items()
                          if key}
            doi = normalize_doi(normalized.get("doi"))
            report = {
                "source": normalized.get("source", ""),
                "title": normalized.get("title", ""),
                "authors": normalized.get("authors", ""),
                "year": normalized.get("year", ""),
                "journal": normalized.get("journal", ""),
                "doi": doi,
                "pdf_url": "",
                "status": "",
            }

            try:
                if not doi:
                    raise ValueError("DOI tidak tersedia")

                pdf_urls = find_pdf_urls(session, doi, args.email)
                if not pdf_urls:
                    raise ValueError("PDF open-access tidak ditemukan di OpenAlex")

                safe_title = safe_filename(report["title"])
                filename = f"{index:04d}_{safe_title}.pdf"
                destination = success_dir / filename
                last_error = None
                for pdf_url in pdf_urls:
                    report["pdf_url"] = pdf_url
                    try:
                        download_pdf(session, pdf_url, destination)
                        last_error = None
                        break
                    except (requests.RequestException, ValueError) as error:
                        last_error = error
                if last_error is not None:
                    raise ValueError(f"Gagal mengunduh PDF: {last_error}")

                report["status"] = f"Berhasil: {filename}"
                downloaded.append(report)
                print(f"[OK] {report['title'] or doi}")
            except (requests.RequestException, ValueError) as error:
                report["status"] = str(error)
                failed.append(report)
                print(f"[GAGAL] {report['title'] or doi or '(tanpa DOI)'}: {error}")
            time.sleep(0.1)

    write_report(success_dir / "daftar_referensi_terunduh.csv", downloaded)
    write_report(failed_dir / "daftar_referensi_tidak_terunduh.csv", failed)
    print(
        f"\nSelesai: {len(downloaded)} PDF berhasil, {len(failed)} gagal.\n"
        f"Berhasil: {success_dir}\n"
        f"Gagal: {failed_dir}"
    )


if __name__ == "__main__":
    main()
