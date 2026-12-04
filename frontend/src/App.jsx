import { useEffect, useRef, useState } from "react";
import { UploadCloud, FileText, X, Download, ShieldCheck, Flag, Users, FilesIcon, ArrowLeft, Image as ImageIcon, Fingerprint, FlaskConical, Loader2 } from "lucide-react";

const pct = (n) => `${Math.round(n * 100)}%`;
const sevColor = (n) => (n >= 0.85 ? "bg-rose-600" : n >= 0.6 ? "bg-amber-500" : "bg-sky-600");

export default function App() {
  const [jobId, setJobId] = useState(null);
  const [job, setJob] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!jobId) return;
    const t = setInterval(async () => {
      try {
        const j = await (await fetch(`/api/jobs/${jobId}`)).json();
        setJob(j);
        if (j.status === "done" || j.status === "error") clearInterval(t);
      } catch { setError("Lost connection to the server."); clearInterval(t); }
    }, 600);
    return () => clearInterval(t);
  }, [jobId]);

  const reset = () => { setJobId(null); setJob(null); setError(""); };

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <button onClick={reset} className="flex items-center gap-2 text-lg font-semibold tracking-tight">
            <span className="grid h-8 w-8 place-items-center rounded-md bg-slate-900 text-white"><Fingerprint size={18} /></span>
            CopyCheck
          </button>
          {jobId && <button onClick={reset} className="text-sm text-slate-600 hover:text-slate-900">New assignment</button>}
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-6 py-8">
        {error && <p className="mb-4 rounded-md bg-rose-50 p-3 text-sm text-rose-700">{error}</p>}
        {!jobId && <Upload onStart={setJobId} onError={setError} />}
        {jobId && (!job || (job.status !== "done" && job.status !== "error")) && <Progress job={job} />}
        {job?.status === "error" && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 p-5 text-rose-800">
            <p className="font-medium">Analysis failed</p><p className="text-sm">{job.message}</p>
            <button onClick={reset} className="mt-3 text-sm underline">Start over</button>
          </div>
        )}
        {job?.status === "done" && <Results job={job} />}
      </main>
    </div>
  );
}

function Upload({ onStart, onError }) {
  const [title, setTitle] = useState("");
  const [subject, setSubject] = useState("");
  const [skip, setSkip] = useState(true);
  const [files, setFiles] = useState([]);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const input = useRef();

  const add = (list) => setFiles((f) => [...f, ...[...list].filter((x) => /\.(pdf|docx|zip)$/i.test(x.name))]);
  const post = async (url, body) => {
    setBusy(true); onError("");
    try {
      const r = await fetch(url, { method: "POST", body });
      if (!r.ok) throw new Error((await r.json()).detail || "Upload failed");
      onStart((await r.json()).job_id);
    } catch (e) { onError(e.message); setBusy(false); }
  };
  const submit = () => {
    const fd = new FormData();
    fd.append("title", title); fd.append("subject", subject); fd.append("ignore_cover", skip);
    files.forEach((f) => fd.append("files", f));
    post("/api/analyze", fd);
  };

  return (
    <div className="grid gap-8 lg:grid-cols-[1fr_320px]">
      <section className="rounded-xl border border-slate-200 bg-white p-6">
        <h1 className="text-2xl font-semibold tracking-tight">Check an assignment</h1>
        <p className="mt-1 text-sm text-slate-600">Upload every submission and CopyCheck compares each pair, page by page.</p>
        <div className="mt-6 grid gap-4 sm:grid-cols-2">
          <label className="text-sm font-medium">Assignment title
            <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Lab 3: Op-amp circuits"
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-normal outline-none focus:border-slate-900" />
          </label>
          <label className="text-sm font-medium">Subject
            <input value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="Electronics"
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-normal outline-none focus:border-slate-900" />
          </label>
        </div>
        <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); add(e.dataTransfer.files); }}
          onClick={() => input.current.click()}
          className={`mt-6 grid cursor-pointer place-items-center rounded-lg border-2 border-dashed px-6 py-12 text-center transition ${drag ? "border-slate-900 bg-slate-50" : "border-slate-300"}`}>
          <UploadCloud className="text-slate-500" size={32} />
          <p className="mt-3 font-medium">Drop PDF or DOCX files, or one ZIP folder</p>
          <p className="text-sm text-slate-500">Click to browse</p>
          <input ref={input} type="file" multiple accept=".pdf,.docx,.zip" hidden onChange={(e) => add(e.target.files)} />
        </div>
        {files.length > 0 && (
          <ul className="mt-4 max-h-44 divide-y divide-slate-100 overflow-auto rounded-md border border-slate-200 text-sm">
            {files.map((f, i) => (
              <li key={i} className="flex items-center justify-between px-3 py-2">
                <span className="flex items-center gap-2 truncate"><FileText size={15} className="text-slate-400" />{f.name}</span>
                <button onClick={() => setFiles(files.filter((_, k) => k !== i))} aria-label="Remove"><X size={15} /></button>
              </li>))}
          </ul>
        )}
        <label className="mt-5 flex cursor-pointer items-start gap-3">
          <input type="checkbox" checked={skip} onChange={(e) => setSkip(e.target.checked)} className="mt-1 h-4 w-4" />
          <span><span className="text-sm font-medium">Ignore page 1 (cover page)</span>
            <span className="block text-sm text-slate-500">Name and roll number changes on the cover won't lower similarity.</span></span>
        </label>
        <button disabled={busy || !title || files.length === 0} onClick={submit}
          className="mt-6 rounded-md bg-slate-900 px-5 py-2.5 text-sm font-medium text-white disabled:opacity-40">Analyze submissions</button>
      </section>
      <aside className="h-fit rounded-xl border border-slate-200 bg-white p-6">
        <FlaskConical className="text-slate-500" />
        <h2 className="mt-3 font-semibold">Try it with sample data</h2>
        <p className="mt-1 text-sm text-slate-600">Five generated lab reports: three share a base file with only the cover changed, one copies part of it, one is original.</p>
        <button disabled={busy} onClick={() => post("/api/sample")}
          className="mt-4 w-full rounded-md border border-slate-300 px-4 py-2 text-sm font-medium hover:bg-slate-50">Load sample data</button>
      </aside>
    </div>
  );
}

