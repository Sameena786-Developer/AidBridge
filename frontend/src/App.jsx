import { useEffect, useMemo, useRef, useState } from "react";
import { LangContext, LANGS, docMethodLabel, makeT, optionLabel, useLang } from "./i18n.js";
import { hasVoice, listen, recognitionSupported, speak, stopSpeaking } from "./voice.js";

const API = import.meta.env.VITE_API_URL || ""; // empty = use the Vite proxy
const TOKEN_KEY = "aidbridge_token";
const LANG_KEY = "aidbridge_lang";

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
  ["eligible_matches", "group.eligible", "group.eligibleHint", "green"],
  ["potential_matches", "group.potential", "group.potentialHint", "green"],
  ["needs_verification", "group.verify", "group.verifyHint", "amber"],
  ["not_eligible", "group.notEligible", "group.notEligibleHint", "red"],
  ["other_relevant", "group.other", "group.otherHint", "grey"],
];

const PAGES = [
  ["discover", "nav.discover"],
  ["check", "nav.check"],
  ["documents", "nav.documents"],
  ["readiness", "nav.readiness"],
  ["deadlines", "nav.deadlines"],
  ["applications", "nav.applications"],
  ["saved", "nav.saved"],
];

const APP_STATUSES = ["submitted", "under_review", "approved", "rejected"];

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

// ---------- Translation of result text ----------
// Scheme names and rule text come from official English pages. When the page
// language is Kannada or Hindi, the text is machine translated on the server
// and cached here, so the same sentence is asked for only once.
const TR_CACHE = new Map();
const TR_STORE = (lang) => `aidbridge_tr_${lang}`;
const TR_LOADED = new Set();

function cacheKey(lang, text) {
  return `${lang}\u0000${text}`;
}

function loadCache(lang) {
  if (TR_LOADED.has(lang)) return;
  TR_LOADED.add(lang);
  try {
    const saved = JSON.parse(localStorage.getItem(TR_STORE(lang)) || "{}");
    Object.entries(saved).forEach(([text, translated]) => TR_CACHE.set(cacheKey(lang, text), translated));
  } catch { /* a broken cache only costs one more request */ }
}

function saveCache(lang, pairs) {
  if (Object.keys(pairs).length === 0) return;
  try {
    const saved = JSON.parse(localStorage.getItem(TR_STORE(lang)) || "{}");
    Object.assign(saved, pairs);
    const keys = Object.keys(saved);
    if (keys.length > 600) keys.slice(0, keys.length - 600).forEach((k) => delete saved[k]);
    localStorage.setItem(TR_STORE(lang), JSON.stringify(saved));
  } catch { /* the page still works without the cache */ }
}

// Returns { map, ok }. map holds the English text -> translated text.
// onProgress gets the map after each batch, so a long list shows text early.
async function translateTexts(texts, lang, onProgress) {
  loadCache(lang);
  const map = {};
  const todo = [];
  texts.filter(Boolean).forEach((text) => {
    if (TR_CACHE.has(cacheKey(lang, text))) { map[text] = TR_CACHE.get(cacheKey(lang, text)); return; }
    if (!/[A-Za-z]/.test(text)) { map[text] = text; return; }
    if (!todo.includes(text)) todo.push(text);
  });
  let ok = true;
  for (let i = 0; i < todo.length; i += 12) {
    try {
      const data = await api("/api/translate", {
        method: "POST",
        body: JSON.stringify({ lang, texts: todo.slice(i, i + 12) }),
      });
      (data.items || []).forEach((item) => {
        if (item.ok && item.text) {
          map[item.source] = item.text;
          TR_CACHE.set(cacheKey(lang, item.source), item.text);
        }
      });
      if (data.provider === "none") ok = false;
      if (onProgress && Object.keys(map).length) onProgress({ ...map });
    } catch {
      ok = false;
    }
  }
  saveCache(lang, map);
  return { map, ok };
}

// Translate a list of strings for the current page language.
function useTranslated(texts, lang) {
  const [state, setState] = useState({ map: {}, ok: true, busy: false });
  const list = useMemo(() => Array.from(new Set((texts || []).filter(Boolean))), [texts]);
  const signature = `${lang}|${list.length}|${list.join("\u0001")}`;
  useEffect(() => {
    if (lang === "en" || list.length === 0) { setState({ map: {}, ok: true, busy: false }); return; }
    let live = true;
    setState({ map: {}, ok: true, busy: true });
    translateTexts(list, lang, (partial) => {
      if (live) setState({ map: partial, ok: true, busy: true });
    }).then((res) => { if (live) setState({ ...res, busy: false }); });
    return () => { live = false; };
  }, [signature]);
  const tr = (value) => (value ? state.map[value] || value : value);
  return { tr, ok: state.ok, busy: state.busy };
}

export default function App() {
  const [lang, setLangState] = useState(() => localStorage.getItem(LANG_KEY) || "en");
  const t = useMemo(() => makeT(lang), [lang]);

  useEffect(() => {
    document.documentElement.lang = lang;
    localStorage.setItem(LANG_KEY, lang);
  }, [lang]);

  function changeLang(next) {
    stopSpeaking();
    setLangState(LANGS.some((l) => l.code === next) ? next : "en");
  }

  return (
    <LangContext.Provider value={{ lang, setLang: changeLang, t }}>
      <Shell />
    </LangContext.Provider>
  );
}

function Shell() {
  const { t } = useLang();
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
    stopSpeaking();
    setToken("");
    setUser(null);
    setProfile({});
    setPage("discover");
  }

  function go(next) {
    stopSpeaking();
    setPage(next);
  }

  if (!ready) return <p className="boot">{t("app.loading")}</p>;
  if (!user) return <Auth onDone={afterAuth} />;

  return (
    <>
      <header className="topbar no-print">
        <div className="container topbar-inner">
          <button className="brand" onClick={() => go("discover")}>
            <span className="brand-mark">AB</span>
            <strong>AidBridge</strong>
          </button>
          <nav className="tabbar" aria-label="Pages">
            {PAGES.map(([key, labelKey]) => (
              <button key={key} className={page === key ? "on" : ""} onClick={() => go(key)}>{t(labelKey)}</button>
            ))}
            {user.role === "admin" && (
              <button className={page === "admin" ? "on" : ""} onClick={() => go("admin")}>{t("nav.admin")}</button>
            )}
          </nav>
          <div className="account">
            <LangSelect />
            <span className="who" title={user.email}>{user.email}</span>
            <button className="btn quiet small" onClick={logout}>{t("nav.logout")}</button>
          </div>
        </div>
      </header>

      <main>
        {page === "discover" && <Discover profile={profile} setProfile={setProfile} go={go} />}
        {page === "check" && <EligibilityChecker profile={profile} setProfile={setProfile} go={go} />}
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
          <span>{t("footer.text")}</span>
          <a href="https://www.myscheme.gov.in" target="_blank" rel="noreferrer">{t("footer.link")}</a>
        </div>
      </footer>
    </>
  );
}

