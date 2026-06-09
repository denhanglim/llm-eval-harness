/* ── Tab switching ── */
function switchTab(name) {
  document.querySelectorAll('.nav-tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
  const tab = document.querySelector(`.nav-tab[data-tab="${name}"]`);
  const content = document.getElementById(`tab-${name}`);
  if (tab) tab.classList.add('active');
  if (content) content.classList.add('active');
  if (name === 'dashboard') loadDashboard();
  if (name === 'runs') loadRuns();
  if (name === 'cases') loadCases();
  if (name === 'prompts') loadPrompts();
}

document.querySelectorAll('.nav-tab').forEach(tab => {
  tab.addEventListener('click', () => switchTab(tab.dataset.tab));
});

/* ── Score colour helper ── */
function scoreClass(v) {
  if (v >= 0.8) return 'score-hi';
  if (v >= 0.5) return 'score-mid';
  return 'score-lo';
}

function fmtScore(v) {
  if (v == null) return '—';
  return `<span class="${scoreClass(v)}">${v.toFixed(2)}</span>`;
}

function fmtDate(iso) {
  if (!iso) return '—';
  return iso.slice(0, 16).replace('T', ' ');
}

/* ── Dashboard ── */
async function loadDashboard() {
  const [runsRes, casesRes] = await Promise.all([
    fetch('/api/runs'),
    fetch('/api/cases'),
  ]);
  const runs = await runsRes.json();
  const cases = await casesRes.json();

  const totalRuns = runs.length;
  const avgScore = runs.length
    ? (runs.reduce((s, r) => s + r.avg_score, 0) / runs.length).toFixed(3)
    : '—';
  const totalCost = runs.reduce((s, r) => s + r.total_cost, 0);

  document.getElementById('stat-runs').textContent = totalRuns;
  document.getElementById('stat-score').textContent = avgScore;
  document.getElementById('stat-cost').textContent = `$${totalCost.toFixed(4)}`;
  document.getElementById('stat-cases').textContent = cases.length;

  const tbody = document.getElementById('dash-runs-body');
  const recent = runs.slice(0, 10);
  tbody.innerHTML = recent.length
    ? recent.map(r => `
      <tr onclick="switchTab('runs');showRunDetail('${r.run_id}')">
        <td class="mono">${r.run_id}</td>
        <td class="mono">${r.prompt_hash}</td>
        <td>${r.model}</td>
        <td>${r.case_count}</td>
        <td>${fmtScore(r.avg_score)}</td>
        <td>$${r.total_cost.toFixed(4)}</td>
        <td>${fmtDate(r.created_at)}</td>
      </tr>`).join('')
    : '<tr><td colspan="7" class="empty-row">No runs yet.</td></tr>';
}

/* ── Runs list ── */
async function loadRuns() {
  const res = await fetch('/api/runs');
  const runs = await res.json();
  document.getElementById('runs-list-view').style.display = '';
  document.getElementById('runs-detail-view').style.display = 'none';

  const tbody = document.getElementById('runs-body');
  tbody.innerHTML = runs.length
    ? runs.map(r => `
      <tr onclick="showRunDetail('${r.run_id}')">
        <td class="mono">${r.run_id}</td>
        <td class="mono">${r.prompt_hash}</td>
        <td>${r.model}</td>
        <td>${r.case_count}</td>
        <td>${fmtScore(r.avg_score)}</td>
        <td>$${r.total_cost.toFixed(4)}</td>
        <td>${fmtDate(r.created_at)}</td>
      </tr>`).join('')
    : '<tr><td colspan="7" class="empty-row">No runs yet.</td></tr>';
}

async function showRunDetail(runId) {
  const res = await fetch(`/api/runs/${runId}`);
  if (!res.ok) return;
  const run = await res.json();

  document.getElementById('runs-list-view').style.display = 'none';
  const detail = document.getElementById('runs-detail-view');
  detail.style.display = '';

  const scoreMap = {};
  run.scores.forEach(s => { scoreMap[s.case_id] = s; });
  const fbMap = {};
  run.feedback.forEach(f => { fbMap[f.case_id] = f; });

  const avgScore = run.scores.length
    ? run.scores.reduce((s, sc) => s + sc.value, 0) / run.scores.length
    : 0;
  const totalCost = run.outputs.reduce((s, o) => s + o.cost_usd, 0);

  detail.innerHTML = `
    <div class="breadcrumb"><a onclick="loadRuns()">Runs</a> › ${runId}</div>
    <div class="card">
      <div style="display:flex; justify-content:space-between; align-items:start; margin-bottom:16px;">
        <div>
          <div style="font-size:18px; font-weight:600; font-family:monospace;">${runId}</div>
          <div style="display:flex; gap:20px; font-size:13px; color:#6b7280; margin-top:6px;">
            <span>Prompt: <b class="mono">${run.outputs[0]?.prompt_hash || '—'}</b></span>
            <span>Model: <b>${run.outputs[0]?.model || '—'}</b></span>
            <span>Cases: <b>${run.outputs.length}</b></span>
          </div>
        </div>
        <div style="display:flex; gap:8px;">
          <span class="pill pill-train">${fmtScore(avgScore)}</span>
        </div>
      </div>
      <table class="runs-table">
        <thead><tr><th>Case</th><th>Scorer</th><th>Score</th><th>Feedback</th></tr></thead>
        <tbody>
          ${run.outputs.map(o => {
            const sc = scoreMap[o.case_id];
            const fb = fbMap[o.case_id];
            const score = sc ? sc.value : null;
            const dotColor = score == null ? '#d1d5db' : score >= 0.8 ? '#22c55e' : score >= 0.5 ? '#f59e0b' : '#ef4444';
            return `
              <tr class="case-summary-row" onclick="toggleCaseDetail(this, '${o.run_id}', '${o.case_id}')">
                <td>
                  <div style="display:flex; align-items:center; gap:12px;">
                    <span class="score-dot" style="background:${dotColor};"></span>
                    <span class="case-id">${o.case_id}</span>
                  </div>
                </td>
                <td style="color:#9ca3af;">${sc?.scorer_type || '—'}</td>
                <td>${fmtScore(score)}</td>
                <td>
                  <div class="fb-btns">
                    <button class="fb-btn up ${fb?.rating === 'thumbs_up' ? 'active' : ''}"
                      onclick="event.stopPropagation(); sendFeedback('${o.run_id}','${o.case_id}','thumbs_up',this)">👍</button>
                    <button class="fb-btn down ${fb?.rating === 'thumbs_down' ? 'active' : ''}"
                      onclick="event.stopPropagation(); sendFeedback('${o.run_id}','${o.case_id}','thumbs_down',this)">👎</button>
                  </div>
                </td>
              </tr>
              <tr class="case-expanded-row" id="exp-${o.run_id}-${o.case_id}" style="display:none;">
                <td colspan="4">
                  <div class="case-expanded">
                    <div class="detail-grid">
                      <div class="detail-box"><div class="detail-label">Input</div><div class="detail-text">${escHtml(o.case_id)}</div></div>
                      <div class="detail-box"><div class="detail-label">Output</div><div class="detail-text">${escHtml(o.output)}</div></div>
                      <div class="detail-box"><div class="detail-label">Reasoning</div><div class="detail-text">${escHtml(sc?.reasoning || '—')}</div></div>
                      <div class="detail-box"><div class="detail-label">Cost</div><div class="detail-text">$${o.cost_usd.toFixed(5)}</div></div>
                    </div>
                  </div>
                </td>
              </tr>`;
          }).join('')}
        </tbody>
      </table>
      <div style="padding:16px 0 0; display:flex; gap:24px; align-items:center; border-top:1px solid #f0f0f0; margin-top:8px;">
        <span style="font-size:13px; color:#6b7280;">Avg score <b>${fmtScore(avgScore)}</b></span>
        <span style="font-size:13px; color:#6b7280;">Cost <b>$${totalCost.toFixed(4)}</b></span>
        <button class="btn-primary" style="margin-left:auto;"
          onclick="switchTab('optimize')">
          Use prompt as baseline →
        </button>
      </div>
    </div>`;
}

function toggleCaseDetail(row, runId, caseId) {
  const exp = document.getElementById(`exp-${runId}-${caseId}`);
  if (exp) exp.style.display = exp.style.display === 'none' ? '' : 'none';
}

function escHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

async function sendFeedback(runId, caseId, rating, btn) {
  await fetch('/api/feedback', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({run_id: runId, case_id: caseId, rating}),
  });
  const container = btn.closest('.fb-btns');
  container.querySelectorAll('.fb-btn').forEach(b => b.classList.remove('active'));
  const cls = rating === 'thumbs_up' ? 'up' : 'down';
  container.querySelector(`.fb-btn.${cls}`).classList.add('active');
}

