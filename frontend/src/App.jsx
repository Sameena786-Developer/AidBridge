import { useEffect, useState } from "react";

const API = import.meta.env.VITE_API_URL || ""; // empty = use the Vite proxy
const TOKEN_KEY = "aidbridge_token";

const STATES = ["Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
  "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana", "Himachal Pradesh",
  "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep", "Madhya Pradesh", "Maharashtra",
  "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry", "Punjab", "Rajasthan", "Sikkim",
  "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal"];

const CATEGORIES = ["General", "OBC", "SC", "ST", "EWS", "Minority"];
const GENDERS = ["Female", "Male", "Other", "Prefer not to say"];
const EDUCATION = ["No formal education", "Primary", "Secondary (10th)", "Higher Secondary (12th)", "Diploma",
  "Undergraduate", "Postgraduate"];
const OCCUPATIONS = ["Student", "Farmer", "Salaried", "Self-employed", "Daily wage worker", "Unemployed",
  "Homemaker", "Retired"];

const EMPTY_PROFILE = {
  age: "", state: "Karnataka", district: "", annual_income: "", occupation: "Student",
  category: "", gender: "", education_level: "", course: "", query: "",
};

const GROUPS = [
  ["eligible_matches", "Eligible by stated rules", "Every rule written on the official page matches your details. Confirm with the department before you apply.", "green"],
  ["potential_matches", "Potentially eligible", "Some stated rules match your details, and none fail. Check the rest.", "green"],
  ["needs_verification", "Needs verification", "A rule needs details we do not have, or the page states no clear rule.", "amber"],
  ["not_eligible", "Not eligible by stated rules", "A rule written on the official page does not match your details.", "red"],
  ["other_relevant", "Other results", "Related results that may still be useful.", "grey"],
];

const PAGES = [
  ["discover", "Discover"],
  ["documents", "Documents"],
  ["readiness", "Readiness"],
  ["deadlines", "Deadlines"],
  ["applications", "Applications"],
  ["saved", "Saved"],
];

function getToken() {
  return localStorage.getItem(TOKEN_KEY) || "";
}

function setToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (options.body && !(options.body instanceof FormData)) headers["Content-Type"] = "application/json";
  const res = await fetch(API + path, { ...options, headers });
  let data = {};
  try { data = await res.json(); } catch { data = {}; }
  if (!res.ok) {
    let detail = data.detail;
    if (Array.isArray(detail)) detail = detail[0]?.msg;
    throw new Error(detail || `Request failed (${res.status}).`);
  }
  return data;
}

export default function App() {
  const [user, setUser] = useState(null);
  const [profile, setProfile] = useState({});
  const [page, setPage] = useState("discover");
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!getToken()) { setReady(true); return; }
    api("/api/auth/me")
      .then((me) => { setUser(me.user); setProfile(me.profile || {}); })
      .catch(() => setToken(""))
      .finally(() => setReady(true));
  }, []);

  function afterAuth(data) {
    setToken(data.token);
    setUser(data.user);
    setProfile({});
    setPage("discover");
  }

  function logout() {
    setToken("");
    setUser(null);
    setProfile({});
    setPage("discover");
  }

  if (!ready) return <div className="container section"><p className="muted">Loading…</p></div>;
  if (!user) return <Auth onDone={afterAuth} />;

  return (
    <>
      <nav className="nav no-print">
        <div className="container nav-inner">
          <button className="logo" onClick={() => setPage("discover")}><span className="logo-mark">A</span>AidBridge</button>
          <div className="nav-links">
            {PAGES.map(([key, label]) => (
              <button key={key} className={page === key ? "on" : ""} onClick={() => setPage(key)}>{label}</button>
            ))}
            {user.role === "admin" && <button className={page === "admin" ? "on" : ""} onClick={() => setPage("admin")}>Admin</button>}
            <span className="who">{user.email}</span>
            <button onClick={logout}>Log out</button>
          </div>
        </div>
      </nav>
      <main>
        {page === "discover" && <Discover profile={profile} setProfile={setProfile} go={setPage} />}
        {page === "documents" && <Documents />}
        {page === "readiness" && <Readiness />}
        {page === "deadlines" && <Deadlines />}
        {page === "applications" && <Applications />}
        {page === "saved" && <Saved />}
        {page === "admin" && <Admin />}
      </main>
      <footer className="footer no-print">
        <div className="container footer-inner">
          <strong>AidBridge</strong>
          <span>Information comes from public government sources. Always confirm eligibility with the official department.</span>
          <a href="https://www.myscheme.gov.in" target="_blank" rel="noreferrer">myScheme.gov.in</a>
        </div>
      </footer>
    </>
  );
}

