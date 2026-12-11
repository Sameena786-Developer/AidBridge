import { useState } from "react";

const API = import.meta.env.VITE_API_URL || ""; // empty = use Vite proxy

const STATES = ["Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
  "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana", "Himachal Pradesh",
  "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep", "Madhya Pradesh", "Maharashtra",
  "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry", "Punjab", "Rajasthan", "Sikkim",
  "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal"];

// [key, label, type, required, suggestions]
const FIELDS = [
  ["name", "Name (optional)", "text", false],
  ["age", "Age", "number", true],
  ["state", "State", "text", true, STATES],
  ["district", "District (optional)", "text", false],
  ["annual_income", "Annual family income (₹)", "number", true],
  ["occupation", "Occupation", "text", true, ["Student", "Farmer", "Salaried", "Self-employed", "Daily wage worker", "Unemployed", "Homemaker", "Retired"]],
  ["category", "Category (optional)", "text", false, ["General", "OBC", "SC", "ST", "EWS", "Minority"]],
  ["gender", "Gender (optional)", "text", false, ["Female", "Male", "Other", "Prefer not to say"]],
  ["education_level", "Education level", "text", true, ["No formal education", "Primary", "Secondary (10th)", "Higher Secondary (12th)", "Diploma", "Undergraduate", "Postgraduate"]],
];
const EMPTY = Object.fromEntries([...FIELDS.map((f) => [f[0], ""]), ["query", ""]]);

const FEATURES = [
  ["Live scheme search", "Searches official government websites first, so results stay current."],
  ["Upload instead of typing", "Have your details in a PDF? Upload it, then check what we read."],
  ["Official sources only", "Every scheme links to its source, plus data.gov.in and myScheme."],
  ["Plain-language summaries", "Benefits and eligibility explained simply, without guesswork."],
];
const STEPS = [
  ["Tell us about yourself", "Fill a short form or upload a PDF. No Aadhaar or bank details needed."],
  ["We search official sources", "Government portals are searched live for schemes like yours."],
  ["Review and apply", "See possible matches, what to verify, and where to apply."],
];
const GROUPS = [
  ["eligible_matches", "Eligible by stated rules", "Every rule written on the official page matches your details. Still confirm with the department.", "green"],
  ["potential_matches", "Potentially eligible", "Some stated rules match your details. Check the rest before you apply.", "green"],
  ["needs_verification", "Needs eligibility verification", "A rule needs details we do not have, or the source states no clear rule.", "amber"],
  ["not_eligible", "Not eligible by stated rules", "A rule written on the official page does not match your details.", "red"],
  ["other_relevant", "Other relevant schemes", "Related schemes that may still be useful to you.", "grey"],
];

