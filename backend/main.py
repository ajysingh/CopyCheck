"""CopyCheck backend: extraction, similarity, image/metadata checks, clustering."""
import base64, csv, difflib, io, itertools, random, re, threading, uuid, zipfile
from pathlib import Path

import fitz  # PyMuPDF
import imagehash
import numpy as np
from docx import Document
from fastapi import FastAPI, File, Form, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from PIL import Image, ImageDraw
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

app = FastAPI(title="CopyCheck")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

JOBS: dict = {}
PAGE_MATCH = 0.80     # TF-IDF cosine needed to call two pages a match
MIN_WORDS = 15        # ignore near-empty pages
IMG_DIST = 6          # max pHash hamming distance for "same image"
FLAG_TEXT = 0.50      # overall text similarity that flags a pair
WORD = re.compile(r"[a-z0-9]+")


# ---------------------------------------------------------------- extraction
def _img(im: Image.Image, page):
    if im.width < 60 or im.height < 60:
        return None
    im = im.convert("RGB")
    th = im.copy(); th.thumbnail((220, 220))
    buf = io.BytesIO(); th.save(buf, "PNG")
    return {"hash": imagehash.phash(im), "page": page,
            "thumb": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()}


def extract_pdf(data: bytes):
    doc = fitz.open(stream=data, filetype="pdf")
    pages, images = [p.get_text() for p in doc], []
    for i, p in enumerate(doc):
        for info in p.get_images(full=True):
            try:
                raw = doc.extract_image(info[0])["image"]
                r = _img(Image.open(io.BytesIO(raw)), i + 1)
                if r: images.append(r)
            except Exception:
                pass
    m = doc.metadata or {}
    meta = {"author": m.get("author") or "", "creator": m.get("creator") or "",
            "producer": m.get("producer") or "", "created": m.get("creationDate") or ""}
    return pages, images, meta


def extract_docx(data: bytes):
    d = Document(io.BytesIO(data))
    pages, cur = [], []
    for p in d.paragraphs:
        cur.append(p.text)
        xml = p._p.xml
        if 'w:type="page"' in xml or "lastRenderedPageBreak" in xml:
            pages.append("\n".join(cur)); cur = []
    pages.append("\n".join(cur))
    if len(pages) == 1:  # no page breaks stored: chunk by ~400 words
        w = pages[0].split()
        pages = [" ".join(w[i:i + 400]) for i in range(0, len(w), 400)] or [""]
    images = []
    for rel in d.part.rels.values():
        if "image" in rel.reltype:
            try:
                r = _img(Image.open(io.BytesIO(rel.target_part.blob)), None)
                if r: images.append(r)
            except Exception:
                pass
    c = d.core_properties
    meta = {"author": c.author or "", "creator": c.last_modified_by or "", "producer": "",
            "created": c.created.isoformat() if c.created else ""}
    return pages, images, meta


def collect_files(files):
    """files: [(filename, bytes)] -> expands ZIPs, keeps pdf/docx only."""
    out = []
    for name, data in files:
        if name.lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for n in z.namelist():
                    if n.startswith("__MACOSX") or n.endswith("/") or Path(n).name.startswith("."):
                        continue
                    if n.lower().endswith((".pdf", ".docx")):
                        out.append((Path(n).name, z.read(n)))
        elif name.lower().endswith((".pdf", ".docx")):
            out.append((Path(name).name, data))
    return out


# ---------------------------------------------------------------- analysis
def norm(t): return " ".join(WORD.findall(t.lower()))


def ranges(nums):
    nums, out = sorted(set(nums)), []
    for n in nums:
        if out and n == out[-1][1] + 1: out[-1][1] = n
        else: out.append([n, n])
    return ", ".join(f"{a}" if a == b else f"{a}–{b}" for a, b in out)


def highlight(a: str, b: str):
    """Word-level diff -> ([(text, matched)], [(text, matched)]) for both sides."""
    wa, wb = a.split(), b.split()
    na, nb = [" ".join(WORD.findall(w.lower())) for w in wa], [" ".join(WORD.findall(w.lower())) for w in wb]
    fa, fb = [False] * len(wa), [False] * len(wb)
    for blk in difflib.SequenceMatcher(None, na, nb, autojunk=False).get_matching_blocks():
        if blk.size >= 3:
            for k in range(blk.size): fa[blk.a + k] = fb[blk.b + k] = True

    def runs(words, flags):
        out = []
        for w, f in zip(words, flags):
            if out and out[-1][1] == f: out[-1][0] += " " + w
            else: out.append([w, f])
        return out
    return runs(wa, fa), runs(wb, fb)