/* ── Cases ── */
async function loadCases() {
  const res = await fetch('/api/cases');
  const cases = await res.json();
  const tbody = document.getElementById('cases-body');
  tbody.innerHTML = cases.length
    ? cases.map(c => `
      <tr onclick="showCaseDetail(${JSON.stringify(JSON.stringify(c))})">
        <td class="mono">${c.id}</td>
        <td><span class="pill pill-${c.split || 'train'}">${c.split || 'train'}</span></td>
        <td>${c.rubric?.scorer_type || '—'}</td>
        <td style="max-width:400px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escHtml(c.input_template)}</td>
      </tr>`).join('')
    : '<tr><td colspan="4" class="empty-row">No cases.</td></tr>';
}

function showCaseDetail(jsonStr) {
  const c = JSON.parse(jsonStr);
  const panel = document.getElementById('case-detail-panel');
  panel.style.display = '';
  panel.innerHTML = `
    <div class="card-title">Case: ${escHtml(c.id)}</div>
    <div class="detail-grid">
      <div class="detail-box"><div class="detail-label">Input Template</div><div class="detail-text">${escHtml(c.input_template)}</div></div>
      <div class="detail-box"><div class="detail-label">Variables</div><div class="detail-text">${escHtml(JSON.stringify(c.variables, null, 2))}</div></div>
      <div class="detail-box"><div class="detail-label">Expected Output</div><div class="detail-text">${escHtml(c.expected_output || '(none)')}</div></div>
      <div class="detail-box"><div class="detail-label">Rubric</div><div class="detail-text">${escHtml(JSON.stringify(c.rubric, null, 2))}</div></div>
    </div>`;
}

