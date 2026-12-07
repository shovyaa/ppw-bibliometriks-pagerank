#!/usr/bin/env python3
"""
referensi_kositasi.py — Ekstrak daftar referensi setiap paper hasil kueri (kueri.py),
lalu bangun jaringan sitasi, kopling bibliografis, dan KOSITASI (co-citation).

Alur:
  1. Baca hasil_slr/hasil_gabungan.csv (hasil slr_fetch.py / jalankan.py dengan kueri.py)
  2. Cari setiap paper di OpenAlex (berdasarkan DOI, atau judul jika DOI kosong)
     -> ambil daftar referensinya (referenced_works)
  3. Jika OpenAlex tidak punya daftar referensi -> cadangan: Semantic Scholar
  4. Lengkapi metadata setiap referensi (penulis pertama, tahun, judul, DOI, jumlah sitasi global)
  5. Hitung:
       - Sitasi langsung   : paper hasil kueri yang mengutip paper hasil kueri lain
       - Kopling bibliografis : dua paper hasil kueri yang berbagi referensi yang sama
       - Kositasi          : dua referensi yang DIKUTIP BERSAMA oleh paper yang sama
                             (kekuatan = jumlah paper yang mengutip keduanya)
       - Klaster kositasi  : algoritma Louvain (networkx)
  6. Simpan (folder hasil_slr/kositasi/):
       referensi_per_paper.csv   setiap baris = 1 paper -> 1 referensi
       referensi_unik.csv        referensi unik + berapa kali dikutip oleh korpus
       kositasi_pasangan.csv     pasangan referensi yang paling sering dikutip bersama
       kopling_bibliografis.csv  pasangan paper korpus + jumlah referensi bersama
       sitasi_langsung.csv       paper korpus -> paper korpus yang dikutip
       status_referensi.csv      sumber & jumlah referensi per paper (untuk dilaporkan)
       jaringan_*.gexf           untuk dibuka di Gephi / VOSviewer (via GEXF)
       tampilan_kositasi.html    tampilan interaktif (buka di browser)

Pemakaian:
  python referensi_kositasi.py --email anda@kampus.ac.id
  python referensi_kositasi.py --min-sitasi 3 --top-ref 150 --min-kositasi 2
Semua respons API disimpan di hasil_slr/kositasi/cache, jadi menjalankan ulang cepat.
"""

import argparse
import csv
import hashlib
import itertools
import json
import math
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("Modul 'requests' belum terpasang. Jalankan: pip install requests")
try:
    import networkx as nx
except ImportError:
    sys.exit("Modul 'networkx' belum terpasang. Jalankan: pip install networkx")

SCRIPT_DIR = Path(__file__).resolve().parent
OPENALEX_URL = "https://api.openalex.org/works"
S2_URL = "https://api.semanticscholar.org/graph/v1/paper"
OA_FIELDS = "id,doi,title,publication_year,authorships,primary_location,cited_by_count,referenced_works"

CACHE_DIR = None
EMAIL = ""


# ----------------------------------------------------------------------------- utilitas
def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def norm_doi(value):
    doi = (value or "").strip().lower()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
    return re.sub(r"^doi:\s*", "", doi).strip()


def norm_title(t):
    return re.sub(r"[^a-z0-9]+", "", (t or "").lower())


def short_oa(oa_id):
    return (oa_id or "").rsplit("/", 1)[-1]


def http_json(session, url, params=None, label="", pause=0.12, tries=6):
    """GET JSON dengan cache di disk dan coba ulang saat 429/5xx."""
    key = hashlib.sha1((url + json.dumps(params or {}, sort_keys=True)).encode()).hexdigest()
    path = CACHE_DIR / f"{key}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    wait = 2.0
    for attempt in range(tries):
        try:
            r = session.get(url, params=params, timeout=(15, 60))
        except requests.RequestException as e:
            log(f"  {label}: koneksi gagal ({e}); coba lagi {wait:.0f} dtk")
            time.sleep(wait)
            wait *= 2
            continue
        if r.status_code == 404:
            data = None
            break
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(wait)
            wait = min(wait * 2, 60)
            continue
        r.raise_for_status()
        data = r.json()
        break
    else:
        log(f"  {label}: menyerah setelah {tries} percobaan")
        return None
    path.write_text(json.dumps(data), encoding="utf-8")
    time.sleep(pause)
    return data


def oa_params(extra):
    p = dict(extra)
    if EMAIL:
        p["mailto"] = EMAIL
    return p