function Auth({ onDone }) {
  const [mode, setMode] = useState("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setError(""); setBusy(true);
    try {
      const data = await api(`/api/auth/${mode}`, { method: "POST", body: JSON.stringify({ email, password }) });
      onDone(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="section">
      <div className="container narrow">
        <h1 className="page-title">AidBridge</h1>
        <p className="muted">Find government schemes for students in Karnataka. Every result keeps its official source.</p>
        <div className="tabs">
          <button className={mode === "login" ? "active" : ""} onClick={() => { setMode("login"); setError(""); }}>Log in</button>
          <button className={mode === "register" ? "active" : ""} onClick={() => { setMode("register"); setError(""); }}>Create account</button>
        </div>
        {error && <p className="alert error">{error}</p>}
        <form className="card form" onSubmit={submit}>
          <label className="full">Email
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
          </label>
          <label className="full">Password {mode === "register" && <span className="hint">(at least 8 characters)</span>}
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8}
              autoComplete={mode === "register" ? "new-password" : "current-password"} />
          </label>
          <button className="btn primary full" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Log in" : "Create account"}</button>
        </form>
        <p className="muted small">Your details stay on this computer. AidBridge never asks for Aadhaar or bank details.</p>
      </div>
    </section>
  );
}

function Discover({ profile, setProfile, go }) {
  const [mode, setMode] = useState("form");
  const [text, setText] = useState("");
  const [form, setForm] = useState({ ...EMPTY_PROFILE, ...profile });
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  function change(key, value) {
    setForm({ ...form, [key]: value });
  }

  function saveProfile() {
    api("/api/profile", { method: "PUT", body: JSON.stringify({ data: form }) }).catch(() => {});
    setProfile(form);
  }

  async function runSearch(e) {
    e.preventDefault();
    setError(""); setResult(null); setBusy("Searching official sources. This can take up to a minute…");
    saveProfile();
    try {
      const payload = {
        ...form,
        age: form.age ? Number(form.age) : null,
        annual_income: form.annual_income ? Number(form.annual_income) : null,
        query: form.query || "Government schemes",
      };
      setResult(await api("/api/schemes/search", { method: "POST", body: JSON.stringify(payload) }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy("");
    }
  }

  async function runAssistant(e) {
    e.preventDefault();
    if (text.trim().length < 8) { setError("Please write a few more words."); return; }
    setError(""); setResult(null); setBusy("Reading your message and searching official sources…");
    try {
      setResult(await api("/api/assistant", { method: "POST", body: JSON.stringify({ text, discover: true }) }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy("");
    }
  }

  return (
    <section className="section">
      <div className="container">
        <h1 className="page-title">Find schemes</h1>
        <p className="muted">Describe your need, or fill the form. No Aadhaar or bank details are needed.</p>
        <div className="tabs">
          <button className={mode === "form" ? "active" : ""} onClick={() => setMode("form")}>Fill a form</button>
          <button className={mode === "text" ? "active" : ""} onClick={() => setMode("text")}>Write a sentence</button>
        </div>

        {error && <p className="alert error">{error}</p>}
        {busy && <p className="alert info"><span className="spinner" />{busy}</p>}

        {mode === "text" ? (
          <form className="card" onSubmit={runAssistant}>
            <label className="full">Your situation
              <textarea rows="4" value={text} onChange={(e) => setText(e.target.value)} required
                placeholder="e.g. I am a second year degree student in Karnataka. My family income is 2 lakh a year." />
            </label>
            <button className="btn primary" disabled={!!busy}>Find schemes</button>
          </form>
        ) : (
          <form className="card form" onSubmit={runSearch}>
            <label>Age<input type="number" min="1" max="120" value={form.age} onChange={(e) => change("age", e.target.value)} required /></label>
            <label>State
              <select value={form.state} onChange={(e) => change("state", e.target.value)} required>
                {STATES.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </label>
            <label>Yearly family income (₹)<input type="number" min="0" value={form.annual_income} onChange={(e) => change("annual_income", e.target.value)} required /></label>
            <label>Education level
              <select value={form.education_level} onChange={(e) => change("education_level", e.target.value)} required>
                <option value="">Choose one</option>
                {EDUCATION.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </label>
            <label>Occupation
              <select value={form.occupation} onChange={(e) => change("occupation", e.target.value)}>
                <option value="">Choose one</option>
                {OCCUPATIONS.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </label>
            <label>Category
              <select value={form.category} onChange={(e) => change("category", e.target.value)}>
                <option value="">Not given</option>
                {CATEGORIES.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </label>
            <label>Gender
              <select value={form.gender} onChange={(e) => change("gender", e.target.value)}>
                <option value="">Not given</option>
                {GENDERS.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </label>
            <label>Course (optional)<input value={form.course} onChange={(e) => change("course", e.target.value)} placeholder="e.g. B.Com" /></label>
            <label className="full">What kind of support do you need?
              <textarea rows="2" value={form.query} onChange={(e) => change("query", e.target.value)} required
                placeholder="e.g. Scholarship for degree studies" />
            </label>
            <button className="btn primary full" disabled={!!busy}>Find schemes</button>
          </form>
        )}

        {result && <Results data={result} go={go} />}
      </div>
    </section>
  );
}

function Results({ data, go }) {
  const total = GROUPS.reduce((n, [key]) => n + (data[key]?.length || 0), 0);
  return (
    <>
      <div className="group">
        <h2>Results <span className="count">{total}</span></h2>
        <p className="muted">
          Searched {new Date(data.searched_at).toLocaleString()} for “{data.search_query}”.
          {data.method && ` Profile read by ${data.method}.`}
        </p>
        {data.needs?.missing?.length > 0 && (
          <p className="alert warn">Still missing: {data.needs.missing.join(", ")}. Add these for a better check.</p>
        )}
        {(data.warnings || []).map((w) => <p key={w} className="alert warn">{w}</p>)}
        <p className="alert note">{data.disclaimer}</p>
      </div>

      {total === 0 && <p className="empty">No schemes found now. Try other words, or open an official portal below.</p>}

      {GROUPS.map(([key, title, hint, tone]) => (data[key]?.length || 0) > 0 && (
        <div className="group" key={key}>
          <h2>{title} <span className="count">{data[key].length}</span></h2>
          <p className="muted">{hint}</p>
          <div className="grid">{data[key].map((s) => <SchemeCard key={s.id || s.source_url + s.name} s={s} tone={tone} label={title} go={go} />)}</div>
        </div>
      ))}

      <AgentLog runs={data.agent_log} />

      <div className="group">
        <h2>Official portals</h2>
        <p className="muted">These are entry points, not scheme records. AidBridge does not submit applications for you.</p>
        <div className="grid">
          {(data.portals || []).map((p) => (
            <a className="card portal" key={p.url} href={p.url} target="_blank" rel="noreferrer">
              <strong>{p.name}</strong><span className="muted small">{p.why}</span>
            </a>
          ))}
        </div>
      </div>
    </>
  );
}

function SchemeCard({ s, tone, label, go }) {
  const [saved, setSaved] = useState(Boolean(s.saved));
  const [note, setNote] = useState("");
  const [open, setOpen] = useState(false);
  const check = s.eligibility_check || {};
  const rules = check.rules || [];
  const host = (() => { try { return new URL(s.source_url).hostname.replace("www.", ""); } catch { return "source"; } })();

  async function toggleSave() {
    if (!s.id) { setNote("Search again to save this scheme."); return; }
    try {
      if (saved) await api(`/api/schemes/${s.id}/save`, { method: "DELETE" });
      else await api(`/api/schemes/${s.id}/save`, { method: "POST" });
      setSaved(!saved);
      setNote(saved ? "Removed from saved." : "Saved. Check Readiness and Deadlines.");
    } catch (err) {
      setNote(err.message);
    }
  }

  return (
    <article className={`card scheme ${tone}`}>
      <div className="tags">
        <span className={`badge ${tone}`}>{label}</span>
        <span className={`badge ${s.official ? "blue" : "grey"}`}>{s.official ? "Government source" : "Not a government site"}</span>
        {s.deadline_status && <span className={`badge ${s.deadline_status === "open" ? "green" : s.deadline_status === "closed" ? "red" : "grey"}`}>Deadline: {s.deadline_status}</span>}
      </div>
      <h3>{s.name}</h3>
      <p className="dept">{s.department}</p>
      {s.description && <p>{s.description}</p>}

      {rules.length > 0 && (
        <div className="detail">
          <h4>Rule check ({check.rules_stated} stated rule(s))</h4>
          <ul className="checks">
            {rules.map((r, i) => (
              <li key={i} className={r.state === "pass" ? "pass" : r.state === "fail" ? "bad" : "warn"}>{r.text}</li>
            ))}
          </ul>
        </div>
      )}
      {(check.reasons || []).map((r) => <p className="muted small" key={r}>{r}</p>)}

      {open && (
        <>
          {[["Benefits", s.benefits], ["Eligibility text", s.eligibility], ["Required documents", s.documents], ["How to apply", s.application_process]].map(([t, v]) => (
            v ? <div className="detail" key={t}><h4>{t}</h4><p>{v}</p></div> : null
          ))}
          {s.closing_date && <p className="small"><strong>Last date:</strong> {s.closing_date} {s.deadline_source ? `(${s.deadline_source})` : ""}</p>}
          {s.verification_note && <p className="small muted">{s.verification_note}</p>}
        </>
      )}

      <button className="link" onClick={() => setOpen(!open)}>{open ? "Show less" : "Show details"}</button>
      {note && <p className="small muted">{note}</p>}

      <div className="card-foot">
        <a href={s.source_url} target="_blank" rel="noreferrer">Source: {host}</a>
        <span>{s.search_date}</span>
      </div>
      <div className="row">
        <a className="btn primary" href={s.apply_url} target="_blank" rel="noreferrer">Open official page</a>
        <button className="btn ghost" onClick={toggleSave}>{saved ? "Unsave" : "Save"}</button>
        {s.id && <button className="btn ghost" onClick={() => go("readiness")}>Readiness</button>}
      </div>
    </article>
  );
}

function AgentLog({ runs }) {
  if (!runs || runs.length === 0) return null;
  return (
    <div className="group">
      <h2>Agent activity <span className="count">{runs.length}</span></h2>
      <p className="muted">These are real runs from this request, with their duration.</p>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Agent</th><th>Task</th><th>Status</th><th>Time</th><th>Note</th></tr></thead>
          <tbody>
            {runs.map((r, i) => (
              <tr key={i}>
                <td>{r.agent}</td><td>{r.task}</td>
                <td><span className={`badge ${r.status === "ok" ? "green" : "red"}`}>{r.status}</span></td>
                <td>{(r.duration_ms / 1000).toFixed(1)} s</td>
                <td className="small">{r.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Documents() {
  const [list, setList] = useState([]);
  const [types, setTypes] = useState({});
  const [consent, setConsent] = useState(false);
  const [language, setLanguage] = useState("en");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");

  async function load() {
    try {
      const data = await api("/api/auth/me");
      setConsent(Boolean(data.consent));
      const docs = await api("/api/documents");
      setList(docs.items);
      setTypes(docs.types || {});
    } catch (err) { setError(err.message); }
  }

  useEffect(() => { load(); }, []);

  async function acceptConsent() {
    try {
      await api("/api/consent", { method: "POST" });
      setConsent(true);
    } catch (err) { setError(err.message); }
  }

  async function upload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(""); setInfo(""); setBusy("Reading your file. This can take a few seconds…");
    try {
      const body = new FormData();
      body.append("file", file);
      body.append("language", language);
      const data = await api("/api/documents", { method: "POST", body });
      const a = data.analysis || {};
      setInfo(`${data.document.doc_type_label} · ${a.method || ""} · ${a.pages || 0} page(s) · ${Math.round((data.document.confidence || 0) * 100)}% fields read.`);
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(""); e.target.value = "";
    }
  }

  async function confirm(doc) {
    setError("");
    try {
      await api(`/api/documents/${doc.id}`, { method: "PATCH", body: JSON.stringify({ fields: doc.fields, review_status: "confirmed" }) });
      setInfo("Details confirmed. The scheme check will use this file.");
      await load();
    } catch (err) { setError(err.message); }
  }

  async function remove(doc) {
    if (!window.confirm(`Delete ${doc.filename}?`)) return;
    try {
      await api(`/api/documents/${doc.id}`, { method: "DELETE" });
      await load();
    } catch (err) { setError(err.message); }
  }

  async function openFile(doc) {
    try {
      const res = await fetch(`${API}/api/documents/${doc.id}/file`, { headers: { Authorization: `Bearer ${getToken()}` } });
      if (!res.ok) throw new Error("The file is no longer stored.");
      const url = URL.createObjectURL(await res.blob());
      window.open(url, "_blank");
    } catch (err) { setError(err.message); }
  }

  return (
    <section className="section">
      <div className="container">
        <h1 className="page-title">Your documents</h1>
        <p className="muted">Upload a certificate and we read the details. OCR never proves a document is genuine, and you can correct every value.</p>
        {error && <p className="alert error">{error}</p>}
        {info && <p className="alert note">{info}</p>}
        {busy && <p className="alert info"><span className="spinner" />{busy}</p>}

        {!consent ? (
          <div className="card">
            <h3>Permission needed</h3>
            <p className="muted">AidBridge must read the file to find its details. Files stay on this computer and are not sent to any AI provider.</p>
            <button className="btn primary" onClick={acceptConsent}>I agree — enable uploads</button>
          </div>
        ) : (
          <div className="card">
            <label className="drop">
              <input type="file" accept="application/pdf,image/jpeg,image/png,image/webp" onChange={upload} />
              <strong>Choose a PDF or photo</strong>
              <span>Up to 5 MB. Scanned pages are read with OCR.</span>
            </label>
            <label className="inline">Scan language
              <select value={language} onChange={(e) => setLanguage(e.target.value)}>
                <option value="en">English</option>
                <option value="kn">Kannada</option>
                <option value="hi">Hindi</option>
              </select>
            </label>
            <p className="small muted">Kannada and Hindi need Tesseract language packs. Without them only English text is read.</p>
          </div>
        )}

        <h2>Uploaded ({list.length})</h2>
        {list.length === 0 && <p className="empty">No documents yet.</p>}
        {list.map((doc) => (
          <article className="card" key={doc.id}>
            <div className="row spread">
              <strong>{doc.filename}</strong>
              <span className={`badge ${doc.review_status === "confirmed" ? "green" : "amber"}`}>{doc.review_status === "confirmed" ? "Confirmed" : "Check needed"}</span>
            </div>
            <p className="small muted">{doc.doc_type_label} · {doc.method} · {Math.round((doc.confidence || 0) * 100)}% fields read</p>
            {Object.keys(doc.fields || {}).length > 0 && (
              <div className="table-wrap">
                <table>
                  <tbody>
                    {Object.entries(doc.fields).filter(([, v]) => v).map(([k, v]) => (
                      <tr key={k}><th>{k.replace(/_/g, " ")}</th><td>{String(v)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <div className="row">
              <button className="btn ghost small" onClick={() => openFile(doc)}>Open file</button>
              {doc.review_status !== "confirmed" && <button className="btn primary small" onClick={() => confirm(doc)}>Confirm details</button>}
              <button className="btn ghost small" onClick={() => remove(doc)}>Delete</button>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}

function Readiness() {
  const [data, setData] = useState(null);
  const [detail, setDetail] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api("/api/readiness").then(setData).catch((err) => setError(err.message));
  }, []);

  async function open(schemeId) {
    setBusy("Checking documents and steps…"); setError("");
    try {
      setDetail(await api(`/api/schemes/${schemeId}/readiness`));
    } catch (err) {
      setError(err.message);
    } finally { setBusy(""); }
  }

  return (
    <section className="section">
      <div className="container">
        <h1 className="page-title">Application readiness</h1>
        <p className="muted">AidBridge compares each saved scheme's document list with your uploads. It cannot approve you.</p>
        {error && <p className="alert error">{error}</p>}
        {busy && <p className="alert info"><span className="spinner" />{busy}</p>}

        {!data && !error && <p className="muted">Loading…</p>}
        {data && data.items.length === 0 && (
          <p className="empty">Save a scheme first. Then this page shows which documents are ready.</p>
        )}
        {data && data.items.map((item) => (
          <article className="card row spread" key={item.scheme_id}>
            <div>
              <strong>{item.name}</strong>
              <p className="small muted">{item.ready ? "All listed documents are uploaded." : `${item.missing} missing · ${item.review} need a check`} · {item.required} required</p>
            </div>
            <button className="btn ghost small" onClick={() => open(item.scheme_id)}>Open checklist</button>
          </article>
        ))}

        {detail && (
          <div className="card print-area">
            <button className="link no-print" onClick={() => setDetail(null)}>← Close checklist</button>
            <h2>{detail.scheme.name}</h2>
            <p className="small muted">{detail.scheme.department}</p>
            <h3>Documents</h3>
            {detail.checklist.items.length === 0 && <p className="muted">{detail.checklist.note}</p>}
            <ul className="checks">
              {detail.checklist.items.map((i) => (
                <li key={i.type} className={i.state === "confirmed" ? "pass" : i.state === "missing" ? "bad" : "warn"}>
                  {i.label} — {i.state.replace(/_/g, " ")}. {i.note}
                </li>
              ))}
            </ul>
            {detail.checklist.extra.length > 0 && (
              <>
                <h3>Other uploads</h3>
                <ul className="checks">{detail.checklist.extra.map((i) => <li key={i.type} className="warn">{i.label} — {i.note}</li>)}</ul>
              </>
            )}
            <h3>Application steps</h3>
            <p className="small muted">{detail.guide.note}</p>
            <ol className="steps-list">{detail.guide.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
            <div className="row no-print">
              <a className="btn primary" href={detail.guide.apply_url} target="_blank" rel="noreferrer">Open official page</a>
              <button className="btn ghost" onClick={() => window.print()}>Print checklist</button>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}

function Deadlines() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/api/deadlines").then(setData).catch((err) => setError(err.message));
  }, []);

  const sections = data ? [["Open now", data.open, "green"], ["Closed", data.closed, "red"], ["Date not stated", data.unknown, "grey"]] : [];

  return (
    <section className="section">
      <div className="container">
        <h1 className="page-title">Deadlines</h1>
        <p className="muted">A date appears only when a source states it. Check the official portal before the last date.</p>
        {error && <p className="alert error">{error}</p>}
        {data && data.open.length + data.closed.length + data.unknown.length === 0 && (
          <p className="empty">No saved schemes yet.</p>
        )}
        {sections.map(([title, items, tone]) => items.length > 0 && (
          <div className="group" key={title}>
            <h2>{title} <span className="count">{items.length}</span></h2>
            <div className="grid">
              {items.map((s) => (
                <article className="card" key={s.id}>
                  <span className={`badge ${tone}`}>{s.closing_date || "No date stated"}</span>
                  <h3>{s.name}</h3>
                  <p className="small muted">{s.deadline_source || "The page we read does not show a date."}</p>
                  <a className="btn ghost small" href={s.source_url} target="_blank" rel="noreferrer">Check official page</a>
                </article>
              ))}
            </div>
          </div>
        ))}
        {data && <p className="alert note">{data.note}</p>}
      </div>
    </section>
  );
}

function Applications() {
  const [data, setData] = useState(null);
  const [saved, setSaved] = useState([]);
  const [form, setForm] = useState({ scheme_id: "", reference_no: "", submitted_on: "", status: "submitted", notes: "" });
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      const [apps, savedList] = await Promise.all([api("/api/applications"), api("/api/saved")]);
      setData(apps); setSaved(savedList.items || []);
    } catch (err) { setError(err.message); }
  }
  useEffect(() => { load(); }, []);

  async function add(e) {
    e.preventDefault();
    setError(""); setInfo(""); setBusy(true);
    try {
      await api("/api/applications", {
        method: "POST",
        body: JSON.stringify({
          scheme_id: form.scheme_id ? Number(form.scheme_id) : null,
          scheme_name: "",
          reference_no: form.reference_no,
          submitted_on: form.submitted_on || null,
          status: form.status,
          notes: form.notes,
        }),
      });
      setInfo("Application note added.");
      setForm({ scheme_id: "", reference_no: "", submitted_on: "", status: "submitted", notes: "" });
      await load();
    } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  async function update(app, patch) {
    try {
      await api(`/api/applications/${app.id}`, { method: "PATCH", body: JSON.stringify(patch) });
      await load();
    } catch (err) { setError(err.message); }
  }

  return (
    <section className="section">
      <div className="container">
        <h1 className="page-title">Your applications</h1>
        <p className="alert note">The status is what you entered. AidBridge has no link to government tracking systems.</p>
        {error && <p className="alert error">{error}</p>}
        {info && <p className="alert note">{info}</p>}

        <form className="card form" onSubmit={add}>
          <label className="full">Scheme
            <select value={form.scheme_id} onChange={(e) => setForm({ ...form, scheme_id: e.target.value })} required>
              <option value="">Choose a saved scheme</option>
              {saved.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
          <label>Reference number<input value={form.reference_no} onChange={(e) => setForm({ ...form, reference_no: e.target.value })} /></label>
          <label>Sent on<input type="date" value={form.submitted_on} onChange={(e) => setForm({ ...form, submitted_on: e.target.value })} /></label>
          <label>Status
            <select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
              <option value="submitted">Sent</option>
              <option value="under_review">Waiting for the department</option>
              <option value="approved">Approved (as told by the department)</option>
              <option value="rejected">Rejected</option>
            </select>
          </label>
          <label className="full">Notes<input value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></label>
          <button className="btn primary full" disabled={busy}>{busy ? "Saving…" : "Add this application"}</button>
        </form>

        {!data && !error && <p className="muted">Loading…</p>}
        {data && data.items.length === 0 && <p className="empty">No applications yet.</p>}
        {data && data.items.map((app) => (
          <article className="card row spread" key={app.id}>
            <div>
              <strong>{app.scheme_name}</strong>
              <p className="small muted">Ref: {app.reference_no || "not given"} · Sent: {app.submitted_on || "unknown"} · Status: {app.status}</p>
              {app.notes && <p className="small">{app.notes}</p>}
            </div>
            <select value={app.status} onChange={(e) => update(app, { status: e.target.value })}>
              <option value="submitted">Sent</option>
              <option value="under_review">Waiting</option>
              <option value="approved">Approved</option>
              <option value="rejected">Rejected</option>
            </select>
          </article>
        ))}
        {data && <p className="small muted">{data.note}</p>}
      </div>
    </section>
  );
}

function Saved() {
  const [items, setItems] = useState([]);
  const [picked, setPicked] = useState([]);
  const [combo, setCombo] = useState(null);
  const [error, setError] = useState("");

  async function load() {
    try {
      const data = await api("/api/saved");
      setItems(data.items || []);
    } catch (err) { setError(err.message); }
  }
  useEffect(() => { load(); }, []);

  function toggle(id) {
    setPicked(picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id].slice(-4));
  }

  async function check() {
    setError(""); setCombo(null);
    try {
      setCombo(await api("/api/combinations", { method: "POST", body: JSON.stringify({ scheme_ids: picked }) }));
    } catch (err) { setError(err.message); }
  }

  return (
    <section className="section">
      <div className="container">
        <h1 className="page-title">Saved schemes</h1>
        <p className="muted">Pick two or more schemes to see whether a source allows them together.</p>
        {error && <p className="alert error">{error}</p>}
        {items.length === 0 && <p className="empty">Nothing saved yet. Use Save on a search result.</p>}

        <div className="grid">
          {items.map((s) => (
            <article className="card" key={s.id}>
              <label className="inline">
                <input type="checkbox" checked={picked.includes(s.id)} onChange={() => toggle(s.id)} />
                <strong>{s.name}</strong>
              </label>
              <p className="small muted">{s.department}</p>
              <p className="small"><span className={`badge ${s.verification_status === "verified_source" ? "blue" : "amber"}`}>{s.verification_status.replace(/_/g, " ")}</span></p>
              <a className="btn ghost small" href={s.source_url} target="_blank" rel="noreferrer">Source</a>
            </article>
          ))}
        </div>

        {items.length >= 2 && (
          <button className="btn primary" onClick={check} disabled={picked.length < 2}>
            Check {picked.length || 0} selected scheme(s)
          </button>
        )}

        {combo && (
          <div className="group">
            <h2>Combination check</h2>
            {combo.pairs.map((p, i) => (
              <article className="card" key={i}>
                <span className={`badge ${p.verdict === "likely_incompatible" ? "red" : "amber"}`}>{p.verdict.replace(/_/g, " ")}</span>
                <p><strong>{p.scheme_a}</strong> + <strong>{p.scheme_b}</strong></p>
                <p className="small">{p.note}</p>
              </article>
            ))}
            <p className="alert note">{combo.disclaimer}</p>
          </div>
        )}
      </div>
    </section>
  );
}

function Admin() {
  const [health, setHealth] = useState(null);
  const [items, setItems] = useState([]);
  const [error, setError] = useState("");

  async function load() {
    try {
      const [h, s] = await Promise.all([api("/api/admin/health"), api("/api/admin/schemes")]);
      setHealth(h); setItems(s.items || []);
    } catch (err) { setError(err.message); }
  }
  useEffect(() => { load(); }, []);

  async function mark(id, verification_status) {
    try {
      await api(`/api/admin/schemes/${id}`, { method: "PATCH", body: JSON.stringify({ verification_status }) });
      await load();
    } catch (err) { setError(err.message); }
  }

  return (
    <section className="section">
      <div className="container">
        <h1 className="page-title">Admin</h1>
        {error && <p className="alert error">{error}</p>}
        {health && (
          <div className="card">
            <p className="small">Schemes: {health.schemes} · Users: {health.users} · Documents: {health.documents} · OCR: {health.ocr.ocr ? health.ocr.engine : "off"}</p>
            <p className="small muted">Data files: {health.storage.db}</p>
          </div>
        )}
        {items.length === 0 && <p className="empty">No stored schemes yet.</p>}
        {items.map((s) => (
          <article className="card" key={s.id}>
            <div className="row spread">
              <strong>{s.name}</strong>
              <span className={`badge ${s.verification_status === "verified_source" ? "blue" : "amber"}`}>{s.verification_status.replace(/_/g, " ")}</span>
            </div>
            <p className="small muted">{s.department}</p>
            <div className="row">
              <a className="small" href={s.source_url} target="_blank" rel="noreferrer">Open source</a>
              <button className="btn ghost small" onClick={() => mark(s.id, "verified_source")}>Mark checked</button>
              <button className="btn ghost small" onClick={() => mark(s.id, "needs_verification")}>Needs check</button>
              <button className="btn ghost small" onClick={() => mark(s.id, "rejected")}>Reject</button>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