function Progress({ job }) {
  const p = job?.progress ?? 0;
  return (
    <div className="mx-auto mt-16 max-w-xl rounded-xl border border-slate-200 bg-white p-8">
      <div className="flex items-center gap-3"><Loader2 className="animate-spin text-slate-500" />
        <p className="font-medium">{job?.message || "Starting…"}</p></div>
      <div className="mt-5 h-2 overflow-hidden rounded-full bg-slate-100">
        <div className="h-full bg-slate-900 transition-all" style={{ width: `${p}%` }} />
      </div>
      <p className="mt-2 text-sm text-slate-500">{p}% · {job?.status === "comparing" ? "Comparing every pair" : "Extracting text and images"}</p>
    </div>
  );
}

function Results({ job }) {
  const { summary: s, clusters, pairs, clean } = job.result;
  const [open, setOpen] = useState(null);
  const cards = [
    { label: "Total submissions", v: s.total, icon: FilesIcon },
    { label: "Flagged for review", v: s.flagged, icon: Flag },
    { label: "Copy groups", v: s.groups, icon: Users },
    { label: "Clean submissions", v: s.clean, icon: ShieldCheck },
  ];
  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><h1 className="text-2xl font-semibold tracking-tight">{job.title}</h1>
          <p className="text-sm text-slate-600">{job.subject || "No subject"}{job.result.ignore_cover && " · cover page ignored"}</p></div>
        <a href={`/api/jobs/${job.id}/export.csv`} className="flex items-center gap-2 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white">
          <Download size={16} />Export report (CSV)</a>
      </div>
      <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {cards.map(({ label, v, icon: I }) => (
          <div key={label} className="rounded-xl border border-slate-200 bg-white p-5">
            <I size={18} className="text-slate-400" /><p className="mt-3 text-3xl font-semibold">{v}</p>
            <p className="text-sm text-slate-600">{label}</p></div>))}
      </div>
      <h2 className="mt-10 text-lg font-semibold">Groups flagged for review</h2>
      {clusters.length === 0 && <p className="mt-3 rounded-lg border border-slate-200 bg-white p-6 text-slate-600">No submissions were flagged.</p>}
      <div className="mt-3 space-y-4">
        {clusters.map((c) => (
          <div key={c.id} className="rounded-xl border border-slate-200 bg-white">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 p-5">
              <div><p className="font-semibold">Group {c.id} ({c.size} students) — {pct(c.max_similarity)} match{c.pages && ` on pages ${c.pages}`}</p>
                <p className="mt-1 text-sm text-slate-600">{c.members.join(", ")}</p></div>
              <span className="rounded-full bg-amber-100 px-3 py-1 text-xs font-medium text-amber-800">Flagged for review</span>
            </div>
            <ul className="divide-y divide-slate-100">
              {c.pair_ids.map((id) => { const p = pairs.find((x) => x.id === id); return (
                <li key={id}>
                  <button onClick={() => setOpen(p)} className="flex w-full items-center gap-4 px-5 py-3 text-left hover:bg-slate-50">
                    <span className="min-w-0 flex-1 truncate text-sm font-medium">{p.A} ↔ {p.B}</span>
                    <span className="hidden text-xs text-slate-500 sm:block">{p.reasons.join(" · ")}</span>
                    <span className="flex w-28 items-center gap-2"><span className="h-1.5 flex-1 rounded bg-slate-100"><span className={`block h-full rounded ${sevColor(p.similarity)}`} style={{ width: pct(p.similarity) }} /></span>
                      <span className="text-sm tabular-nums">{pct(p.similarity)}</span></span>
                  </button></li>); })}
            </ul>
          </div>))}
      </div>
      {clean.length > 0 && <>
        <h2 className="mt-10 text-lg font-semibold">No flags</h2>
        <p className="mt-2 text-sm text-slate-600">{clean.join(", ")}</p></>}
      {open && <Evidence pair={open} onClose={() => setOpen(null)} />}
    </>
  );
}

