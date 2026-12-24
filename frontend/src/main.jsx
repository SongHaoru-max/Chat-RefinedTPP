import { SiteExplorer } from "./site-explorer.jsx";
import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import logo from "../logo.png";
import motionSvg from "./transition.svg?raw";
import "./style.css";
import { ResultSummary } from "./summary.jsx";
import { Builder, Services, useNotebook } from "./notebook.jsx";
import "./workbench.css";
import { RichText, TableViewer, Journey, Education } from "./elements.jsx";
import { Orb, AssistantChat } from "./assistant-chat.jsx";
import {
  DesignChecks,
  CompareRuns,
  Replot,
  FigureGallery,
  ModelConfiguration,
} from "./review-panels.jsx";

import {
  IntakeRecommendation,
  DesignPanel,
  RunReview,
  ReportActions,
  ReportSettings,
} from "./agent-panels.jsx";

const active = (s) => ["queued", "running", "cancelling"].includes(s);
const label = (s) =>
  ({
    report_failed: "Report failed",
    succeeded: "Completed",
    failed: "Analysis failed",
    interrupted: "Interrupted",
    cancelling: "Cancelling",
    cancelled: "Cancelled",
    queued: "Queued",
    running: "Running",
  })[s] || "Draft";
const bytes = (n) =>
  n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.ceil(n / 1024) + " KB";