def first_author(authorships):
    if not authorships:
        return ""
    name = (authorships[0].get("author") or {}).get("display_name") or ""
    return name.split()[-1] if name else ""


def oa_meta(w):
    loc = w.get("primary_location") or {}
    src = (loc.get("source") or {}).get("display_name") or ""
    return {
        "id": short_oa(w.get("id")),
        "doi": norm_doi(w.get("doi")),
        "title": w.get("title") or "",
        "year": w.get("publication_year") or "",
        "author": first_author(w.get("authorships")),
        "venue": src,
        "cited_by_global": w.get("cited_by_count") or 0,
    }


# ----------------------------------------------------------------------------- pengambilan data
def fetch_openalex_by_doi(session, dois):
    """dict doi -> karya OpenAlex (batch 40 DOI per permintaan)."""
    found = {}
    dois = sorted(set(d for d in dois if d))
    for i in range(0, len(dois), 40):
        chunk = dois[i:i + 40]
        data = http_json(session, OPENALEX_URL, oa_params({
            "filter": "doi:" + "|".join(chunk), "per-page": 50, "select": OA_FIELDS}),
            label="OpenAlex DOI")
        for w in (data or {}).get("results", []):
            found[norm_doi(w.get("doi"))] = w
    return found


def fetch_openalex_by_title(session, title):
    data = http_json(session, OPENALEX_URL, oa_params({
        "search": title[:250], "per-page": 5, "select": OA_FIELDS}), label="OpenAlex judul")
    target = norm_title(title)
    for w in (data or {}).get("results", []):
        if norm_title(w.get("title")) == target:
            return w
    return None