const Seg = ({ segs }) => <p className="whitespace-pre-wrap text-sm leading-relaxed">
  {segs.map(([t, m], i) => m ? <mark key={i} className="rounded-sm bg-yellow-200 px-0.5">{t} </mark> : <span key={i}>{t} </span>)}</p>;

function Evidence({ pair: p, onClose }) {
  const m = p.metadata;
  return (
    <div className="fixed inset-0 z-10 overflow-auto bg-slate-900/50 p-4" onClick={onClose}>
      <div className="mx-auto max-w-6xl rounded-xl bg-slate-50 p-6" onClick={(e) => e.stopPropagation()}>
        <button onClick={onClose} className="flex items-center gap-1 text-sm text-slate-600"><ArrowLeft size={15} />Back to results</button>
        <h2 className="mt-3 text-xl font-semibold">{p.A} ↔ {p.B}</h2>
        <p className="text-sm text-slate-600">{pct(p.similarity)} text match ({p.A}: {pct(p.simA)} · {p.B}: {pct(p.simB)}) · {p.reasons.join(" · ")}</p>

        <h3 className="mt-6 flex items-center gap-2 font-semibold"><Fingerprint size={16} />File metadata {m.match && <span className="rounded bg-rose-100 px-2 py-0.5 text-xs text-rose-700">Identical creation data</span>}</h3>
        <div className="mt-2 grid gap-3 text-sm sm:grid-cols-2">
          {[[p.A, m.A], [p.B, m.B]].map(([n, d]) => (
            <dl key={n} className="rounded-lg border border-slate-200 bg-white p-3">
              <dt className="font-medium">{n}</dt>
              <dd className="text-slate-600">Author: {d.author || "—"} · Creator: {d.creator || "—"}</dd>
              <dd className="text-slate-600">Created: {d.created || "—"}</dd></dl>))}
        </div>

        {p.images.length > 0 && <>
          <h3 className="mt-6 flex items-center gap-2 font-semibold"><ImageIcon size={16} />Matching images ({p.images.length})</h3>
          <div className="mt-2 space-y-3">
            {p.images.map((im, i) => (
              <div key={i} className="flex items-center gap-4 rounded-lg border border-slate-200 bg-white p-3">
                <img src={im.a} className="h-28 rounded border" /><img src={im.b} className="h-28 rounded border" />
                <p className="text-sm text-slate-600">{im.dist === 0 ? "Identical" : `Near-identical (hash distance ${im.dist})`}<br />
                  Pages {im.pa ?? "?"} and {im.pb ?? "?"}</p></div>))}
          </div>
        </>}

        <h3 className="mt-6 flex items-center gap-2 font-semibold"><FileText size={16} />Matching pages ({p.pages.length})</h3>
        {p.pages.length === 0 && <p className="mt-2 text-sm text-slate-500">No page-level text matches. This pair was flagged by other signals.</p>}
        <div className="mt-2 space-y-4">
          {p.pages.map((pg, i) => (
            <div key={i} className="rounded-lg border border-slate-200 bg-white">
              <p className="border-b border-slate-100 px-4 py-2 text-sm font-medium">{p.A} page {pg.pa} ↔ {p.B} page {pg.pb} <span className="font-normal text-slate-500">({pct(pg.sim)} similar)</span></p>
              <div className="grid gap-4 p-4 md:grid-cols-2"><Seg segs={pg.segA} /><Seg segs={pg.segB} /></div>
            </div>))}
        </div>
        <p className="mt-6 text-xs text-slate-500">Flags are a starting point for review, not a finding. Shared textbook content or lab templates can also produce matches.</p>
      </div>
    </div>
  );
}