async function api(path, options) {
  const res = await fetch(API + path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status}). Is the backend running?`);
  return data;
}

export default function App() {
  const [page, setPage] = useState("home");
  const [form, setForm] = useState(EMPTY);
  const [results, setResults] = useState(null);

  const go = (p, anchor) => {
    setPage(p);
    setTimeout(() => (anchor ? document.getElementById(anchor)?.scrollIntoView({ behavior: "smooth" }) : window.scrollTo({ top: 0, behavior: "smooth" })), 50);
  };

  return (
    <>
      <nav className="nav">
        <div className="container nav-inner">
          <button className="logo" onClick={() => go("home")}><span className="logo-mark">A</span>AidBridge</button>
          <div className="nav-links">
            <button onClick={() => go("home")}>Home</button>
            <button onClick={() => go("home", "how")}>How It Works</button>
            <button onClick={() => go("profile")}>Discover Schemes</button>
            <button className="btn primary small" onClick={() => go("profile")}>Get Started</button>
          </div>
        </div>
      </nav>
      <main>
        {page === "home" && <Home start={() => go("profile")} how={() => go("home", "how")} />}
        {page === "profile" && <Profile form={form} setForm={setForm} onResults={(r) => { setResults(r); go("results"); }} />}
        {page === "results" && results && <Results data={results} back={() => go("profile")} />}
      </main>
      <footer className="footer">
        <div className="container footer-inner">
          <strong>AidBridge</strong>
          <span>Information comes from public government sources. Always confirm eligibility with the official department.</span>
          <a href="https://www.myscheme.gov.in" target="_blank" rel="noreferrer">myScheme.gov.in</a>
        </div>
      </footer>
    </>
  );
}

function Home({ start, how }) {
  return (
    <>
      <section className="hero">
        <div className="container hero-inner">
          <div className="hero-text">
            <h1>Find the Government Support You Deserve.</h1>
            <p>Discover government schemes that match your needs. Understand eligibility, benefits, and application procedures through AI-powered assistance.</p>
            <div className="actions">
              <button className="btn primary" onClick={start}>Get Started</button>
              <button className="btn ghost" onClick={how}>How It Works</button>
            </div>
          </div>
          <div className="hero-visual" aria-hidden="true">
            <div className="bridge">
              <div className="node you">Your profile</div>
              <svg viewBox="0 0 200 60" className="arc"><path d="M5 55 Q100 -15 195 55" /></svg>
              <div className="node gov">Official schemes</div>
            </div>
            <div className="preview">
              <span className="badge green">Potential match</span>
              <strong>Post-Matric Scholarship</strong>
              <small>Department of Social Justice</small>
              <div className="bar"><span /></div>
            </div>
          </div>
        </div>
      </section>
      <section className="section">
        <div className="container">
          <h2>Built around official information</h2>
          <div className="features">
            {FEATURES.map(([t, d]) => <div key={t} className="feature"><h3>{t}</h3><p>{d}</p></div>)}
          </div>
        </div>
      </section>
      <section className="section tinted" id="how">
        <div className="container">
          <h2>How it works</h2>
          <ol className="steps">
            {STEPS.map(([t, d], i) => <li key={t}><span className="step-no">{i + 1}</span><h3>{t}</h3><p>{d}</p></li>)}
          </ol>
          <button className="btn primary" onClick={start}>Find my schemes</button>
        </div>
      </section>
    </>
  );
}

function Profile({ form, setForm, onResults }) {
  const [mode, setMode] = useState("form");
  const [pdf, setPdf] = useState(null);
  const [loading, setLoading] = useState("");
  const [error, setError] = useState("");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  async function upload(e) {
    const file = e.target.files[0];
    if (!file) return;
    const body = new FormData();
    body.append("file", file);
    setError(""); setLoading("Reading your PDF…");
    try {
      const data = await api("/api/profile/pdf", { method: "POST", body });
      setPdf(data);
      setForm({ ...form, ...Object.fromEntries(Object.entries(data.profile).filter(([, v]) => v)) });
    } catch (err) { setError(err.message); setPdf(null); }
    finally { setLoading(""); e.target.value = ""; }
  }

  async function submit(e) {
    e.preventDefault();
    setError(""); setLoading("Searching official sources. This can take up to a minute…");
    const payload = { ...form, age: Number(form.age), annual_income: Number(form.annual_income), query: form.query || "Government schemes" };
    try { onResults(await api("/api/schemes/search", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) })); }
    catch (err) { setError(err.message); }
    finally { setLoading(""); }
  }

  const showForm = mode === "form" || pdf;
  return (
    <section className="section">
      <div className="container narrow">
        <h1 className="page-title">Your details</h1>
        <p className="muted">We only ask what's needed to find schemes. Never enter Aadhaar or bank details.</p>
        <div className="tabs">
          <button className={mode === "form" ? "active" : ""} onClick={() => setMode("form")}>Fill a form</button>
          <button className={mode === "pdf" ? "active" : ""} onClick={() => setMode("pdf")}>Upload a PDF</button>
        </div>

        {mode === "pdf" && (
          <div className="card">
            <label className="drop">
              <input type="file" accept="application/pdf" onChange={upload} />
              <strong>Choose a PDF</strong>
              <span>Text-based PDFs up to 5 MB. Scanned images can't be read (no OCR).</span>
            </label>
            {pdf && (
              <div className="extracted">
                <p className="ok">Read {pdf.pages} page(s) from {pdf.filename} using {pdf.method}. Check the details below and correct anything wrong.</p>
                <details><summary>View extracted text</summary><pre>{pdf.text}</pre></details>
              </div>
            )}
          </div>
        )}

        {error && <p className="alert error">{error}</p>}
        {loading && <p className="alert info"><span className="spinner" />{loading}</p>}

        {showForm && (
          <form className="card form" onSubmit={submit}>
            {FIELDS.map(([key, label, type, required, options]) => (
              <label key={key}>
                {label}
                <input type={type} value={form[key]} onChange={set(key)} required={required}
                  min={type === "number" ? 0 : undefined} list={options ? key + "-list" : undefined} />
                {options && <datalist id={key + "-list"}>{options.map((o) => <option key={o} value={o} />)}</datalist>}
              </label>
            ))}
            <label className="full">
              What kind of support are you looking for?
              <textarea rows="3" value={form.query} onChange={set("query")} required
                placeholder="e.g. Scholarship for engineering studies, crop insurance, housing support" />
            </label>
            <button className="btn primary full" disabled={!!loading}>Find schemes</button>
          </form>
        )}
      </div>
    </section>
  );
}

function Results({ data, back }) {
  const total = GROUPS.reduce((n, [k]) => n + data[k].length, 0);
  return (
    <section className="section">
      <div className="container">
        <button className="link" onClick={back}>← Edit my details</button>
        <h1 className="page-title">Schemes for you</h1>
        <p className="muted">Searched on {new Date(data.searched_at).toLocaleString()} for “{data.search_query}”.</p>
        <p className="alert note">{data.disclaimer}</p>
        {data.warnings.map((w) => <p key={w} className="alert warn">{w}</p>)}

        <div className="myscheme">
          <div><strong>Verify on myScheme</strong><p>{data.myscheme.note}</p></div>
          <a className="btn ghost" href={data.myscheme.search_url} target="_blank" rel="noreferrer">Open myScheme.gov.in ↗</a>
        </div>

        {total === 0 && <p className="empty">No schemes found yet. Try describing your need differently, or check myScheme directly.</p>}
        {GROUPS.map(([key, title, hint, tone]) => data[key].length > 0 && (
          <div key={key} className="group">
            <h2>{title} <span className="count">{data[key].length}</span></h2>
            <p className="muted">{hint}</p>
            <div className="grid">{data[key].map((s) => <SchemeCard key={s.source_url + s.name} s={s} tone={tone} label={title} />)}</div>
          </div>
        ))}
        <DataGov d={data.datagov} />
      </div>
    </section>
  );
}

function SchemeCard({ s, tone, label }) {
  const host = new URL(s.source_url).hostname.replace("www.", "");
  return (
    <article className={`card scheme ${tone}`}>
      <div className="tags">
        <span className={`badge ${tone}`}>{label}</span>
        {s.official && <span className="badge blue">Official source</span>}
      </div>
      <h3>{s.name}</h3>
      <p className="dept">{s.department}</p>
      <p>{s.description}</p>
      {[["Benefits", s.benefits], ["Eligibility", s.eligibility], ["Required documents", s.documents], ["How to apply", s.application_process]].map(([t, v]) => (
        <div key={t} className="detail"><h4>{t}</h4><p>{v}</p></div>
      ))}
      {s.match_reason && <p className="reason">{s.match_reason}</p>}
      {s.eligibility_check && (s.eligibility_check.checked.length + s.eligibility_check.failed.length + s.eligibility_check.unknown.length > 0) && (
        <div className="detail">
          <h4>Eligibility check</h4>
          <ul className="checks">
            {s.eligibility_check.failed.map((t) => <li key={t} className="bad">{t}</li>)}
            {s.eligibility_check.unknown.map((t) => <li key={t} className="warn">{t}</li>)}
            {s.eligibility_check.checked.map((t) => <li key={t} className="pass">{t}</li>)}
          </ul>
        </div>
      )}
      <div className="card-foot">
        <a href={s.source_url} target="_blank" rel="noreferrer">Source: {host}</a>
        <span>{s.search_date}</span>
      </div>
      <a className="btn primary full" href={s.apply_url} target="_blank" rel="noreferrer">Apply Now ↗</a>
    </article>
  );
}

function DataGov({ d }) {
  const cols = (d.fields || []).slice(0, 6);
  return (
    <div className="group">
      <h2>From data.gov.in</h2>
      {(d.datasets || []).filter((x) => x.status !== "ok").map((x) => (
        <p key={x.resource_id} className="alert warn">
          {x.message} <a href={x.source_url} target="_blank" rel="noreferrer">Dataset page ↗</a>
        </p>
      ))}
      {d.status !== "ok" ? (!d.datasets?.length && <p className="alert warn">{d.message}</p>) : (
        <>
          <p className="muted">{d.title} · {d.total} records · {d.datasets.length} dataset(s)</p>
          <p className="muted">{d.note}</p>
          <div className="table-wrap">
            <table>
              <thead><tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr></thead>
              <tbody>{d.records.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c}>{String(r[c] ?? "")}</td>)}</tr>)}</tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