/* ── Prompts ── */
async function loadPrompts() {
  const res = await fetch('/api/prompts');
  const prompts = await res.json();
  const tbody = document.getElementById('prompts-body');
  tbody.innerHTML = prompts.length
    ? prompts.map(p => `
      <tr onclick="showLineage('${p.hash}')">
        <td class="mono">${p.hash}</td>
        <td>${fmtDate(p.created_at)}</td>
        <td class="mono">${p.parent_hash || '—'}</td>
        <td style="color:#6b7280;">${escHtml(p.optimizer_notes || '—')}</td>
      </tr>`).join('')
    : '<tr><td colspan="4" class="empty-row">No prompts yet.</td></tr>';
}

async function showLineage(hash) {
  const res = await fetch(`/api/prompts/${hash}/lineage`);
  if (!res.ok) return;
  const chain = await res.json();
  const panel = document.getElementById('lineage-panel');
  panel.style.display = '';
  panel.innerHTML = `
    <div class="card-title">Lineage for ${hash}</div>
    ${chain.map((v, i) => `
      <div style="display:flex; gap:12px; align-items:flex-start; padding: 12px 0; border-bottom: 1px solid #f0f0f0;">
        <div style="width:28px; height:28px; background:#eff6ff; border:1px solid #bfdbfe; border-radius:50%; display:flex; align-items:center; justify-content:center; font-size:11px; font-weight:700; color:#2563eb; flex-shrink:0;">${chain.length - i}</div>
        <div style="flex:1;">
          <div class="mono" style="font-size:13px;">${v.hash}</div>
          <div style="font-size:12px; color:#9ca3af; margin-top:2px;">${fmtDate(v.created_at)}${v.optimizer_notes ? ' · ' + escHtml(v.optimizer_notes) : ''}</div>
          <div style="font-size:12px; color:#374151; margin-top:6px; white-space:pre-wrap; font-family:monospace;">${escHtml(v.system_prompt.slice(0, 200))}${v.system_prompt.length > 200 ? '…' : ''}</div>
        </div>
      </div>`).join('')}`;
}

/* ── Optimize ── */
let _pendingHash = null;
let _currentIteration = 0;
let _maxIterations = 0;
let _sse = null;

