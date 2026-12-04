I read your index.html and the live payloads. Everything below uses only fields already in the sample responses, so no API changes are needed. Per your preference, I'm giving updated methods, CSS and markup fragments, not a full file.

What makes the current screen hard to read
The queue row shows 7 columns of mixed info (score 0.506, rpts: 7→3 uniq, obs: 12-01 00:00).
Confidence, freshness and owner all compete at the same visual weight.
Judge controls (scenarios, faults) sit in the same bar as operator tools.
The detail panel opens with kv rows and review_required=false, so it reads like a debug dump.
1. Visual hierarchy and simplification
Now	Replace with
7-column dark table	One card per DMA: rank, name, one-line pattern and next step, a colored severity edge, and 2–3 pills
score 0.506	Band word HIGH / MEDIUM / LOW (tune thresholds to your score range)
Temporal: 1.00 × 0.38 = +0.380	One stacked bar (4 colors) plus "Mainly driven by Night-flow trend". Exact numbers go in a hover title
confidence 83% review_required=false	"High confidence 83%", or "Review needed" when review_required is true
obs: 12-01 00:00 / live: 11-30 18:00	One pill: ● Live data, ⚠ Pressure data stale · frozen 14:32, or ✖ Sensor offline
payload_json, flags_json, raw observations	Inside <details>, collapsed by default
z / MAD / CUSUM in evidence text	Plain sentence first, original text under "Technical detail"

Raw JSON stays one click away, so judges can still verify.

2. PS §8 Priority Case brief (right panel)

Render the selected DMA in this fixed order:

Title line: PRIORITY CASE: Name · DMA-ID · Rank #N, plus the priority and confidence pills.
Pattern (bold), then the Operator alert box. The EN/বাংলা toggle swaps this box between next_step and alert_bn.
Caveat/disagreement callouts (amber), computed client-side from data you already have:
feed stale or offline
latest meter reading is more than 12 h old (obs_age_minutes)
a role is down (health.roles)
signals disagree (temporal and reports pull in opposite directions)
Evidence in plain language, 3–4 bullets.
Impact: clinics and schools from critical_sites, plus apparent loss in kL/day from the temporal role meta. I did not invent distances, since the API has none.
Why this rank: the stacked bar with a legend, and alternatives as chips ("Also considered").
Case ownership: owner, crew, status, and the action row.
Collapsed: audit trail, raw observations, technical evidence.
3. Demo-ready layout
Top header (operator only): title, as_of, crew slots, health dot, Role selector and EN/বাংলা.
Main area: left is the Prioritized Investigation Queue with tabs Queue · Needs review · Ambiguous Reports · Ingest Rejections. Right is the brief.
Bottom "Judge Demo Controls" dock: a fixed, slim bar with a purple tint so it clearly reads as "not part of ops". It holds Scenario A–E and Reset, three fault switches with ON/OFF state, and /health, /metrics and Audit JSON links. A dock keeps every control one click away, which a drawer would not.
Drop-in changes
A. Markup: replace <header>, .bar and .grid
html
<header>
  <div>
    <div class="title">Water Loss &amp; Leak Command Center <span class="pill info" id="policyPill">fusion-1.0</span></div>
    <div class="sub">Human-owned cases · Honest about stale data</div>
  </div>
  <div class="hdr-right">
    <span class="pill" id="asOfPill">as of --</span>
    <span class="pill" id="crewPill">Crew --</span>
    <span class="pill" id="healthPill">● --</span>
    <select id="roleSelect">
      <option value="control_room_coordinator">Control Room Coordinator</option>
      <option value="crew_lead_night">Crew / Leak Lead</option>
      <option value="nrw_analyst">NRW Analyst</option>
    </select>
    <span class="seg">
      <button id="langEn" onclick="setLang('en')">EN</button><button id="langBn" onclick="setLang('bn')">বাংলা</button>
    </span>
  </div>
</header>

<div class="banner" id="degradedBanner"></div>
<div class="banner err" id="errBanner"></div>

<div class="grid">
  <div class="card">
    <h2><span>Prioritized Investigation Queue</span></h2>
    <div class="tabs">
      <button class="tab active" onclick="setTab('queue', this)">Queue (<span id="qCount">0</span>)</button>
      <button class="tab" onclick="setTab('review', this)">Needs review</button>
      <button class="tab" onclick="setTab('ambig', this)">Ambiguous Reports (<span id="ambCount">0</span>)</button>
      <button class="tab" onclick="setTab('rejects', this)">Ingest Rejections (<span id="rejCount">0</span>)</button>
    </div>
    <div id="leftBody"></div>
  </div>
  <div class="card"><div id="rightBody" class="muted">Select a DMA to see the priority brief.</div></div>