function LangSelect({ tone }) {
  const { lang, setLang, t } = useLang();
  return (
    <label className={`lang ${tone || ""}`}>
      <span className="sr-only">{t("nav.language")}</span>
      <select value={lang} onChange={(e) => setLang(e.target.value)} aria-label={t("nav.language")}>
        {LANGS.map((l) => <option key={l.code} value={l.code}>{l.native}</option>)}
      </select>
    </label>
  );
}

function PageHeader({ title, sub, speakText }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {sub && <p className="muted">{sub}</p>}
      </div>
      <SpeakButton text={speakText || [title, sub].filter(Boolean).join(". ")} />
    </div>
  );
}

function SpeakButton({ text, compact }) {
  const { lang, t } = useLang();
  const [reading, setReading] = useState(false);
  const [warn, setWarn] = useState(false);

  function toggle() {
    if (reading) { stopSpeaking(); setReading(false); return; }
    if (!text) return;
    // The text is in the page language. Tell the user when the computer has no
    // voice for that language, because the speech will then sound wrong.
    setWarn(lang !== "en" && !hasVoice(lang));
    const started = speak(text, lang, () => setReading(false));
    if (started) setReading(true);
  }

  return (
    <>
      <button type="button" className={`btn ghost small voice ${compact ? "compact" : ""}`} onClick={toggle}
        disabled={!text} title={t("voice.readAloud")}>
        <span aria-hidden="true">{reading ? "■" : "▶"}</span>
        {reading ? t("voice.stopReading") : t("voice.readAloud")}
      </button>
      {warn && <span className="small muted voice-warn">{t("voice.noVoice")}</span>}
    </>
  );
}

function MicButton({ onText, onStart }) {
  const { lang, t } = useLang();
  const [listening, setListening] = useState(false);
  const [notice, setNotice] = useState("");
  const stopRef = useRef(null);

  useEffect(() => () => { stopRef.current?.(); }, []);

  function start() {
    setNotice("");
    if (!recognitionSupported()) { setNotice(t("voice.unsupported")); return; }
    onStart?.();
    const session = listen(lang, {
      onText: (value) => { if (value) onText(value); },
      onError: (error) => {
        if (error === "not-allowed" || error === "service-not-allowed") setNotice(t("voice.notAllowed"));
        else if (error !== "aborted") setNotice(t("voice.noSpeech"));
      },
      onEnd: () => { setListening(false); stopRef.current = null; },
    });
    if (!session) { setNotice(t("voice.unsupported")); return; }
    stopRef.current = session;
    setListening(true);
  }

  function stop() {
    stopRef.current?.();
    stopRef.current = null;
    setListening(false);
  }

  return (
    <div className="mic-wrap">
      <button type="button" className={`btn mic ${listening ? "live" : "ghost"}`}
        onClick={listening ? stop : start} aria-pressed={listening}>
        <span className="dot" aria-hidden="true" />
        {listening ? t("voice.listening") : t("voice.speak")}
      </button>
      <p className="small muted">{notice || t("voice.hint")}</p>
    </div>
  );
}

function Auth({ onDone }) {
  const { t } = useLang();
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
    <div className="auth">
      <section className="auth-brand">
        <div className="brand big">
          <span className="brand-mark">AB</span>
          <strong>AidBridge</strong>
        </div>
        <h1>{t("discover.title")}</h1>
        <p>{t("auth.sub")}</p>
        <ul className="auth-points">
          <li>{t("auth.point1")}</li>
          <li>{t("auth.point2")}</li>
          <li>{t("auth.point3")}</li>
        </ul>
        <LangSelect tone="dark" />
      </section>

      <section className="auth-panel">
        <div className="seg">
          <button className={mode === "login" ? "on" : ""} onClick={() => { setMode("login"); setError(""); }}>
            {t("auth.login")}
          </button>
          <button className={mode === "register" ? "on" : ""} onClick={() => { setMode("register"); setError(""); }}>
            {t("auth.register")}
          </button>
        </div>
        {error && <p className="alert error">{error}</p>}
        <form className="stack" onSubmit={submit}>
          <label>{t("auth.email")}
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
          </label>
          <label>
            {t("auth.password")} {mode === "register" && <span className="hint">{t("auth.passwordHint")}</span>}
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8}
              autoComplete={mode === "register" ? "new-password" : "current-password"} />
          </label>
          <button className="btn primary full" disabled={busy}>
            {busy ? t("auth.wait") : mode === "login" ? t("auth.login") : t("auth.register")}
          </button>
        </form>
        <p className="small muted">{t("auth.privacy")}</p>
      </section>
    </div>
  );
}

