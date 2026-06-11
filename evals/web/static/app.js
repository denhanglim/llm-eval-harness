/* Eval/HARNESS dashboard — vanilla SPA, no build step.
   GSAP (CDN) is progressive enhancement: everything works without it. */
(() => {
  "use strict";

  /* ---------------------------------------------------------- helpers */

  const $ = (sel, el = document) => el.querySelector(sel);
  const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));

  const money = (v) => "$" + Number(v ?? 0).toFixed(4);
  const fmtDate = (iso) => (iso ? iso.slice(0, 16).replace("T", " · ") : "—");
  const scoreClass = (v) => (v >= 0.7 ? "good" : v >= 0.4 ? "warn" : "bad");

  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const hasGsap = () => typeof window.gsap !== "undefined" && !reduced;

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    if (!res.ok) {
      const detail = await res.json().catch(() => ({}));
      throw new Error(detail.detail || `${res.status} ${res.statusText}`);
    }
    return res.json();
  }

  let toastTimer;
  function toast(msg, isError = false) {
    let el = $(".toast");
    if (!el) {
      el = document.createElement("div");
      el.className = "toast";
      el.setAttribute("role", "status");
      document.body.appendChild(el);
    }
    el.textContent = msg;
    el.classList.toggle("error", isError);
    requestAnimationFrame(() => el.classList.add("show"));
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 3200);
  }

  /* ---------------------------------------------------------- components */

  const chip = (text, cls = "") =>
    `<span class="chip ${esc(cls || text)}">${esc(text)}</span>`;

  const scorebar = (v) => `
    <span class="scorebar ${scoreClass(v)}">
      <span class="track"><span class="fill" data-w="${Math.round(v * 100)}"></span></span>
      <span class="val">${v.toFixed(2)}</span>
    </span>`;

  function scoreChart(series) {
    if (!series || series.length < 2) {
      return `<p class="feed-empty">Not enough runs yet to draw a trajectory.</p>`;
    }
    const W = 640, H = 190, padX = 6, padY = 18;
    const n = series.length;
    const x = (i) => padX + (i / (n - 1)) * (W - padX * 2);
    const y = (v) => H - padY - v * (H - padY * 2);
    const pts = series.map((s, i) => [x(i), y(s.avg_score)]);
    const line = pts.map(([px, py], i) => `${i ? "L" : "M"}${px.toFixed(1)},${py.toFixed(1)}`).join(" ");
    const area = `${line} L${pts[n - 1][0].toFixed(1)},${H - padY} L${pts[0][0].toFixed(1)},${H - padY} Z`;
    const grid = [0, 0.5, 1].map((v) =>
      `<line class="grid-line" x1="${padX}" x2="${W - padX}" y1="${y(v)}" y2="${y(v)}"></line>
       <text class="axis-label" x="${padX}" y="${y(v) - 4}">${v.toFixed(1)}</text>`).join("");
    const dots = series.map((s, i) =>
      `<circle class="pt ${s.kind === "drift" ? "drift-pt" : ""}" r="3.5"
        cx="${x(i).toFixed(1)}" cy="${y(s.avg_score).toFixed(1)}">
        <title>${esc(s.run_id)} — ${s.avg_score.toFixed(3)}</title></circle>`).join("");
    return `
      <div class="chart" role="img" aria-label="Average score per run over time">
        <svg viewBox="0 0 ${W} ${H}">
          <defs><linearGradient id="scoreGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#2436e8" stop-opacity=".14"/>
            <stop offset="100%" stop-color="#2436e8" stop-opacity="0"/>
          </linearGradient></defs>
          ${grid}
          <path class="score-area" d="${area}"></path>
          <path class="score-line" d="${line}"></path>
          ${dots}
        </svg>
      </div>
      <div class="legend">
        <span><i style="background:#2436e8"></i>eval / loop run</span>
        <span><i style="background:#c2422e"></i>drift check</span>
      </div>`;
  }

  const emptyState = (title, hint) => `
    <div class="empty" data-animate>
      <span class="big">${esc(title)}</span>
      <p>${hint}</p>
    </div>`;

  /* ---------------------------------------------------------- views */

  async function viewOverview() {
    const [summary, prompts, driftReport] = await Promise.all([
      api("/api/summary"), api("/api/prompts"), api("/api/drift"),
    ]);
    const candidates = prompts.filter((p) => p.status === "candidate");
    const driftAlert = driftReport.find((d) => d.delta !== null && d.delta < -0.05);
    const byModel = (summary.costs?.by_model || []);
    const maxCost = Math.max(...byModel.map((m) => m.cost), 0.000001);
    const hasData = summary.runs > 0;

    const stats = [
      { label: "Runs recorded", value: summary.runs, fmt: (v) => String(v) },
      { label: "Latest avg score", value: summary.latest_avg_score ?? 0,
        fmt: (v) => v.toFixed(3) },
      { label: "Total spend", value: summary.total_cost,
        fmt: (v) => "$" + v.toFixed(2) },
      { label: "Awaiting review", value: summary.candidates ?? 0, fmt: (v) => String(v) },
    ];

    return {
      html: `
      <section class="masthead">
        <p class="masthead-kicker" data-animate>structured evaluation · prompt optimisation</p>
        <h1>
          <span class="mast-line"><span data-mast>Measure the</span></span>
          <span class="mast-line"><span data-mast><em>language</em> your</span></span>
          <span class="mast-line"><span data-mast>models speak.</span></span>
        </h1>
        <p class="masthead-sub" data-animate>
          Every output scored, costed and stamped with its prompt hash.
          The optimizer proposes; you approve. Nothing ships without the gate.
        </p>
        <div class="stat-strip" data-animate>
          ${stats.map((s) => `
            <div class="stat">
              <div class="stat-label">${s.label}</div>
              <div class="stat-value" data-count="${s.value}" data-fmt="${esc(s.fmt(s.value))}">${hasGsap() ? s.fmt(0) : s.fmt(s.value)}</div>
            </div>`).join("")}
        </div>
      </section>

      ${driftAlert ? `
      <div class="callout" data-animate role="alert">
        <strong>Drift detected.</strong>
        <span>Prompt <span class="hash">${esc(driftAlert.prompt_hash)}</span> on
        <span class="model-name">${esc(driftAlert.model)}</span> moved
        <span class="delta">${driftAlert.delta.toFixed(3)}</span> against its baseline.</span>
        <a href="#/drift">Inspect →</a>
      </div>` : ""}

      <section class="section" data-animate>
        <div class="section-head">
          <h2>Score <em>trajectory</em></h2>
          <span class="count">${summary.runs} runs</span>
        </div>
        <div class="chart-wrap">${hasData ? scoreChart(summary.score_series) :
          emptyState("Nothing measured yet.", `Seed sample data with <code>evalharness demo</code>, or run your first eval with <code>evalharness run</code>.`)}</div>
      </section>

      ${candidates.length ? `
      <section class="section" data-animate>
        <div class="section-head">
          <h2>The <em>human gate</em></h2>
          <span class="count">${candidates.length} candidate${candidates.length > 1 ? "s" : ""}</span>
        </div>
        <div class="queue">
          ${candidates.map((p) => `
            <div class="queue-item" data-hash="${esc(p.hash)}">
              <div class="meta">
                <span class="hash">${esc(p.hash)}</span>
                ${chip(p.status)}
                <span class="lineage-when">${fmtDate(p.created_at)}</span>
              </div>
              ${p.optimizer_notes ? `<p class="notes">${esc(p.optimizer_notes)}</p>` : ""}
              <pre class="prompt-text">${esc(p.system_prompt)}</pre>
              <div class="actions">
                <button class="btn approve" data-action="approve" data-hash="${esc(p.hash)}">Approve</button>
                <button class="btn danger" data-action="reject" data-hash="${esc(p.hash)}">Reject</button>
              </div>
            </div>`).join("")}
        </div>
      </section>` : ""}

      ${byModel.length ? `
      <section class="section" data-animate>
        <div class="section-head">
          <h2>Spend by <em>model</em></h2>
          <span class="count">${money(summary.total_cost)} total · ${summary.cached_responses} cached</span>
        </div>
        <div class="costbars">
          ${byModel.map((m) => `
            <div class="costbar">
              <span class="model-name">${esc(m.model)}</span>
              <span class="track"><span class="fill" data-w="${Math.max(1, Math.round((m.cost / maxCost) * 100))}"></span></span>
              <span class="amount">${money(m.cost)} · ${m.calls} calls</span>
            </div>`).join("")}
        </div>
      </section>` : ""}`,
    };
  }

  async function viewRuns() {
    const runs = await api("/api/runs");
    return {
      html: `
      <section class="page-title" data-animate>
        <h1>Every <em>run</em>, on the record.</h1>
        <p>Each run is one prompt hash against one model — scored, costed, reproducible.</p>
      </section>
      <section class="section" data-animate>
        ${runs.length ? `
        <table class="table">
          <thead><tr>
            <th>Run</th><th>Kind</th><th>Prompt</th><th>Model</th>
            <th class="num">Cases</th><th>Score</th><th class="num">Cost</th><th>When</th>
          </tr></thead>
          <tbody>
            ${runs.map((r) => `
            <tr class="row-link" data-href="#/runs/${esc(r.run_id)}" tabindex="0"
                aria-label="Open run ${esc(r.run_id)}">
              <td data-label="run"><span class="hash" style="color:var(--ink)">${esc(r.run_id)}</span></td>
              <td data-label="kind">${chip(r.kind)}${r.status !== "completed" ? " " + chip(r.status) : ""}</td>
              <td data-label="prompt"><span class="hash">${esc(r.prompt_hash.slice(0, 12))}</span></td>
              <td data-label="model"><span class="model-name">${esc(r.model)}</span></td>
              <td data-label="cases" class="num">${r.case_count}</td>
              <td data-label="score">${scorebar(r.avg_score)}</td>
              <td data-label="cost" class="num">${money(r.total_cost)}</td>
              <td data-label="when" class="num">${fmtDate(r.created_at)}</td>
            </tr>`).join("")}
          </tbody>
        </table>` : emptyState("No runs yet.",
          `Try <code>evalharness demo</code> for sample data, or <code>evalharness run --cases examples/cases.yaml --model claude-haiku-4-5 --prompt "…"</code>.`)}
      </section>`,
    };
  }

  async function viewRunDetail(runId) {
    const run = await api(`/api/runs/${encodeURIComponent(runId)}`);
    const scores = Object.fromEntries(run.scores.map((s) => [s.case_id, s]));
    const fb = Object.fromEntries(run.feedback.map((f) => [f.case_id, f]));
    const outputs = [...run.outputs].sort((a, b) => a.case_id.localeCompare(b.case_id));
    const avg = run.scores.length
      ? run.scores.reduce((t, s) => t + s.value, 0) / run.scores.length : 0;
    const cost = outputs.reduce((t, o) => t + o.cost_usd, 0);
    const meta = run.meta || {};

    return {
      html: `
      <section class="page-title" data-animate>
        <a class="back-link" href="#/runs">← All runs</a>
        <h1>Run <em>${esc(runId)}</em></h1>
      </section>
      <div class="kv-grid" data-animate>
        <div class="kv"><div class="k">Prompt</div><div class="v mono">${esc(outputs[0]?.prompt_hash || "—")}</div></div>
        <div class="kv"><div class="k">Model</div><div class="v mono">${esc(outputs[0]?.model || "—")}</div></div>
        <div class="kv"><div class="k">Kind</div><div class="v">${esc(meta.kind || "eval")}</div></div>
        <div class="kv"><div class="k">Status</div><div class="v">${esc(meta.status || "completed")}</div></div>
        <div class="kv"><div class="k">Avg score</div><div class="v">${avg.toFixed(3)}</div></div>
        <div class="kv"><div class="k">Cost</div><div class="v">${money(cost)}</div></div>
      </div>
      <section class="section" data-animate style="margin-top:0">
        <div class="section-head"><h2>Cases</h2><span class="count">${outputs.length}</span></div>
        ${outputs.map((o) => {
          const s = scores[o.case_id];
          const f = fb[o.case_id];
          return `
          <article class="case-card" data-case="${esc(o.case_id)}">
            <button class="case-head" aria-expanded="false">
              <span class="caret">▸</span>
              <span class="case-id">${esc(o.case_id)}</span>
              ${o.cached ? chip("cached") : ""}
              ${s ? scorebar(s.value) : chip("unscored")}
            </button>
            <div class="case-body">
              ${o.input ? `<div class="io-block"><div class="io-label">Input</div><pre>${esc(o.input)}</pre></div>` : ""}
              <div class="io-block"><div class="io-label">Output · ${o.input_tokens}→${o.output_tokens} tok · ${money(o.cost_usd)}</div><pre>${esc(o.output)}</pre></div>
              ${s?.reasoning ? `<div class="io-block reasoning"><div class="io-label">Scorer notes — ${esc(s.scorer_type)}</div><pre>${esc(s.reasoning)}</pre></div>` : ""}
              <div class="fb-row">
                <button class="fb-btn ${f?.rating === "thumbs_up" ? "active-up" : ""}"
                  data-fb="thumbs_up" data-case="${esc(o.case_id)}" aria-label="Thumbs up">👍</button>
                <button class="fb-btn ${f?.rating === "thumbs_down" ? "active-down" : ""}"
                  data-fb="thumbs_down" data-case="${esc(o.case_id)}" aria-label="Thumbs down">👎</button>
                ${f?.notes ? `<span class="fb-note">“${esc(f.notes)}”</span>` : `<span class="fb-note">Feedback feeds the optimizer.</span>`}
              </div>
            </div>
          </article>`;
        }).join("")}
      </section>`,
      after() { window.__runId = runId; },
    };
  }

  async function viewPrompts() {
    const prompts = await api("/api/prompts");
    return {
      html: `
      <section class="page-title" data-animate>
        <h1>Prompt <em>lineage</em>.</h1>
        <p>Every version is content-addressed. Optimizer proposals stay candidates until a human approves them.</p>
      </section>
      <section class="section" data-animate>
        ${prompts.length ? `
        <div class="lineage">
          ${prompts.map((p) => `
          <div class="lineage-item ${esc(p.status)}">
            <div class="lineage-head">
              <span class="hash">${esc(p.hash)}</span>
              ${chip(p.status)}
              ${chip(p.origin, "")}
              ${p.parent_hash ? `<span class="lineage-when">from ${esc(p.parent_hash)}</span>` : `<span class="lineage-when">root</span>`}
              <span class="lineage-when">${fmtDate(p.created_at)}</span>
            </div>
            ${p.optimizer_notes ? `<p class="lineage-notes">${esc(p.optimizer_notes)}</p>` : ""}
            <details class="prompt-details">
              <summary>prompt text</summary>
              <pre>${esc(p.system_prompt)}</pre>
            </details>
            ${p.status === "candidate" ? `
            <div class="lineage-actions">
              <button class="btn approve" data-action="approve" data-hash="${esc(p.hash)}">Approve</button>
              <button class="btn danger" data-action="reject" data-hash="${esc(p.hash)}">Reject</button>
            </div>` : ""}
          </div>`).join("")}
        </div>` : emptyState("Registry is empty.",
          `Prompts are registered automatically when you run <code>evalharness run</code> or <code>evalharness loop</code>.`)}
      </section>`,
    };
  }

  /* -- optimize: live loop ------------------------------------------- */

  const opt = { running: false, source: null };

  function feedLine(html, cls = "") {
    const feed = $("#optFeed");
    if (!feed) return;
    $(".feed-empty", feed)?.remove();
    const el = document.createElement("div");
    el.className = `feed-event ${cls}`;
    el.innerHTML = `<span class="t">${new Date().toTimeString().slice(0, 8)}</span><span>${html}</span>`;
    feed.appendChild(el);
    feed.scrollTop = feed.scrollHeight;
  }

  function attachStream() {
    opt.source?.close();
    const source = new EventSource("/api/optimize/stream");
    opt.source = source;
    source.onmessage = (msg) => {
      const { event, data } = JSON.parse(msg.data);
      if (event === "case_done") {
        feedLine(`${esc(data.case_id)} → <strong>${data.score.toFixed(2)}</strong> · ${money(data.cost)}`);
      } else if (event === "iteration_done") {
        feedLine(`iteration ${data.iteration} — avg <strong>${data.avg_score.toFixed(3)}</strong> · prompt ${esc(data.prompt_hash)} · total ${money(data.total_cost)}`, "iter");
      } else if (event === "propose") {
        const feed = $("#optFeed");
        const el = document.createElement("div");
        el.className = "proposal";
        el.innerHTML = `
          <h3>Proposal — iteration ${data.iteration}</h3>
          <pre>${esc(data.new_prompt)}</pre>
          <div class="btn-row">
            <button class="btn approve" data-promote="${esc(data.new_hash)}">Promote ${esc(data.new_hash)}</button>
            <button class="btn ghost" data-skip>Skip</button>
          </div>`;
        feed?.appendChild(el);
        feed && (feed.scrollTop = feed.scrollHeight);
      } else if (event === "done") {
        feedLine(`done — final prompt <strong>${esc(data.final_hash)}</strong> · spend ${money(data.total_cost)}`, "iter");
        endLoopUI();
      } else if (event === "error") {
        feedLine(`error: ${esc(data.message)}`, "err");
        endLoopUI();
      }
    };
    source.onerror = () => { if (!opt.running) source.close(); };
  }

  function endLoopUI() {
    opt.running = false;
    opt.source?.close();
    const startBtn = $("#optStart");
    const stopBtn = $("#optStop");
    if (startBtn) startBtn.disabled = false;
    if (stopBtn) stopBtn.disabled = true;
  }

  async function startLoop() {
    const cfg = {
      system_prompt: $("#fPrompt").value.trim(),
      cases_path: $("#fCases").value.trim(),
      model: $("#fModel").value.trim(),
      runner_type: $("#fRunner").value,
      optimizer_model: $("#fOptModel").value.trim(),
      max_iterations: parseInt($("#fIters").value, 10) || 3,
      budget: $("#fBudget").value ? parseFloat($("#fBudget").value) : null,
    };
    if (!cfg.system_prompt) { toast("System prompt required", true); return; }
    try {
      await api("/api/optimize/start", { method: "POST", body: JSON.stringify(cfg) });
      opt.running = true;
      $("#optStart").disabled = true;
      $("#optStop").disabled = false;
      feedLine(`loop started — ${esc(cfg.model)} · ${cfg.max_iterations} iterations`, "iter");
      attachStream();
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function viewOptimize() {
    return {
      html: `
      <section class="page-title" data-animate>
        <h1>The <em>self-learning</em> loop.</h1>
        <p>Evaluate, analyse failures, propose a better prompt — then wait at the gate for your verdict. Live, below.</p>
      </section>
      <section class="section" data-animate>
        <div class="opt-grid">
          <form class="opt-form" id="optForm">
            <div class="field">
              <label for="fPrompt">Initial system prompt</label>
              <textarea id="fPrompt" placeholder="You are a precise assistant…"></textarea>
            </div>
            <div class="field">
              <label for="fCases">Cases file</label>
              <input id="fCases" value="examples/cases.yaml">
            </div>
            <div class="field-row">
              <div class="field">
                <label for="fModel">Model under test</label>
                <input id="fModel" value="claude-haiku-4-5">
              </div>
              <div class="field">
                <label for="fRunner">Runner</label>
                <select id="fRunner">
                  <option value="anthropic">anthropic</option>
                  <option value="ollama">ollama</option>
                </select>
              </div>
            </div>
            <div class="field-row">
              <div class="field">
                <label for="fOptModel">Optimizer model</label>
                <input id="fOptModel" value="claude-opus-4-8">
              </div>
              <div class="field">
                <label for="fIters">Max iterations</label>
                <input id="fIters" type="number" min="1" max="20" value="3">
              </div>
            </div>
            <div class="field">
              <label for="fBudget">Budget cap (USD, optional)</label>
              <input id="fBudget" type="number" step="0.01" placeholder="e.g. 1.50">
            </div>
            <div class="btn-row">
              <button type="button" class="btn" id="optStart">Start loop</button>
              <button type="button" class="btn danger" id="optStop" ${opt.running ? "" : "disabled"}>Stop</button>
            </div>
          </form>
          <div class="opt-feed" id="optFeed" aria-live="polite">
            <p class="feed-empty">The loop narrates here — every case, every iteration, every proposal.</p>
          </div>
        </div>
      </section>`,
      after() { if (opt.running) attachStream(); },
    };
  }

  async function viewDrift() {
    const report = await api("/api/drift");
    return {
      html: `
      <section class="page-title" data-animate>
        <h1>Has the <em>model</em> moved?</h1>
        <p>Drift checks re-run an approved prompt with the cache bypassed and compare against its historical baseline.
           Run one with <code style="font-family:var(--mono);font-size:.85em">evalharness detect-drift</code>.</p>
      </section>
      <section class="section" data-animate>
        ${report.length ? `
        <div class="drift-grid">
          ${report.map((d) => {
            const hasBase = d.baseline_avg !== null;
            const down = hasBase && d.delta < 0;
            const significant = hasBase && Math.abs(d.delta) >= 0.05;
            return `
            <div class="drift-card">
              <div class="meta" style="display:flex;gap:.7rem;align-items:center;flex-wrap:wrap">
                <span class="hash">${esc(d.prompt_hash)}</span>
                <span class="model-name">${esc(d.model)}</span>
                <span class="lineage-when">${fmtDate(d.created_at)}</span>
              </div>
              <div class="pair">
                <div class="pair-row">
                  <span class="lbl">Baseline</span>
                  <span class="track"><span class="fill base" data-w="${hasBase ? Math.round(d.baseline_avg * 100) : 0}"></span></span>
                  <span class="num" style="font-family:var(--mono);font-size:.8rem">${hasBase ? d.baseline_avg.toFixed(3) : "—"}</span>
                </div>
                <div class="pair-row">
                  <span class="lbl">Now</span>
                  <span class="track"><span class="fill ${down ? "new-bad" : "new-ok"}" data-w="${Math.round(d.new_avg * 100)}"></span></span>
                  <span class="num" style="font-family:var(--mono);font-size:.8rem">${d.new_avg.toFixed(3)}</span>
                </div>
              </div>
              <div class="drift-delta ${down ? "down" : "up"}">
                ${hasBase ? (d.delta > 0 ? "+" : "") + d.delta.toFixed(3) : "no baseline"}
                <span class="sub">${significant ? (down ? "drift — investigate" : "improved") : hasBase ? "within tolerance" : `${d.baseline_runs} baseline runs`}</span>
              </div>
            </div>`;
          }).join("")}
        </div>` : emptyState("No drift checks yet.",
          `Re-run any approved prompt against today's model: <code>evalharness detect-drift --prompt-hash &lt;hash&gt; --cases … --model …</code>`)}
      </section>`,
    };
  }

  async function viewCases() {
    const cases = await api("/api/cases");
    return {
      html: `
      <section class="page-title" data-animate>
        <h1>The <em>test bench</em>.</h1>
        <p>Single-turn cases with one scorer each — exact match, semantic, LLM judge, or JSON schema.</p>
      </section>
      <section class="section" data-animate>
        ${cases.length ? `
        <div class="cases-grid">
          ${cases.map((c) => {
            let rendered = c.input_template || "";
            Object.entries(c.variables || {}).forEach(([k, v]) => {
              rendered = rendered.split(`{{${k}}}`).join(String(v));
            });
            return `
            <div class="case-tile">
              <div class="top">
                <span class="cid">${esc(c.id)}</span>
                ${chip(c.rubric?.scorer_type || "?", "drift")}
              </div>
              <p class="tmpl">${esc(rendered)}</p>
              ${c.expected_output ? `<div class="expected">expects → ${esc(c.expected_output)}</div>` : ""}
              ${(c.tags || []).length ? `<div class="tags">${c.tags.map((t) => chip(t, "cached")).join("")}</div>` : ""}
            </div>`;
          }).join("")}
        </div>` : emptyState("No cases found.", `Add cases to <code>examples/cases.yaml</code>.`)}
      </section>`,
    };
  }

  /* ---------------------------------------------------------- router */

  const routes = {
    overview: viewOverview,
    runs: viewRuns,
    prompts: viewPrompts,
    optimize: viewOptimize,
    drift: viewDrift,
    cases: viewCases,
  };

  function parseHash() {
    const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
    return { route: parts[0] || "overview", arg: parts[1] || null };
  }

  async function render() {
    const { route, arg } = parseHash();
    const main = $("#main");
    document.body.dataset.view = route;
    $$("#nav a").forEach((a) =>
      a.classList.toggle("active", a.dataset.route === route));
    $("#nav").classList.remove("open");
    $("#menuBtn").setAttribute("aria-expanded", "false");

    main.innerHTML = `<div class="loading">measuring…</div>`;
    try {
      const view = route === "runs" && arg
        ? await viewRunDetail(arg)
        : await (routes[route] || viewOverview)();
      main.innerHTML = view.html;
      view.after?.();
      animateIn(main);
      window.scrollTo({ top: 0, behavior: "instant" });
    } catch (err) {
      main.innerHTML = emptyState("Something broke.", esc(err.message));
    }
  }

  /* ---------------------------------------------------------- animation */

  function animateIn(scope) {
    // bars fill regardless of GSAP (CSS transition does the easing)
    requestAnimationFrame(() => {
      $$(".fill[data-w]", scope).forEach((el) => { el.style.width = el.dataset.w + "%"; });
    });

    if (!hasGsap()) return;
    const masts = $$("[data-mast]", scope);
    if (masts.length) {
      gsap.from(masts, {
        yPercent: 110, duration: 1.05, ease: "power4.out", stagger: 0.09,
      });
    }
    gsap.from($$("[data-animate]", scope), {
      y: 22, opacity: 0, duration: 0.8, ease: "power3.out", stagger: 0.08,
      clearProps: "all",
    });
    $$(".stat-value[data-count]", scope).forEach((el) => {
      const target = parseFloat(el.dataset.count);
      const final = el.dataset.fmt;
      const obj = { v: 0 };
      gsap.to(obj, {
        v: target, duration: 1.4, ease: "power2.out", delay: 0.25,
        onUpdate() {
          if (final.startsWith("$")) el.textContent = "$" + obj.v.toFixed(2);
          else if (final.includes(".")) el.textContent = obj.v.toFixed(3);
          else el.textContent = String(Math.round(obj.v));
        },
        onComplete() { el.textContent = final; },
      });
    });
  }

  /* ---------------------------------------------------------- events */

  document.addEventListener("click", async (e) => {
    const row = e.target.closest(".row-link");
    if (row) { location.hash = row.dataset.href.replace(/^#/, ""); return; }

    const caseHead = e.target.closest(".case-head");
    if (caseHead) {
      const card = caseHead.closest(".case-card");
      const open = card.classList.toggle("open");
      caseHead.setAttribute("aria-expanded", String(open));
      return;
    }

    const fbBtn = e.target.closest(".fb-btn");
    if (fbBtn) {
      try {
        await api("/api/feedback", {
          method: "POST",
          body: JSON.stringify({
            run_id: window.__runId,
            case_id: fbBtn.dataset.case,
            rating: fbBtn.dataset.fb,
          }),
        });
        const rowEl = fbBtn.closest(".fb-row");
        $$(".fb-btn", rowEl).forEach((b) => b.classList.remove("active-up", "active-down"));
        fbBtn.classList.add(fbBtn.dataset.fb === "thumbs_up" ? "active-up" : "active-down");
        toast("Feedback recorded — it feeds the optimizer.");
      } catch (err) { toast(err.message, true); }
      return;
    }

    const gateBtn = e.target.closest("[data-action]");
    if (gateBtn) {
      const { action, hash } = gateBtn.dataset;
      try {
        await api(`/api/prompts/${hash}/${action}`, { method: "POST" });
        toast(`${action === "approve" ? "Approved" : "Rejected"} ${hash}`);
        render();
      } catch (err) { toast(err.message, true); }
      return;
    }

    const promoteBtn = e.target.closest("[data-promote]");
    if (promoteBtn) {
      try {
        await api("/api/optimize/promote", {
          method: "POST",
          body: JSON.stringify({ prompt_hash: promoteBtn.dataset.promote }),
        });
        promoteBtn.closest(".proposal").style.opacity = ".55";
        feedLine(`promoted ${esc(promoteBtn.dataset.promote)}`, "iter");
      } catch (err) { toast(err.message, true); }
      return;
    }

    if (e.target.closest("[data-skip]")) {
      try {
        await api("/api/optimize/skip", { method: "POST" });
        e.target.closest(".proposal").style.opacity = ".55";
        feedLine("proposal skipped — loop continues", "iter");
      } catch (err) { toast(err.message, true); }
      return;
    }

    if (e.target.closest("#optStart")) { startLoop(); return; }
    if (e.target.closest("#optStop")) {
      try {
        await api("/api/optimize/stop", { method: "POST" });
        feedLine("stop requested…", "err");
      } catch (err) { toast(err.message, true); }
      return;
    }

    if (e.target.closest("#menuBtn")) {
      const nav = $("#nav");
      const open = nav.classList.toggle("open");
      $("#menuBtn").setAttribute("aria-expanded", String(open));
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.classList?.contains("row-link")) {
      location.hash = e.target.dataset.href.replace(/^#/, "");
    }
  });

  window.addEventListener("hashchange", render);
  window.addEventListener("DOMContentLoaded", render);
  if (document.readyState !== "loading") render();
})();