</div>

<!-- Judge Demo Controls: always visible, 1 click each -->
<div class="dock">
  <b class="dock-label">JUDGE DEMO</b>
  <button class="primary" onclick="replay('reset')">Reset</button>
  <button onclick="replay('A')">A Billing spike</button>
  <button onclick="replay('B')">B Report flood</button>
  <button onclick="replay('C')">C Stale pressure</button>
  <button onclick="replay('D')">D Combined</button>
  <button onclick="replay('E')">E Closure</button>
  <span class="dock-sep"></span>
  <button class="fault" id="btnFaultReports" onclick="toggleFault('reports')">Reports</button>
  <button class="fault" id="btnFaultHydraulic" onclick="toggleFault('hydraulic')">Hydraulic</button>
  <button class="fault" id="btnFaultDb" onclick="toggleFault('db')">DB snapshot</button>
  <span class="dock-sep"></span>
  <span class="pill info" id="scenarioPill">baseline</span>
  <a href="/health" target="_blank">/health</a><a href="/metrics" target="_blank">/metrics</a><a href="/audit/export" target="_blank">Audit JSON</a>
</div>
B. CSS: append
css
body { font-size: 14px; padding-bottom: 64px; }
.hdr-right { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
.seg button { border-radius:0; } .seg button:first-child { border-radius:6px 0 0 6px; } .seg button:last-child { border-radius:0 6px 6px 0; }
.seg button.on { background:#0369a1; border-color:#0284c7; }
.banner.err { background:#450a0a; border-color:#dc2626; color:#fecaca; }

/* queue cards */
.qcard { display:grid; grid-template-columns:52px 1fr auto; gap:12px; padding:12px 14px; margin-bottom:10px;
  background:var(--panel2); border:1px solid var(--border); border-left:6px solid var(--sev,var(--border)); border-radius:12px; cursor:pointer; }
.qcard:hover { border-color:var(--accent); } .qcard.selected { outline:2px solid var(--accent); }
.rank { text-align:center; font-size:24px; font-weight:800; line-height:1; } .rank .sub { font-size:10px; margin-top:4px; }
.qtitle { font-weight:700; font-size:15px; } .qline { margin:3px 0 8px; }
.qside { display:flex; flex-direction:column; gap:6px; align-items:flex-end; text-align:right; max-width:210px; }
.meter { display:flex; height:8px; border-radius:4px; overflow:hidden; background:#0f1728; margin:4px 0; }
.meter i { display:block; }
.legend span { margin-right:12px; font-size:11px; color:var(--muted); } .legend b { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:4px; }

/* brief */
.brief-h { font-size:12px; letter-spacing:.6px; color:var(--muted); font-weight:700; margin:14px 0 6px; text-transform:uppercase; }
.callout { border:1px solid; border-radius:10px; padding:9px 12px; margin:6px 0; }
.callout.warn { background:#451a03; border-color:#d97706; color:#fef3c7; }
.callout.info { background:#2e1065; border-color:#7c3aed; color:#ede9fe; }
.callout.alert { background:#0c2a3f; border-color:#0284c7; font-size:15px; }
.actions { display:flex; gap:6px; flex-wrap:wrap; margin:8px 0; }
.actions button.next { border-color:var(--accent); box-shadow:0 0 0 1px var(--accent) inset; }
details { margin:8px 0; } summary { cursor:pointer; color:var(--muted); font-size:12px; }

/* judge dock */
.dock { position:fixed; left:0; right:0; bottom:0; display:flex; flex-wrap:wrap; gap:6px; align-items:center; padding:8px 14px;
  background:#1a1033; border-top:2px solid #7c3aed; z-index:10; }
.dock-label { color:#c4b5fd; font-size:11px; letter-spacing:1px; } .dock-sep { width:1px; height:20px; background:#4c1d95; margin:0 4px; }
.dock a { color:#c4b5fd; font-size:12px; }
.dock button.fault::before { content:'OFF · '; color:var(--ok); } .dock button.fault.on { background:#7f1d1d; border-color:#dc2626; }
.dock button.fault.on::before { content:'DOWN · '; color:#fecaca; }
C. JS: helpers (new)
js
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : '-';
const fmtT = iso => iso ? new Date(iso).toLocaleString('en-GB', {day:'numeric', month:'short', hour:'2-digit', minute:'2-digit', timeZone:'UTC'}) + ' UTC' : '—';
function ago(min) { if (min == null) return 'unknown'; if (min < 1) return 'just now'; if (min < 90) return Math.round(min) + ' min ago';
  if (min < 2880) return Math.round(min / 60) + ' h ago'; return Math.round(min / 1440) + ' d ago'; }

const ROLE_UI = {
  temporal:  { name: 'Night-flow trend',       color: '#38bdf8' },
  hydraulic: { name: 'Pressure & work orders', color: '#a78bfa' },
  reports:   { name: 'Citizen reports',        color: '#f59e0b' },
  impact:    { name: 'People & sites affected', color: '#22c55e' },
};
const prio = s => s >= 0.60 ? ['bad','HIGH'] : s >= 0.45 ? ['warn','MEDIUM'] : ['ok','LOW'];   // tune to your score range

function band(it) {
  if (it.review_required) return { cls: 'info', txt: 'Review needed' };
  if (it.freshness.stale || it.freshness.feed_status !== 'live') return { cls: 'warn', txt: 'Reduced confidence' };
  return it.confidence >= 0.65 ? { cls: 'ok', txt: 'High confidence' } : it.confidence >= 0.40 ? { cls: 'warn', txt: 'Medium confidence' } : { cls: 'bad', txt: 'Low confidence' };
}
function freshPill(fr) {
  if (fr.feed_status === 'live' && !fr.stale) return '<span class="pill ok">● Live data</span>';
  if (fr.feed_status === 'offline') return `<span class="pill bad">✖ Sensor offline · last live ${fmtT(fr.last_live_at)}</span>`;
  return `<span class="pill warn">⚠ Pressure stale · frozen ${fmtT(fr.last_live_at)}</span>`;
}
function meter(factors) {
  const tot = factors.reduce((a, f) => a + f.contribution, 0) || 1;
  return '<div class="meter">' + factors.map(f => `<i title="${ROLE_UI[f.key].name}: ${(f.contribution / tot * 100).toFixed(0)}% of priority (weight ${f.weight})" style="width:${f.contribution / tot * 100}%;background:${ROLE_UI[f.key].color}"></i>`).join('') + '</div>';
}
const legend = () => '<div class="legend">' + Object.values(ROLE_UI).map(r => `<span><b style="background:${r.color}"></b>${r.name}</span>`).join('') + '</div>';
const topDriver = fs => { const t = [...fs].sort((a, b) => b.contribution - a.contribution)[0]; return t && t.contribution > 0 ? ROLE_UI[t.key].name : '—'; };
function caseChip(it) {
  if (it.case) return `<span class="pill info">${esc(it.case.case_id)} · ${esc(it.case.status)}</span><div class="sub">${esc(it.case.owner_role)}${it.case.assigned_crew_id ? ' · ' + esc(it.case.assigned_crew_id) : ''}</div>`;
  return it.capacity.blocked ? '<span class="pill warn">No crew free · queued</span>' : '<span class="pill">Unassigned</span>';
}
function humanReject(r) {
  const x = (r.reason || '').split('\n')[0];
  if (/less than the minimum/.test(x)) return 'Negative value not allowed';
  if (/invalid ISO/.test(x)) return 'Bad date/time';
  if (/unknown or empty dma_id/.test(x)) return 'Unknown or missing DMA';
  if (/data_quality_flags/.test(x)) return 'Unknown quality flag';
  if (/could not convert/.test(x)) return 'Value is not a number';
  return x.slice(0, 80);
}
D. renderLeft(): replace
js
function renderLeft() {
  const box = document.getElementById('leftBody');
  if (state.tab === 'ambig') {
    box.innerHTML = (state.ambig.length ? '<div class="sub" style="margin-bottom:8px">Excluded from scoring until a person confirms location/meaning.</div>' : '<div class="muted">No ambiguous reports.</div>') +
      state.ambig.map(r => `<div class="qcard" style="--sev:var(--warn);grid-template-columns:1fr auto">
        <div><b>${esc(r.text)}</b><div class="sub">${esc(r.report_id)} · ${fmtT(r.ts)} · near ${esc(r.landmark || 'unknown')}</div></div>
        <span class="pill warn">${r.semantic_ambiguous ? 'Unclear meaning (negation)' : 'Unclear location'}</span></div>`).join('');
    return;
  }
  if (state.tab === 'rejects') {
    box.innerHTML = (state.rejects.length ? `<div class="sub" style="margin-bottom:8px">${state.rejects.length} row(s) rejected at the door. Nothing from them reached the models.</div>` : '<div class="muted">No ingest rejections logged.</div>') +
      state.rejects.map(r => `<div class="qcard" style="--sev:var(--bad);grid-template-columns:1fr auto">
        <div><b>${esc(humanReject(r))}</b><div class="sub">${esc(r.source_file)} · row ${r.row_no}</div>
          <details><summary>Raw row &amp; validator message</summary><pre class="log">${esc(r.reason)}\n\n${esc(r.raw_json)}</pre></details></div>
        <span class="pill bad">Rejected</span></div>`).join('');
    return;
  }
  const rows = state.tab === 'review' ? state.queue.filter(x => x.review_required) : state.queue;
  if (!rows.length) { box.innerHTML = '<div class="muted">Nothing needs review right now.</div>'; return; }
  box.innerHTML = rows.map(it => {
    const [pc, pl] = prio(it.priority_score), b = band(it), rs = it.report_summary;
    return `<div class="qcard ${state.selectedDma === it.dma_id ? 'selected' : ''}" style="--sev:var(--${pc})" onclick="selectDma('${it.dma_id}')">
      <div class="rank">#${it.rank}<div class="sub">${pl}</div>${it.rank_frozen ? '<div class="pill warn" style="margin-top:4px">FROZEN</div>' : ''}</div>
      <div>
        <div class="qtitle">${esc(it.name)} <span class="sub">${esc(it.dma_id)}</span></div>
        <div class="qline"><b>${esc(cap(it.pattern))}</b> — ${esc(it.next_step)}</div>
        ${meter(it.factors)}
        <div class="sub">Mainly driven by ${topDriver(it.factors)} · ${rs.unique} unique report(s)${rs.raw > rs.unique ? ` (from ${rs.raw} raw)` : ''}</div>
        ${it.gaps.length ? `<div class="sub" style="color:#fca5a5">Missing: ${esc(it.gaps.join(', '))}</div>` : ''}
      </div>
      <div class="qside"><span class="pill ${b.cls}">${b.txt} · ${fmtPct(it.confidence)}</span>${freshPill(it.freshness)}${caseChip(it)}</div>
    </div>`;
  }).join('');
}
E. Conflict and staleness storytelling (new)
js
function callouts(dec, d) {
  const out = [], fr = dec.freshness || {}, roles = {}, h = state.health.roles || {};
  (d.role_outputs || []).forEach(r => roles[r.role] = r);
  if (fr.feed_status && fr.feed_status !== 'live')
    out.push(['warn', `<b>Pressure feed ${fr.feed_status}.</b> Showing last known readings (live until ${fmtT(fr.last_live_at)}). Confidence is lowered${dec.rank_frozen ? ' and the rank is frozen' : ''}. Verify on site before acting.`]);
  if (fr.obs_age_minutes > 720)
    out.push(['warn', `<b>Latest meter reading is ${ago(fr.obs_age_minutes)}</b> (${fmtT(fr.obs_ts)}). Pressure data is current, so the two may not line up yet.`]);
  Object.entries(h).filter(([, v]) => v !== 'up').forEach(([k]) =>
    out.push(['warn', `<b>${ROLE_UI[k].name} is unavailable.</b> Ranking uses the remaining signals. A human should review.`]));
  const t = roles.temporal?.score ?? 0, r = roles.reports?.score ?? 0;
  if (r >= 0.4 && t < 0.3) out.push(['info', '<b>Signals disagree:</b> citizens report problems but meters look normal. Verify first, and do not dispatch an excavation crew.']);
  if (t >= 0.6 && r < 0.1) out.push(['info', '<b>Signals disagree:</b> meters show an unusual night flow, but no citizens have reported yet. Possible hidden leak or a data artifact.']);
  if (dec.review_required) out.push(['info', '<b>Human review required.</b> No automatic dispatch.']);
  return out.map(([c, h]) => `<div class="callout ${c}">${h}</div>`).join('');
}

function plainEvidence(e, d) {
  const tm = (d.role_outputs || []).find(r => r.role === 'temporal'), meta = tm ? JSON.parse(tm.meta_json || '{}') : {};
  if (e.kind === 'temporal_baseline' && meta.pct_uplift != null) {
    const nf = d.observations?.[0]?.night_flow_kl_h;
    return `Night flow is <b>${meta.pct_uplift.toFixed(0)}% above the 4-week normal</b>${nf ? ` (${nf} vs ${meta.baseline_nf_median} kL/h)` : ''}; about <b>${Math.round(meta.apparent_loss_kl)} kL/day</b> unaccounted for.`;
  }
  return esc(e.text.replace(/\s*\([^)]*(z=|MAD)[^)]*\)/g, ''));
}
F. loadDmaDetail(): replace (PS §8 brief)
js
async function loadDmaDetail(dmaId) {
  const d = await api('/dma/' + dmaId);
  const dec = d.decision || {}, it = state.queue.find(x => x.dma_id === dmaId) || {};
  const [pc, pl] = prio(dec.priority_score ?? it.priority_score ?? 0), b = band({ ...it, ...dec });
  const wo = (d.work_orders || []).find(w => w.status !== 'closed');
  const sites = (d.critical_sites || []).map(s => `${cap(s.site_type)}: ${esc(s.name)}`);
  const loss = (() => { try { const m = JSON.parse((d.role_outputs || []).find(r => r.role === 'temporal').meta_json); return Math.round(m.apparent_loss_kl); } catch { return null; } })();
  const alertText = state.lang === 'bn' ? (dec.alert_bn || dec.next_step) : dec.next_step;

  let audit = '';
  const c = dec.case;
  if (c && c.case_id) {
    const au = await api('/cases/' + c.case_id + '/audit');
    audit = `<details open><summary>Case history (${au.audit.length})</summary><ul style="margin:6px 0 0 18px;padding:0">` +
      au.audit.map(a => `<li>${fmtT(a.ts)} — <b>${esc(a.actor)}</b>: ${esc(a.action)} <span class="muted">(${esc(a.from_status || 'new')} → ${esc(a.to_status)})</span>
        <details><summary>raw</summary><pre class="log">${esc(a.payload_json)}</pre></details></li>`).join('') + '</ul></details>';
  }
  const act = (label, a, cls = '', extra = '') => `<button class="${cls}" onclick="trCase('${c?.case_id}','${a}'${extra})">${label}</button>`;
  const caseHtml = c
    ? `<div>Case <b>${esc(c.case_id)}</b>${c.wo_id ? ' · ' + esc(c.wo_id) : ''} — <span class="pill info">${esc(c.status)}</span></div>
       <div class="sub">Owner: ${esc(c.owner_role)} · Crew: ${esc(c.assigned_crew_id || 'not assigned')} · Next: ${esc(c.next_step)}</div>
       <div class="actions">
         ${act('Assign CREW-N1', 'assign', '', ",{assigned_crew_id:'CREW-N1'}")}${act('Ack', 'ack')}${act('Act', 'act')}
         ${act('Escalate', 'escalate', 'warn')}${act('Close', 'close', 'primary')}
       </div>${audit}`
    : `<div class="sub">No human owner yet. The system recommends but never dispatches by itself.</div>
       <div class="actions"><button class="primary" onclick="newCase('${dmaId}', false)">Create case</button>
       <button onclick="newCase('${dmaId}', true)">Create &amp; assign CREW-N1</button></div>`;

  document.getElementById('rightBody').innerHTML = `
    <div class="sub">PRIORITY CASE · Rank #${dec.rank ?? it.rank}</div>
    <div style="font-size:18px;font-weight:800">${esc(it.name || dmaId)} <span class="sub">${esc(dmaId)}</span></div>
    <div style="margin:6px 0"><span class="pill ${pc}">${pl} priority</span> <span class="pill ${b.cls}">${b.txt} · ${fmtPct(dec.confidence || 0)}</span> ${freshPill(dec.freshness || it.freshness)}</div>

    <div class="brief-h">Pattern</div>
    <div style="font-size:15px"><b>${esc(cap(dec.pattern))}</b></div>
    <div class="callout alert">${esc(alertText || '-')}</div>

    <div class="brief-h">Caveats &amp; disagreement</div>
    ${callouts({ ...it, ...dec }, d) || '<div class="sub">All signals current and consistent.</div>'}

    <div class="brief-h">Evidence</div>
    <ul style="margin:0 0 0 18px;padding:0">
      ${(dec.evidence || []).filter(e => e.kind !== 'impact_factors').map(e => `<li>${plainEvidence(e, d)}</li>`).join('') || '<li class="muted">No anomaly evidence logged.</li>'}
      ${wo ? `<li>${esc(wo.type_label || wo.type)} <b>${esc(wo.wo_id)}</b> open since ${fmtT(wo.opened_at)}${wo.sla_hours_remaining != null ? ` · SLA ${wo.sla_hours_remaining} h left` : ''}</li>` : ''}
    </ul>

    <div class="brief-h">Impact</div>
    <div>${sites.length ? 'Near: ' + sites.join(' · ') : 'No critical sites registered in this zone'}${loss ? `<br>Apparent loss ≈ <b>${loss} kL/day</b> (suspected, needs verification)` : ''}</div>

    <div class="brief-h">Safe next step</div>
    <div><b>${esc(dec.next_step || '-')}</b> <span class="sub">— a person decides whether to dispatch.</span></div>

    <div class="brief-h">Why this rank</div>
    ${meter(dec.factors || [])}${legend()}
    <div style="margin-top:6px">${(dec.alternatives || []).map(a => `<span class="chip">Also considered: ${esc(a)}</span>`).join('')}</div>

    <div class="brief-h">Ownership</div>
    ${caseHtml}

    <details><summary>Technical detail (role signals, raw observations)</summary>
      ${(d.role_outputs || []).map(r => `<div class="sub">${ROLE_UI[r.role]?.name || r.role}: strength ${(r.score * 100).toFixed(0)}% · ${r.available ? 'available' : 'DOWN'} — ${esc(JSON.parse(r.evidence_json || '[]').map(e => e.text).join(' | '))}</div>`).join('')}
      <table><tr><th>Time</th><th>Night kL/h</th><th>Inflow</th><th>Metered</th><th>Origin</th></tr>
      ${(d.observations || []).slice(0, 6).map(o => `<tr><td>${fmtT(o.ts)}</td><td>${o.night_flow_kl_h}</td><td>${o.inflow_kl}</td><td>${o.metered_consumption_kl}</td>
        <td><span class="pill ${o.is_synthetic ? 'info' : 'ok'}">${o.is_synthetic ? 'synthetic baseline' : esc(o.source)}</span></td></tr>`).join('')}</table>
    </details>`;
}
G. Small edits to existing methods
js
// refreshAll(): replace the pill/banner lines
document.getElementById('asOfPill').textContent = 'as of ' + fmtT(q.as_of);
document.getElementById('scenarioPill').textContent = q.scenario || 'baseline';
document.getElementById('crewPill').textContent = 'Night crews free: ' + (q.slots_free ?? '--') + '/2';
const hp = document.getElementById('healthPill');
hp.textContent = (h.status === 'ok' ? '● Healthy' : '● Degraded'); hp.className = 'pill ' + (h.status === 'ok' ? 'ok' : 'warn');
['reports','hydraulic','db'].forEach(k => document.getElementById('btnFault' + cap(k))
  .classList.toggle('on', state.faults[k] === 'down'));
document.getElementById('langEn').classList.toggle('on', state.lang === 'en');
document.getElementById('langBn').classList.toggle('on', state.lang === 'bn');
// banner: reword the messages
if (q.stale_snapshot) msgs.push(`Showing a saved snapshot (${Math.round(q.snapshot_age_s)} s old). Database unavailable, read-only.`);
if (h.degraded_dma_count > 0) msgs.push(`${h.degraded_dma_count} area(s) have stale or offline pressure data. Ranks are frozen and confidence lowered.`);
// drop the "Active simulated faults: JSON" message; the dock now shows it

// setBusy(): the buttons moved
document.querySelectorAll('.dock button, .actions button').forEach(/* unchanged */);

// setLang(): keep the toggle in the header
function setLang(l) { state.lang = l; document.getElementById('langEn').classList.toggle('on', l === 'en');
  document.getElementById('langBn').classList.toggle('on', l === 'bn'); if (state.selectedDma) loadDmaDetail(state.selectedDma); }

// selectDma(): remove the line that set 'selDmaPill', since that element no longer exists
Demo script (what the 3 seconds should show)
Baseline: top cards read HIGH, "High confidence", ● Live data, and the stacked bar shows who drove the rank.
Scenario C: the affected cards flip to a ⚠ amber "Pressure stale · frozen HH:MM" pill. The brief opens with an amber caveat and "Reduced confidence".
Scenario B: the card shows "7 unique (from 31 raw)" and a blue "Signals disagree: verify first" callout.
Fault toggle: the dock button turns red ("DOWN · Reports") and a callout names the missing role.

Two things to tune once you see real numbers. The prio() thresholds should match your actual score spread (the sample tops out near 0.65). The case-status strings in trCase should match your backend's state names if you later want to highlight the "next" action button, which I left unhighlighted since I haven't seen api.py's status values.