function Discover({ profile, setProfile, go }) {
  const { t, lang } = useLang();
  const [mode, setMode] = useState("text");
  const [text, setText] = useState("");
  const [form, setForm] = useState({ ...EMPTY_PROFILE, ...profile });
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const speechBase = useRef("");

  function change(key, value) {
    setForm({ ...form, [key]: value });
  }

  function saveProfile() {
    api("/api/profile", { method: "PUT", body: JSON.stringify({ data: form }) }).catch(() => {});
    setProfile(form);
  }

  async function runSearch(e) {
    e.preventDefault();
    setError(""); setResult(null); setBusy(t("discover.searching"));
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
    if (text.trim().length < 8) { setError(t("discover.tooShort")); return; }
    setError(""); setResult(null); setBusy(t("discover.reading"));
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
        <PageHeader title={t("discover.title")} sub={t("discover.sub")} />
        <div className="seg">
          <button className={mode === "text" ? "on" : ""} onClick={() => setMode("text")}>{t("discover.text")}</button>
          <button className={mode === "form" ? "on" : ""} onClick={() => setMode("form")}>{t("discover.form")}</button>
        </div>

        {error && <p className="alert error">{error}</p>}
        {busy && <p className="alert info"><span className="spinner" />{busy}</p>}

        {mode === "text" ? (
          <form className="card" onSubmit={runAssistant}>
            <label className="field">{t("discover.situation")}
              <textarea rows="4" value={text} onChange={(e) => setText(e.target.value)} required
                placeholder={t("discover.situationPlaceholder")} />
            </label>
            <div className="row between">
              <MicButton
                onStart={() => { speechBase.current = text; }}
                onText={(value) => setText((speechBase.current ? `${speechBase.current} ` : "") + value)}
              />
              <button className="btn primary" disabled={!!busy}>{t("discover.find")}</button>
            </div>
          </form>
        ) : (
          <form className="card form" onSubmit={runSearch}>
            <label>{t("field.age")}
              <input type="number" min="1" max="120" value={form.age} onChange={(e) => change("age", e.target.value)} required />
            </label>
            <label>{t("field.state")}
              <select value={form.state} onChange={(e) => change("state", e.target.value)} required>
                {STATES.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </label>
            <label>{t("field.income")}
              <input type="number" min="0" value={form.annual_income} onChange={(e) => change("annual_income", e.target.value)} required />
            </label>
            <label>{t("field.education")}
              <select value={form.education_level} onChange={(e) => change("education_level", e.target.value)} required>
                <option value="">{t("field.choose")}</option>
                {EDUCATION.map((s) => <option key={s} value={s}>{optionLabel(lang, s)}</option>)}
              </select>
            </label>
            <label>{t("field.occupation")}
              <select value={form.occupation} onChange={(e) => change("occupation", e.target.value)}>
                <option value="">{t("field.choose")}</option>
                {OCCUPATIONS.map((s) => <option key={s} value={s}>{optionLabel(lang, s)}</option>)}
              </select>
            </label>
            <label>{t("field.category")}
              <select value={form.category} onChange={(e) => change("category", e.target.value)}>
                <option value="">{t("field.notGiven")}</option>
                {CATEGORIES.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </label>
            <label>{t("field.gender")}
              <select value={form.gender} onChange={(e) => change("gender", e.target.value)}>
                <option value="">{t("field.notGiven")}</option>
                {GENDERS.map((s) => <option key={s} value={s}>{optionLabel(lang, s)}</option>)}
              </select>
            </label>
            <label>{t("field.course")}
              <input value={form.course} onChange={(e) => change("course", e.target.value)} placeholder={t("field.coursePlaceholder")} />
            </label>
            <label className="full">{t("field.query")}
              <textarea rows="2" value={form.query} onChange={(e) => change("query", e.target.value)} required
                placeholder={t("field.queryPlaceholder")} />
            </label>
            <button className="btn primary full" disabled={!!busy}>{t("discover.find")}</button>
          </form>
        )}

        {result && <Results data={result} go={go} />}
      </div>
    </section>
  );
}

function Results({ data, go }) {
  const { t, lang } = useLang();
  const total = GROUPS.reduce((n, [key]) => n + (data[key]?.length || 0), 0);
  const texts = useMemo(() => {
    const list = [data.disclaimer];
    GROUPS.forEach(([key]) => (data[key] || []).forEach((s) => {
      list.push(s.name, s.department, s.description, s.benefits, s.eligibility, s.documents,
        s.application_process, ...(s.eligibility_check?.rules || []).map((r) => r.text),
        ...(s.eligibility_check?.reasons || []));
    }));
    return list;
  }, [data]);
  const { tr, ok, busy } = useTranslated(texts, lang);
  const spoken = [`${t("results.title")}: ${total}.`]
    .concat(GROUPS.filter(([key]) => (data[key]?.length || 0) > 0)
      .map(([key, titleKey]) => `${t(titleKey)}: ${data[key].length}.`))
    .join(" ");

  return (
    <>
      <div className="group">
        <div className="group-head">
          <h2>{t("results.title")} <span className="count">{total}</span></h2>
          <SpeakButton text={spoken} compact />
        </div>
        <p className="muted">
          {t("results.meta", {
            date: new Date(data.searched_at).toLocaleString(),
            query: data.search_query,
          })}
          {data.method ? t("results.method", { method: data.method }) : ""}
        </p>
        {data.needs?.missing?.length > 0 && (
          <p className="alert warn">{t("results.missing", { list: data.needs.missing.join(", ") })}</p>
        )}
        {(data.warnings || []).map((w) => <p key={w} className="alert warn">{w}</p>)}
        <p className="alert note">{tr(data.disclaimer)}</p>
        {lang !== "en" && (
          <p className={`alert ${busy ? "info" : ok ? "note" : "warn"} no-print`}>
            {busy && <span className="spinner" />}
            {busy ? t("tr.pending") : ok ? t("tr.note") : t("tr.someFailed")}
          </p>
        )}
      </div>

      {total === 0 && <p className="empty">{t("results.none")}</p>}

      {GROUPS.map(([key, titleKey, hintKey, tone]) => (data[key]?.length || 0) > 0 && (
        <div className="group" key={key}>
          <h2>{t(titleKey)} <span className="count">{data[key].length}</span></h2>
          <p className="muted">{t(hintKey)}</p>
          <div className="grid">
            {data[key].map((s, index) => (
              <SchemeCard key={`${key}-${s.id || s.source_url}-${index}`} s={s} tone={tone} label={t(titleKey)}
                go={go} tr={tr} lang={lang} />
            ))}
          </div>
        </div>
      ))}

      <AgentLog runs={data.agent_log} />

      <div className="group">
        <h2>{t("portals.title")}</h2>
        <p className="muted">{t("portals.note")}</p>
        <div className="grid">
          {(data.portals || []).map((p) => (
            <a className="card portal" key={p.url} href={p.url} target="_blank" rel="noreferrer">
              <strong>{p.name}</strong>
              <span className="small muted">{p.why}</span>
            </a>
          ))}
        </div>
      </div>
    </>
  );
}

function SchemeCard({ s, tone, label, go, tr, lang }) {
  const { t } = useLang();
  const [saved, setSaved] = useState(Boolean(s.saved));
  const [note, setNote] = useState("");
  const [open, setOpen] = useState(false);
  const [english, setEnglish] = useState(false);
  const check = s.eligibility_check || {};
  const rules = check.rules || [];
  const reasons = check.reasons || [];
  const host = (() => { try { return new URL(s.source_url).hostname.replace("www.", ""); } catch { return "source"; } })();
  const deadlineKey = ["open", "closed", "unknown"].includes(s.deadline_status) ? `deadline.${s.deadline_status}` : "";
  // Showing or speaking the card uses the page language. "Show English original"
  // puts the official text back for a check against the source page.
  const text = (value) => (lang === "en" || english ? value : tr(value));

  const spoken = [
    text(s.name),
    text(s.department),
    text(s.description),
    ...rules.map((r) => text(r.text)),
  ].filter(Boolean).join(". ");

  async function toggleSave() {
    if (!s.id) { setNote(t("card.saveNeedsSearch")); return; }
    try {
      if (saved) await api(`/api/schemes/${s.id}/save`, { method: "DELETE" });
      else await api(`/api/schemes/${s.id}/save`, { method: "POST" });
      setSaved(!saved);
      setNote(saved ? t("card.unsavedNote") : t("card.savedNote"));
    } catch (err) {
      setNote(err.message);
    }
  }

  return (
    <article className={`card scheme ${tone}`} lang={lang}>
      <div className="tags">
        <span className={`badge ${tone}`}>{label}</span>
        <span className={`badge ${s.official ? "blue" : "grey"}`}>{s.official ? t("card.govSource") : t("card.notGov")}</span>
        {deadlineKey && (
          <span className={`badge ${s.deadline_status === "open" ? "green" : s.deadline_status === "closed" ? "red" : "grey"}`}>
            {t("card.deadline", { status: t(deadlineKey) })}
          </span>
        )}
      </div>
      <h3>{text(s.name)}</h3>
      <p className="dept">{text(s.department)}</p>
      {s.last_verified && <p className="small muted">{t("check.lastVerified")}: {String(s.last_verified).slice(0, 10)}</p>}
      {s.expired && <p className="small bad-text">{t("check.expired")}</p>}
      {s.description && <p>{text(s.description)}</p>}

      {rules.length > 0 && (
        <div className="detail">
          <h4>{t("card.ruleCheck", { n: check.rules_stated })}</h4>
          <ul className="checks">
            {rules.map((r, i) => (
              <li key={i} className={r.state === "pass" ? "pass" : r.state === "fail" ? "bad" : "warn"}>{text(r.text)}</li>
            ))}
          </ul>
        </div>
      )}
      {reasons.map((r) => <p className="muted small" key={r}>{text(r)}</p>)}

      {open && (
        <>
          {[[t("card.benefits"), s.benefits], [t("card.eligibility"), s.eligibility],
            [t("card.documents"), s.documents], [t("card.process"), s.application_process]].map(([title, value]) => (
            value ? <div className="detail" key={title}><h4>{title}</h4><p>{text(value)}</p></div> : null
          ))}
          {s.closing_date && (
            <p className="small"><strong>{t("card.lastDate")}</strong> {s.closing_date} {s.deadline_source ? `(${s.deadline_source})` : ""}</p>
          )}
          {s.verification_note && <p className="small muted">{s.verification_note}</p>}
        </>
      )}

      <div className="row">
        <button className="link" onClick={() => setOpen(!open)}>{open ? t("card.hide") : t("card.show")}</button>
        <SpeakButton text={spoken} compact />
        {lang !== "en" && (
          <button className="link" onClick={() => setEnglish(!english)}>
            {english ? t("tr.showMine") : t("tr.showOriginal")}
          </button>
        )}
      </div>
      {note && <p className="small muted">{note}</p>}

      <div className="card-foot">
        <a href={s.source_url} target="_blank" rel="noreferrer">{t("card.source", { host })}</a>
        <span>{s.search_date}</span>
      </div>
      <div className="row">
        <a className="btn primary small" href={s.apply_url} target="_blank" rel="noreferrer">{t("card.open")}</a>
        <button className="btn ghost small" onClick={toggleSave}>{saved ? t("card.unsave") : t("card.save")}</button>
        {s.id && <button className="btn ghost small" onClick={() => go("readiness")}>{t("card.readiness")}</button>}
      </div>
    </article>
  );
}

const CHECK_GROUPS = [
  ["eligible", "check.g.eligible", "check.g.eligibleHint", "green"],
  ["potential", "check.g.potential", "check.g.potentialHint", "green"],
  ["needs_info", "check.g.needsInfo", "check.g.needsInfoHint", "amber"],
  ["manual", "check.g.manual", "check.g.manualHint", "amber"],
  ["ineligible", "check.g.ineligible", "check.g.ineligibleHint", "red"],
];

const CHECK_CATEGORIES = ["education", "scholarship", "employment", "healthcare", "other"];

const EMPTY_CHECK = {
  age: "", state: "Karnataka", district: "", gender: "", annual_income: "", category: "",
  occupation: "Student", education_level: "", course: "", institution_type: "",
  academic_year: "", marks_percentage: "", disability: "", employment: "",
};

const INSTITUTION = { gov: "Government", aided: "Aided", private: "Private" };

function EligibilityChecker({ profile, setProfile, go }) {
  const { t, lang } = useLang();
  const [form, setForm] = useState({ ...EMPTY_CHECK, ...profile });
  const [remember, setRemember] = useState(false);
  const [data, setData] = useState(null);
  const [status, setStatus] = useState("all");
  const [gov, setGov] = useState("");
  const [cat, setCat] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");

  const change = (key, value) => setForm({ ...form, [key]: value });

  // Names and rule text translate first, so the useful words appear early.
  const texts = useMemo(() => {
    if (!data) return [];
    const items = Object.values(data.groups || {}).flat();
    return [data.disclaimer]
      .concat(items.flatMap((s) => [s.name, s.department]))
      .concat(items.flatMap((s) => (s.eligibility_check?.rules || []).map((r) => r.text)))
      .concat(items.flatMap((s) => [s.description, ...(s.eligibility_check?.reasons || [])]));
  }, [data]);
  // The free translation service allows a few thousand characters a day, so
  // the page asks for the most useful text first and keeps the rest in English.
  const { tr, ok, busy: translating } = useTranslated(texts.slice(0, 220), lang);

  async function run(e) {
    e.preventDefault();
    setError(""); setNote(""); setBusy(true); setData(null);
    try {
      const payload = { remember };
      Object.entries(form).forEach(([key, value]) => {
        if (value === "" || value === null) return;
        payload[key] = ["age", "annual_income", "marks_percentage"].includes(key) ? Number(value) : value;
      });
      const result = await api("/api/eligibility/check", { method: "POST", body: JSON.stringify(payload) });
      setData(result);
      if (result.saved) { setProfile({ ...form }); setNote(t("check.saved")); }
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function clearDetails() {
    setError(""); setNote("");
    try {
      await api("/api/eligibility/details", { method: "DELETE" });
      setForm(EMPTY_CHECK);
      setProfile({});
      setData(null);
      setRemember(false);
      setNote(t("check.cleared"));
    } catch (err) {
      setError(err.message);
    }
  }

  const groups = data?.groups || {};
  const shown = (items) => (items || []).filter((s) =>
    (!gov || (gov === "karnataka" ? s.karnataka : s.government === "central"))
    && (!cat || s.category === cat));
  const total = shown(Object.values(groups).flat()).length;
  const spoken = data
    ? [t("check.title"), ...CHECK_GROUPS.filter(([key]) => (groups[key] || []).length)
      .map(([key, labelKey]) => `${t(labelKey)}: ${groups[key].length}`)].join(". ")
    : "";

  return (
    <section className="section">
      <div className="container">
        <PageHeader title={t("check.title")} sub={t("check.sub")} speakText={spoken} />
        {error && <p className="alert error">{error}</p>}
        {note && <p className="alert note">{note}</p>}

        <form className="card form" onSubmit={run}>
          <h2 className="full sub-title">{t("check.formTitle")}</h2>
          <label>{t("field.age")}
            <input type="number" min="1" max="120" value={form.age} onChange={(e) => change("age", e.target.value)} />
            <span className="hint">{t("check.whyAge")}</span>
          </label>
          <label>{t("field.state")}
            <select value={form.state} onChange={(e) => change("state", e.target.value)}>
              {STATES.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </label>
          <label>{t("check.district")}
            <input value={form.district} onChange={(e) => change("district", e.target.value)} />
          </label>
          <label>{t("field.education")}
            <select value={form.education_level} onChange={(e) => change("education_level", e.target.value)}>
              <option value="">{t("field.notGiven")}</option>
              {EDUCATION.map((s) => <option key={s} value={s}>{optionLabel(lang, s)}</option>)}
            </select>
          </label>
          <label>{t("field.course")}
            <input value={form.course} onChange={(e) => change("course", e.target.value)} placeholder={t("field.coursePlaceholder")} />
          </label>
          <label>{t("check.year")}
            <input value={form.academic_year} onChange={(e) => change("academic_year", e.target.value)} />
          </label>
          <label>{t("check.institute")}
            <select value={form.institution_type} onChange={(e) => change("institution_type", e.target.value)}>
              <option value="">{t("field.notGiven")}</option>
              {Object.entries(INSTITUTION).map(([key, label]) => (
                <option key={key} value={key}>{t(`check.institute.${key}`) || label}</option>
              ))}
            </select>
          </label>
          <label>{t("field.income")}
            <input type="number" min="0" value={form.annual_income} onChange={(e) => change("annual_income", e.target.value)} />
            <span className="hint">{t("check.whyIncome")}</span>
          </label>
          <label>{t("check.marks")}
            <input type="number" min="0" max="100" value={form.marks_percentage} onChange={(e) => change("marks_percentage", e.target.value)} />
          </label>
          <label>{t("field.category")}
            <select value={form.category} onChange={(e) => change("category", e.target.value)}>
              <option value="">{t("field.notGiven")}</option>
              {CATEGORIES.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
            <span className="hint">{t("check.whyCategory")}</span>
          </label>
          <label>{t("field.gender")}
            <select value={form.gender} onChange={(e) => change("gender", e.target.value)}>
              <option value="">{t("field.notGiven")}</option>
              {GENDERS.map((s) => <option key={s} value={s}>{optionLabel(lang, s)}</option>)}
            </select>
          </label>
          <label>{t("field.occupation")}
            <select value={form.occupation} onChange={(e) => change("occupation", e.target.value)}>
              <option value="">{t("field.notGiven")}</option>
              {OCCUPATIONS.map((s) => <option key={s} value={s}>{optionLabel(lang, s)}</option>)}
            </select>
          </label>
          <label>{t("check.disability")}
            <select value={form.disability} onChange={(e) => change("disability", e.target.value)}>
              <option value="">{t("field.notGiven")}</option>
              <option value="yes">{t("check.yes")}</option>
              <option value="no">{t("check.no")}</option>
            </select>
          </label>
          <label className="full inline">
            <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
            {t("check.remember")}
          </label>
          <p className="small muted full">{t("check.formNote")}</p>
          <div className="row full">
            <button className="btn primary" disabled={busy}>{busy ? t("check.running") : t("check.run")}</button>
            <button type="button" className="btn ghost" onClick={clearDetails}>{t("check.clear")}</button>
          </div>
        </form>

        {busy && <p className="alert info"><span className="spinner" />{t("check.running")}</p>}

        {data && (
          <>
            <div className="group">
              <div className="group-head">
                <h2>{t("check.results")} <span className="count">{total}</span></h2>
                <SpeakButton text={spoken} compact />
              </div>
              <p className="muted">
                {t("check.data", {
                  n: data.data.schemes, rules: data.data.with_rules,
                  date: data.data.last_source_check ? String(data.data.last_source_check).slice(0, 16) : t("app.unknown"),
                })}
              </p>
              {data.data.approval_required && <p className="alert warn">{t("check.approval")}</p>}
              {(data.warnings || []).map((w) => <p key={w} className="alert warn">{w}</p>)}
              <p className="alert note">{tr(data.disclaimer)}</p>
              {lang !== "en" && (
                <p className={`alert ${translating ? "info" : ok ? "note" : "warn"} no-print`}>
                  {translating && <span className="spinner" />}
                  {translating ? t("tr.pending") : ok ? t("tr.note") : t("tr.someFailed")}
                </p>
              )}

              <div className="filters no-print">
                <label>{t("check.filter")}
                  <select value={status} onChange={(e) => setStatus(e.target.value)}>
                    <option value="all">{t("check.all")}</option>
                    {CHECK_GROUPS.map(([key, labelKey]) => (
                      <option key={key} value={key}>{t(labelKey)} ({(groups[key] || []).length})</option>
                    ))}
                  </select>
                </label>
                <label>{t("check.government")}
                  <select value={gov} onChange={(e) => setGov(e.target.value)}>
                    <option value="">{t("check.all")}</option>
                    <option value="karnataka">{t("check.karnataka")}</option>
                    <option value="central">{t("check.central")}</option>
                  </select>
                </label>
                <label>{t("check.category")}
                  <select value={cat} onChange={(e) => setCat(e.target.value)}>
                    <option value="">{t("check.all")}</option>
                    {CHECK_CATEGORIES.map((key) => <option key={key} value={key}>{t(`check.cat.${key}`)}</option>)}
                  </select>
                </label>
              </div>
            </div>

            {total === 0 && <p className="empty">{t("check.noMatch")}</p>}

            {CHECK_GROUPS.map(([key, labelKey, hintKey, tone]) => {
              if (status !== "all" && status !== key) return null;
              const items = shown(groups[key]);
              if (items.length === 0) return null;
              return (
                <div className="group" key={key}>
                  <h2>{t(labelKey)} <span className="count">{items.length}</span></h2>
                  <p className="muted">{t(hintKey)}</p>
                  <div className="grid">
                    {items.map((s, index) => (
                      <SchemeCard key={`${key}-${s.id}-${index}`} s={s} tone={tone} label={t(labelKey)}
                        go={go} tr={tr} lang={lang} />
                    ))}
                  </div>
                </div>
              );
            })}
          </>
        )}
      </div>
    </section>
  );
}

function AgentLog({ runs }) {
  const { t } = useLang();
  if (!runs || runs.length === 0) return null;
  return (
    <div className="group">
      <h2>{t("agents.title")} <span className="count">{runs.length}</span></h2>
      <p className="muted">{t("agents.note")}</p>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>{t("agents.agent")}</th><th>{t("agents.task")}</th><th>{t("agents.status")}</th>
              <th>{t("agents.time")}</th><th>{t("agents.detail")}</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((r, i) => (
              <tr key={i}>
                <td>{r.agent}</td>
                <td>{r.task}</td>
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
  const { t, lang } = useLang();
  const [list, setList] = useState([]);
  const [consent, setConsent] = useState(false);
  const [scanLang, setScanLang] = useState("en");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");

  async function load() {
    try {
      const me = await api("/api/auth/me");
      setConsent(Boolean(me.consent));
      const docs = await api("/api/documents");
      setList(docs.items);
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
    setError(""); setInfo(""); setBusy(t("docs.reading"));
    try {
      const body = new FormData();
      body.append("file", file);
      body.append("language", scanLang);
      const data = await api("/api/documents", { method: "POST", body });
      const a = data.analysis || {};
      setInfo([
        data.document.doc_type_label,
        docMethodLabel(lang, a.method || ""),
        `${a.pages || 0} page(s)`,
        t("docs.fieldsRead", { n: Math.round((data.document.confidence || 0) * 100) }),
      ].filter(Boolean).join(" · "));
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
      await api(`/api/documents/${doc.id}`, {
        method: "PATCH",
        body: JSON.stringify({ fields: doc.fields, review_status: "confirmed" }),
      });
      setInfo(t("docs.confirmNote"));
      await load();
    } catch (err) { setError(err.message); }
  }

  async function remove(doc) {
    if (!window.confirm(t("docs.deleteAsk", { name: doc.filename }))) return;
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
        <PageHeader title={t("docs.title")} sub={t("docs.sub")} />
        {error && <p className="alert error">{error}</p>}
        {info && <p className="alert note">{info}</p>}
        {busy && <p className="alert info"><span className="spinner" />{busy}</p>}

        {!consent ? (
          <div className="card">
            <h3>{t("docs.permission")}</h3>
            <p className="muted">{t("docs.permissionText")}</p>
            <button className="btn primary" onClick={acceptConsent}>{t("docs.agree")}</button>
          </div>
        ) : (
          <div className="card">
            <label className="drop">
              <input type="file" accept="application/pdf,image/jpeg,image/png,image/webp" onChange={upload} />
              <strong>{t("docs.choose")}</strong>
              <span>{t("docs.chooseHint")}</span>
            </label>
            <label className="inline">{t("docs.scanLang")}
              <select value={scanLang} onChange={(e) => setScanLang(e.target.value)}>
                <option value="en">English</option>
                <option value="kn">ಕನ್ನಡ</option>
                <option value="hi">हिन्दी</option>
              </select>
            </label>
            <p className="small muted">{t("docs.scanNote")}</p>
          </div>
        )}

        <h2 className="sub-title">{t("docs.uploaded", { n: list.length })}</h2>
        {list.length === 0 && <p className="empty">{t("docs.none")}</p>}
        <div className="grid">
          {list.map((doc) => (
            <article className="card" key={doc.id}>
              <div className="row between">
                <strong className="break">{doc.filename}</strong>
                <span className={`badge ${doc.review_status === "confirmed" ? "green" : "amber"}`}>
                  {doc.review_status === "confirmed" ? t("docs.confirmed") : t("docs.checkNeeded")}
                </span>
              </div>
              <p className="small muted">
                {[doc.doc_type_label, docMethodLabel(lang, doc.method),
                  t("docs.fieldsRead", { n: Math.round((doc.confidence || 0) * 100) })].filter(Boolean).join(" · ")}
              </p>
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
                <button className="btn ghost small" onClick={() => openFile(doc)}>{t("docs.openFile")}</button>
                {doc.review_status !== "confirmed" && (
                  <button className="btn primary small" onClick={() => confirm(doc)}>{t("docs.confirm")}</button>
                )}
                <button className="btn ghost small" onClick={() => remove(doc)}>{t("docs.delete")}</button>
              </div>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}

function Readiness() {
  const { t, lang } = useLang();
  const [data, setData] = useState(null);
  const [detail, setDetail] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const texts = useMemo(() => {
    const list = (data?.items || []).map((item) => item.name);
    if (detail) {
      list.push(detail.scheme.name, detail.scheme.department, detail.guide.note,
        ...detail.guide.steps,
        ...detail.checklist.items.flatMap((item) => [item.label, item.note]),
        ...detail.checklist.extra.flatMap((item) => [item.label, item.note]));
    }
    return list;
  }, [data, detail]);
  const { tr } = useTranslated(texts, lang);

  useEffect(() => {
    api("/api/readiness").then(setData).catch((err) => setError(err.message));
  }, []);

  async function open(schemeId) {
    setBusy(t("read.checking")); setError("");
    try {
      setDetail(await api(`/api/schemes/${schemeId}/readiness`));
    } catch (err) {
      setError(err.message);
    } finally { setBusy(""); }
  }

  const detailSpoken = detail
    ? [tr(detail.scheme.name), ...detail.checklist.items.map((i) => `${tr(i.label)}: ${i.state.replace(/_/g, " ")}`)]
      .join(". ")
    : "";

  return (
    <section className="section">
      <div className="container">
        <PageHeader title={t("read.title")} sub={t("read.sub")} />
        {error && <p className="alert error">{error}</p>}
        {busy && <p className="alert info"><span className="spinner" />{busy}</p>}

        {!data && !error && <p className="muted">{t("read.loading")}</p>}
        {data && data.items.length === 0 && <p className="empty">{t("read.empty")}</p>}
        {data && data.items.map((item) => (
          <article className="card row between" key={item.scheme_id}>
            <div>
              <strong>{tr(item.name)}</strong>
              <p className="small muted">
                {item.ready
                  ? t("read.allReady")
                  : t("read.summary", { missing: item.missing, review: item.review, required: item.required })}
              </p>
            </div>
            <button className="btn ghost small" onClick={() => open(item.scheme_id)}>{t("read.open")}</button>
          </article>
        ))}

        {detail && (
          <div className="card print-area">
            <div className="row between no-print">
              <button className="link" onClick={() => setDetail(null)}>{t("read.close")}</button>
              <SpeakButton text={detailSpoken} compact />
            </div>
            <h2>{tr(detail.scheme.name)}</h2>
            <p className="small muted">{tr(detail.scheme.department)}</p>
            <h3>{t("read.documents")}</h3>
            {detail.checklist.items.length === 0 && <p className="muted">{detail.checklist.note}</p>}
            <ul className="checks">
              {detail.checklist.items.map((i) => (
                <li key={i.type} className={i.state === "confirmed" ? "pass" : i.state === "missing" ? "bad" : "warn"}>
                  {tr(i.label)} — {i.state.replace(/_/g, " ")}. {tr(i.note)}
                </li>
              ))}
            </ul>
            {detail.checklist.extra.length > 0 && (
              <>
                <h3>{t("read.other")}</h3>
                <ul className="checks">
                  {detail.checklist.extra.map((i) => <li key={i.type} className="warn">{tr(i.label)} — {tr(i.note)}</li>)}
                </ul>
              </>
            )}
            <h3>{t("read.steps")}</h3>
            <p className="small muted">{tr(detail.guide.note)}</p>
            <ol className="steps-list">{detail.guide.steps.map((s, i) => <li key={i}>{tr(s)}</li>)}</ol>
            <div className="row no-print">
              <a className="btn primary" href={detail.guide.apply_url} target="_blank" rel="noreferrer">{t("card.open")}</a>
              <button className="btn ghost" onClick={() => window.print()}>{t("read.print")}</button>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}

function Deadlines() {
  const { t, lang } = useLang();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api("/api/deadlines").then(setData).catch((err) => setError(err.message));
  }, []);

  const texts = useMemo(() => (data
    ? [...data.open, ...data.closed, ...data.unknown].flatMap((s) => [s.name, s.deadline_source]).concat([data.note])
    : []), [data]);
  const { tr } = useTranslated(texts, lang);

  const sections = data
    ? [["dl.open", data.open, "green"], ["dl.closed", data.closed, "red"], ["dl.unknown", data.unknown, "grey"]]
    : [];

  return (
    <section className="section">
      <div className="container">
        <PageHeader title={t("dl.title")} sub={t("dl.sub")} />
        {error && <p className="alert error">{error}</p>}
        {data && data.open.length + data.closed.length + data.unknown.length === 0 && (
          <p className="empty">{t("dl.none")}</p>
        )}
        {sections.map(([titleKey, items, tone]) => items.length > 0 && (
          <div className="group" key={titleKey}>
            <h2>{t(titleKey)} <span className="count">{items.length}</span></h2>
            <div className="grid">
              {items.map((s) => (
                <article className="card" key={s.id}>
                  <span className={`badge ${tone}`}>{s.closing_date || t("dl.noDate")}</span>
                  <h3>{tr(s.name)}</h3>
                  <p className="small muted">{tr(s.deadline_source) || t("dl.source")}</p>
                  <a className="btn ghost small" href={s.source_url} target="_blank" rel="noreferrer">{t("dl.check")}</a>
                </article>
              ))}
            </div>
          </div>
        ))}
        {data && <p className="alert note">{tr(data.note)}</p>}
      </div>
    </section>
  );
}

function Applications() {
  const { t, lang } = useLang();
  const [data, setData] = useState(null);
  const [saved, setSaved] = useState([]);
  const texts = useMemo(() => (data ? [data.note] : []), [data]);
  const { tr } = useTranslated(texts, lang);
  const [form, setForm] = useState({ scheme_id: "", reference_no: "", submitted_on: "", status: "submitted", notes: "" });
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      const [apps, savedList] = await Promise.all([api("/api/applications"), api("/api/saved")]);
      setData(apps);
      setSaved(savedList.items || []);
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
      setInfo(t("app.added"));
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
        <PageHeader title={t("app.title")} sub={t("app.note")} />
        {error && <p className="alert error">{error}</p>}
        {info && <p className="alert note">{info}</p>}

        <form className="card form" onSubmit={add}>
          <label className="full">{t("app.scheme")}
            <select value={form.scheme_id} onChange={(e) => setForm({ ...form, scheme_id: e.target.value })} required>
              <option value="">{t("app.chooseSaved")}</option>
              {saved.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
          <label>{t("app.ref")}
            <input value={form.reference_no} onChange={(e) => setForm({ ...form, reference_no: e.target.value })} />
          </label>
          <label>{t("app.sentOn")}
            <input type="date" value={form.submitted_on} onChange={(e) => setForm({ ...form, submitted_on: e.target.value })} />
          </label>
          <label>{t("app.status")}
            <select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
              {APP_STATUSES.map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}
            </select>
          </label>
          <label className="full">{t("app.notes")}
            <input value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
          </label>
          <button className="btn primary full" disabled={busy}>{busy ? t("app.saving") : t("app.add")}</button>
        </form>

        {!data && !error && <p className="muted">{t("app.loading")}</p>}
        {data && data.items.length === 0 && <p className="empty">{t("app.none")}</p>}
        {data && data.items.map((app) => (
          <article className="card row between" key={app.id}>
            <div>
              <strong>{app.scheme_name}</strong>
              <p className="small muted">
                {t("app.refShort")} {app.reference_no || t("app.notGiven")} ·{" "}
                {t("app.sentShort")} {app.submitted_on || t("app.unknown")} ·{" "}
                {t("app.statusShort")} {t(`statusShort.${app.status}`)}
              </p>
              {app.notes && <p className="small">{app.notes}</p>}
            </div>
            <select value={app.status} onChange={(e) => update(app, { status: e.target.value })} aria-label={t("app.status")}>
              {APP_STATUSES.map((s) => <option key={s} value={s}>{t(`statusShort.${s}`)}</option>)}
            </select>
          </article>
        ))}
        {data && <p className="small muted">{tr(data.note)}</p>}
      </div>
    </section>
  );
}

function Saved() {
  const { t, lang } = useLang();
  const [items, setItems] = useState([]);
  const [picked, setPicked] = useState([]);
  const [combo, setCombo] = useState(null);
  const [error, setError] = useState("");
  const texts = useMemo(() => items.flatMap((s) => [s.name, s.department]), [items]);
  const { tr } = useTranslated(texts, lang);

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
        <PageHeader title={t("saved.title")} sub={t("saved.sub")} />
        {error && <p className="alert error">{error}</p>}
        {items.length === 0 && <p className="empty">{t("saved.none")}</p>}

        <div className="grid">
          {items.map((s) => (
            <article className="card" key={s.id}>
              <label className="inline">
                <input type="checkbox" checked={picked.includes(s.id)} onChange={() => toggle(s.id)} />
                <strong>{tr(s.name)}</strong>
              </label>
              <p className="small muted">{tr(s.department)}</p>
              <p className="small">
                <span className={`badge ${s.verification_status === "verified_source" ? "blue" : "amber"}`}>
                  {s.verification_status.replace(/_/g, " ")}
                </span>
              </p>
              <a className="btn ghost small" href={s.source_url} target="_blank" rel="noreferrer">{t("saved.source")}</a>
            </article>
          ))}
        </div>

        {items.length >= 2 && (
          <button className="btn primary" onClick={check} disabled={picked.length < 2}>
            {t("saved.check", { n: picked.length || 0 })}
          </button>
        )}

        {combo && (
          <div className="group">
            <h2>{t("saved.combo")}</h2>
            {combo.pairs.map((p, i) => (
              <article className="card" key={i}>
                <span className={`badge ${p.verdict === "likely_incompatible" ? "red" : "amber"}`}>
                  {p.verdict.replace(/_/g, " ")}
                </span>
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
  const { t } = useLang();
  const [health, setHealth] = useState(null);
  const [items, setItems] = useState([]);
  const [rules, setRules] = useState([]);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  async function load() {
    try {
      const [h, s, r] = await Promise.all([api("/api/admin/health"), api("/api/admin/schemes"),
        api("/api/admin/rules?limit=200")]);
      setHealth(h);
      setItems(s.items || []);
      setRules(r.items || []);
    } catch (err) { setError(err.message); }
  }

  useEffect(() => { load(); }, []);

  async function setRule(id, status) {
    setError("");
    try {
      await api(`/api/admin/rules/${id}`, { method: "PATCH", body: JSON.stringify({ status }) });
      await load();
    } catch (err) { setError(err.message); }
  }

  async function refreshSources() {
    setError(""); setNotice("");
    try {
      const result = await api("/api/admin/refresh", { method: "POST" });
      setNotice(t("admin.refreshDone", { checked: result.checked, failed: result.failed }));
      await load();
    } catch (err) { setError(err.message); }
  }

  async function mark(id, verification_status) {
    try {
      await api(`/api/admin/schemes/${id}`, { method: "PATCH", body: JSON.stringify({ verification_status }) });
      await load();
    } catch (err) { setError(err.message); }
  }

  return (
    <section className="section">
      <div className="container">
        <PageHeader title={t("admin.title")} />
        {error && <p className="alert error">{error}</p>}
        {notice && <p className="alert note">{notice}</p>}
        {health && (
          <div className="card">
            <p className="small">
              {t("admin.counts", {
                schemes: health.schemes, users: health.users, documents: health.documents,
                ocr: health.ocr.ocr ? health.ocr.engine : "off",
              })}
            </p>
            <p className="small muted">{t("admin.storage", { db: health.storage.db })}</p>
          </div>
        )}
        <h2 className="sub-title">{t("admin.rulesTitle")} <span className="count">{rules.length}</span></h2>
        <p className="muted small">{t("admin.rulesNote")}</p>
        <div className="row">
          <button className="btn ghost small" onClick={refreshSources}>{t("admin.refresh")}</button>
        </div>
        {rules.length === 0 && <p className="empty">{t("admin.noRules")}</p>}
        {rules.map((r) => (
          <article className="card" key={r.id}>
            <div className="row between">
              <strong className="break">{r.scheme_name}</strong>
              <span className={`badge ${r.status === "approved" ? "green" : r.status === "rejected" ? "red" : "amber"}`}>{r.status}</span>
            </div>
            <p className="small">{r.field.replace(/_/g, " ")}: <strong>{Array.isArray(r.expected) ? r.expected.join(", ") : r.expected}</strong></p>
            {r.quote && <p className="small muted">“{r.quote}”</p>}
            <div className="row">
              <a className="small" href={r.source_url} target="_blank" rel="noreferrer">{t("admin.openSource")}</a>
              <button className="btn ghost small" onClick={() => setRule(r.id, "approved")}>{t("admin.approve")}</button>
              <button className="btn ghost small" onClick={() => setRule(r.id, "rejected")}>{t("admin.rejectRule")}</button>
            </div>
          </article>
        ))}

        <h2 className="sub-title">{t("admin.schemesTitle")}</h2>
        {items.length === 0 && <p className="empty">{t("admin.none")}</p>}
        {items.map((s) => (
          <article className="card" key={s.id}>
            <div className="row between">
              <strong>{s.name}</strong>
              <span className={`badge ${s.verification_status === "verified_source" ? "blue" : "amber"}`}>
                {s.verification_status.replace(/_/g, " ")}
              </span>
            </div>
            <p className="small muted">{s.department}</p>
            <div className="row">
              <a className="small" href={s.source_url} target="_blank" rel="noreferrer">{t("admin.openSource")}</a>
              <button className="btn ghost small" onClick={() => mark(s.id, "verified_source")}>{t("admin.markChecked")}</button>
              <button className="btn ghost small" onClick={() => mark(s.id, "needs_verification")}>{t("admin.needsCheck")}</button>
                                <button className="btn ghost small" onClick={() => mark(s.id, "rejected")}>{t("admin.reject")}</button>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