def analyze(job, files, ignore_cover):
    try:
        job["status"], job["message"] = "extracting", "Reading files…"
        subs = []
        for i, (name, data) in enumerate(files):
            job["message"], job["progress"] = f"Extracting {name}", 3 + int(45 * i / len(files))
            try:
                pages, images, meta = (extract_pdf if name.lower().endswith(".pdf") else extract_docx)(data)
            except Exception as e:
                job.setdefault("errors", []).append(f"{name}: {e}"); continue
            subs.append({"name": Path(name).stem, "pages": pages, "images": images, "meta": meta})
        if len(subs) < 2:
            raise ValueError("Need at least two readable PDF/DOCX files.")

        # page index (TF-IDF over every eligible page of every submission)
        job["status"], job["message"], job["progress"] = "comparing", "Comparing text…", 50
        idx = []  # (sub, page_no, normtext, nwords)
        for si, s in enumerate(subs):
            for pi, t in enumerate(s["pages"]):
                n = norm(t)
                if (pi == 0 and ignore_cover) or len(n.split()) < MIN_WORDS: continue
                idx.append((si, pi + 1, n, len(n.split())))
        S = np.zeros((1, 1))
        if len(idx) > 1:
            X = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True).fit_transform([r[2] for r in idx])
            S = cosine_similarity(X)
        rows = {si: [k for k, r in enumerate(idx) if r[0] == si] for si in range(len(subs))}
        tot = {si: sum(idx[k][3] for k in rows[si]) for si in rows}

        pairs, combos = [], list(itertools.combinations(range(len(subs)), 2))
        for c, (a, b) in enumerate(combos):
            job["progress"] = 50 + int(45 * c / max(1, len(combos)))
            ra, rb = rows[a], rows[b]
            matches, ma, mb = [], 0, 0
            if ra and rb:
                blk = S[np.ix_(ra, rb)]
                for i, k in enumerate(ra):
                    j = int(blk[i].argmax())
                    if blk[i, j] >= PAGE_MATCH:
                        matches.append((idx[k][1], idx[rb[j]][1], float(blk[i, j])))
                        ma += idx[k][3]
                mb = sum(idx[rb[j]][3] for j in range(len(rb)) if blk[:, j].max() >= PAGE_MATCH)
            simA, simB = (ma / tot[a] if tot[a] else 0), (mb / tot[b] if tot[b] else 0)
            sim = max(simA, simB)

            imgs = []
            for ia in subs[a]["images"]:
                for ib in subs[b]["images"]:
                    d = ia["hash"] - ib["hash"]
                    if d <= IMG_DIST:
                        imgs.append({"a": ia["thumb"], "b": ib["thumb"], "dist": int(d),
                                     "pa": ia["page"], "pb": ib["page"]}); break

            ma_, mb_ = subs[a]["meta"], subs[b]["meta"]
            meta_match = bool(ma_["created"]) and ma_["created"] == mb_["created"] \
                and ma_["author"] == mb_["author"] and ma_["creator"] == mb_["creator"]

            reasons = []
            if sim >= FLAG_TEXT: reasons.append(f"{round(sim*100)}% of text matches")
            if len(imgs) >= 2: reasons.append(f"{len(imgs)} matching images")
            if meta_match: reasons.append("identical file creation metadata")
            flagged = bool(reasons)
            ev = []
            if flagged:
                for pa, pb, s in sorted(matches)[:40]:
                    sa, sb = highlight(subs[a]["pages"][pa - 1], subs[b]["pages"][pb - 1])
                    ev.append({"pa": pa, "pb": pb, "sim": round(s, 3), "segA": sa, "segB": sb})
            pairs.append({"id": len(pairs), "a": a, "b": b, "A": subs[a]["name"], "B": subs[b]["name"],
                          "similarity": round(sim, 3), "simA": round(simA, 3), "simB": round(simB, 3),
                          "flagged": flagged, "reasons": reasons, "pages": ev,
                          "match_pages": ranges([m[0] for m in matches]), "images": imgs,
                          "metadata": {"match": meta_match, "A": ma_, "B": mb_}})

        # clustering (union-find over flagged pairs)
        par = list(range(len(subs)))
        def find(x):
            while par[x] != x: par[x] = par[par[x]]; x = par[x]
            return x
        for p in pairs:
            if p["flagged"]: par[find(p["a"])] = find(p["b"])
        groups = {}
        for p in pairs:
            if p["flagged"]: groups.setdefault(find(p["a"]), []).append(p)
        clusters = []
        for n, ps in enumerate(sorted(groups.values(), key=lambda g: -max(p["similarity"] for p in g)), 1):
            members = sorted({subs[x]["name"] for p in ps for x in (p["a"], p["b"])})
            pg = [int(x) for p in ps for pr in p["pages"] for x in (pr["pa"], pr["pb"])]
            clusters.append({"id": n, "size": len(members), "members": members,
                             "max_similarity": max(p["similarity"] for p in ps),
                             "avg_similarity": round(sum(p["similarity"] for p in ps) / len(ps), 3),
                             "pages": ranges(pg), "pair_ids": [p["id"] for p in sorted(ps, key=lambda p: -p["similarity"])]})
        flagged_names = {m for c in clusters for m in c["members"]}
        job["result"] = {
            "summary": {"total": len(subs), "flagged": len(flagged_names), "groups": len(clusters),
                        "clean": len(subs) - len(flagged_names)},
            "clusters": clusters, "pairs": [p for p in pairs if p["flagged"]],
            "clean": [s["name"] for s in subs if s["name"] not in flagged_names],
            "ignore_cover": ignore_cover}
        job["status"], job["progress"], job["message"] = "done", 100, "Analysis complete"
    except Exception as e:
        job["status"], job["message"] = "error", str(e)


