import React, {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  AssistantRuntimeProvider,
  useExternalStoreRuntime,
  ThreadPrimitive,
  MessagePrimitive,
  ComposerPrimitive,
} from "@assistant-ui/react";
import { MarkdownTextPrimitive } from "@assistant-ui/react-markdown";
import { AgentProgress } from "./agent-panels.jsx";
import { ThinkingOrb } from "thinking-orbs";

export function Orb({
  state = "breathing",
  label = "Ready",
  size = 64,
  theme = "light",
}) {
  return (
    <span className={"thinking-orb orb-" + state} title={label}>
      <ThinkingOrb state={state} size={size} theme={theme} aria-label={label} />
    </span>
  );
}
const Text = () => (
  <MarkdownTextPrimitive className="rich-text markdown-text" />
);
const convertMessage = (m, index) => ({
  // Stable database identity; append-only fallback for pre-fix API responses.
  id: m.id == null ? `legacy-message:${index}` : `message:${m.id}`,
  role: m.role === "user" ? "user" : "assistant",
  content: [{ type: "text", text: m.content || " " }],
  createdAt: new Date((m.created || Date.now() / 1000) * 1000),
  metadata: { custom: { record: m } },
  ...(m.live ? { status: { type: "running" } } : {}),
});

export function ExecutionTrail({ run }) {
  return (
    <details className="execution-details">
      <summary>
        Execution trail{" "}
        <span>
          {run?.status || "No run submitted"}
          {run?.queue_position ? " · queue " + run.queue_position : ""}
        </span>
      </summary>
      <p className="quiet-note">
        Observed stages from this run’s execution log. Unobserved stages have no
        completion claim.
      </p>
      {!run?.stages?.length && <p>No computation stages recorded yet.</p>}
      {run?.stages?.map((s, i) => (
        <div key={i + ":" + s.name} className={"pipeline-step " + s.state}>
          <span>{i + 1}</span>
          <p>
            <strong>{s.name}</strong>
            <small>
              {s.state}
              {s.duration_seconds != null
                ? ` · ${s.duration_seconds.toFixed(1)} s`
                : ""}
            </small>
          </p>
        </div>
      ))}
      {run?.summary && (
        <p className="recorded-route">
          {run.summary.statistical_route}
          <small>
            Source: run {run.id.slice(0, 8)} · {run.summary.pipeline_metadata}
          </small>
        </p>
      )}
      {run?.warnings?.length > 0 && (
        <p className="warning-card">
          {run.warnings.length} recorded warnings · inspect events.jsonl and
          execution.log in Results.
        </p>
      )}
      {run?.error && <p className="error-card">{run.error}</p>}
    </details>
  );
}