def fetch_openalex_by_ids(session, ids):
    """dict W-id -> metadata (batch 50)."""
    out = {}
    ids = sorted(set(ids))
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        data = http_json(session, OPENALEX_URL, oa_params({
            "filter": "openalex:" + "|".join(chunk), "per-page": 50,
            "select": "id,doi,title,publication_year,authorships,primary_location,cited_by_count"}),
            label="OpenAlex referensi")
        for w in (data or {}).get("results", []):
            out[short_oa(w["id"])] = oa_meta(w)
        if (i // 50) % 10 == 9:
            log(f"  metadata referensi: {min(i + 50, len(ids))}/{len(ids)}")
    return out


def fetch_s2_references(session, doi, title):
    ident = f"DOI:{doi}" if doi else None
    if not ident:
        return []
    data = http_json(session, f"{S2_URL}/{ident}/references",
                     {"fields": "title,year,externalIds,authors,venue,citationCount", "limit": 1000},
                     label="Semantic Scholar", pause=1.1)
    refs = []
    for item in (data or {}).get("data", []) or []:
        p = item.get("citedPaper") or {}
        if not p.get("title"):
            continue
        ext = p.get("externalIds") or {}
        authors = p.get("authors") or []
        refs.append({
            "s2id": p.get("paperId") or "",
            "doi": norm_doi(ext.get("DOI")),
            "title": p.get("title") or "",
            "year": p.get("year") or "",
            "author": (authors[0]["name"].split()[-1] if authors and authors[0].get("name") else ""),
            "venue": p.get("venue") or "",
            "cited_by_global": p.get("citationCount") or 0,
        })
    return refs


# ----------------------------------------------------------------------------- analisis
def louvain(G, seed=42):
    if G.number_of_edges() == 0:
        return {n: i for i, n in enumerate(G.nodes)}
    comms = nx.community.louvain_communities(G, weight="weight", seed=seed)
    comms = sorted(comms, key=len, reverse=True)
    return {n: i for i, c in enumerate(comms) for n in c}


def layout(G, seed=42):
    """Spring layout untuk komponen terhubung (>= 3 simpul) dalam kotak [-1, 1];
    komponen kecil & simpul terisolasi dijajarkan di baris bawah agar tidak
    memampatkan komponen utama."""
    if G.number_of_nodes() == 0:
        return {}
    comps = sorted(nx.connected_components(G), key=len, reverse=True)
    main = set().union(*[c for c in comps if len(c) >= 3]) if comps else set()
    rest = [n for c in comps if len(c) < 3 for n in sorted(c, key=str)]
    out = {}
    if main:
        H = G.subgraph(main)
        k = 1.8 / math.sqrt(len(main))
        pos = nx.spring_layout(H, weight="weight", seed=seed, k=k, iterations=400)
        xs = [p[0] for p in pos.values()]
        ys = [p[1] for p in pos.values()]
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        s = max(max(xs) - min(xs), max(ys) - min(ys)) / 2 or 1
        out = {n: (round((p[0] - cx) / s, 4), round((p[1] - cy) / s, 4)) for n, p in pos.items()}
    per_row = max(10, int(math.sqrt(len(rest)) * 2) or 1)
    for i, n in enumerate(rest):
        r, c = divmod(i, per_row)
        out[n] = (round(-1 + 2 * c / max(per_row - 1, 1), 4), round(1.2 + 0.12 * r, 4))
    return out


def ref_label(m):
    a = m.get("author") or "?"
    return f"{a} ({m.get('year') or 'n.d.'})"


def write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


# ----------------------------------------------------------------------------- utama
def main():
    global CACHE_DIR, EMAIL
    ap = argparse.ArgumentParser(description="Ekstrak referensi & analisis kositasi korpus SLR.")
    ap.add_argument("--input", default=str(SCRIPT_DIR / "hasil_slr" / "hasil_gabungan.csv"))
    ap.add_argument("--out", default=str(SCRIPT_DIR / "hasil_slr" / "kositasi"))
    ap.add_argument("--email", default="", help="email untuk OpenAlex (polite pool)")
    ap.add_argument("--min-sitasi", type=int, default=2,
                    help="referensi minimal dikutip oleh N paper korpus agar masuk analisis kositasi")
    ap.add_argument("--top-ref", type=int, default=120,
                    help="jumlah maksimal referensi (terbanyak dikutip) pada peta kositasi")
    ap.add_argument("--min-kositasi", type=int, default=2,
                    help="ambang awal kekuatan kositasi yang ditampilkan (bisa diubah di HTML)")
    ap.add_argument("--no-s2", action="store_true", help="jangan pakai cadangan Semantic Scholar")
    args = ap.parse_args()

    EMAIL = args.email
    out = Path(args.out)
    CACHE_DIR = out / "cache"
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    inp = Path(args.input)
    if not inp.is_file():
        sys.exit(f"{inp} tidak ditemukan. Jalankan dulu jalankan.py / slr_fetch.py dengan kueri.py.")
    with inp.open(encoding="utf-8-sig", newline="") as f:
        records = list(csv.DictReader(f))
    log(f"Korpus: {len(records)} paper dari {inp.name}")

    session = requests.Session()
    session.headers["User-Agent"] = "slr-kositasi/1.0" + (f" (mailto:{EMAIL})" if EMAIL else "")

    # 1) Cocokkan korpus ke OpenAlex ---------------------------------------------------------
    by_doi = fetch_openalex_by_doi(session, [norm_doi(r.get("doi")) for r in records])
    papers = []
    for i, r in enumerate(records, 1):
        doi = norm_doi(r.get("doi"))
        w = by_doi.get(doi) if doi else None
        if w is None and r.get("title"):
            w = fetch_openalex_by_title(session, r["title"])
        p = {
            "pid": f"P{i:03d}",
            "title": r.get("title", ""),
            "authors": r.get("authors", ""),
            "year": r.get("year", ""),
            "journal": r.get("journal", ""),
            "doi": doi,
            "openalex": short_oa(w["id"]) if w else "",
            "cited_by_global": (w or {}).get("cited_by_count") or 0,
            "refs": [],          # daftar kunci referensi
            "ref_source": "",
        }
        if w and w.get("referenced_works"):
            p["refs"] = [short_oa(x) for x in w["referenced_works"]]
            p["ref_source"] = "OpenAlex"
        papers.append(p)
    log(f"OpenAlex: {sum(1 for p in papers if p['openalex'])} cocok, "
        f"{sum(1 for p in papers if p['refs'])} punya daftar referensi")

    # 2) Cadangan Semantic Scholar -----------------------------------------------------------
    meta = {}            # kunci referensi -> metadata
    s2_doi_refs = {}     # (pid) -> list ref S2
    if not args.no_s2:
        need = [p for p in papers if not p["refs"] and p["doi"]]
        if need:
            log(f"Semantic Scholar: mencari referensi untuk {len(need)} paper...")
        for p in need:
            refs = fetch_s2_references(session, p["doi"], p["title"])
            if refs:
                s2_doi_refs[p["pid"]] = refs
                p["ref_source"] = "Semantic Scholar"
        # Petakan referensi S2 ber-DOI ke ID OpenAlex agar tergabung dengan referensi lain
        s2_dois = {r["doi"] for refs in s2_doi_refs.values() for r in refs if r["doi"]}
        doi2w = fetch_openalex_by_doi(session, s2_dois) if s2_dois else {}
        for pid, refs in s2_doi_refs.items():
            p = next(x for x in papers if x["pid"] == pid)
            keys = []
            for r in refs:
                w = doi2w.get(r["doi"]) if r["doi"] else None
                if w:
                    keys.append(short_oa(w["id"]))
                else:
                    k = f"S2:{r['s2id'] or norm_title(r['title'])[:40]}"
                    meta[k] = {"id": k, **{f: r[f] for f in
                               ("doi", "title", "year", "author", "venue", "cited_by_global")}}
                    keys.append(k)
            p["refs"] = list(dict.fromkeys(keys))
        if need:
            log(f"Semantic Scholar: {len(s2_doi_refs)} paper mendapat daftar referensi")

    for p in papers:
        p["refs"] = list(dict.fromkeys(p["refs"]))
        if not p["refs"]:
            p["ref_source"] = "tidak tersedia"

    # 3) Metadata referensi ------------------------------------------------------------------
    oa_ids = {k for p in papers for k in p["refs"] if not k.startswith("S2:")}
    log(f"Mengambil metadata {len(oa_ids)} referensi unik dari OpenAlex...")
    meta.update(fetch_openalex_by_ids(session, oa_ids))
    for k in oa_ids - meta.keys():
        meta[k] = {"id": k, "doi": "", "title": "", "year": "", "author": "", "venue": "",
                   "cited_by_global": 0}

    corpus_by_oa = {p["openalex"]: p for p in papers if p["openalex"]}

    # 4) Hitung -----------------------------------------------------------------------------
    cite_count = Counter(k for p in papers for k in p["refs"])
    citing = defaultdict(list)
    for p in papers:
        for k in p["refs"]:
            citing[k].append(p["pid"])

    # Sitasi langsung antar paper korpus
    direct = [(p["pid"], corpus_by_oa[k]["pid"]) for p in papers for k in p["refs"]
              if k in corpus_by_oa and corpus_by_oa[k]["pid"] != p["pid"]]

    # Kopling bibliografis
    refsets = {p["pid"]: set(p["refs"]) for p in papers if p["refs"]}
    coupling = []
    for a, b in itertools.combinations(sorted(refsets), 2):
        shared = refsets[a] & refsets[b]
        if shared:
            coupling.append((a, b, len(shared),
                             len(shared) / math.sqrt(len(refsets[a]) * len(refsets[b]))))

    # Kositasi
    eligible = {k for k, c in cite_count.items() if c >= args.min_sitasi}
    cocit = Counter()
    for p in papers:
        rs = sorted(set(p["refs"]) & eligible)
        for a, b in itertools.combinations(rs, 2):
            cocit[(a, b)] += 1
    cocit_rows = sorted(cocit.items(), key=lambda kv: (-kv[1], kv[0]))
    log(f"Kositasi: {len(eligible)} referensi dikutip >= {args.min_sitasi}x, "
        f"{len(cocit)} pasangan dikutip bersama")

    # 5) Simpan CSV -------------------------------------------------------------------------
    pinfo = {p["pid"]: p for p in papers}
    rows = []
    for p in papers:
        for k in p["refs"]:
            m = meta.get(k, {})
            rows.append({"paper_id": p["pid"], "paper_judul": p["title"], "paper_tahun": p["year"],
                         "paper_doi": p["doi"], "ref_id": k, "ref_penulis": m.get("author", ""),
                         "ref_tahun": m.get("year", ""), "ref_judul": m.get("title", ""),
                         "ref_doi": m.get("doi", ""), "ref_sumber": m.get("venue", ""),
                         "ref_ada_di_korpus": "ya" if k in corpus_by_oa else ""})
    write_csv(out / "referensi_per_paper.csv", rows, list(rows[0].keys()) if rows else ["paper_id"])

    uniq = sorted(cite_count, key=lambda k: (-cite_count[k], str(meta.get(k, {}).get("year"))))
    write_csv(out / "referensi_unik.csv", [{
        "ref_id": k, "dikutip_oleh_korpus": cite_count[k], "penulis": meta[k]["author"],
        "tahun": meta[k]["year"], "judul": meta[k]["title"], "doi": meta[k]["doi"],
        "sumber": meta[k]["venue"], "sitasi_global": meta[k]["cited_by_global"],
        "dikutip_oleh": "; ".join(citing[k])} for k in uniq],
        ["ref_id", "dikutip_oleh_korpus", "penulis", "tahun", "judul", "doi", "sumber",
         "sitasi_global", "dikutip_oleh"])

    def cosine(a, b, c):
        return round(c / math.sqrt(cite_count[a] * cite_count[b]), 4)

    write_csv(out / "kositasi_pasangan.csv", [{
        "ref_a": ref_label(meta[a]), "judul_a": meta[a]["title"], "doi_a": meta[a]["doi"],
        "ref_b": ref_label(meta[b]), "judul_b": meta[b]["title"], "doi_b": meta[b]["doi"],
        "kositasi": c, "kekuatan_cosine": cosine(a, b, c),
        "dikutip_bersama_oleh": "; ".join(sorted(set(citing[a]) & set(citing[b])))}
        for (a, b), c in cocit_rows],
        ["ref_a", "judul_a", "doi_a", "ref_b", "judul_b", "doi_b", "kositasi",
         "kekuatan_cosine", "dikutip_bersama_oleh"])

    write_csv(out / "kopling_bibliografis.csv", [{
        "paper_a": a, "judul_a": pinfo[a]["title"], "paper_b": b, "judul_b": pinfo[b]["title"],
        "referensi_bersama": n, "kekuatan_cosine": round(s, 4)}
        for a, b, n, s in sorted(coupling, key=lambda x: -x[2])],
        ["paper_a", "judul_a", "paper_b", "judul_b", "referensi_bersama", "kekuatan_cosine"])

    write_csv(out / "sitasi_langsung.csv", [{
        "pengutip": a, "judul_pengutip": pinfo[a]["title"], "dikutip": b,
        "judul_dikutip": pinfo[b]["title"]} for a, b in direct],
        ["pengutip", "judul_pengutip", "dikutip", "judul_dikutip"])

    write_csv(out / "status_referensi.csv", [{
        "paper_id": p["pid"], "judul": p["title"], "tahun": p["year"], "doi": p["doi"],
        "openalex": p["openalex"], "sumber_referensi": p["ref_source"],
        "jumlah_referensi": len(p["refs"])} for p in papers],
        ["paper_id", "judul", "tahun", "doi", "openalex", "sumber_referensi", "jumlah_referensi"])

    # 6) Graf --------------------------------------------------------------------------------
    # 6a. Kositasi: top-N referensi terbanyak dikutip
    top = [k for k in uniq if k in eligible][:args.top_ref]
    topset = set(top)
    Gc = nx.Graph()
    for k in top:
        Gc.add_node(k)
    for (a, b), c in cocit.items():
        if a in topset and b in topset:
            Gc.add_edge(a, b, weight=c)
    cl_c = louvain(Gc)
    pos_c = layout(Gc)

    # 6b. Jaringan sitasi: paper korpus + referensi yang dikutip >= min_sitasi (maks top-N)
    Gs = nx.DiGraph()
    for p in papers:
        Gs.add_node(p["pid"])
    for p in papers:
        for k in p["refs"]:
            if k in corpus_by_oa:
                Gs.add_edge(p["pid"], corpus_by_oa[k]["pid"], weight=1)
            elif k in topset:
                Gs.add_edge(p["pid"], k, weight=1)
    pos_s = layout(Gs.to_undirected())

    # 6c. Kopling bibliografis antar paper korpus
    Gb = nx.Graph()
    for p in papers:
        Gb.add_node(p["pid"])
    for a, b, n, s in coupling:
        Gb.add_edge(a, b, weight=n)
    cl_b = louvain(Gb)
    pos_b = layout(Gb)

    def paper_node(pid, pos, group, kind="paper"):
        p = pinfo[pid]
        a = (p["authors"].split(";")[0].split(",")[0].strip() or "?").split()[-1]
        return {"id": pid, "label": f"{a} ({p['year']})", "title": p["title"],
                "year": p["year"], "doi": p["doi"], "venue": p["journal"], "kind": kind,
                "group": group, "nref": len(p["refs"]),
                "size": len(p["refs"]), "x": pos[pid][0], "y": pos[pid][1]}

    def ref_node(k, pos, group):
        m = meta[k]
        return {"id": k, "label": ref_label(m), "title": m["title"], "year": m["year"],
                "doi": m["doi"], "venue": m["venue"], "kind": "ref", "group": group,
                "cites": cite_count[k], "global": m["cited_by_global"], "size": cite_count[k],
                "citing": citing[k], "x": pos[k][0], "y": pos[k][1]}

    data = {
        "meta": {
            "n_papers": len(papers),
            "n_with_refs": sum(1 for p in papers if p["refs"]),
            "n_refs_total": sum(len(p["refs"]) for p in papers),
            "n_refs_unique": len(cite_count),
            "n_eligible": len(eligible),
            "n_pairs": len(cocit),
            "n_direct": len(direct),
            "n_coupling": len(coupling),
            "min_sitasi": args.min_sitasi,
            "min_kositasi": args.min_kositasi,
            "top_ref": args.top_ref,
            "source": {s: sum(1 for p in papers if p["ref_source"] == s)
                       for s in ("OpenAlex", "Semantic Scholar", "tidak tersedia")},
            "generated": time.strftime("%Y-%m-%d %H:%M"),
        },
        "papers": [{"id": p["pid"], "title": p["title"], "authors": p["authors"],
                    "year": p["year"], "doi": p["doi"], "venue": p["journal"],
                    "nref": len(p["refs"]), "src": p["ref_source"]} for p in papers],
        "cocit": {
            "nodes": [ref_node(k, pos_c, cl_c.get(k, 0)) for k in top],
            "edges": [{"s": a, "t": b, "w": d["weight"], "cos": cosine(a, b, d["weight"]),
                       "by": sorted(set(citing[a]) & set(citing[b]))}
                      for a, b, d in Gc.edges(data=True)],
        },
        "citation": {
            "nodes": [paper_node(n, pos_s, 0) if n in pinfo else ref_node(n, pos_s, 1)
                      for n in Gs.nodes],
            "edges": [{"s": a, "t": b, "w": 1,
                       "direct": a in pinfo and b in pinfo} for a, b in Gs.edges],
        },
        "coupling": {
            "nodes": [paper_node(n, pos_b, cl_b.get(n, 0)) for n in Gb.nodes],
            "edges": [{"s": a, "t": b, "w": d["weight"]} for a, b, d in Gb.edges(data=True)],
        },
        "pairs": [{"a": a, "b": b, "w": c, "cos": cosine(a, b, c)} for (a, b), c in cocit_rows[:500]],
        "refs": {k: {"label": ref_label(meta[k]), "title": meta[k]["title"],
                     "year": meta[k]["year"], "doi": meta[k]["doi"],
                     "cites": cite_count[k], "global": meta[k]["cited_by_global"],
                     "citing": citing[k], "cluster": cl_c.get(k, None)}
                 for k in set(uniq[:500]) | {k for (a, b), _ in cocit_rows[:500] for k in (a, b)}},
    }

    # GEXF untuk Gephi
    for G, name, lab in ((Gc, "kositasi", True), (Gs, "sitasi", False), (Gb, "kopling", False)):
        H = G.copy()
        for n in H.nodes:
            if n in pinfo:
                H.nodes[n]["label"] = f"{pinfo[n]['pid']} {pinfo[n]['title'][:80]}"
                H.nodes[n]["jenis"] = "korpus"
            else:
                H.nodes[n]["label"] = ref_label(meta[n])
                H.nodes[n]["judul"] = meta[n]["title"]
                H.nodes[n]["dikutip"] = cite_count[n]
                H.nodes[n]["jenis"] = "referensi"
            if name == "kositasi":
                H.nodes[n]["klaster"] = cl_c.get(n, 0)
            if name == "kopling":
                H.nodes[n]["klaster"] = cl_b.get(n, 0)
        nx.write_gexf(H, out / f"jaringan_{name}.gexf")

    template = (SCRIPT_DIR / "tampilan_kositasi_template.html").read_text(encoding="utf-8")
    html = template.replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False))
    (out / "tampilan_kositasi.html").write_text(html, encoding="utf-8")

    log("SELESAI")
    log(f"  Paper dengan referensi : {data['meta']['n_with_refs']}/{len(papers)} "
        f"(OpenAlex {data['meta']['source']['OpenAlex']}, "
        f"Semantic Scholar {data['meta']['source']['Semantic Scholar']})")
    log(f"  Referensi unik         : {len(cite_count)}")
    log(f"  Sitasi langsung korpus : {len(direct)}")
    log(f"  Pasangan kositasi      : {len(cocit)}")
    if cocit_rows:
        (a, b), c = cocit_rows[0]
        log(f"  Kositasi terkuat       : {ref_label(meta[a])} + {ref_label(meta[b])} = {c} paper")
    log(f"  Tampilan               : {out / 'tampilan_kositasi.html'}")


if __name__ == "__main__":
    main()