def start(title, subject, ignore_cover, files):
    files = collect_files(files)
    if len(files) < 2: raise HTTPException(400, "Upload at least two PDF/DOCX files (or a ZIP containing them).")
    jid = uuid.uuid4().hex[:10]
    JOBS[jid] = {"id": jid, "title": title, "subject": subject, "status": "queued", "progress": 0, "message": "Queued"}
    threading.Thread(target=analyze, args=(JOBS[jid], files, ignore_cover), daemon=True).start()
    return {"job_id": jid}


# ---------------------------------------------------------------- sample data
VOCAB = ("voltage current resistor circuit signal amplifier frequency gain output input sample result "
         "measure observe table graph value error average compare experiment procedure apparatus "
         "calculate waveform capacitor inductor impedance transistor diode bias junction analysis").split()


def _text(seed, n=130):
    r = random.Random(seed)
    return " ".join(r.choice(VOCAB) for _ in range(n)) + "."


def _diagram(seed):
    r = random.Random(seed); im = Image.new("RGB", (300, 200), "white"); d = ImageDraw.Draw(im)
    for _ in range(9):
        x, y = r.randint(0, 250), r.randint(0, 150)
        d.rectangle([x, y, x + r.randint(20, 60), y + r.randint(20, 60)], outline=(r.randint(0, 200),) * 3, width=3)
    buf = io.BytesIO(); im.save(buf, "PNG"); return buf.getvalue()


def _pdf(name, roll, body_seeds, img_seed, created, tweak=0):
    doc = fitz.open()
    p = doc.new_page(); p.insert_textbox(fitz.Rect(60, 200, 540, 400), f"Lab Report\n\nName: {name}\nRoll No: {roll}", fontsize=18)
    for i, sd in enumerate(body_seeds):
        t = _text(sd)
        if tweak: t = " ".join("the" if k % tweak == 0 else w for k, w in enumerate(t.split()))
        p = doc.new_page(); p.insert_textbox(fitz.Rect(50, 50, 545, 450), t, fontsize=11)
        if i == 1: p.insert_image(fitz.Rect(100, 460, 400, 660), stream=_diagram(img_seed))
    doc.set_metadata({"author": "lab-pc", "creator": "Writer", "creationDate": created})
    return doc.tobytes()


@app.post("/api/sample")
def sample():
    same = "D:20241105101500+05'30'"
    base = [11, 12, 13, 14, 15]
    files = [("Aarav_Sharma.pdf", _pdf("Aarav Sharma", "21CS001", base, 1, same)),
             ("Bhavya_Singh.pdf", _pdf("Bhavya Singh", "21CS014", base, 1, same, tweak=30)),
             ("Chirag_Mehta.pdf", _pdf("Chirag Mehta", "21CS027", base, 1, same)),
             ("Divya_Rao.pdf", _pdf("Divya Rao", "21CS033", [21, 12, 13, 24, 25], 2, "D:20241107150000+05'30'")),
             ("Esha_Verma.pdf", _pdf("Esha Verma", "21CS040", [31, 32, 33, 34, 35], 3, "D:20241106090000+05'30'"))]
    return start("Sample Lab 3", "Electronics", True, files)


# ---------------------------------------------------------------- routes
@app.post("/api/analyze")
async def analyze_route(title: str = Form(...), subject: str = Form(""), ignore_cover: bool = Form(True),
                        files: list[UploadFile] = File(...)):
    return start(title, subject, ignore_cover, [(f.filename, await f.read()) for f in files])


@app.get("/api/jobs/{jid}")
def job(jid: str):
    if jid not in JOBS: raise HTTPException(404, "Unknown job")
    return JOBS[jid]


@app.get("/api/jobs/{jid}/export.csv")
def export(jid: str):
    j = JOBS.get(jid)
    if not j or "result" not in j: raise HTTPException(404, "No results yet")
    out = io.StringIO(); w = csv.writer(out)
    w.writerow(["Group", "Student A", "Student B", "Text similarity %", "Matching pages", "Matching images", "Metadata match", "Status"])
    pair_group = {pid: c["id"] for c in j["result"]["clusters"] for pid in c["pair_ids"]}
    for p in j["result"]["pairs"]:
        w.writerow([pair_group.get(p["id"]), p["A"], p["B"], round(p["similarity"] * 100), p["match_pages"],
                    len(p["images"]), "Yes" if p["metadata"]["match"] else "No", "Flagged for Review"])
    for n in j["result"]["clean"]: w.writerow(["", n, "", "", "", "", "", "No flags"])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="copycheck_{j["title"]}.csv"'})