export function AssistantChat({
  task,
  api,
  onRefresh,
  activeTurn,
  onBusy,
  onProposal,
  onReview,
  run,
  initialPrompt,
  clearPrompt,
  modelSettings,
  selectedRunId,
}) {
  const [thinking, setThinking] = useState(
    modelSettings?.thinking || "disabled",
  );
  const [phase, setPhase] = useState("");
  const [allowModel, permit] = useState(false),
    [trace, log] = useState([]),
    [finished, complete] = useState(null);
  const attachment = initialPrompt?.attachment;
  const selectedRun = run ?? task.runs?.find((r) => r.id === selectedRunId);
  const hasAnalysis =
    selectedRun?.analysis_status === "succeeded" ||
    selectedRun?.status === "succeeded";
  const savedActivity = task.activity?.[selectedRunId || ""];
  const activity = finished || savedActivity;
  // Once the persisted turn arrives, prefer it over a transient success.
  useEffect(() => {
    if (savedActivity?.finished) complete(null);
  }, [savedActivity?.finished]);
  const inFlight = useRef(false);
  const [syncError, setSyncError] = useState("");
  const locked = !!activeTurn;
  const elsewhere = locked && activeTurn.scope !== (selectedRunId || "");
  const remoteTool = elsewhere
    ? activeTurn.scope
      ? "Responding in another run"
      : "Responding in task context"
    : activeTurn?.phase === "thinking"
      ? "Thinking…"
      : activeTurn?.phase === "composing"
        ? "Composing reply"
        : activeTurn?.steps?.at(-1) || "Reading task context";
  const eventName = (n) =>
    ({
      search_pubmed: "Searching PubMed",
      verify_selected_row: "Checking the selected row",
      get_analysis_context: "Reading analysis context",
      read_result_table: "Reading a result table",
    })[n] || n.replaceAll("_", " ");
  useEffect(() => {
    permit(false);
    setError("");
    if (!inFlight.current) setOptimistic(null);
  }, [initialPrompt]);

  useEffect(() => {
    if (modelSettings?.thinking) setThinking(modelSettings.thinking);
  }, [modelSettings?.thinking]);
  const requestSequence = useRef(0);
  const [requestId, setRequestId] = useState(0);
  const [sending, setSending] = useState(false),
    [optimistic, setOptimistic] = useState(null),
    [live, setLive] = useState(""),
    [tool, setTool] = useState(""),
    [error, setError] = useState(""),
    [last, setLast] = useState("");
  const transmit = useCallback(
    async (text) => {
      if (inFlight.current || locked || !text.trim() || text.length > 4000)
        return;
      if (attachment && attachment.selection.run !== selectedRunId) {
        setError("The selection belongs to another run.");
        return;
      }
      inFlight.current = true;
      setSyncError("");
      const start = performance.now(),
        actions = [];
      complete(null);
      log([]);
      setLast(text);
      setError("");
      setLive("");
      setTool("Reading task context");
      setPhase("connecting");
      setSending(true);
      let sentPhase = "";
      function publishPhase(phase) {
        if (phase === sentPhase && phase !== "tool") return;
        sentPhase = phase;
        onBusy({
          phase,
          scope: selectedRunId || "",
          steps: actions.slice(-30),
        });
      }
      publishPhase("connecting");
      const sequence = ++requestSequence.current;
      setRequestId(sequence);
      setOptimistic({
        id: `pending-user:${sequence}`,
        role: "user",
        content: text,
        created: Date.now() / 1000,
      });
      try {
        const response = await fetch(`/api/tasks/${task.id}/chat/stream`, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-Requested-With": "RefinedTPP",
          },
          body: JSON.stringify({
            text,
            selection: attachment
              ? { ...attachment.selection, model: allowModel }
              : undefined,
            run_id: run?.id || selectedRunId || null,
            thinking: modelSettings?.thinking_supported ? thinking : null,
          }),
        });
        if (!response.ok)
          throw new Error(
            (await response.json()).detail || "Assistant request failed.",
          );
        const reader = response.body.getReader(),
          decoder = new TextDecoder();
        let buffer = "",
          done = false;
        while (true) {
          const chunk = await reader.read();
          if (chunk.done) break;
          buffer += decoder
            .decode(chunk.value, { stream: true })
            .replaceAll("\r\n", "\n");
          let end;
          while ((end = buffer.indexOf("\n\n")) >= 0) {
            const block = buffer.slice(0, end);
            buffer = buffer.slice(end + 2);
            const data = block
              .split("\n")
              .filter((l) => l.startsWith("data:"))
              .map((l) => l.slice(5).trim())
              .join("\n");
            if (!data) continue;
            const event = JSON.parse(data);
            if (["agent_state", "tool"].includes(event.type)) {
              actions.push(event.name);
              log(actions.slice(-30));
              publishPhase("tool");
            }
            if (event.type === "delta") {
              setLive((t) => t + event.text);
              setTool("");
              setPhase("composing");
              publishPhase("composing");
            }
            if (event.type === "agent_state") {
              setTool(event.name);
              setPhase("connecting");
            }
            if (event.type === "thinking") {
              setPhase("thinking");
              publishPhase("thinking");
              setTool("Thinking…");
            }
            if (event.type === "tool") {
              setTool(event.name);
              setPhase("connecting");
            }
            if (event.type === "error") throw new Error(event.message);
            if (event.type === "done") done = true;
          }
        }
        if (!done)
          throw new Error(
            "Connection ended before the reply was saved. Retry the message.",
          );
        complete({
          status: "completed",
          seconds: (performance.now() - start) / 1000,
          steps: actions,
        });
        clearPrompt();
        try {
          await onRefresh();
        } catch (e) {
          setSyncError("Reply saved. Refresh the conversation to display it.");
        }
        setOptimistic(null);
      } catch (e) {
        setOptimistic(null);
        setError(e.message);
      } finally {
        setLive("");
        setTool("");
        setSending(false);
        inFlight.current = false;
        onBusy(null);
      }
    },
    [
      attachment,
      locked,
      clearPrompt,
      allowModel,
      task.id,
      run?.id,
      selectedRunId,
      onRefresh,
      onBusy,
      thinking,
      modelSettings?.thinking_supported,
    ],
  );
  const onNew = useCallback(
    async (message) => {
      const text = message.content
        .filter((p) => p.type === "text")
        .map((p) => p.text)
        .join("\n");
      await transmit(text);
    },
    [transmit],
  );
  const messages = useMemo(
    () => [
      ...(task.messages || []),
      ...(optimistic ? [optimistic] : []),
      ...(sending && live
        ? [
            {
              id: `pending-assistant:${requestId}`,
              role: "assistant",
              content: live,
              live: true,
            },
          ]
        : []),
    ],
    [task.messages, optimistic, sending, live, tool, requestId],
  );
  const runtime = useExternalStoreRuntime({
    messages,
    convertMessage,
    isRunning: sending,
    onNew,
  });
  useEffect(() => {
    if (initialPrompt?.text)
      runtime.thread.composer.setText(initialPrompt.text);
  }, [initialPrompt]);
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <ThreadPrimitive.Root className="assistant-thread">
        <AgentProgress
          {...{
            task,
            selectedRunId,
            sending: sending || locked,
            error,
            trace: sending
              ? trace
              : elsewhere
                ? []
                : activeTurn?.steps || trace,
            activity,
            eventName,
            tool: sending ? tool : locked ? remoteTool : "",
            activeScope: locked ? activeTurn.scope : undefined,
          }}
        />
        <ExecutionTrail run={run} />
        <ThreadPrimitive.Viewport className="messages" autoScroll>
          <ThreadPrimitive.Messages>
            {({ message }) => {
              // assistant-ui reserves a reply before the first streamed token.
              // Its optimistic placeholder has no database record. The live Orb covers this phase.
              const m = message.metadata?.custom?.record;
              if (!m) return null;
              if (
                hasAnalysis &&
                !m.context_run_id &&
                /^(G2|P2) selected: upload/i.test(m.content || "")
              )
                return (
                  <MessagePrimitive.Root className="message wb-previous">
                    <details>
                      <summary>Initial input instructions</summary>
                      {m.content}
                    </details>
                  </MessagePrimitive.Root>
                );
              return (
                <MessagePrimitive.Root className={"message " + m.role}>
                  <div className="message-label">
                    {m.context_run_id && m.context_run_id !== selectedRunId && (
                      <span>Run {m.context_run_id.slice(0, 8)} · </span>
                    )}
                    {m.role === "user"
                      ? "You"
                      : m.role === "tool"
                        ? "Tool activity"
                        : m.live
                          ? "RefinedTPP · responding"
                          : "RefinedTPP"}
                  </div>
                  {m.role === "proposal" || m.role === "design_proposal" ? (
                    <>
                      <strong>
                        {m.role === "design_proposal"
                          ? "Suggested experimental design"
                          : "Suggested configuration"}
                      </strong>
                      <p>
                        {JSON.parse(m.content).reason ||
                          "Review this proposal before applying it."}
                      </p>
                      <small>
                        {JSON.parse(m.content).source || "Model suggestion"}
                      </small>
                      <pre>
                        {JSON.stringify(
                          JSON.parse(m.content).changes ||
                            JSON.parse(m.content).patch,
                          null,
                          2,
                        )}
                      </pre>
                      <button
                        disabled={sending}
                        onClick={async () => {
                          if (m.role === "design_proposal") {
                            try {
                              await api(`/tasks/${task.id}/design`, {
                                method: "PUT",
                                body: JSON.stringify(
                                  JSON.parse(m.content).design,
                                ),
                              });
                              await onRefresh();
                            } catch (e) {
                              setError(e.message);
                            }
                          } else onProposal(JSON.parse(m.content).patch);
                        }}
                      >
                        {m.role === "design_proposal"
                          ? "Confirm experimental design"
                          : "Apply proposal to draft"}
                      </button>
                    </>
                  ) : m.role === "run_review" ? (
                    <>
                      <MessagePrimitive.Parts components={{ Text }} />
                      <button disabled={sending} onClick={onReview}>
                        Review & launch analysis →
                      </button>
                    </>
                  ) : (
                    <MessagePrimitive.Parts components={{ Text }} />
                  )}
                </MessagePrimitive.Root>
              );
            }}
          </ThreadPrimitive.Messages>
          {sending && (
            <div className="live-tool" role="status">
              <Orb
                size={20}
                state={
                  phase === "thinking"
                    ? "solving"
                    : tool
                      ? "connecting"
                      : "composing"
                }
                label={tool ? eventName(tool) : "Composing reply"}
              />
              {tool ? eventName(tool) : "Composing reply"}
            </div>
          )}
          {syncError && (
            <div className="error-card" role="alert">
              {syncError}
              <button
                onClick={async () => {
                  try {
                    await onRefresh();
                    setSyncError("");
                  } catch {
                    setSyncError(
                      "Could not load the saved reply. Refresh again.",
                    );
                  }
                }}
              >
                Refresh conversation
              </button>
            </div>
          )}
          {error && (
            <div className="error-card" role="alert">
              <p>{error}</p>
              {last && (
                <button
                  disabled={sending || locked}
                  onClick={() => transmit(last)}
                >
                  Retry message
                </button>
              )}
            </div>
          )}
        </ThreadPrimitive.Viewport>
        {attachment && (
          <div className="wb-attachment">
            <button
              disabled={sending}
              aria-label="Detach selection"
              onClick={() => {
                clearPrompt();
                runtime.thread.composer.setText("");
              }}
            >
              ×
            </button>
            <b>{attachment.label}</b>
            <small>
              {attachment.source} · {attachment.selection.run.slice(0, 8)}
            </small>
            <small>
              {attachment.selection.pmids.map((x) => "PMID " + x).join(" · ")}
            </small>
            <small>
              {attachment.branch === "P2"
                ? "PQE contrast · protein level."
                : attachment.ambiguous
                  ? "Shared group test. Localization unresolved."
                  : "Site Group test."}{" "}
              Read-only · one turn.
            </small>
            {modelSettings?.assistant === "model" && (
              <label>
                <input
                  type="checkbox"
                  checked={allowModel}
                  disabled={sending}
                  onChange={(e) => permit(e.target.checked)}
                />{" "}
                Send question, row metrics, mapping and selected citation
                metadata to the configured model
              </label>
            )}
            {!allowModel && (
              <small>Local facts only. No model or web lookup.</small>
            )}
          </div>
        )}
        {!attachment && (
          <p className="context-note">
            Agent reads saved settings. Unsaved edits in Parameters are drafts.
          </p>
        )}
        {modelSettings?.thinking_supported && (
          <label className="thinking-choice">
            Reply mode{" "}
            <select
              aria-label="Reply mode"
              value={thinking}
              disabled={sending}
              onChange={(e) => setThinking(e.target.value)}
            >
              <option value="disabled">Standard</option>
              <option value="enabled">Thinking</option>
            </select>
          </label>
        )}
        <ComposerPrimitive.Root className="composer">
          <ComposerPrimitive.Input
            disabled={locked && !sending}
            aria-label="Message RefinedTPP assistant"
            placeholder="Ask about inputs, saved parameters, QC or results…"
            maxLength={4000}
            rows={3}
          />
          <div>
            <span>
              {sending || locked
                ? "Responding…"
                : "Evidence from this task · review before running"}
            </span>
            <ComposerPrimitive.Send disabled={locked || sending || undefined}>
              Send ↗
            </ComposerPrimitive.Send>
          </div>
        </ComposerPrimitive.Root>
      </ThreadPrimitive.Root>
    </AssistantRuntimeProvider>
  );
}