async function startLoop() {
  const btn = document.getElementById('btn-run-loop');
  if (btn.classList.contains('stop')) {
    await fetch('/api/optimize/stop', {method: 'POST'});
    btn.classList.remove('stop');
    btn.textContent = 'Run Loop';
    return;
  }

  const config = {
    system_prompt: document.getElementById('opt-prompt').value.trim(),
    cases_path: document.getElementById('opt-cases').value.trim(),
    runner_type: document.getElementById('opt-runner').value,
    model: document.getElementById('opt-model').value.trim(),
    optimizer_model: document.getElementById('opt-optimizer-model').value.trim(),
    max_iterations: parseInt(document.getElementById('opt-iterations').value) || 5,
    budget: parseFloat(document.getElementById('opt-budget').value) || null,
  };

  if (!config.system_prompt) {
    alert('Enter a system prompt first.');
    return;
  }

  _maxIterations = config.max_iterations;
  _currentIteration = 0;

  const res = await fetch('/api/optimize/start', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(config),
  });

  if (!res.ok) {
    const err = await res.json();
    alert('Cannot start: ' + (err.detail || res.statusText));
    return;
  }

  btn.classList.add('stop');
  btn.textContent = 'Stop';

  // Clear live panel
  document.getElementById('log-feed').innerHTML = '';
  document.getElementById('chart-bars').innerHTML = '';
  document.getElementById('live-score').textContent = '—';
  document.getElementById('live-cases').textContent = '0';
  document.getElementById('live-cost').textContent = '$0.000';
  document.getElementById('live-hash').textContent = '—';
  document.getElementById('promote-card').style.display = 'none';
  setProgress(0, _maxIterations);

  if (_sse) _sse.close();
  _sse = new EventSource('/api/optimize/stream');
  _sse.onmessage = handleSSEEvent;
  _sse.onerror = () => {
    btn.classList.remove('stop');
    btn.textContent = 'Run Loop';
  };
}

function handleSSEEvent(e) {
  const payload = JSON.parse(e.data);
  const {event, data} = payload;

  if (event === 'case_done') {
    const count = parseInt(document.getElementById('live-cases').textContent) + 1;
    document.getElementById('live-cases').textContent = count;
    appendLog(data.case_id, data.score, data.cost);
    addBar(data.case_id, data.score);
  }

  if (event === 'iteration_done') {
    _currentIteration = data.iteration;
    document.getElementById('live-score').textContent = data.avg_score.toFixed(3);
    document.getElementById('live-cost').textContent = '$' + data.total_cost.toFixed(4);
    document.getElementById('live-hash').textContent = data.prompt_hash;
    setProgress(data.iteration, _maxIterations);
  }

  if (event === 'propose') {
    _pendingHash = data.new_hash;
    document.getElementById('promote-preview').textContent = data.new_prompt;
    document.getElementById('promote-card').style.display = '';
  }

  if (event === 'done' || event === 'error') {
    _sse.close();
    document.getElementById('btn-run-loop').classList.remove('stop');
    document.getElementById('btn-run-loop').textContent = 'Run Loop';
    if (event === 'error') appendLog('[error] ' + data.message, null, 0);
    else appendLog('[done] final=' + data.final_hash, null, 0);
  }
}

function appendLog(caseId, score, cost) {
  const feed = document.getElementById('log-feed');
  const ts = new Date().toISOString().slice(11, 19);
  const scoreStr = score != null
    ? `<span class="${scoreClass(score)}">${score.toFixed(2)}</span>`
    : '';
  const line = document.createElement('div');
  line.className = 'log-line';
  line.innerHTML = `<span class="log-ts">${ts}</span><span class="log-text">${escHtml(caseId)}</span>${scoreStr}`;
  feed.appendChild(line);
  feed.scrollTop = feed.scrollHeight;
}

function addBar(caseId, score) {
  const bars = document.getElementById('chart-bars');
  const color = score >= 0.8 ? '#22c55e' : score >= 0.5 ? '#f59e0b' : '#ef4444';
  const pct = Math.max(2, Math.round(score * 100));
  const wrap = document.createElement('div');
  wrap.className = 'chart-bar-wrap';
  wrap.innerHTML = `
    <div class="chart-bar" style="height:${pct}%; background:${color};"></div>
    <div class="chart-bar-label" title="${escHtml(caseId)}">${escHtml(caseId.slice(-6))}</div>`;
  bars.appendChild(wrap);
}

function setProgress(current, max) {
  const pct = max ? Math.round((current / max) * 100) : 0;
  document.getElementById('prog-iter').style.width = pct + '%';
  document.getElementById('prog-iter-text').textContent = `${current}/${max}`;
}

async function promotePrompt() {
  if (!_pendingHash) return;
  await fetch('/api/optimize/promote', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({prompt_hash: _pendingHash}),
  });
  document.getElementById('promote-card').style.display = 'none';
  _pendingHash = null;
}

async function skipPrompt() {
  await fetch('/api/optimize/promote', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({prompt_hash: '__skip__'}),
  });
  document.getElementById('promote-card').style.display = 'none';
  _pendingHash = null;
}

/* ── Init ── */
loadDashboard();