async function api(path, options = {}) {
  const r = await fetch("/api" + path, {
    credentials: "same-origin",
    ...options,
    headers: {
      "X-Requested-With": "RefinedTPP",
      ...(options.body instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
      ...options.headers,
    },
  });
  if (!r.ok) {
    let d;
    try {
      d = await r.json();
    } catch {
      d = { detail: "Request failed" };
    }
    throw new Error(
      Array.isArray(d.detail)
        ? d.detail.map((x) => x.msg).join("; ")
        : d.detail || `HTTP ${r.status}`,
    );
  }
  return r.json();
}
function Brand({ small = false }) {
  return (
    <div className={"brand " + (small ? "small" : "")}>
      <img src={logo} alt="Refined-TPP logo" />
      <div>
        Chat-RefinedTPP<small>UPLOAD. ANALYZE. UNDERSTAND.</small>
      </div>
    </div>
  );
}
function Transition({ done }) {
  const ref = useRef();
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      done();
      return;
    }
    let id, start;
    const root = ref.current;
    const $ = (s) => root.querySelector(s);
    const clamp = (x) => Math.max(0, Math.min(1, x));
    const ease = (x) => {
      x = clamp(x);
      if (x === 0 || x === 1) return x;
      let lo = 0,
        hi = 1,
        u = x;
      for (let i = 0; i < 22; i++) {
        u = (lo + hi) / 2;
        const v =
          3 * (1 - u) ** 2 * u * 0.4 + 3 * (1 - u) * u * u * 0.2 + u ** 3;
        if (v < x) lo = u;
        else hi = u;
      }
      return 3 * (1 - u) * u * u + u ** 3;
    };
    const p = (t, a, b) => ease((t - a) / (b - a));
    const tick = (now) => {
      start ??= now;
      let t = now - start;
      const b = p(t, 260, 1150),
        c = p(t, 760, 1300),
        d = p(t, 1080, 1640);
      $("#wave-reveal-rect").setAttribute("width", 660 * p(t, 100, 1000));
      $("#mark-reveal-rect").setAttribute("height", 600 * b);
      $("#mark-r").setAttribute("opacity", 0.1 + 0.9 * b);
      $("#accent-delta").setAttribute("opacity", c);
      $("#accent-delta").setAttribute(
        "transform",
        `translate(500 260) scale(${0.9 + 0.1 * c}) translate(-500 -260)`,
      );
      $("#word-reveal-rect").setAttribute("width", 900 * d);
      $("#wordmark").setAttribute("opacity", d);
      root.style.opacity = 1 - p(t, 1960, 2320);
      if (t >= 2350) done();
      else id = requestAnimationFrame(tick);
    };
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, []);
  return (
    <div className="transition" ref={ref}>
      <button className="skip" onClick={done}>
        Skip intro →
      </button>
      <div dangerouslySetInnerHTML={{ __html: motionSvg }} />
      <p>THERMAL PROFILING, THOUGHTFULLY GUIDED.</p>
    </div>
  );
}
function Landing({ signIn, signUp, open }) {
  return (
    <div className="landing">
      <nav>
        <Brand />
        <div>
          <a href="#workflow">Workflow</a>
          <a href="#resources">Resources</a>
          <button onClick={signIn}>Sign in</button>
          <button className="dark" onClick={signUp}>
            Sign up ↗
          </button>
        </div>
      </nav>
      <main>
        <section className="hero">
          <div className="floating-fragment fragment-input" aria-hidden="true">
            <small>INPUTS / DESIGN</small>
            <strong>Every condition, mapped.</strong>
            <div className="fragment-file">▤ Protein quantification</div>
            <div className="fragment-pairs">
              BR1 129 / 126
              <br />
              BR2 130 / 127
              <br />
              BR3 131 / 128
            </div>
          </div>
          <div
            className="floating-fragment fragment-evidence"
            aria-hidden="true"
          >
            <small>RESULTS / PROVENANCE</small>
            <strong>Keep the evidence.</strong>
            <div className="fragment-tags">
              <span>Tables</span>
              <span>Figures</span>
              <span>Frozen settings</span>
            </div>
            <div className="fragment-file">↗ A report you can trace</div>
          </div>
          <p className="eyebrow">REFINED ANALYSIS. CLEARER DISCOVERIES.</p>
          <h1>
            Your data.
            <br />A more <em>thoughtful</em> workflow.
          </h1>
          <p className="subtitle">
            From protein quantification to glycosite evidence.
            <br />
            One guided workspace for analysis you can inspect and reproduce.
          </p>
          <div className="hero-actions">
            <button className="dark" onClick={open}>
              Start analysis →
            </button>
            <a href="#demo">View demo ↗</a>
          </div>
          <div className="hero-tags">
            <span>P2 · Whole proteome</span>
            <span>G2 · N-glycosites</span>
            <span>Local · 1.0.0</span>
          </div>
          <div className="hero-line" aria-hidden="true">
            <i />
            <b />
          </div>
        </section>
        <section id="workflow" className="workflow">
          <div>
            <p className="eyebrow">A WORKFLOW YOU CAN FOLLOW</p>
            <h2>Every step, in context.</h2>
          </div>
          <div className="flow-grid">
            {[
              [
                "01",
                "Bring your data",
                "Upload PEAKS reporter tables and map your conditions explicitly.",
              ],
              [
                "02",
                "Inspect the analysis",
                "Review fixed biological-replicate pairing, QC and the recorded statistical route.",
              ],
              [
                "03",
                "Keep the evidence",
                "Download tables, figures, parameters, logs and an execution report.",
              ],
            ].map(([n, t, d]) => (
              <article key={n}>
                <span>{n}</span>
                <h3>{t}</h3>
                <p>{d}</p>
              </article>
            ))}
          </div>
        </section>
        <section id="demo" className="demo-teaser">
          <div>
            <p className="eyebrow">MEET YOUR WORKSPACE</p>
            <h2>One task. All the context.</h2>
            <p>
              Conversation in the center. Inputs, parameters and results beside
              it. Each run keeps its own immutable snapshot.
            </p>
            <button className="dark" onClick={open}>
              Try a synthetic example →
            </button>
          </div>
          <div className="teaser-window">
            <div className="window-top">
              <span className="window-dots" aria-hidden="true">
                ● ● ●
              </span>
              <span className="window-title">Workspace / P2 example</span>
            </div>
            <div className="teaser-content">
              <Orb theme="dark" label="Workspace ready" />
              <strong>Ready when you are.</strong>
              <p className="teaser-flow">
                Upload <span>→</span> Validate <span>→</span> Execute{" "}
                <span>→</span> Results
              </p>
              <small>
                Synthetic examples demonstrate execution, not method
                performance.
              </small>
            </div>
          </div>
        </section>
        <section id="resources" className="resources">
          <h2>Built to be understood.</h2>
          <p>
            Keep using the original scripts in your IDE. The local package
            includes both branches, a user guide and a developer manual.
          </p>
          <div className="resource-links">
            <a href="/api/resources/user-guide">User guide ↓</a>
            <a href="/api/resources/developer-guide">Developer guide ↓</a>
            <a href="/api/resources/site-guide">Site explorer guide ↓</a>
            <a href="/api/resources/api-setup">Connect your model ↓</a>
            <a href="/api/resources/P2.py">P2 script ↓</a>
            <a href="/api/resources/G2.py">G2 script ↓</a>
          </div>
          <p className="muted">
            Paper and experimental benchmark materials will be added alongside
            the publication.
          </p>
        </section>
      </main>
      <footer>
        <Brand small />
        <span>Scientific workflows, with a visible reasoning trail.</span>
      </footer>
    </div>
  );
}
function Auth({ mode, setMode, success, back, fail }) {
  const [email, setEmail] = useState(""),
    [password, setPassword] = useState(""),
    [busy, setBusy] = useState(false);
  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    try {
      success(
        await api("/auth/" + mode, {
          method: "POST",
          body: JSON.stringify({ email, password }),
        }),
      );
    } catch (e) {
      fail(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="auth">
      <button className="back" onClick={back}>
        ← Back to home
      </button>
      <div className="auth-copy">
        <Brand />
        <h1>
          Make room
          <br />
          for discovery.
        </h1>
        <p>
          Bring your evidence.
          <br />
          Keep your analysis reproducible.
        </p>
      </div>
      <form onSubmit={submit}>
        <p className="eyebrow">YOUR RESEARCH WORKSPACE</p>
        <h2>{mode === "signup" ? "Create your account." : "Welcome back."}</h2>
        <p className="muted">
          Accounts and data stay on this local installation.
        </p>
        <label>
          Email
          <input
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>
        <label>
          Password
          <input
            type="password"
            autoComplete={
              mode === "signup" ? "new-password" : "current-password"
            }
            minLength={10}
            maxLength={256}
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        <small>At least 10 characters.</small>
        <button className="dark" disabled={busy}>
          {busy
            ? "Please wait…"
            : mode === "signup"
              ? "Create account →"
              : "Sign in →"}
        </button>
        <button
          type="button"
          className="link"
          onClick={() => setMode(mode === "signup" ? "signin" : "signup")}
        >
          {mode === "signup"
            ? "Already have an account? Sign in"
            : "New here? Create an account"}
        </button>
      </form>
    </div>
  );
}
function Modal({ title, children, close, visible = true }) {
  const ref = useRef();
  useEffect(() => {
    if (visible && !ref.current.open) ref.current.showModal();
    if (!visible && ref.current.open) ref.current.close();
  }, [visible]);
  return (
    <dialog ref={ref} inert={!visible} onCancel={close}>
      <div className="dialog-top">
        <h2>{title}</h2>
        <button onClick={close} aria-label="Close dialog">
          ×
        </button>
      </div>
      {children}
    </dialog>
  );
}
function Workspace({ user, logout, home, fail }) {
  const [tasks, setTasks] = useState([]),
    [selected, setSelected] = useState(null),
    [detail, setDetail] = useState(null),
    [config, setConfig] = useState(null),
    [tab, setTab] = useState("inputs"),
    [search, setSearch] = useState(""),
    [trash, setTrash] = useState(false),
    [modal, setModal] = useState(null),
    [manageId, setManageId] = useState(null),
    [newBranch, setNewBranch] = useState("P2"),
    [name, setName] = useState(""),
    [chat, setChat] = useState(""),
    [runId, setRunId] = useState(null),
    [run, setRun] = useState(null),
    [pending, setPending] = useState(false),
    [note, setNote] = useState(""),
    [uploading, setUploading] = useState(false),
    [table, setTable] = useState(null),
    [showJourney, setShowJourney] = useState(true),
    [turns, setTurns] = useState({}),
    [opening, setOpening] = useState(false);
  const navigation = useRef(0),
    listSeq = useRef(0),
    detailSeq = useRef(0),
    runSeq = useRef(0);
  const selectedRef = useRef(null),
    runRef = useRef(null);
  const didUnmount = useRef(false);
  useEffect(() => {
    didUnmount.current = false;
    return () => {
      didUnmount.current = true;
      navigation.current++;
    };
  }, []);
  const activeTask = tasks.find((t) => t.id === selected);
  const activeTurn = turns[selected] || activeTask?.active_turn;
  const reportBusy = Object.values(run?.report_jobs || {}).some(
    (j) => j && active(j.status),
  );
  function changeRun(id) {
    runSeq.current++;
    runRef.current = id;
    setRunId(id);
    setRun(null);
    setNote("");
    setQuestion(null);
    setExplorer(null);
    showExplorer(null);
    setTable(null);
    setOverview(false);
    setBuilder(false);
  }
  function showTask(d) {
    selectedRef.current = d?.id || null;
    detailSeq.current++;
    setDetail(d);
    setChecks(null);
    setSelected(d?.id || null);
    setConfig(d?.config || null);
    changeRun(d?.runs?.[0]?.id || null);
    setTab("inputs");
    setModal(null);
    setTrash(false);
  }
  function turnStatus(tid, info) {
    setTurns((prev) => {
      const next = { ...prev };
      if (info) next[tid] = info;
      else delete next[tid];
      return next;
    });
  }
  const [typeface, setTypeface] = useState(() => {
    try {
      return localStorage.getItem("refinedtpp:workspace-font") === "arial"
        ? "arial"
        : "classic";
    } catch {
      return "classic";
    }
  });
  function switchTypeface(e) {
    const font = e.target.value;
    setTypeface(font);
    try {
      localStorage.setItem("refinedtpp:workspace-font", font);
    } catch {
      /* In private mode, retain the choice in this tab. */
    }
  }
  const [explorer, showExplorer] = useState(null),
    [visibleExplorer, reveal] = useState(false);
  const [overview, setOverview] = useState(false);
  const [builder, setBuilder] = useState(false),
    [services, setServices] = useState(false);
  const book = useNotebook(
    api,
    run?.analysis_status === "succeeded" ? run.id : null,
  );
  function setExplorer(next) {
    reveal(Boolean(next));
    if (next)
      showExplorer((prev) => ({
        ...next,
        generation:
          (prev?.generation || 0) +
          (prev?.rid !== next.rid || next.initial || next.fresh ? 1 : 0),
      }));
  }
  function openReport() {
    reveal(false);
    setTable(null);
    setBuilder(true);
  }
  function askSelection(attachment) {
    setQuestion({
      text: "Review this selection and distinguish the measured evidence from reference annotations.",
      attachment,
    });
    reveal(false);
    setTable(null);
    document
      .querySelector(".conversation")
      ?.scrollIntoView({ block: "nearest" });
  }
  const [artifactSearch, setArtifactSearch] = useState("");
  useEffect(() => {
    setArtifactSearch("");
    setOverview(false);
    setExplorer(null);
    showExplorer(null);
    setTable(null);
    setBuilder(false);
    setQuestion(null);
  }, [selected, runId]);
  const [question, setQuestion] = useState(null);
  const [intakeText, setIntakeText] = useState(""),
    [intakeMessages, setIntakeMessages] = useState([]),
    [intakeBusy, setIntakeBusy] = useState(false);
  const [intakeRevision, setIntakeRevision] = useState(0);
  const [modelSettings, setModelSettings] = useState(null);
  useEffect(() => {
    api("/intake")
      .then(setIntakeMessages)
      .catch((e) => fail(e.message));
    api("/health")
      .then(setModelSettings)
      .catch(() => {});
  }, []);
  async function sendIntake(e) {
    e.preventDefault();
    if (!intakeText.trim() || intakeBusy) return;
    setIntakeBusy(true);
    try {
      setIntakeMessages(
        await api("/intake", {
          method: "POST",
          body: JSON.stringify({ text: intakeText }),
        }),
      );
      setIntakeText("");
    } catch (e) {
      fail(e.message);
    } finally {
      setIntakeBusy(false);
    }
  }
  async function workspaceHome() {
    const token = ++navigation.current;
    setOpening(true);
    try {
      const messages = await api("/intake");
      if (token !== navigation.current) return;
      setIntakeMessages(messages);
      showTask(null);
      setIntakeRevision((v) => v + 1);
    } catch (e) {
      if (token === navigation.current) fail(e.message);
    } finally {
      if (token === navigation.current) setOpening(false);
    }
  }
  async function resetIntake() {
    setIntakeBusy(true);
    try {
      await api("/intake/reset", { method: "POST" });
      setIntakeMessages([]);
      setIntakeText("");
      setIntakeRevision((v) => v + 1);
      return true;
    } catch (e) {
      fail(e.message);
      return false;
    } finally {
      setIntakeBusy(false);
    }
  }
  const [checks, setChecks] = useState(null),
    [connection, setConnection] = useState("");
  const loadTable = React.useCallback(
    (q, offset) =>
      api(
        table?.slot
          ? `/tasks/${selected}/files/${table.slot}/preview`
          : `/runs/${table?.rid}/table?path=${encodeURIComponent(table?.path || "")}&q=${encodeURIComponent(q)}&offset=${offset}`,
      ),
    [table, selected],
  );
  async function refresh() {
    const seq = ++listSeq.current;
    const ts = await api("/tasks");
    if (seq === listSeq.current && !didUnmount.current) setTasks(ts);
    return ts;
  }
  async function refreshReport(id) {
    if (runRef.current !== id) return;
    const seq = ++runSeq.current;
    const updated = await api("/runs/" + id);
    if (
      seq === runSeq.current &&
      runRef.current === id &&
      updated.id === id &&
      updated.task_id === selectedRef.current
    )
      setRun(updated);
  }
  async function refreshDetail(id, copy = false) {
    if (id !== selectedRef.current || didUnmount.current) return;
    const seq = ++detailSeq.current;
    const d = await api("/tasks/" + id);
    if (seq !== detailSeq.current || selectedRef.current !== id || d.id !== id)
      return;
    setDetail(d);
    // A response for a different run must never change an unsaved form.
    if (copy) {
      setConfig(d.config);
      setTab("parameters");
      setChecks(null);
    }
    setTasks((ts) =>
      ts.map((t) => (t.id === id ? { ...t, active_turn: d.active_turn } : t)),
    );
    return d;
  }
  async function choose(id) {
    const token = ++navigation.current;
    setOpening(true);
    try {
      const d = await api("/tasks/" + id);
      if (token !== navigation.current || d.id !== id) return;
      showTask(d);
      setTasks((ts) =>
        ts.map((t) => (t.id === id ? { ...t, active_turn: d.active_turn } : t)),
      );
    } catch (e) {
      if (token === navigation.current) fail(e.message);
    } finally {
      if (token === navigation.current) setOpening(false);
    }
  }
  useEffect(() => {
    let alive = true,
      inFlight = false;
    async function poll() {
      if (!alive || inFlight) return;
      inFlight = true;
      try {
        await Promise.all([refresh(), runId ? refreshReport(runId) : null]);
      } catch (e) {
        if (alive) fail(e.message);
      } finally {
        inFlight = false;
      }
    }
    const visible = () => {
      if (!document.hidden) poll();
    };
    poll();
    const timer = setInterval(visible, 1500);
    document.addEventListener("visibilitychange", visible);
    return () => {
      alive = false;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", visible);
    };
  }, [runId, selected]);
  // On re-entry the SSE stream may belong to a different browser tab.
  // Reconcile the saved transcript when that turn finishes.
  const watched = useRef(null);
  useEffect(() => {
    const previous = watched.current;
    watched.current = activeTurn && !turns[selected] ? selected : null;
    if (previous && previous === selected && !activeTurn) {
      refreshDetail(selected).catch((e) => {
        if (selected === selectedRef.current) fail(e.message);
      });
    }
  }, [selected, !!activeTurn, !!turns[selected]]);
  async function guard(fn) {
    setPending(true);
    try {
      await fn();
    } catch (e) {
      fail(e.message);
    } finally {
      setPending(false);
    }
  }
  async function create(e) {
    e.preventDefault();
    await guard(async () => {
      const d = await api("/tasks", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim() || `Untitled ${newBranch} analysis`,
          branch: newBranch,
          initial_intent: selected
            ? ""
            : intakeMessages
                .filter((m) => m.role === "user")
                .map((m) => m.content)
                .join("\n")
                .slice(-4000),
        }),
      });
      setModal(null);
      setIntakeMessages([]);
      setIntakeText("");
      setIntakeRevision((v) => v + 1);
      await refresh();
      await choose(d.id);
    });
  }
  async function save() {
    await api(`/tasks/${selected}/config`, {
      method: "PUT",
      body: JSON.stringify(config),
    });
  }
  async function validate() {
    await guard(async () => {
      await save();
      const d = await api(`/tasks/${selected}/validate`, { method: "POST" });
      setChecks(d);
      setDetail((p) => ({ ...p, config }));
      setNote(
        d.ok
          ? "Saved configuration checked. Review findings below."
          : "Review input errors below.",
      );
    });
  }
  async function start(reviewToken) {
    setModal(null);
    await guard(async () => {
      const r = await api(`/tasks/${selected}/runs`, {
        method: "POST",
        body: JSON.stringify({ review_token: reviewToken }),
      });
      if (selectedRef.current !== selected) return;
      changeRun(r.id);
      setTab("results");
      setNote("Queued. This run has a frozen input and parameter snapshot.");
      await refresh();
    });
  }
  async function fileUpload(slot, file) {
    if (!file) return;
    setUploading(true);
    const tid = selected;
    try {
      const form = new FormData();
      form.append("file", file);
      const f = await api(`/tasks/${tid}/files/${slot}`, {
        method: "POST",
        body: form,
      });
      if (selectedRef.current !== tid) return;
      const d = await refreshDetail(tid);
      if (!d || selectedRef.current !== tid) return;
      if (slot !== "fasta") {
        setConfig((c) => {
          const names = {};
          f.inspection.samples.forEach((s, i) => {
            names[s.id] =
              c[slot + "_samples"]?.[s.id] ||
              (slot === "peptide"
                ? i === 0
                  ? "N-Glyco"
                  : `Group ${s.id}`
                : detail.branch === "P2"
                  ? i === 0
                    ? "Vehicle"
                    : `Treatment ${s.id}`
                  : i === 0
                    ? "control"
                    : `Protein ${s.id}`);
          });
          return { ...c, [slot + "_samples"]: names };
        });
      }
      setChecks(null);
      setNote(
        "File uploaded. Review sample names and save or validate the configuration.",
      );
    } catch (e) {
      fail(e.message);
    } finally {
      setUploading(false);
    }
  }
  async function synthetic() {
    await guard(async () => {
      const d = await api(`/tasks/${selected}/example`, { method: "POST" });
      if (selectedRef.current !== selected) return;
      setDetail((p) => ({ ...p, ...d, messages: p.messages }));
      setConfig(d.config);
      setChecks(null);
      setNote(
        "Synthetic plumbing data loaded — not experimental or benchmark data.",
      );
      await refresh();
    });
  }
  async function mutate(body, id = selected) {
    await api("/tasks/" + id, { method: "PATCH", body: JSON.stringify(body) });
    await refresh();
  }
  const modelMode = modelSettings
    ? modelSettings.assistant === "model"
    : user.assistant_mode === "model";
  const current = activeTask,
    branch = detail?.branch,
    latest = current?.runs[0],
    busy = active(latest?.status),
    visible = tasks.filter(
      (t) =>
        Boolean(t.deleted) === trash &&
        t.name.toLowerCase().includes(search.toLowerCase()),
    );
  useEffect(() => {
    const handler = (e) => {
      if (tasks.some((t) => t.runs.some((r) => active(r.status)))) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [tasks]);
  const field = (key, value) => setConfig((c) => ({ ...c, [key]: value }));
  return (
    <div className="workspace" data-font={typeface}>
      <aside className="sidebar">
        <button
          className="brand-button"
          disabled={pending || uploading}
          onClick={home}
        >
          <Brand small />
        </button>
        <button
          className="workspace-home"
          disabled={pending || uploading || intakeBusy}
          onClick={workspaceHome}
        >
          Workspace home
        </button>
        <button
          className="new-task"
          disabled={pending || uploading || intakeBusy}
          onClick={async () => {
            if (await resetIntake()) await workspaceHome();
          }}
        >
          ＋ New task
        </button>
        <label className="search">
          <span className="sr-only">Search tasks</span>
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search tasks…"
          />
        </label>
        <div className="side-heading">
          {trash ? "TRASH" : "YOUR TASKS"} <span>{visible.length}</span>
        </div>
        <div className="task-list">
          {visible.map((t) => (
            <div
              key={t.id}
              className={"task-row " + (t.id === selected ? "selected" : "")}
            >
              <button
                className="task-open"
                disabled={
                  Boolean(t.deleted) || pending || uploading || intakeBusy
                }
                onClick={() => choose(t.id)}
              >
                <span>{t.branch}</span>
                <div>
                  {t.name}
                  <small className={"state " + (t.runs[0]?.status || "draft")}>
                    {label(t.runs[0]?.status)}
                    {turns[t.id] || t.active_turn ? " · Agent active" : ""}
                  </small>
                </div>
              </button>
              {trash ? (
                <button
                  aria-label={"Restore " + t.name}
                  onClick={() => guard(() => mutate({ deleted: false }, t.id))}
                >
                  ↶
                </button>
              ) : (
                <button
                  disabled={pending || uploading}
                  aria-label={"Manage " + t.name}
                  onClick={() => {
                    setManageId(t.id);
                    setName(t.name);
                    setModal("manage");
                  }}
                >
                  •••
                </button>
              )}
            </div>
          ))}
          {!visible.length && (
            <p className="empty-list">
              {search
                ? "No matching tasks."
                : trash
                  ? "Trash is empty."
                  : "Your next discovery starts here."}
            </p>
          )}
        </div>
        <div className="side-bottom">
          <button
            disabled={pending || uploading}
            onClick={() => {
              ++navigation.current;
              setOpening(false);
              setTrash(!trash);
            }}
          >
            {trash ? "← Back to tasks" : "⌫ Trash"}
          </button>
          <button onClick={() => setModal("guide")}>? Quick guide</button>
          <div className="account">
            <span>{user.email}</span>
            <button disabled={pending || uploading} onClick={logout}>
              Sign out
            </button>
          </div>
        </div>
      </aside>
      <main className="work-main" inert={opening} aria-busy={opening}>
        <header className="work-top">
          <div>
            Workspace <span>/ {current?.name || "Overview"}</span>
          </div>
          <span className="local-badge">LOCAL · 1.0.0</span>
        </header>
        {!detail || trash ? (
          <section className="welcome">
            <Orb />
            <p className="eyebrow">YOUR EVIDENCE, CONNECTED</p>
            <h1>What will you explore?</h1>
            <p>
              Start a P2 protein analysis or a G2 glycosite analysis.
              <br />
              Each task keeps its own data, conversation and run history.
            </p>
            <section
              className="intake-conversation"
              aria-label="Experiment intake"
            >
              <button
                className="intake-reset"
                disabled={intakeBusy || pending || uploading}
                onClick={resetIntake}
              >
                Start a new experiment
              </button>
              {intakeMessages.slice(-8).map((m) => (
                <article className={"intake-message " + m.role} key={m.id}>
                  <strong>
                    {m.role === "user"
                      ? "You"
                      : modelMode
                        ? "Experiment guide · model"
                        : "Experiment guide · local rules"}
                  </strong>
                  <RichText text={m.content} />
                </article>
              ))}
              <form className="welcome-intent" onSubmit={sendIntake}>
                <label htmlFor="intent">
                  What would you like to investigate?
                </label>
                <textarea
                  id="intent"
                  value={intakeText}
                  onChange={(e) => setIntakeText(e.target.value)}
                  maxLength={4000}
                  rows={3}
                  required
                  placeholder="Describe your experiment, conditions and available files…"
                />
                <button className="dark" disabled={intakeBusy}>
                  {intakeBusy
                    ? "Preparing guidance…"
                    : "Discuss my experiment →"}
                </button>
                <small>
                  Continue the conversation, then explicitly choose a branch
                  below. Your request will be kept with the new task.
                </small>
              </form>
            </section>
            <IntakeRecommendation
              api={api}
              revision={intakeMessages.length + ":" + intakeRevision}
              onChoose={(b) => {
                setNewBranch(b);
                setModal("new");
              }}
            />
            <div className="branch-choices">
              {[
                [
                  "P2",
                  "Whole-proteome analysis",
                  "Treatment vs Vehicle · matched biological replicates",
                ],
                [
                  "G2",
                  "N-glycosite analysis",
                  "Site Groups vs matched PQEs · sequence-aware mapping",
                ],
              ].map(([b, t, d]) => (
                <button
                  key={b}
                  onClick={() => {
                    setNewBranch(b);
                    setName("");
                    setTrash(false);
                    setModal("new");
                  }}
                >
                  <b>{b} ↗</b>
                  <strong>{t}</strong>
                  <span>{d}</span>
                </button>
              ))}
            </div>
            <div className="welcome-links">
              <a href="/api/resources/user-guide">User guide ↓</a>
              <button onClick={() => setModal("guide")}>
                Examples & workflow ↗
              </button>
            </div>
            <div className="overview-stats">
              <span>{tasks.filter((t) => !t.deleted).length} tasks</span>
              <span>
                {
                  tasks.flatMap((t) => t.runs).filter((r) => active(r.status))
                    .length
                }{" "}
                active runs
              </span>
              <span>
                {
                  tasks
                    .flatMap((t) => t.runs)
                    .filter((r) => r.status === "succeeded").length
                }{" "}
                completed runs
              </span>
            </div>
            <p className="quiet-note">
              {modelMode
                ? "Model connected · Chat, configuration and summaries are sent to the provider"
                : "Local rules assistant · No external model connected"}
            </p>
          </section>
        ) : (
          <>
            <section className="task-heading">
              <div>
                <p className="eyebrow">
                  {branch === "P2" ? "WHOLE-PROTEOME" : "N-GLYCOSITE"} ANALYSIS
                </p>
                <h1>{current?.name || detail.name}</h1>
              </div>
              <div className="run-controls">
                <span
                  className={
                    "state " + (run?.status || latest?.status || "draft")
                  }
                >
                  {label(run?.status || latest?.status)}
                </span>
                <button
                  className="run-button"
                  disabled={pending || uploading || busy || !!activeTurn}
                  onClick={() => setModal("review")}
                >
                  {busy ? "Run in progress…" : "Run analysis →"}
                </button>
              </div>
            </section>
            <button
              className="guide-toggle"
              onClick={() => setShowJourney(!showJourney)}
            >
              {showJourney ? "Hide guidance ↑" : "Show guidance ↓"}
            </button>
            {showJourney && (
              <Journey
                branch={branch}
                files={detail.files}
                tab={tab}
                setTab={setTab}
                run={run}
                review={() => setModal("review")}
              />
            )}
            <div className="analysis-grid">
              <section className="conversation">
                <div className="assistant-heading">
                  <Orb
                    state={
                      activeTurn
                        ? activeTurn.phase === "thinking"
                          ? "solving"
                          : activeTurn.phase === "composing"
                            ? "composing"
                            : "connecting"
                        : active(run?.status)
                          ? "working"
                          : "breathing"
                    }
                    label={
                      activeTurn
                        ? "Assistant responding"
                        : active(run?.status)
                          ? "Analysis running"
                          : "Ready"
                    }
                  />
                  <div>
                    <strong>RefinedTPP assistant</strong>
                    <small>
                      {modelMode ? "Model tools" : "Local rules"} · Branch{" "}
                      {branch} · Evidence-linked replies
                    </small>
                  </div>
                </div>
                <AssistantChat
                  key={detail.id + ":" + (runId || "")}
                  task={detail}
                  modelSettings={modelSettings}
                  selectedRunId={runId}
                  initialPrompt={question}
                  clearPrompt={() => {
                    if (
                      selectedRef.current === selected &&
                      runRef.current === runId
                    )
                      setQuestion((q) => (q === question ? null : q));
                  }}
                  api={api}
                  run={run}
                  activeTurn={activeTurn}
                  onBusy={(info) => turnStatus(detail.id, info)}
                  onRefresh={() => refreshDetail(detail.id)}
                  onReview={() => setModal("review")}
                  onProposal={(patch) => {
                    setConfig((c) => ({ ...c, ...patch }));
                    setTab("parameters");
                    setNote(
                      "Applied to draft. Save before asking Agent about these values.",
                    );
                  }}
                />
              </section>
              <aside className="drawer">
                <div className="drawer-tabs">
                  {["inputs", "parameters", "results", "learn"].map((t) => (
                    <button
                      key={t}
                      aria-pressed={tab === t}
                      onClick={() => setTab(t)}
                    >
                      {t[0].toUpperCase() + t.slice(1)}
                    </button>
                  ))}
                </div>
                {tab === "learn" && (
                  <div className="drawer-body">
                    <section className="sx-card">
                      {branch === "P2" && (
                        <>
                          <strong>Search protein literature</strong>
                          <p>
                            Open Results → Explore proteins, or type{" "}
                            <code>/pubmed GAPDH thermal</code> in the assistant.
                            P2 tests a PQE within a treatment contrast.
                          </p>
                        </>
                      )}
                      <strong>Explore an independent reference site</strong>
                      <p>
                        Check a residue in UniProt, inspect a PDB or AlphaFold
                        DB structure, and search PubMed. Try EGFR N361 without
                        uploading data.
                      </p>
                      <button onClick={() => setExplorer({})}>
                        Open site explorer
                      </button>
                    </section>
                    <Education branch={branch} />
                    <button
                      className="panel-button secondary"
                      onClick={() => setServices(true)}
                    >
                      Check services
                    </button>
                    <ModelConfiguration
                      api={api}
                      busy={pending || intakeBusy}
                      onChange={async () => {
                        setModelSettings(await api("/health"));
                      }}
                    />
                  </div>
                )}
                {tab === "inputs" && (
                  <div className="drawer-body">
                    <h3>Your data</h3>
                    <p>
                      PEAKS-style CSV headers must explicitly identify Sample N
                      and raw TMT126–131 reporters.
                    </p>
                    {(branch === "G2"
                      ? ["protein", "peptide", "fasta"]
                      : ["protein"]
                    ).map((slot) => (
                      <section
                        className="upload-slot"
                        key={slot}
                        onDragOver={(e) => e.preventDefault()}
                        onDrop={(e) => {
                          e.preventDefault();
                          if (!uploading && !pending)
                            fileUpload(slot, e.dataTransfer.files[0]);
                        }}
                      >
                        <div>
                          <strong>
                            {
                              {
                                protein: "Protein quantification",
                                peptide: "Enriched peptide evidence",
                                fasta: "UniProt sequences",
                              }[slot]
                            }
                          </strong>
                          <span>{slot === "fasta" ? "FASTA" : "CSV"}</span>
                        </div>
                        {detail.files[slot] ? (
                          <>
                            <p className="filename">
                              {detail.files[slot].name}
                            </p>
                            <small>
                              {bytes(detail.files[slot].size)} ·{" "}
                              {detail.files[slot].synthetic
                                ? "Synthetic fixture"
                                : "Header validated"}
                            </small>
                            {slot !== "fasta" && (
                              <button
                                className="preview-input"
                                onClick={() =>
                                  setTable({
                                    slot,
                                    title: detail.files[slot].name,
                                  })
                                }
                              >
                                Preview first 10 rows ↗
                              </button>
                            )}
                          </>
                        ) : (
                          <p>Drop a file here, or browse below</p>
                        )}
                        <label className="upload-button">
                          {uploading
                            ? "Uploading…"
                            : detail.files[slot]
                              ? "Replace file"
                              : "＋ Upload file"}
                          <input
                            type="file"
                            disabled={uploading || pending}
                            accept={
                              slot === "fasta" ? ".fa,.fasta,.faa" : ".csv"
                            }
                            onChange={(e) => {
                              fileUpload(slot, e.target.files[0]);
                              e.target.value = "";
                            }}
                          />
                        </label>
                      </section>
                    ))}
                    <button
                      className="panel-button"
                      disabled={pending || uploading}
                      onClick={validate}
                    >
                      Validate inputs & mapping
                    </button>
                    <DesignChecks report={checks} />
                    {!Object.keys(detail.files).length && (
                      <button
                        className="panel-button secondary"
                        disabled={pending}
                        onClick={synthetic}
                      >
                        Load synthetic example
                      </button>
                    )}
                    <p className="quiet-note">
                      Header validation is a preflight check. Full data
                      validation happens inside the analysis script.
                    </p>
                    <DesignPanel
                      key={"design:" + detail.id}
                      task={detail}
                      api={api}
                      disabled={pending || uploading}
                      onRefresh={() => refreshDetail(detail.id)}
                    />
                    <TaskContinuity task={detail} />
                    <ReportSettings
                      key={"preferences:" + detail.id}
                      task={detail}
                      api={api}
                      disabled={pending || uploading}
                      onRefresh={() => refreshDetail(detail.id)}
                    />
                  </div>
                )}
                {tab === "parameters" && config && (
                  <div className="drawer-body">
                    <h3>Analysis configuration</h3>
                    <p>
                      Map the detected sample blocks. Channel pairing stays
                      fixed in the original scripts.
                    </p>
                    {["protein", ...(branch === "G2" ? ["peptide"] : [])].map(
                      (slot) => (
                        <fieldset key={slot}>
                          <legend>
                            {slot === "protein"
                              ? "Protein samples"
                              : "Peptide groups"}
                          </legend>
                          {detail.files[slot]?.inspection?.samples?.map((s) => (
                            <label key={s.id}>
                              Sample {s.id}
                              <input
                                maxLength={60}
                                value={config[slot + "_samples"][s.id] || ""}
                                onChange={(e) =>
                                  field(slot + "_samples", {
                                    ...config[slot + "_samples"],
                                    [s.id]: e.target.value,
                                  })
                                }
                              />
                            </label>
                          ))}
                          {!detail.files[slot] && (
                            <p>Upload this CSV to detect samples.</p>
                          )}
                        </fieldset>
                      ),
                    )}
                    {branch === "P2" ? (
                      <label>
                        Vehicle / normalization anchor
                        <select
                          value={config.vehicle}
                          onChange={(e) => field("vehicle", e.target.value)}
                        >
                          <option value="">Select anchor</option>
                          {Object.values(config.protein_samples).map((v) => (
                            <option key={v} value={v}>
                              {v}
                            </option>
                          ))}
                        </select>
                      </label>
                    ) : (
                      <>
                        <p className="parameter-help">
                          Name exactly one protein sample <code>control</code>.
                        </p>
                        <label>
                          Glycosite sample group
                          <select
                            value={config.glycosite_group}
                            onChange={(e) =>
                              field("glycosite_group", e.target.value)
                            }
                          >
                            <option value="">Select group</option>
                            {Object.values(config.peptide_samples).map((v) => (
                              <option key={v} value={v}>
                                {v}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label>
                          Motif window length
                          <input
                            type="number"
                            min={3}
                            max={101}
                            step={2}
                            value={config.motif_length}
                            onChange={(e) =>
                              field("motif_length", Number(e.target.value))
                            }
                          />
                        </label>
                      </>
                    )}
                    <label>
                      Raw-Rm CV threshold (fraction)
                      <input
                        type="number"
                        min={0.01}
                        max={1}
                        step={0.05}
                        value={config.cv_threshold}
                        onChange={(e) =>
                          field("cv_threshold", Number(e.target.value))
                        }
                      />
                    </label>
                    <label>
                      Minimum unique peptides
                      <input
                        type="number"
                        min={0}
                        max={10000}
                        value={config.min_unique_peptides}
                        onChange={(e) =>
                          field("min_unique_peptides", Number(e.target.value))
                        }
                      />
                    </label>
                    <label className="checkbox">
                      <input
                        type="checkbox"
                        checked={config.apply_bh}
                        onChange={(e) => field("apply_bh", e.target.checked)}
                      />{" "}
                      Benjamini–Hochberg correction
                    </label>
                    <p className="parameter-help">
                      {branch === "G2"
                        ? "Paired limma · right-tailed SG > matched PQE. All three ΔRm > 0 and mean ΔRm > 0.10."
                        : "Joint paired limma · two-sided treatment vs Vehicle. Same-sign replicates and |mean ΔRm| > 0.10."}{" "}
                      {config.apply_bh ? "BH-FDR" : "Raw p"} &lt; 0.05.
                    </p>
                    <button
                      className="panel-button"
                      disabled={pending}
                      onClick={() =>
                        guard(async () => {
                          await save();
                          setNote(
                            "Configuration saved. Existing runs are unchanged.",
                          );
                        })
                      }
                    >
                      Save configuration
                    </button>
                  </div>
                )}
                {tab === "results" && (
                  <div className="drawer-body">
                    <h3>Runs & outputs</h3>
                    <CompareRuns
                      key={detail.id}
                      task={current || detail}
                      api={api}
                      onCopy={() => refreshDetail(detail.id, true)}
                    />
                    {current?.runs?.length ? (
                      <>
                        <label>
                          Run history
                          <select
                            value={runId || ""}
                            disabled={pending}
                            onChange={(e) => {
                              changeRun(e.target.value);
                            }}
                          >
                            {current.runs.map((r, i) => (
                              <option key={r.id} value={r.id}>
                                {r.id.slice(0, 8)} · {label(r.status)}
                                {i === 0 ? " · latest" : ""}
                              </option>
                            ))}
                          </select>
                        </label>
                        {run ? (
                          <>
                            {run.analysis_status === "succeeded" && (
                              <nav
                                className="run-shortcuts"
                                aria-label="Explore this run"
                              >
                                <button
                                  onClick={() => setExplorer({ rid: run.id })}
                                >
                                  Explore{" "}
                                  {branch === "G2" ? "sites" : "proteins"} →
                                </button>
                                <button onClick={openReport}>
                                  Custom report
                                  {book?.value?.pins.length
                                    ? " · " + book.value.pins.length
                                    : ""}
                                </button>
                                <button onClick={() => setOverview(true)}>
                                  Result overview
                                </button>
                              </nav>
                            )}
                            <details className="frozen-config">
                              <summary>
                                Frozen settings · {run.id.slice(0, 8)}
                              </summary>
                              <p>
                                Saved at submission. Current Parameters may
                                differ.
                              </p>
                              <pre>
                                {JSON.stringify(run.frozen_config, null, 2)}
                              </pre>
                            </details>
                            <ReportActions
                              key={`report:${run.id}`}
                              run={run}
                              api={api}
                              onUpdate={() => refreshReport(run.id)}
                            />
                            <Replot
                              key={`replot:${run.id}`}
                              run={run}
                              api={api}
                            />
                            <div className="run-summary">
                              <strong>{label(run.status)}</strong>
                              <p>
                                {run.analysis_status === "succeeded"
                                  ? active(run.figures_status)
                                    ? "Preparing figures"
                                    : reportBusy
                                      ? "Report in progress"
                                      : "Analysis complete"
                                  : run.stage}
                              </p>
                              <small>
                                Analysis: {run.analysis_status} · Report:{" "}
                                {run.report_status}
                              </small>
                            </div>
                            {active(run.status) ? (
                              <button
                                className="panel-button secondary"
                                onClick={() =>
                                  guard(async () => {
                                    await api(`/runs/${run.id}/cancel`, {
                                      method: "POST",
                                    });
                                    setNote("Cancellation requested.");
                                  })
                                }
                              >
                                Cancel this run
                              </button>
                            ) : active(run.figures_status) || reportBusy ? (
                              <p role="status">
                                {active(run.figures_status)
                                  ? "Preparing figures."
                                  : "Preparing reports."}{" "}
                                The archive will be available when background
                                jobs finish. Individual tables remain available
                                below.
                              </p>
                            ) : (
                              <a
                                className="panel-button"
                                href={`/api/runs/${run.id}/download`}
                              >
                                Download run archive ↓
                              </a>
                            )}
                            {run.summary && (
                              <div className="recorded-route">
                                <small>RECORDED STATISTICAL ROUTE</small>
                                <p>{run.summary.statistical_route}</p>
                                <details>
                                  <summary>Why this statistical route?</summary>
                                  <p>
                                    {run.summary.method ||
                                      (run.summary.statistical_route?.startsWith(
                                        "limma_",
                                      )
                                        ? "Paired limma uses matched replicate blocks. Population normality is diagnostic only."
                                        : "This run predates the limma update. Read the recorded route and its frozen metadata for the historical method.")}
                                  </p>
                                  {run.summary.normality_evidence?.map((e) => (
                                    <div key={e.source}>
                                      <small>{e.source}</small>
                                      <pre>
                                        {JSON.stringify(e.rows, null, 2)}
                                      </pre>
                                    </div>
                                  ))}
                                </details>
                                <details>
                                  <summary>
                                    Count sources & filtering populations
                                  </summary>
                                  {run.summary.count_evidence?.map((e) => (
                                    <p key={e.name}>
                                      <strong>
                                        {e.name}: {e.value}
                                      </strong>
                                      <br />
                                      <small>
                                        {e.source} · {e.unit}
                                      </small>
                                    </p>
                                  ))}
                                  <p>
                                    Raw rows, PQEs, evidence rows and Site
                                    Groups are different units. Counts across
                                    different units are not consecutive
                                    filtering losses.
                                  </p>
                                </details>
                                {Object.entries(run.summary.counts).map(
                                  ([k, v]) => (
                                    <div key={k}>
                                      <span>{k.replaceAll("_", " ")}</span>
                                      <b>{v}</b>
                                    </div>
                                  ),
                                )}
                              </div>
                            )}
                            <FigureGallery
                              run={run}
                              onOpen={(image, title) =>
                                setTable({ image, title, rid: run.id })
                              }
                              onAsk={(f) =>
                                setQuestion({
                                  text: `Explain the figure ${f.name} from selected run ${run.id}. Read source table ${f.source_table} and explain the plotted population, axes and limitations. Figure note: ${f.note}`,
                                })
                              }
                            />
                            <details>
                              <summary>Execution log</summary>
                              <pre className="log">
                                {run.log || "Waiting for the worker…"}
                              </pre>
                            </details>
                            <p className="quiet-note">
                              Agent result tools use the selected run shown
                              above. Include filenames when asking about
                              results.
                            </p>
                            <label className="sx-filter">
                              Find outputs
                              <input
                                type="search"
                                placeholder="Filter filenames or folders…"
                                value={artifactSearch}
                                onChange={(e) =>
                                  setArtifactSearch(e.target.value)
                                }
                              />
                            </label>
                            {!run.artifacts?.some((f) =>
                              f.path
                                .toLowerCase()
                                .includes(artifactSearch.trim().toLowerCase()),
                            ) && <p>No matching outputs.</p>}
                            <div className="table-actions">
                              {run.artifacts
                                ?.filter(
                                  (f) =>
                                    f.path
                                      .toLowerCase()
                                      .includes(
                                        artifactSearch.trim().toLowerCase(),
                                      ) &&
                                    f.path.includes("/tables/") &&
                                    /\.(csv|tsv)$/.test(f.path),
                                )
                                .map((f) => (
                                  <button
                                    key={f.path}
                                    onClick={() =>
                                      setTable({
                                        path: f.path,
                                        rid: run.id,
                                        title: f.path.split("/").at(-1),
                                      })
                                    }
                                  >
                                    ▤ {f.path.split("/").at(-1)} ↗
                                  </button>
                                ))}
                            </div>
                            <div className="artifacts">
                              {run.artifacts
                                ?.filter((f) =>
                                  f.path
                                    .toLowerCase()
                                    .includes(
                                      artifactSearch.trim().toLowerCase(),
                                    ),
                                )
                                .map((f) => (
                                  <a
                                    key={f.path}
                                    href={`/api/runs/${run.id}/download?path=${encodeURIComponent(f.path)}`}
                                  >
                                    <span>{f.path.split("/").at(-1)}</span>
                                    <small>{bytes(f.size)} ↓</small>
                                  </a>
                                ))}
                            </div>
                          </>
                        ) : (
                          <p>Loading run…</p>
                        )}
                      </>
                    ) : (
                      <p>
                        No runs yet. Upload your data, review Parameters and
                        select Run analysis.
                      </p>
                    )}
                  </div>
                )}
                {note && (
                  <div className="panel-note" role="status">
                    {note}
                  </div>
                )}
              </aside>
            </div>
          </>
        )}
      </main>
      {overview && run && (
        <Modal title="Result overview" close={() => setOverview(false)}>
          <ResultSummary
            key={run.id}
            {...{ branch, run, api, book }}
            open={(next) => {
              setOverview(false);
              setExplorer(next);
            }}
            report={() => {
              setOverview(false);
              openReport();
            }}
          />
        </Modal>
      )}
      {services && (
        <Modal title="Service status" close={() => setServices(false)}>
          <Services api={api} />
        </Modal>
      )}
      {explorer && (
        <Modal
          key={"sites" + explorer.generation}
          title={
            explorer.rid && branch === "P2"
              ? "Protein explorer"
              : "Site explorer"
          }
          visible={visibleExplorer}
          close={() => setExplorer(null)}
        >
          <SiteExplorer
            {...explorer}
            {...{ api, book }}
            attach={askSelection}
            report={openReport}
            ask={(text) => {
              setQuestion({ text });
              setExplorer(null);
              setTable(null);
            }}
          />
        </Modal>
      )}
      {builder && run && (
        <Modal title="Custom report" close={() => setBuilder(false)}>
          <Builder
            key={run.id}
            {...{ run, book, branch, api, modelMode }}
            task={detail.name}
            open={(p) => {
              setBuilder(false);
              setExplorer({
                rid: run.id,
                ...(p
                  ? { initial: p.row.table + "|" + p.row.id, restore: p }
                  : {}),
              });
            }}
          />
        </Modal>
      )}
      {table && (
        <Modal title="Data explorer" close={() => setTable(null)}>
          {table.image ? (
            <>
              <img
                className="expanded-figure"
                src={table.image}
                alt={table.title}
              />
              <p>
                {table.title} · Run {table.rid?.slice(0, 8)}
              </p>
            </>
          ) : (
            <>
              <TableViewer
                title={table.title}
                load={loadTable}
                inspect={
                  /^(14_nglycosite_site_groups_significance|11_pqe_significance_)/.test(
                    table.title,
                  ) && table.path
                    ? (id) =>
                        setExplorer({
                          rid: table.rid,
                          initial: table.title + "|" + id,
                        })
                    : null
                }
                download={
                  table.path
                    ? `/api/runs/${table.rid}/download?path=${encodeURIComponent(table.path)}`
                    : null
                }
              />
              {table.path && (
                <button
                  onClick={() => {
                    setQuestion({
                      text: `Please read and explain this result table from run ${table.rid}: ${table.path}. State the source and excerpt limits.`,
                    });
                    setTable(null);
                  }}
                >
                  Ask Agent about this table →
                </button>
              )}
            </>
          )}
        </Modal>
      )}
      {modal === "review" && (
        <Modal title="Review this run" close={() => setModal(null)}>
          <RunReview
            api={api}
            task={detail}
            config={config}
            disabled={pending || uploading || busy || !!activeTurn}
            onConfirm={start}
            onEdit={() => {
              setModal(null);
              setTab("parameters");
            }}
          />
        </Modal>
      )}
      {modal === "new" && (
        <Modal title="Create an analysis task" close={() => setModal(null)}>
          <form onSubmit={create}>
            <label>
              Branch
              <select
                value={newBranch}
                onChange={(e) => setNewBranch(e.target.value)}
              >
                <option value="P2">
                  P2 · Whole-proteome treatment analysis
                </option>
                <option value="G2">
                  G2 · N-glycosite / matched-protein analysis
                </option>
              </select>
            </label>
            <label>
              Task name
              <input
                autoFocus
                value={name}
                onChange={(e) => setName(e.target.value)}
                maxLength={80}
                placeholder={`Untitled ${newBranch} analysis`}
              />
            </label>
            <p>
              Choose the biological analysis explicitly. New runs use paired
              limma with branch-specific contrasts.
            </p>
            <button className="dark" disabled={pending}>
              Create task →
            </button>
          </form>
        </Modal>
      )}
      {modal === "manage" && (
        <Modal title="Manage task" close={() => setModal(null)}>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              guard(async () => {
                await mutate({ name }, manageId);
                setModal(null);
              });
            }}
          >
            <label>
              Task name
              <input
                autoFocus
                maxLength={80}
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <button className="dark" disabled={pending}>
              Save name
            </button>
          </form>
          <hr />
          <button className="danger" onClick={() => setModal("delete")}>
            Move task to Trash…
          </button>
        </Modal>
      )}
      {modal === "delete" && (
        <Modal title="Move this task to Trash?" close={() => setModal(null)}>
          <p>
            <strong>{name}</strong>
          </p>
          <p>
            The conversation, uploaded files and all runs will be hidden
            together. You can restore the task from Trash. Your original local
            files remain on your computer.
          </p>
          <p>Active runs must be cancelled first.</p>
          <div className="dialog-actions">
            <button onClick={() => setModal(null)}>Keep task</button>
            <button
              className="danger"
              disabled={pending}
              onClick={() =>
                guard(async () => {
                  await mutate({ deleted: true }, manageId);
                  if (detail?.id === manageId) {
                    ++navigation.current;
                    showTask(null);
                  }
                  setModal(null);
                })
              }
            >
              Move to Trash
            </button>
          </div>
        </Modal>
      )}
      {modal === "guide" && (
        <Modal title="From data to evidence" close={() => setModal(null)}>
          <ol>
            <li>Create a P2 or G2 task.</li>
            <li>
              Upload the required CSV / FASTA files, or load the synthetic
              example.
            </li>
            <li>
              Review sample mappings in Parameters. P2 requires Vehicle; G2
              requires one protein sample named control.
            </li>
            <li>
              Validate, then Run analysis. Each run snapshots inputs and
              parameters.
            </li>
            <li>
              Inspect logs and download your report, tables and figures in
              Results.
            </li>
          </ol>
          <p>
            One local worker executes analyses. A maximum of two active tasks
            per account and ten across this installation may be queued.
          </p>
          <p>
            {modelMode
              ? "Model mode is enabled by the server operator. Chat, configuration and execution summaries are sent to the configured provider; the model can inspect task context and propose configuration changes for your review."
              : "The assistant currently answers using explicit rules and run metadata. No external model is connected."}
          </p>
          <p>
            For original IDE scripts and architecture details, see the package’s
            docs folder.
          </p>
          <div className="wb-preferences">
            <label>
              Workspace font{" "}
              <select
                aria-label="Workspace font"
                value={typeface}
                onChange={switchTypeface}
              >
                <option value="classic">v0.5 (default)</option>
                <option value="arial">Arial</option>
              </select>
            </label>
            <button
              onClick={() => {
                setModal(null);
                setServices(true);
              }}
            >
              Check services
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}
function App() {
  const [user, setUser] = useState(null),
    [screen, setScreen] = useState("landing"),
    [mode, setMode] = useState("signin"),
    [transition, setTransition] = useState(false),
    [error, setError] = useState("");
  useEffect(() => {
    api("/me")
      .then(setUser)
      .catch(() => {});
  }, []);
  const fail = (e) => setError(e);
  function auth(m) {
    setMode(m);
    setScreen("auth");
    setError("");
  }
  function open() {
    user ? setScreen("workspace") : auth("signin");
  }
  async function logout() {
    try {
      await api("/logout", { method: "POST" });
      setUser(null);
      setScreen("landing");
    } catch (e) {
      fail(e.message);
    }
  }
  return (
    <>
      {screen === "landing" ? (
        <Landing
          signIn={() => auth("signin")}
          signUp={() => auth("signup")}
          open={open}
        />
      ) : screen === "auth" ? (
        <Auth
          mode={mode}
          setMode={setMode}
          back={() => setScreen("landing")}
          fail={fail}
          success={(u) => {
            setUser(u);
            setScreen("workspace");
            setTransition(true);
          }}
        />
      ) : (
        <Workspace
          user={user}
          home={() => setScreen("landing")}
          logout={logout}
          fail={fail}
        />
      )}{" "}
      {transition && <Transition done={() => setTransition(false)} />}{" "}
      {error && (
        <div className="toast" role="alert">
          <span>{error}</span>
          <button onClick={() => setError("")} aria-label="Dismiss error">
            ×
          </button>
        </div>
      )}
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);

function TaskContinuity({ task }) {
  return (
    <details className="agent-design-card">
      <summary>Task continuity and privacy</summary>
      <p>
        Saved task: {task.id.slice(0, 8)}. Browser edits are used only after
        saving; selected runs keep their frozen parameters. Chat history remains
        visible, while model tool history is scoped to the selected run.
      </p>
      {task.memory ? (
        <>
          <p>
            Continuity updated:{" "}
            {new Date(task.memory.updated * 1000).toLocaleString()}. Structured
            design and up to 12 recent user decision excerpts; current results
            are read separately.
          </p>
          <ul>
            {task.memory.recent_user_decisions.map((n) => (
              <li key={n.message_id}>
                Message {n.message_id}: {n.text}
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p>A local continuity summary is created after task conversations.</p>
      )}
      <p>
        Local analysis does not require internet. When model mode is enabled,
        relevant messages, configuration and requested result evidence are sent
        to your configured provider. No default usage telemetry is sent to the
        developer.
      </p>
    </details>
  );
}
