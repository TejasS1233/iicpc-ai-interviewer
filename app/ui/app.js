/* Evident UI: offline single-page app. No frameworks, no network assets. */
(function () {
  'use strict';

  // ------------------------------------------------------------------ helpers
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const ESCAPE = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, (ch) => ESCAPE[ch]);
  }
  function fmtDate(iso) {
    if (!iso) return '–';
    const date = new Date(iso);
    if (isNaN(date.getTime())) return String(iso);
    return date.toLocaleString(undefined, { month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit' });
  }
  function fmtBytes(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) return n + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB';
    return (n / (1024 * 1024)).toFixed(2) + ' MB';
  }
  function basename(path) {
    return String(path || '').replace(/\\/g, '/').split('/').pop();
  }
  function go(hash) {
    if (location.hash === hash) route();
    else location.hash = hash;
  }
  function levelBadge(level, suffix = '') {
    if (level == null || level === '') return '<span class="badge">Not assessed</span>';
    return `<span class="badge accent">Level ${esc(level)}${suffix}</span>`;
  }
  function verdictClass(verdict) {
    const value = String(verdict || '').toLowerCase();
    if (value === 'author') return 'good';
    if (value === 'not author') return 'bad';
    if (value === 'inconclusive') return 'warn';
    return '';
  }
  function verdictBadge(verdict) {
    if (!verdict) return '<span class="badge">No verdict</span>';
    const cls = verdictClass(verdict);
    return `<span class="badge ${cls}"><span class="dot"></span>${esc(verdict)}</span>`;
  }
  function claimStatusBadge(status) {
    const value = String(status || '').toLowerCase();
    if (value === 'verified') return '<span class="badge good"><span class="dot"></span>Verified</span>';
    if (value === 'contradicted') return '<span class="badge bad"><span class="dot"></span>Contradicted</span>';
    if (value === 'unverifiable') return '<span class="badge info"><span class="dot"></span>Unverifiable</span>';
    return `<span class="badge">${esc(status || 'Unknown')}</span>`;
  }
  function certificateBadge(claim) {
    const cert = claim && claim.certificate;
    if (!cert || !cert.proof) return '';
    const from = Array.isArray(cert.proof.from) ? cert.proof.from.join(', ') : '';
    const rule = String(cert.proof.rule || 'open');
    const label = rule === 'witness' ? 'witness ' + from : rule === 'refutation' ? 'refutation ' + from : 'open audit';
    const digest = String(cert.digest || '').slice(0, 12);
    return `<span class="badge" title="Proof-carrying certificate ${esc(cert.schema || '')} digest ${esc(digest)}">${esc(label)}</span>`;
  }
  function readerBadge(turn) {
    const status = turn && turn.reader;
    if (!status) return '';
    const text = String(status);
    const label = /level interval did not collapse/.test(text)
      ? 'reader: level interval abstained'
      : /conformal gate abstained/.test(text)
        ? 'reader: gate abstained'
        : /conformal levels/.test(text)
          ? 'reader: level interval committed'
          : 'reader: option ids';
    return `<span class="badge" title="${esc(text)}">${esc(label)}</span>`;
  }
  function ablationHtml(claim, ctx) {
    const ab = claim && claim.ablation;
    if (!ab || typeof ab !== 'object') return '';
    const single = ab.single_point;
    if (ab.fragile && single && single.evidence) {
      const effect = single.effect ? ` (${single.effect})` : '';
      return `<div class="claim-ev"><span class="badge warn">Fragile verdict</span><span class="muted" style="font-size:12px;">Load-bearing evidence: removing this single item changes the claim status${esc(effect)}.</span>${evidenceChips([single.evidence], ctx, 1)}</div>`;
    }
    const items = Array.isArray(ab.load_bearing) ? ab.load_bearing : [];
    if (items.length) {
      return `<div class="claim-ev"><span class="badge">Ablation</span><span class="muted" style="font-size:12px;">${items.length} load-bearing item(s), ${esc(ab.redundant || 0)} redundant; the verdict is not fragile.</span></div>`;
    }
    if (ab.tested) {
      return `<div class="claim-ev"><span class="badge">Ablation</span><span class="muted" style="font-size:12px;">${esc(ab.tested)} item(s) tested; no single removal changes the verdict.</span></div>`;
    }
    return '';
  }
  function changeVerdictHtml(project) {
    const items = (project && project.change_verdict) || [];
    if (!items.length) return '';
    return `<details class="json-details mt-2"><summary>What would change this verdict (${esc(project.verdict || 'current')})</summary><div class="doc-list mt-2">${items.map((item) => `<li>${esc(item)}</li>`).join('')}</div></details>`;
  }
  function readerFallbackHtml(report) {
    const grounded = (report.methods && report.methods.grounded_reader) || {};
    const statuses = Array.isArray(grounded.statuses) ? grounded.statuses : [];
    const fallbacks = statuses.filter((status) => /^deterministic/.test(String(status)));
    const warnings = Array.isArray(grounded.warnings) ? grounded.warnings : [];
    let html = '';
    if (warnings.length) {
      html += `<div class="warn-item bad card tight mb-3">${icon('alert', 15)}<div><strong>Calibration warning.</strong> The active reader calibration does not match the live reader or prompt.<ul>${warnings.map((item) => `<li>${esc(item)}</li>`).join('')}</ul></div></div>`;
    }
    if (fallbacks.length) {
      const unique = Array.from(new Set(fallbacks)).slice(0, 3);
      html += `<div class="warn-item card tight mb-3">${icon('info', 15)}<div><strong>Reader abstained on ${fallbacks.length} of ${statuses.length} answer(s). Deterministic keyword scoring was used instead.</strong><div class="muted mt-1" style="font-size:12px;">${unique.map((item) => esc(String(item).slice(0, 220))).join('<br>')}</div></div></div>`;
    }
    return html;
  }
  function rankReasonHtml(entry) {
    const detail = entry.detail || {};
    const ctx = { kind: 'run', id: entry.run_id || entry.candidate };
    const skills = detail.skills || {};
    const defs = [['ownership', 'Ownership'], ['understanding', 'Understanding'], ['design_reasoning', 'Design']];
    const skillRows = defs.map(([key, label]) => {
      const item = skills[key] || {};
      const evidence = item.evidence || [];
      return `<div class="ev-line"><span class="muted" style="min-width:104px;">${esc(label)}</span>${evidence.length ? evidenceChips(evidence, ctx, 3) : `<span class="faint">${item.level == null ? 'Not assessed' : 'Level ' + esc(item.level) + ' (no cited evidence)'}</span>`}</div>`;
    }).join('');
    const jobRows = (detail.job_fit || []).map((item) => `<div class="ev-line"><span class="muted" style="min-width:104px;">Job fit</span><span style="font-size:12px;">${esc(item.requirement || '')} ${levelBadge(item.level)}</span>${(item.evidence || []).length ? evidenceChips(item.evidence, ctx, 2) : ''}</div>`).join('');
    const projects = (detail.projects || []).map((item) => `<div class="mini-card"><div class="row between"><div class="title">${esc(item.name || '')}</div>${verdictBadge(item.verdict || '')}</div>${item.reason ? `<div class="sub">${esc(item.reason)}</div>` : ''}</div>`).join('');
    if (!skillRows && !jobRows && !projects) return `<span style="font-size:12.5px;">${esc(entry.reason || '')}</span>`;
    return `<details class="json-details"><summary style="font-size:12.5px;">${esc(entry.reason || '')}</summary><div class="col gap-sm mt-2">${skillRows}${jobRows}${projects ? `<div class="mini-list">${projects}</div>` : ''}</div></details>`;
  }
  function methodsCard(report) {
    const methods = report.methods;
    if (!methods) return '';
    const summary = report.certificate_summary || {};
    const planner = report.planner || null;
    const cert = summary.total
      ? `${summary.valid}/${summary.total} valid (${summary.witnesses} witness, ${summary.refutations} refutation, ${summary.open} open)`
      : 'no claim verdicts in this run';
    const cf = methods.counterfactual || {};
    const ablation = methods.ablation || {};
    const ablationSummary = report.ablation_summary || {};
    const active = methods.active_selection || {};
    const grounded = methods.grounded_reader || {};
    const gate = grounded.gate;
    const levelCal = grounded.level_calibration;
    const reportCert = report.report_certificate || null;
    const reportSummary = report.report_certificate_summary || {};
    let proofText = 'no report certificate in this run';
    if (reportCert) {
      const overall = reportCert.overall || {};
      proofText = `${reportSummary.valid ? 'valid' : 'INVALID'} chain (${reportSummary.projects || 0} project premise(s), overall ${overall.verdict || '-'} via ${overall.rule || '-'}, digest ${String(reportCert.digest || '').slice(0, 12)})`;
    }
    const selections = planner && Array.isArray(planner.selections)
      ? planner.selections.filter((entry) => entry.selected !== false).length
      : 0;
    let activeText = 'fixed script';
    if (active.enabled) {
      const name = active.method === 'robust_cost_aware_eig' ? 'robust cost-aware EIG' : 'expected information-gain';
      const stopping = planner && planner.stopping ? planner.stopping : null;
      const stopText = stopping && active.cost_aware
        ? `, ${stopping.selected || 0} asked, ${stopping.skipped || 0} skipped for low value${stopping.stopped ? ' (stopped early)' : ''}`
        : '';
      activeText = `${name}, ${selections} selection(s)${stopText}`;
    }
    let groundedText = 'free-form reader';
    let calibrationHtml = '';
    const live = grounded.live || {};
    const warnings = Array.isArray(grounded.warnings) ? grounded.warnings : [];
    if (grounded.enabled) {
      const statuses = Array.isArray(grounded.statuses) ? grounded.statuses : [];
      const abstained = statuses.filter((status) => /^deterministic/.test(String(status))).length;
      const parts = ['option ids only'];
      if (levelCal) {
        const qMap = levelCal.quantiles || {};
        const counts = Object.keys(qMap).sort((a, b) => Number(a) - Number(b));
        const qText = counts.length
          ? counts.map((count) => `m=${count}: ${qMap[count] == null ? 'inf' : qMap[count]}`).join(', ')
          : (levelCal.quantile == null ? 'inf' : levelCal.quantile);
        const modeText = levelCal.method === 'max-score-conformal-concepts' ? 'max-score' : 'Bonferroni';
        parts.push(`conformal level intervals (${modeText}) alpha ${levelCal.alpha}, quantile ${qText} (${levelCal.calibration} calibration questions)`);
      }
      if (gate) {
        parts.push(`gate alpha ${gate.alpha}, threshold ${gate.threshold} (${gate.accepted}/${gate.total} calibration accepted)`);
      } else if (!levelCal) {
        parts.push('no conformal gate fitted');
      }
      if (statuses.length) parts.push(`reader abstained on ${abstained} of ${statuses.length} answer(s)`);
      groundedText = parts.join(', ');
      calibrationHtml = `<div class="kv"><span class="k">Live reader</span><span class="v">model ${esc(live.model || 'not set')} · quant ${esc(live.quant || 'not set')} · prompt hash ${esc(String(live.prompt_hash || '').slice(0, 12) || 'unknown')}</span></div>`;
      const pieces = [];
      if (gate) {
        const prov = gate.provenance || {};
        pieces.push(`gate: model ${esc(prov.model || 'unknown')}${prov.quant ? ' ' + esc(prov.quant) : ''}, prompt ${esc(String(prov.prompt_hash || '').slice(0, 12) || 'unknown')}, alpha ${esc(gate.alpha)}, threshold ${esc(gate.threshold)}, calibration accepted ${esc(gate.accepted)}/${esc(gate.total)}, empirical risk ${esc(gate.empirical_risk)}, declared coverage ${esc(prov.declared_coverage != null ? prov.declared_coverage : '-')}`);
      }
      if (levelCal) {
        const prov = levelCal.provenance || {};
        pieces.push(`level calibration: model ${esc(prov.model || 'unknown')}${prov.quant ? ' ' + esc(prov.quant) : ''}, prompt ${esc(String(prov.prompt_hash || '').slice(0, 12) || 'unknown')}, alpha ${esc(levelCal.alpha)}, calibration questions ${esc(levelCal.calibration)}, declared coverage ${esc(prov.declared_coverage != null ? prov.declared_coverage : '-')}`);
      }
      if (pieces.length) {
        calibrationHtml += `<div class="kv"><span class="k">Active calibration</span><span class="v">${pieces.join(' · ')}</span></div>`;
      }
      if (warnings.length) {
        calibrationHtml += `<div class="warn-list mt-2">${warnings.map((item) => `<div class="warn-item bad">${icon('alert', 14)}<div class="break">${esc(item)}</div></div>`).join('')}</div>`;
      }
    }
    const ablationText = ablation.enabled
      ? `enabled, ${ablation.fragile_verdicts || 0} fragile verdict(s), ${ablationSummary.load_bearing_items || 0} load-bearing evidence item(s), ${ablation.probes || 0} targeted probe(s)`
      : 'off';
    return `<div class="card">
      <div class="card-head"><div><div class="card-title">Research methods</div><div class="card-sub">Additive and opt-in layers over the deterministic engine. Certificates are attached to every claim verdict and the whole report.</div></div></div>
      <div class="doc-list">
        <li><strong>Proof-carrying verification:</strong> ${esc(cert)}</li>
        <li><strong>Whole-report proof chain:</strong> ${esc(proofText)}</li>
        <li><strong>Counterfactual probes:</strong> ${cf.enabled ? `enabled, ${esc(cf.probes)} mutation-grounded probe(s)` : 'off'}</li>
        <li><strong>Evidence-necessity ablation:</strong> ${esc(ablationText)}</li>
        <li><strong>Active selection:</strong> ${esc(activeText)}</li>
        <li><strong>Grounded reader:</strong> ${esc(groundedText)}</li>
      </div>
      ${calibrationHtml ? `<div class="mt-3">${calibrationHtml}</div>` : ''}
    </div>`;
  }
  function modeLabel(mode) {
    if (mode === 'ai_only') return 'AI only';
    if (mode === 'copilot') return 'Copilot';
    return mode || 'copilot';
  }

  // -------------------------------------------------------------------- icons
  const ICON_PATHS = {
    grid: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    list: '<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.5" cy="6" r="1" fill="currentColor" stroke="none"/><circle cx="3.5" cy="12" r="1" fill="currentColor" stroke="none"/><circle cx="3.5" cy="18" r="1" fill="currentColor" stroke="none"/>',
    compare: '<path d="M4 6h6v12H4zM14 6h6v12h-6z"/><path d="M8 3v3M16 18v3"/>',
    help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 115 .8c0 1.7-2.5 2-2.5 3.7"/><circle cx="12" cy="17.5" r="0.9" fill="currentColor" stroke="none"/>',
    shield: '<path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z"/><path d="M9 12l2 2 4-4"/>',
    search: '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
    upload: '<path d="M12 16V4M7 9l5-5 5 5M5 20h14"/>',
    file: '<path d="M14 3H7a2 2 0 00-2 2v14a2 2 0 002 2h10a2 2 0 002-2V8z"/><path d="M14 3v5h5"/>',
    trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    x: '<path d="M6 6l12 12M18 6L6 18"/>',
    chevronRight: '<path d="M9 6l6 6-6 6"/>',
    chevronLeft: '<path d="M15 6l-6 6 6 6"/>',
    chevronDown: '<path d="M6 9l6 6 6-6"/>',
    arrowLeft: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    arrowRight: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    sparkles: '<path d="M12 3l1.8 4.7L18.5 9l-4.7 1.8L12 15.5l-1.8-4.7L5.5 9l4.7-1.3z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>',
    code: '<path d="M8 8l-4 4 4 4M16 8l4 4-4 4M13.5 5l-3 14"/>',
    commit: '<circle cx="12" cy="12" r="3"/><path d="M3 12h6M15 12h6"/>',
    build: '<path d="M14.5 6.5a4 4 0 00-5.2 5.2L3 18v3h3l6.3-6.3a4 4 0 005.2-5.2l-2.4 2.4-2.5-2.5z"/>',
    quote: '<path d="M21 12a8 8 0 01-8 8H5l-2 2V12a8 8 0 018-8h2a8 8 0 018 8z"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    play: '<path d="M7 5l12 7-12 7z" fill="currentColor" stroke="none"/>',
    alert: '<path d="M12 4l9 16H3z"/><path d="M12 10v4"/><circle cx="12" cy="17" r="0.9" fill="currentColor" stroke="none"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><circle cx="12" cy="8" r="0.9" fill="currentColor" stroke="none"/>',
    download: '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',
    refresh: '<path d="M20 11a8 8 0 10-2.3 5.7M20 5v6h-6"/>',
    external: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 01-1 1H5a1 1 0 01-1-1V7a1 1 0 011-1h5"/>',
    menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
    brief: '<path d="M14 3H7a2 2 0 00-2 2v14a2 2 0 002 2h10a2 2 0 002-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
    target: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r="1" fill="currentColor" stroke="none"/>',
    user: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c1.2-3.4 4-5 7-5s5.8 1.6 7 5"/>',
    zap: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
    checkCircle: '<circle cx="12" cy="12" r="9"/><path d="M8 12.3l2.7 2.7L16 9.5"/>',
    save: '<path d="M5 4h11l3 3v13H5z"/><path d="M8 4v5h7V4M8 20v-6h8v6"/>',
  };
  function icon(name, size = 16) {
    return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON_PATHS[name] || ''}</svg>`;
  }
  function evidenceIcon(type) {
    if (type === 'code') return 'code';
    if (type === 'commit') return 'commit';
    if (type === 'build') return 'build';
    if (type === 'answer') return 'quote';
    if (type === 'resume' || type === 'job_description') return 'file';
    return 'info';
  }

  // ---------------------------------------------------------------------- api
  async function api(path, options = {}) {
    const init = { method: options.method || (options.body !== undefined ? 'POST' : 'GET'), headers: {} };
    if (options.body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(options.body);
    }
    if (options.signal) init.signal = options.signal;
    let response;
    try {
      response = await fetch(path, init);
    } catch (error) {
      if (error && error.name === 'AbortError') throw error;
      throw new Error('Cannot reach the local server. Check that it is still running.');
    }
    let data = null;
    try { data = await response.json(); } catch (error) { data = null; }
    if (!response.ok) {
      const failure = new Error((data && data.error) || `Request failed (${response.status})`);
      failure.status = response.status;
      failure.data = data;
      throw failure;
    }
    return data;
  }
  function readFile(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ''));
      reader.onerror = () => reject(reader.error || new Error('Could not read the file'));
      reader.readAsDataURL(file);
    });
  }

  // -------------------------------------------------------------------- toast
  function toast(message, kind = 'info') {
    const host = $('#toasts');
    if (!host) return;
    const node = document.createElement('div');
    node.className = 'toast ' + kind;
    const name = kind === 'good' ? 'checkCircle' : kind === 'bad' ? 'alert' : kind === 'warn' ? 'alert' : 'info';
    node.innerHTML = `${icon(name, 15)}<div class="break">${esc(message)}</div>`;
    host.appendChild(node);
    setTimeout(() => { node.remove(); }, 4500);
  }
  function loadingBox(text = 'Loading') {
    return `<div class="loading-box"><span class="spinner"></span><span>${esc(text)}</span></div>`;
  }

  // -------------------------------------------------------------------- state
  function freshSetup() {
    return {
      step: 0, resumeInputPath: '', resumeText: '', resumeFileName: '', resumeParsed: null,
      jobInputPath: '', jobText: '', jobFileName: '', jobParsed: null,
      pages: '', reviewPath: '', needsPages: false, pageError: '', pagePlan: null,
      lastResumePayload: null, repos: [], mode: 'copilot', fetch: false, busy: false,
    };
  }
  const state = {
    meta: null,
    runs: [],
    route: { page: 'dashboard', param: '' },
    setup: freshSetup(),
    session: null,
    interviewId: '',
    sessionStartedAt: 0,
    timerId: null,
    draft: { question: '', answer: '' },
    busy: null,
    run: null,
    reportTab: 'overview',
    runsFilter: { query: '', verdict: '', origin: '' },
    compare: { selected: new Set(), result: null, busy: false },
    palette: { items: [], index: 0, query: '' },
    evidenceSeq: 0,
  };
  let routeSeq = 0;

  const PAGE_META = {
    dashboard: { title: 'Overview', subtitle: 'Every interview, verdict and citation in one place.' },
    new: { title: 'New interview', subtitle: 'Resume, job description and repositories. The engine verifies before it asks.' },
    interview: { title: 'Interview', subtitle: 'Questions come from the code and the plan. Answers are scored by rubric coverage.' },
    report: { title: 'Report', subtitle: 'Every verdict and score traces to a line of code, a commit, a log or an answer.' },
    runs: { title: 'Runs', subtitle: 'Finished interviews saved on this machine.' },
    compare: { title: 'Compare', subtitle: 'Rank finished reports with the deterministic key.' },
    help: { title: 'Help & settings', subtitle: 'How the engine works, what it stores and where its limits are.' },
  };
  function setPageTitle(title, subtitle) {
    const t = $('#page-title');
    const s = $('#page-subtitle');
    if (t) t.textContent = title;
    if (s) s.textContent = subtitle || '';
    document.title = `${title} · Evident`;
  }

  // ------------------------------------------------------------------- theme
  function applyTheme() {
    const saved = localStorage.getItem('evident-theme') || 'dark';
    document.documentElement.dataset.theme = saved === 'light' ? 'light' : 'dark';
  }
  function toggleTheme() {
    const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    localStorage.setItem('evident-theme', next);
    const button = $('#theme-btn');
    if (button) button.setAttribute('aria-label', next === 'dark' ? 'Switch to light theme' : 'Switch to dark theme');
  }

  // ----------------------------------------------------------------- sidebar
  const NAV_ITEMS = [
    { page: 'dashboard', label: 'Overview', hash: '#/', icon: 'grid' },
    { page: 'new', label: 'New interview', hash: '#/new', icon: 'plus' },
    { page: 'runs', label: 'Runs', hash: '#/runs', icon: 'list' },
    { page: 'compare', label: 'Compare', hash: '#/compare', icon: 'compare' },
    { page: 'help', label: 'Help & settings', hash: '#/help', icon: 'help' },
  ];
  function renderSidebar() {
    const nav = $('#nav');
    if (nav) {
      const active = state.route.page === 'interview' ? 'new' : state.route.page === 'report' ? 'runs' : state.route.page;
      nav.innerHTML = NAV_ITEMS.map((item) => {
        const count = item.page === 'runs' && state.runs.length ? `<span class="nav-count">${state.runs.length}</span>` : '';
        return `<a class="nav-item ${item.page === active ? 'active' : ''}" href="${item.hash}">${icon(item.icon, 16)}<span>${esc(item.label)}</span>${count}</a>`;
      }).join('');
    }
    const recent = $('#recent-runs');
    if (recent) {
      const items = state.runs.slice(0, 5);
      recent.innerHTML = `<div class="recent-label">Recent runs</div>` + (items.length
        ? items.map((run) => `<a class="recent-item" href="#/report/${encodeURIComponent(run.id)}" title="${esc(run.name)}"><span class="v-dot ${verdictClass(run.verdict)}"></span><span class="truncate">${esc(run.name)}</span></a>`).join('')
        : '<div class="recent-empty">No saved runs yet.</div>');
    }
    const foot = $('#sidebar-foot');
    if (foot) {
      const model = state.meta && state.meta.model;
      const configured = model && model.configured;
      foot.innerHTML = `
        <div class="side-card">
          <div class="row"><span class="dot"></span><span><strong>Offline</strong> · 127.0.0.1</span></div>
          <small>No network assets. Runs stay on this machine.</small>
        </div>
        <div class="side-card">
          <div class="row"><span class="dot ${configured ? '' : 'off'}"></span><span><strong>${configured ? 'Local model reader on' : 'Deterministic mode'}</strong></span></div>
          <small>${configured ? 'Replies are validated, cached and discarded on doubt.' : 'No model is configured. Every check runs in code.'}</small>
        </div>`;
    }
  }
  function openSidebar() {
    const bar = $('#sidebar');
    const overlay = $('#sidebar-overlay');
    if (bar) bar.classList.add('open');
    if (overlay) overlay.classList.add('open');
  }
  function closeSidebar() {
    const bar = $('#sidebar');
    const overlay = $('#sidebar-overlay');
    if (bar) bar.classList.remove('open');
    if (overlay) overlay.classList.remove('open');
  }

  // ------------------------------------------------------------------- runs
  async function refreshRuns() {
    try {
      const data = await api('/api/runs');
      state.runs = Array.isArray(data.runs) ? data.runs : [];
    } catch (error) {
      toast(error.message, 'bad');
    }
    renderSidebar();
    return state.runs;
  }

  // ---------------------------------------------------------------- evidence
  function metricsHtml(metrics) {
    if (!metrics || typeof metrics !== 'object') return '';
    const parts = [];
    const shape = metrics.commit_shape;
    if (shape && shape.commits) parts.push(`${shape.commits} commit(s), ${shape.mean_files} files/commit`);
    const rework = metrics.rework;
    if (rework && rework.top_file) parts.push(`top rework: ${rework.top_file} (${rework.top_changes})`);
    const bus = metrics.bus_factor;
    if (bus && bus.authors) parts.push(`bus factor ${bus.bus_factor}`);
    const tests = metrics.tests;
    if (tests && tests.source_lines != null) parts.push(`tests ${tests.test_lines}/${tests.source_lines} lines`);
    const deps = metrics.dependencies;
    if (deps && deps.count != null) parts.push(`${deps.count} dep(s)`);
    const smells = metrics.smells;
    if (smells && (smells.todo || smells.debug || smells.long_lines)) parts.push(`${smells.todo} TODO, ${smells.debug} debug, ${smells.long_lines} long line(s)`);
    const hygiene = metrics.hygiene;
    if (hygiene) parts.push(`${hygiene.tags || 0} tag(s)`);
    if (!parts.length) return '';
    return `<div class="msg-reason">${icon('info', 12)}<span>Repo metrics: ${esc(parts.join(' · '))}</span></div>`;
  }
  function evidenceLabel(ev) {
    if (!ev || typeof ev !== 'object') return 'evidence';
    if (ev.type === 'code') return `${basename(ev.path)}:${ev.start_line || 1}`;
    if (ev.type === 'commit') return `commit ${String(ev.commit || '').slice(0, 7)}`;
    if (ev.type === 'build') return 'build log';
    if (ev.type === 'resume') return 'resume quote';
    if (ev.type === 'job_description') return 'job description';
    if (ev.type === 'answer') return 'answer' + (ev.turn ? ` · turn ${ev.turn}` : '');
    return String(ev.type || 'evidence');
  }
  function evidenceChips(evidence, ctx, limit = 4) {
    const list = Array.isArray(evidence) ? evidence : [];
    if (!list.length) return '';
    const shown = list.slice(0, limit);
    const rest = list.length - shown.length;
    return `<div class="msg-evidence">` + shown.map((ev) => {
      const label = evidenceLabel(ev);
      return `<button type="button" class="evidence-chip" data-ev="${esc(JSON.stringify(ev))}" data-ctx="${esc(JSON.stringify(ctx))}" title="${esc(label)}">${icon(evidenceIcon(ev.type), 12)}<span class="truncate">${esc(label)}</span></button>`;
    }).join('') + (rest > 0 ? `<span class="chip">+${rest} more</span>` : '') + `</div>`;
  }
  function closeModal() {
    state.evidenceSeq++;
    const root = $('#modal-root');
    if (root) root.innerHTML = '';
  }
  function modalShell(title, bodyHtml, foot = 'Quotes and lines come from the saved run or the live checked-out repository.') {
    return `<div class="overlay" data-overlay="modal">
      <div class="modal" role="dialog" aria-modal="true" aria-label="${esc(title)}">
        <div class="modal-head"><div class="modal-title">${esc(title)}</div><button type="button" class="icon-btn" data-close-modal aria-label="Close">${icon('x', 16)}</button></div>
        <div class="modal-body" id="modal-body">${bodyHtml}</div>
        <div class="modal-foot"><span>${esc(foot)}</span><button type="button" class="btn outline xs" data-close-modal>Close</button></div>
      </div>
    </div>`;
  }
  function codeLinesHtml(result) {
    const lines = result.lines || [];
    const highlight = result.highlight || [];
    return `<div class="code-view">` + lines.map((line) => {
      const isHl = line.number >= highlight[0] && line.number <= highlight[1];
      return `<div class="code-line ${isHl ? 'hl' : ''}"><span class="ln">${line.number}</span><span class="lc">${esc(line.text)}</span></div>`;
    }).join('') + `</div>`;
  }
  async function openEvidence(ev, ctx) {
    const root = $('#modal-root');
    if (!root) return;
    state.evidenceSeq++;
    const seq = state.evidenceSeq;
    const title = evidenceLabel(ev);
    root.innerHTML = modalShell(title, '<div class="evidence-loading">Loading evidence…</div>');
    document.body.style.overflow = 'hidden';
    let bodyHtml = '';
    try {
      if (ev.type === 'code' || ev.type === 'commit' || ev.type === 'build') {
        const base = ctx && ctx.kind === 'session' ? `/api/session/${encodeURIComponent(ctx.id)}` : `/api/runs/${encodeURIComponent((ctx && ctx.id) || '')}`;
        const params = new URLSearchParams({ kind: ev.type, repo: ev.repo || '' });
        if (ev.type === 'code') {
          params.set('path', ev.path || '');
          params.set('start', String(ev.start_line || 1));
          params.set('end', String(ev.end_line || ev.start_line || 1));
        }
        if (ev.type === 'commit') params.set('commit', ev.commit || '');
        let result = null;
        try {
          result = await api(`${base}/evidence?${params.toString()}`);
        } catch (error) {
          result = { error: error.message };
        }
        if (seq !== state.evidenceSeq) return;
        if (result && result.error) {
          if ((ev.type === 'build' || ev.type === 'resume' || ev.type === 'job_description') && ev.quote) {
            bodyHtml = `<div class="quote-block">${esc(ev.quote)}</div><p class="muted mt-2">The full log is not stored with this run, so the cited line is shown.</p>`;
          } else {
            bodyHtml = `<div class="warn-item bad">${icon('alert', 15)}<div>${esc(result.error)}</div></div>` + (ev.quote ? `<div class="quote-block mt-2">${esc(ev.quote)}</div>` : '');
          }
        } else if (result && result.lines) {
          const hl = result.highlight || [];
          bodyHtml = `<div class="row between mb-2"><span class="muted mono break">${esc((ev.repo || '') + '/' + (ev.path || ''))}</span><span class="badge">lines ${esc(hl[0] || '')}–${esc(hl[1] || '')}</span></div>${codeLinesHtml(result)}`;
        } else if (result && typeof result.text === 'string') {
          bodyHtml = `<pre class="pre-view">${esc(result.text)}</pre>`;
        } else {
          bodyHtml = '<div class="warn-item bad">' + icon('alert', 15) + '<div>No evidence was returned.</div></div>';
        }
      } else if (ev.type === 'resume' || ev.type === 'job_description' || ev.type === 'answer') {
        const source = ev.type === 'resume' ? 'Resume' : ev.type === 'job_description' ? 'Job description' : `Candidate answer${ev.turn ? ` · turn ${ev.turn}` : ''}`;
        bodyHtml = `<div class="msg-who mb-2">${esc(source)}</div><div class="quote-block">${esc(ev.quote || '')}</div>`;
      } else {
        bodyHtml = `<pre class="pre-view">${esc(JSON.stringify(ev, null, 2))}</pre>`;
      }
    } catch (error) {
      bodyHtml = `<div class="warn-item bad">${icon('alert', 15)}<div>${esc(error.message)}</div></div>`;
    }
    if (seq !== state.evidenceSeq) return;
    const body = $('#modal-body');
    if (body) body.innerHTML = bodyHtml;
  }

  // -------------------------------------------------------------- dashboard
  async function pageDashboard(seq) {
    await refreshRuns();
    if (seq !== routeSeq) return;
    const runs = state.runs;
    const verified = runs.reduce((sum, run) => sum + ((run.claims && run.claims.verified) || 0), 0);
    const contradicted = runs.reduce((sum, run) => sum + ((run.claims && run.claims.contradicted) || 0), 0);
    const turns = runs.reduce((sum, run) => sum + (run.turns || 0), 0);
    const verdicts = { Author: 0, 'Not Author': 0, Inconclusive: 0 };
    runs.forEach((run) => { if (verdicts[run.verdict] != null) verdicts[run.verdict]++; });
    const totalVerdicts = Object.values(verdicts).reduce((a, b) => a + b, 0);
    const activeId = localStorage.getItem('evident-session');
    const activeBanner = activeId ? `<div class="card tight mb-3 row between wrap" style="border-color: rgba(139,92,246,.35); background: var(--accent-soft);">
      <div class="row">${icon('zap', 16)}<span><strong>An interview is open.</strong> <span class="muted">It stays in this server until you finish or discard it.</span></span></div>
      <div class="row"><a class="btn primary sm" href="#/interview/${encodeURIComponent(activeId)}">Resume interview</a><a class="btn ghost sm" href="#/new">Start another</a></div>
    </div>` : '';
    const bars = [
      { label: 'Author', count: verdicts.Author, cls: 'good' },
      { label: 'Inconclusive', count: verdicts.Inconclusive, cls: 'warn' },
      { label: 'Not Author', count: verdicts['Not Author'], cls: 'bad' },
    ];
    const recentRows = runs.slice(0, 8).map((run) => {
      const claims = run.claims || {};
      return `<tr class="clickable" data-open-run="${esc(run.id)}">
        <td><div class="cell-title truncate">${esc(run.name)}</div><div class="cell-sub truncate">${esc(run.id)}${run.origin === 'harness' ? ' · harness sample' : ''}${run.role ? ' · ' + esc(run.role) : ''}</div></td>
        <td>${verdictBadge(run.verdict)}</td>
        <td class="num"><span style="color: var(--good)">${claims.verified || 0}</span> <span class="faint">/</span> <span style="color: var(--bad)">${claims.contradicted || 0}</span></td>
        <td class="num">${run.turns || 0}</td>
        <td class="muted nowrap">${esc(fmtDate(run.created))}</td>
        <td class="nowrap"><a class="btn ghost xs" href="#/report/${encodeURIComponent(run.id)}">Open ${icon('chevronRight', 12)}</a></td>
      </tr>`;
    }).join('');
    $('#view').innerHTML = `
      ${activeBanner}
      <section class="hero">
        <div class="hero-grid">
          <div>
            <div class="hero-eyebrow">${icon('shield', 13)} Evidence-first interviewing</div>
            <h2>Hire on proof, not polish.</h2>
            <p>Evident reads the resume, the job description and the repositories before the first question. Every score, verdict and follow-up is produced by deterministic code and points at the exact lines, commits or answers that justify it.</p>
            <div class="hero-actions">
              <a class="btn primary" href="#/new">${icon('plus', 16)} Start an interview</a>
              <a class="btn outline" href="#/runs">${icon('list', 16)} Browse runs</a>
            </div>
          </div>
          <div class="hero-steps">
            <div class="hero-step"><span class="num">1</span><span><strong>Read and verify</strong><span>Parse the resume, detect the role, check claims against code, commits, manifests and build logs.</span></span></div>
            <div class="hero-step"><span class="num">2</span><span><strong>Ask with evidence</strong><span>Up to ten questions planned from the code and the job, with adaptive follow-ups on weak answers.</span></span></div>
            <div class="hero-step"><span class="num">3</span><span><strong>Defend the report</strong><span>Every verdict, skill level and job-fit level cites evidence you can open in one click.</span></span></div>
          </div>
        </div>
      </section>
      <div class="kpi-grid">
        <div class="kpi accent"><div class="kpi-label">${icon('brief', 14)} Saved runs</div><div class="kpi-value">${runs.length}</div><div class="kpi-note">${runs.filter((r) => r.origin === 'ui').length} from this UI · ${runs.filter((r) => r.origin === 'harness').length} harness</div></div>
        <div class="kpi good"><div class="kpi-label">${icon('checkCircle', 14)} Claims verified</div><div class="kpi-value">${verified}</div><div class="kpi-note">Backed by cited code or commits</div></div>
        <div class="kpi bad"><div class="kpi-label">${icon('alert', 14)} Contradictions caught</div><div class="kpi-value">${contradicted}</div><div class="kpi-note">Conflicts between resume and code</div></div>
        <div class="kpi"><div class="kpi-label">${icon('quote', 14)} Questions answered</div><div class="kpi-value">${turns}</div><div class="kpi-note">Scored by rubric coverage</div></div>
      </div>
      <div class="dash-grid">
        <div class="card flush">
          <div class="card-head" style="padding: 16px 18px 0; margin-bottom: 10px;">
            <div><div class="card-title">Recent runs</div><div class="card-sub">Open any run to trace its verdicts and scores.</div></div>
            <a class="btn ghost sm" href="#/runs">View all ${icon('arrowRight', 13)}</a>
          </div>
          ${recentRows ? `<div class="table-wrap" style="border: 0; border-top: 1px solid var(--border); border-radius: 0;">
            <table class="table"><thead><tr><th>Candidate / run</th><th>Verdict</th><th class="num">Verified / contra.</th><th class="num">Turns</th><th>Created</th><th></th></tr></thead><tbody>${recentRows}</tbody></table>
          </div>` : `<div style="padding: 0 18px 18px;"><div class="empty"><strong>No saved runs yet.</strong>Start an interview to build the first report. Harness runs in <code>starter-kit/runs/</code> appear here too when present.</div></div>`}
        </div>
        <div class="col">
          <div class="card">
            <div class="card-head"><div><div class="card-title">Verdict mix</div><div class="card-sub">Across ${runs.length} saved run${runs.length === 1 ? '' : 's'}.</div></div>${icon('target', 17)}</div>
            <div class="verdict-bars">
              ${bars.map((bar) => {
                const pct = totalVerdicts ? Math.round((bar.count / totalVerdicts) * 100) : 0;
                return `<div class="verdict-bar-row"><div class="row"><span>${esc(bar.label)}</span><span class="muted">${bar.count} · ${pct}%</span></div><div class="bar ${bar.cls}"><span style="width:${pct}%"></span></div></div>`;
              }).join('')}
            </div>
            <hr class="divider">
            <p class="muted" style="font-size:12px;">A verdict is never written by a model. Author needs at least two verified claims; Not Author needs two contradictions. Anything else stays Inconclusive.</p>
          </div>
          <div class="card">
            <div class="card-head"><div><div class="card-title">Quick start</div><div class="card-sub">Zero setup. Everything runs locally.</div></div>${icon('zap', 17)}</div>
            <div class="col gap-sm">
              <a class="btn primary block" href="#/new">${icon('plus', 15)} New interview</a>
              <a class="btn outline block" href="#/runs">${icon('list', 15)} Open the runs library</a>
              <a class="btn outline block" href="#/compare">${icon('compare', 15)} Compare and rank candidates</a>
            </div>
          </div>
        </div>
      </div>
      <div class="feature-grid">
        <div class="feature"><div class="feature-icon">${icon('code', 16)}</div><strong>Code before questions</strong><p>Claims are checked against the indexed repository, manifests and commit history. A README mention is not evidence.</p></div>
        <div class="feature"><div class="feature-icon">${icon('target', 16)}</div><strong>Rubric scoring</strong><p>Answers earn a level from rubric coverage, not fluency or length. Presentation changes never move a level.</p></div>
        <div class="feature"><div class="feature-icon">${icon('shield', 16)}</div><strong>Injection-safe by design</strong><p>Resume, repository and job text are untrusted data. Text that addresses a model is reported, never followed.</p></div>
      </div>`;
    $$('[data-open-run]').forEach((row) => row.addEventListener('click', (event) => {
      if (event.target.closest('a')) return;
      go('#/report/' + encodeURIComponent(row.dataset.openRun));
    }));
  }

  // ------------------------------------------------------------------ setup
  function stepHeader(step) {
    const labels = ['Resume', 'Job description', 'Repositories', 'Review & start'];
    return `<div class="stepper" role="tablist" aria-label="Interview setup steps">` + labels.map((label, index) => {
      const cls = index === step ? 'active' : index < step ? 'done' : '';
      const num = index < step ? icon('check', 13) : index + 1;
      return `${index > 0 ? '<span class="step-line"></span>' : ''}<button type="button" class="step ${cls}" data-step="${index}" role="tab" aria-selected="${index === step}"><span class="step-num">${num}</span><span>${esc(label)}</span></button>`;
    }).join('') + `</div>`;
  }
  function parsedResumeHtml(parsed) {
    if (!parsed) return '';
    const projects = parsed.projects || [];
    const experiences = parsed.experiences || [];
    const items = parsed.items || [];
    const warnings = parsed.warnings || [];
    const confirms = parsed.needs_confirmation || [];
    const skills = parsed.skills || [];
    return `<div class="parsed-box">
      <div class="parsed-head">
        <div><div class="row wrap"><strong>${esc(parsed.name || 'Candidate')}</strong>${parsed.reviewed ? '<span class="badge good">Reviewed</span>' : ''}<span class="badge info">Confidence ${Math.round((parsed.confidence || 0) * 100)}%</span><span class="badge">${esc(String(parsed.source || 'text').toUpperCase())}</span></div>
        <div class="cell-sub break">${esc(parsed.contact || 'No contact line found')}</div></div>
      </div>
      <div class="parsed-body">
        <div class="meta-grid">
          <div class="meta-item"><div class="k">Projects</div><div class="v">${projects.length}</div></div>
          <div class="meta-item"><div class="k">Experience</div><div class="v">${experiences.length}</div></div>
          <div class="meta-item"><div class="k">Resume items</div><div class="v">${items.length}</div></div>
          <div class="meta-item"><div class="k">Skills</div><div class="v">${skills.length}</div></div>
        </div>
        ${warnings.length ? `<div class="warn-list">${warnings.slice(0, 6).map((w) => `<div class="warn-item">${icon('alert', 14)}<div class="break">${esc(w)}</div></div>`).join('')}</div>` : ''}
        ${confirms.length ? `<div class="warn-list">${confirms.map((c) => { const text = typeof c === 'string' ? c : [c.reason || 'Check this entry', c.project || c.value || '', c.url || ''].filter(Boolean).join(' · '); return `<div class="warn-item info">${icon('info', 14)}<div class="break">Confirm: ${esc(text)}</div></div>`; }).join('')}</div>` : ''}
        ${projects.length ? `<div><div class="field-label mb-2">Projects (${projects.length})</div><div class="mini-list">${projects.map((p) => `<div class="mini-card"><div class="title">${esc(p.name)}</div><div class="sub">${esc([p.descriptor, p.dates].filter(Boolean).join(' · ') || 'No descriptor')}${p.url ? ` · ${esc(p.url)}` : ''}</div>${(p.claims || []).length ? `<ul>${p.claims.slice(0, 4).map((c) => `<li>${esc(c.text || c)}</li>`).join('')}</ul>` : ''}</div>`).join('')}</div></div>` : ''}
        ${experiences.length ? `<div><div class="field-label mb-2">Experience (${experiences.length})</div><div class="mini-list">${experiences.map((p) => `<div class="mini-card"><div class="title">${esc(p.name)}</div><div class="sub">${esc([p.descriptor, p.dates].filter(Boolean).join(' · ') || 'No descriptor')}</div>${(p.claims || []).length ? `<ul>${p.claims.slice(0, 3).map((c) => `<li>${esc(c.text || c)}</li>`).join('')}</ul>` : ''}</div>`).join('')}</div></div>` : ''}
        ${items.length ? `<div><div class="field-label mb-2">Tiered resume items (${items.length})</div><div class="mini-list">${items.slice(0, 8).map((it) => `<div class="mini-card"><div class="row between"><div class="title">${esc(it.name)}</div><span class="badge ${it.tier === 1 ? 'accent' : ''}">Tier ${esc(it.tier)} · ${esc(it.tier_label || '')}</span></div><div class="sub">${esc(it.section || '')}${it.dates ? ' · ' + esc(it.dates) : ''}</div></div>`).join('')}</div></div>` : ''}
        ${skills.length ? `<div><div class="field-label mb-2">Skills</div><div class="chips">${skills.slice(0, 40).map((s) => `<span class="chip">${esc(s)}</span>`).join('')}</div></div>` : ''}
        ${!projects.length && !experiences.length && !items.length ? `<div class="warn-item info">${icon('info', 14)}<div>No project, experience or item was extracted. Check the page range or paste a text version in the Resume step.</div></div>` : ''}
      </div>
    </div>`;
  }
  function parsedJobHtml(parsed) {
    if (!parsed) return '';
    const role = parsed.role || {};
    const reqs = parsed.requirements || [];
    const injection = parsed.injection || [];
    return `<div class="parsed-box">
      <div class="parsed-head"><div><div class="row wrap"><strong>${esc(parsed.title || 'Job description')}</strong><span class="badge accent">${esc(role.title || role.id || 'general')}</span><span class="badge">${role.code_expected ? 'Code evidence expected' : 'No repository expected'}</span></div><div class="cell-sub">Role id: ${esc(role.id || 'general')}${role.family ? ' · ' + esc(role.family) : ''}${role.seniority ? ' · ' + esc(role.seniority) : ''}</div></div></div>
      <div class="parsed-body">
        ${injection.length ? `<div class="warn-list">${injection.map((f) => `<div class="warn-item bad">${icon('alert', 14)}<div class="break">Injection text at line ${esc(f.line)} (${esc(f.kind)}): ${esc(f.quote)}</div></div>`).join('')}</div>` : ''}
        <div><div class="field-label mb-2">Requirements extracted (${reqs.length})</div>
        ${reqs.length ? `<div class="mini-list">${reqs.map((r) => `<div class="mini-card"><div class="title">${esc(r.text)}</div><div class="sub">${esc(r.category || 'other')} · ${esc(r.id || '')}</div></div>`).join('')}</div>` : `<div class="warn-item">${icon('alert', 14)}<div>The deterministic parser found no requirement lines. The job still works; job fit has fewer entries. Use clear headings like "Requirements" or bullet lists for better results.</div></div>`}
        </div>
      </div>
    </div>`;
  }
  async function setupParseResume(payload) {
    const s = state.setup;
    s.busy = true;
    s.needsPages = false;
    s.pageError = '';
    s.lastResumePayload = payload;
    renderSetupBody();
    try {
      const data = await api('/api/resume/parse', { body: payload });
      s.resumeParsed = data;
      s.resumeInputPath = data.path || s.resumeInputPath;
      s.busy = false;
      toast('Resume parsed' + (data.name ? ': ' + data.name : ''), 'good');
    } catch (error) {
      s.busy = false;
      if (error.data && error.data.needs_pages) {
        s.needsPages = true;
        s.pageError = error.message;
        s.pagePlan = error.data.plan || null;
      }
      toast(error.message, 'bad');
    }
    renderSetupBody();
  }
  async function setupParseJob(payload) {
    const s = state.setup;
    s.busy = true;
    s.lastJobPayload = payload;
    renderSetupBody();
    try {
      const data = await api('/api/job/parse', { body: payload });
      s.jobParsed = data;
      s.jobInputPath = data.path || s.jobInputPath;
      s.busy = false;
      toast('Job description parsed: ' + (data.role && data.role.title ? data.role.title : 'role detected'), 'good');
    } catch (error) {
      s.busy = false;
      toast(error.message, 'bad');
    }
    renderSetupBody();
  }
  async function setupUploadResume(file) {
    if (!file) return;
    const s = state.setup;
    s.busy = true;
    s.resumeFileName = file.name;
    renderSetupBody();
    try {
      const dataUrl = await readFile(file);
      const uploaded = await api('/api/upload', { body: { filename: file.name, content_base64: dataUrl } });
      s.resumeInputPath = uploaded.path;
      s.busy = false;
      await setupParseResume({ path: uploaded.path, pages: s.pages || undefined, review_path: s.reviewPath || undefined });
    } catch (error) {
      s.busy = false;
      toast(error.message, 'bad');
      renderSetupBody();
    }
  }
  async function setupUploadJob(file) {
    if (!file) return;
    const s = state.setup;
    s.busy = true;
    s.jobFileName = file.name;
    renderSetupBody();
    try {
      const dataUrl = await readFile(file);
      const uploaded = await api('/api/upload', { body: { filename: file.name, content_base64: dataUrl } });
      s.jobInputPath = uploaded.path;
      s.busy = false;
      await setupParseJob({ path: uploaded.path });
    } catch (error) {
      s.busy = false;
      toast(error.message, 'bad');
      renderSetupBody();
    }
  }
  async function setupDemo() {
    const sample = state.meta && state.meta.sample;
    if (!sample || !sample.resume || !sample.job) {
      toast('No demo inputs are available in this workspace.', 'warn');
      return;
    }
    const s = state.setup;
    s.resumeInputPath = sample.resume;
    s.jobInputPath = sample.job;
    await setupParseResume({ path: sample.resume });
    await setupParseJob({ path: sample.job });
  }
  function setupStepHtml() {
    const s = state.setup;
    if (s.step === 0) {
      return `<div class="col">
        ${s.busy ? loadingBox('Reading the resume and checking its structure…') : ''}
        <div class="dropzone" id="resume-drop" tabindex="0" role="button" aria-label="Upload a resume file">
          <input type="file" id="resume-file" accept=".pdf,.docx,.txt,.md">
          <span class="dz-icon">${icon('upload', 18)}</span>
          <strong>Drop a resume here or click to upload</strong>
          <span>PDF, DOCX, TXT or Markdown · up to 25 MB${s.resumeFileName ? ' · last file: ' + esc(s.resumeFileName) : ''}</span>
        </div>
        <div class="or-divider">or use a path or pasted text</div>
        <div class="field">
          <label for="resume-path">Server file path</label>
          <div class="row"><input class="input" id="resume-path" placeholder="C:\\resumes\\candidate.pdf" value="${esc(s.resumeInputPath)}"><button type="button" class="btn outline" id="resume-parse-path" ${s.busy ? 'disabled' : ''}>Parse path</button></div>
          <div class="hint">Paths resolve on the machine that runs the local server.</div>
        </div>
        <details class="json-details" ${s.resumeText ? 'open' : ''}>
          <summary>Paste resume text instead</summary>
          <div class="field mt-2"><textarea class="textarea" id="resume-text" placeholder="Paste the resume text here...">${esc(s.resumeText)}</textarea>
          <div class="row" style="justify-content:flex-end;"><button type="button" class="btn outline sm" id="resume-parse-text" ${s.busy ? 'disabled' : ''}>Parse pasted text</button></div></div>
        </details>
        <div class="form-row">
          <div class="field"><label for="resume-pages">PDF pages (optional)</label><input class="input" id="resume-pages" placeholder="e.g. 2-4 or 2,4" value="${esc(s.pages)}"><div class="hint">Use this when a PDF holds several resumes.</div></div>
          <div class="field"><label for="resume-review">Review JSON path (optional)</label><input class="input" id="resume-review" placeholder="review.json" value="${esc(s.reviewPath)}"><div class="hint">Applies a human correction file made by <code>cli resume --write-review</code>.</div></div>
        </div>
        ${s.needsPages ? `<div class="page-range-box">
          <div class="row top">${icon('alert', 16)}<div><strong>This PDF holds more than one resume.</strong><p class="muted mt-1">${esc(s.pageError)}</p>${s.pagePlan && s.pagePlan.segments && s.pagePlan.segments.length ? `<div class="chips mt-2">${s.pagePlan.segments.map((seg) => `<button type="button" class="btn outline xs" data-page-range="${esc(seg.start_page + '-' + seg.end_page)}">Pages ${esc(seg.start_page)}–${esc(seg.end_page)}${seg.name ? ' · ' + esc(seg.name) : ''}</button>`).join('')}</div>` : ''}<div class="row mt-2"><input class="input sm" id="resume-pages-retry" placeholder="Pages for one resume, e.g. 2-4" value="${esc(s.pages)}" style="max-width:220px;"><button type="button" class="btn primary sm" id="resume-retry-pages">Parse these pages</button></div></div></div>
        </div>` : ''}
        ${s.resumeParsed ? parsedResumeHtml(s.resumeParsed) : `<div class="empty"><strong>No resume parsed yet.</strong>Upload a file, paste the text or load the demo inputs. The parsed preview shows here before you continue.</div>`}
        <div class="row wrap"><button type="button" class="btn ghost sm" id="load-demo">${icon('sparkles', 14)} Load demo inputs</button>${s.resumeParsed ? `<button type="button" class="btn ghost sm" id="clear-resume">Clear resume</button>` : ''}</div>
      </div>`;
    }
    if (s.step === 1) {
      return `<div class="col">
        ${s.busy ? loadingBox('Reading the job description…') : ''}
        <div class="dropzone" id="job-drop" tabindex="0" role="button" aria-label="Upload a job description file">
          <input type="file" id="job-file" accept=".txt,.md,.markdown">
          <span class="dz-icon">${icon('upload', 18)}</span>
          <strong>Drop a job description here or click to upload</strong>
          <span>TXT or Markdown · up to 25 MB${s.jobFileName ? ' · last file: ' + esc(s.jobFileName) : ''}</span>
        </div>
        <div class="or-divider">or use a path or pasted text</div>
        <div class="field">
          <label for="job-path">Server file path</label>
          <div class="row"><input class="input" id="job-path" placeholder="C:\\jobs\\role.md" value="${esc(s.jobInputPath)}"><button type="button" class="btn outline" id="job-parse-path" ${s.busy ? 'disabled' : ''}>Parse path</button></div>
        </div>
        <div class="field">
          <label for="job-text">Or paste the job description</label>
          <textarea class="textarea" id="job-text" placeholder="Paste the job description here...">${esc(s.jobText)}</textarea>
          <div class="row" style="justify-content:flex-end;"><button type="button" class="btn outline sm" id="job-parse-text" ${s.busy ? 'disabled' : ''}>Parse pasted text</button></div>
        </div>
        ${s.jobParsed ? parsedJobHtml(s.jobParsed) : `<div class="empty"><strong>No job description parsed yet.</strong>Bullet lists and clear headings extract the most requirements. Prose still works with fewer entries.</div>`}
        <div class="row wrap"><button type="button" class="btn ghost sm" id="load-demo-job">${icon('sparkles', 14)} Use demo job description</button>${s.jobParsed ? `<button type="button" class="btn ghost sm" id="clear-job">Clear job</button>` : ''}</div>
      </div>`;
    }
    if (s.step === 2) {
      const rows = s.repos.map((repo, index) => `<div class="repo-row" data-repo-index="${index}">
        <input class="input sm" data-repo-field="name" placeholder="forge" value="${esc(repo.name)}" aria-label="Repository name">
        <input class="input sm" data-repo-field="url" placeholder="https://github.com/you/repo" value="${esc(repo.url)}" aria-label="Repository URL">
        <input class="input sm" data-repo-field="path" placeholder="or local path" value="${esc(repo.path)}" aria-label="Local repository path">
        <input class="input sm" data-repo-field="ref" placeholder="auto" value="${esc(repo.ref)}" aria-label="Branch or tag">
        <input class="input sm" data-repo-field="scope" placeholder="scope (opt.)" value="${esc(repo.scope)}" aria-label="Monorepo scope">
        <button type="button" class="icon-btn repo-remove" data-remove-repo="${index}" aria-label="Remove repository">${icon('trash', 15)}</button>
      </div>`).join('');
      return `<div class="col">
        <div class="warn-item info">${icon('info', 15)}<div><strong>Repositories are optional.</strong> A repository is matched to a resume project by name, URL, contact link or monorepo scope. Unmatched projects still get resume-only questions. Matching the resume project name to the repository name gives the best link.</div></div>
        ${s.repos.length ? `<div><div class="repo-head"><span>Name</span><span>URL</span><span>Local path</span><span>Ref</span><span>Scope</span><span></span></div>${rows}</div>` : `<div class="empty"><strong>No repositories added.</strong>Projects and experience entries will be interviewed from resume claims only. Add a repository to verify claims against code.</div>`}
        <div class="row wrap">
          <button type="button" class="btn outline sm" id="add-repo">${icon('plus', 14)} Add repository</button>
          <button type="button" class="btn ghost sm" id="demo-local-repos" title="Fill the two local checkouts used in development, if they exist">${icon('sparkles', 14)} Try local checkouts</button>
        </div>
        <p class="muted" style="font-size:12px;">Local paths work offline. A URL is cloned only when you turn on "Allow cloning repository URLs" in the next step. Only the default branch (or your ref) is read.</p>
      </div>`;
    }
    const s2 = state.setup;
    const parsedResume = s2.resumeParsed;
    const parsedJob = s2.jobParsed;
    const repoCount = s2.repos.filter((r) => (r.name || '').trim() || (r.url || '').trim() || (r.path || '').trim()).length;
    return `<div class="col">
      <div class="card">
        <div class="card-title">Mode</div>
        <div class="card-sub mb-2">Both modes use the same engine and produce identical evidence for the same answers.</div>
        <div class="col gap-sm">
          <label class="radio-card"><input type="radio" name="iv-mode" value="copilot" ${s2.mode === 'copilot' ? 'checked' : ''}><span><strong>Copilot</strong><span>The system suggests each question. You can edit or replace it. The answer is judged against the question actually asked.</span></span></label>
          <label class="radio-card"><input type="radio" name="iv-mode" value="ai_only" ${s2.mode === 'ai_only' ? 'checked' : ''}><span><strong>AI only</strong><span>The system asks its own questions without edits. Best for a consistent, automated screen.</span></span></label>
        </div>
      </div>
      <div class="card">
        <div class="card-title">Repositories</div>
        <div class="col gap-sm mt-2">
          <label class="check"><input type="checkbox" id="allow-fetch" ${s2.fetch ? 'checked' : ''}><span><strong>Allow cloning repository URLs</strong><span class="muted">Turns on network access for this run only. Clones are cached locally in the system temp folder. Without this, URL rows are skipped with a warning and local paths still work.</span></span></label>
        </div>
      </div>
      <div class="card">
        <div class="card-title">Ready to start</div>
        <div class="kv mt-2"><span class="k">Resume</span><span class="v">${parsedResume ? esc(parsedResume.name || basename(parsedResume.path)) + ' · ' + (parsedResume.projects || []).length + ' project(s) · ' + (parsedResume.experiences || []).length + ' experience · ' + (parsedResume.items || []).length + ' item(s)' : '<span class="badge warn">Resume not parsed</span>'}</span></div>
        <div class="kv"><span class="k">Job description</span><span class="v">${parsedJob ? esc(parsedJob.title) + ' · ' + (parsedJob.requirements || []).length + ' requirement(s) · ' + esc((parsedJob.role && parsedJob.role.title) || 'general') : '<span class="badge warn">Job not parsed</span>'}</span></div>
        <div class="kv"><span class="k">Repositories</span><span class="v">${repoCount} row(s)</span></div>
        <div class="kv"><span class="k">Pages / review</span><span class="v">${esc(s2.pages || 'all pages')}${s2.reviewPath ? ' · review: ' + esc(basename(s2.reviewPath)) : ''}</span></div>
        <div class="kv"><span class="k">Mode</span><span class="v">${esc(modeLabel(s2.mode))}</span></div>
        <p class="muted mt-2" style="font-size:12px;">On start the engine parses both documents, loads each repository, verifies every claim, plans up to ${esc((state.meta && state.meta.max_questions) || 10)} questions and returns the brief. Cloning a repository can take a few seconds.</p>
      </div>
      <div class="row wrap" style="justify-content:flex-end;">
        <button type="button" class="btn outline" id="iv-start-back" ${s2.busy ? 'disabled' : ''}>${icon('chevronLeft', 15)} Back</button>
        <button type="button" class="btn primary" id="iv-start" ${s2.busy || !parsedResume || !parsedJob ? 'disabled' : ''}>${s2.busy ? '<span class="spinner"></span> Building brief…' : icon('play', 15) + ' Start interview'}</button>
      </div>
    </div>`;
  }
  function renderSetupBody() {
    const view = $('#view');
    if (!view || state.route.page !== 'new') return;
    const s = state.setup;
    const body = $('#setup-step-body');
    if (!body) { renderSetup(); return; }
    body.innerHTML = setupStepHtml() + setupFooterHtml(s.step);
    // Update stepper state in place.
    $$('.stepper .step').forEach((button) => {
      const index = Number(button.dataset.step);
      button.classList.toggle('active', index === s.step);
      button.classList.toggle('done', index < s.step);
      button.setAttribute('aria-selected', String(index === s.step));
      const num = button.querySelector('.step-num');
      if (num) num.innerHTML = index < s.step ? icon('check', 13) : String(index + 1);
    });
    bindSetup();
  }
  function setupFooterHtml(step) {
    if (step >= 3) return '';
    const s = state.setup;
    const labels = ['Continue to job description', 'Continue to repositories', 'Review & start'];
    return `<div class="setup-foot">
      <button type="button" class="btn outline" id="iv-step-back" ${step === 0 || s.busy ? 'disabled' : ''}>${icon('chevronLeft', 15)} Back</button>
      <div class="row"><a class="btn ghost" href="#/runs">Cancel</a><button type="button" class="btn primary" id="iv-step-next" ${s.busy ? 'disabled' : ''}>${esc(labels[step] || 'Continue')} ${icon('chevronRight', 15)}</button></div>
    </div>`;
  }
  function renderSetup() {
    const s = state.setup;
    const view = $('#view');
    view.innerHTML = `
      <div class="page-head">
        <div><h2>Set up an interview</h2><p>Bring a resume, a job description and any repositories you want checked. Nothing reaches a score until you start the interview.</p></div>
        <a class="btn ghost sm" href="#/runs">${icon('arrowLeft', 14)} Back to runs</a>
      </div>
      ${stepHeader(s.step)}
      <div class="setup-grid">
        <div class="col"><div id="setup-step-body">${setupStepHtml()}${setupFooterHtml(s.step)}</div></div>
        <div class="col">
          <div class="card">
            <div class="card-title">How the brief is built</div>
            <div class="doc-list mt-2">
              <li>Resume text, PDF or DOCX is parsed into projects, experience, skills and tiered items (education, certifications, publications).</li>
              <li>The job description becomes requirement lines and a detected role profile.</li>
              <li>Every repository is read on its own default branch. Claims are checked against code, manifests, commits and any captured build logs you supply.</li>
              <li>The brief lists what is verified, contradicted or unverifiable before a single question is asked.</li>
            </div>
          </div>
          <div class="card">
            <div class="card-title">Tips for clean parsing</div>
            <div class="doc-list mt-2">
              <li>Use a PDF with selectable text. Scanned images are not decoded.</li>
              <li>If a PDF holds several resumes, pick the page range for one candidate.</li>
              <li>Name a repository row like the resume project so matching is exact.</li>
              <li>Keep PDF or DOCX under 25 MB. Text files are the most predictable.</li>
            </div>
          </div>
        </div>
      </div>`;
    bindSetup();
  }
  function bindSetup() {
    const s = state.setup;
    const on = (sel, event, handler) => { const el = $(sel); if (el) el.addEventListener(event, handler); };
    $$('.stepper .step').forEach((button) => {
      if (button.dataset.bound) return;
      button.dataset.bound = '1';
      button.addEventListener('click', () => {
        const index = Number(button.dataset.step);
        if (index > 0 && !s.resumeParsed) { toast('Parse a resume first.', 'warn'); return; }
        if (index > 1 && !s.jobParsed) { toast('Parse a job description first.', 'warn'); return; }
        s.step = index;
        renderSetup();
      });
    });

    if (s.step === 0) {
      const drop = $('#resume-drop');
      const fileInput = $('#resume-file');
      if (drop && fileInput) {
        drop.addEventListener('click', () => { if (!s.busy) fileInput.click(); });
        drop.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); if (!s.busy) fileInput.click(); } });
        ['dragenter', 'dragover'].forEach((name) => drop.addEventListener(name, (event) => { event.preventDefault(); drop.classList.add('drag'); }));
        ['dragleave', 'drop'].forEach((name) => drop.addEventListener(name, (event) => { event.preventDefault(); drop.classList.remove('drag'); }));
        drop.addEventListener('drop', (event) => {
          const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
          if (file) setupUploadResume(file);
        });
        fileInput.addEventListener('change', () => { const file = fileInput.files && fileInput.files[0]; if (file) setupUploadResume(file); });
      }
      on('#resume-path', 'input', (event) => { s.resumeInputPath = event.target.value; });
      on('#resume-text', 'input', (event) => { s.resumeText = event.target.value; });
      on('#resume-pages', 'input', (event) => { s.pages = event.target.value; });
      on('#resume-review', 'input', (event) => { s.reviewPath = event.target.value; });
      on('#resume-parse-path', 'click', () => {
        const path = (s.resumeInputPath || '').trim();
        if (!path) { toast('Enter a resume file path or upload a file.', 'warn'); return; }
        setupParseResume({ path, pages: s.pages || undefined, review_path: s.reviewPath || undefined });
      });
      on('#resume-parse-text', 'click', () => {
        const text = (s.resumeText || '').trim();
        if (!text) { toast('Paste resume text first.', 'warn'); return; }
        setupParseResume({ text, pages: s.pages || undefined, review_path: s.reviewPath || undefined });
      });
      on('#load-demo', 'click', setupDemo);
      on('#clear-resume', 'click', () => {
        s.resumeParsed = null; s.resumeInputPath = ''; s.resumeText = ''; s.resumeFileName = ''; s.needsPages = false;
        renderSetup();
      });
      on('#resume-retry-pages', 'click', () => {
        const pages = (s.pages || '').trim();
        if (!pages) { toast('Enter a page range such as 2-4.', 'warn'); return; }
        const payload = Object.assign({}, s.lastResumePayload || { path: s.resumeInputPath }, { pages, review_path: s.reviewPath || undefined });
        setupParseResume(payload);
      });
      $$('[data-page-range]').forEach((button) => button.addEventListener('click', () => {
        s.pages = button.dataset.pageRange;
        const payload = Object.assign({}, s.lastResumePayload || { path: s.resumeInputPath }, { pages: s.pages, review_path: s.reviewPath || undefined });
        setupParseResume(payload);
      }));
    } else if (s.step === 1) {
      const drop = $('#job-drop');
      const fileInput = $('#job-file');
      if (drop && fileInput) {
        drop.addEventListener('click', () => { if (!s.busy) fileInput.click(); });
        drop.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); if (!s.busy) fileInput.click(); } });
        ['dragenter', 'dragover'].forEach((name) => drop.addEventListener(name, (event) => { event.preventDefault(); drop.classList.add('drag'); }));
        ['dragleave', 'drop'].forEach((name) => drop.addEventListener(name, (event) => { event.preventDefault(); drop.classList.remove('drag'); }));
        drop.addEventListener('drop', (event) => {
          const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
          if (file) setupUploadJob(file);
        });
        fileInput.addEventListener('change', () => { const file = fileInput.files && fileInput.files[0]; if (file) setupUploadJob(file); });
      }
      on('#job-path', 'input', (event) => { s.jobInputPath = event.target.value; });
      on('#job-text', 'input', (event) => { s.jobText = event.target.value; });
      on('#job-parse-path', 'click', () => {
        const path = (s.jobInputPath || '').trim();
        if (!path) { toast('Enter a job description file path or upload a file.', 'warn'); return; }
        setupParseJob({ path });
      });
      on('#job-parse-text', 'click', () => {
        const text = (s.jobText || '').trim();
        if (!text) { toast('Paste a job description first.', 'warn'); return; }
        setupParseJob({ text });
      });
      on('#load-demo-job', 'click', async () => {
        const sample = state.meta && state.meta.sample;
        if (!sample || !sample.job) { toast('No demo job description is available.', 'warn'); return; }
        s.jobInputPath = sample.job;
        await setupParseJob({ path: sample.job });
      });
      on('#clear-job', 'click', () => { s.jobParsed = null; s.jobInputPath = ''; s.jobText = ''; s.jobFileName = ''; renderSetup(); });
    } else if (s.step === 2) {
      $$('[data-repo-field]').forEach((input) => input.addEventListener('input', () => {
        const row = input.closest('[data-repo-index]');
        const index = Number(row.dataset.repoIndex);
        if (s.repos[index]) s.repos[index][input.dataset.repoField] = input.value;
      }));
      $$('[data-remove-repo]').forEach((button) => button.addEventListener('click', () => {
        s.repos.splice(Number(button.dataset.removeRepo), 1);
        renderSetup();
      }));
      on('#add-repo', 'click', () => {
        s.repos.push({ name: '', url: '', path: '', ref: '', scope: '' });
        renderSetup();
      });
      on('#demo-local-repos', 'click', () => {
        const rows = [
          { name: 'Forge: Distributed Trading Engine Evaluation Platform', url: '', path: '.scratch/repos/forge', ref: 'auto', scope: '' },
          { name: 'Aetheris: Distributed Anomaly Detection Pipeline', url: '', path: '.scratch/repos/aetheris', ref: 'auto', scope: '' },
        ];
        s.repos = rows;
        renderSetup();
        toast('Filled two local checkout paths. Edit them if your folders differ.', 'info');
      });
    } else {
      $$('input[name="iv-mode"]').forEach((input) => input.addEventListener('change', () => { s.mode = input.value; renderSetupBody(); }));
      on('#allow-fetch', 'change', (event) => { s.fetch = event.target.checked; });
      on('#iv-start-back', 'click', () => { s.step = 2; renderSetup(); });
      on('#iv-start', 'click', startInterviewFromSetup);
    }
    // Shared footer for steps 0-2.
    on('#iv-step-next', 'click', () => {
      if (s.busy) return;
      if (s.step === 0) {
        if (!s.resumeParsed) { toast('Parse a resume before continuing.', 'warn'); return; }
        s.step = 1; renderSetup(); return;
      }
      if (s.step === 1) {
        if (!s.jobParsed) { toast('Parse a job description before continuing.', 'warn'); return; }
        s.step = 2; renderSetup(); return;
      }
      if (s.step === 2) { s.step = 3; renderSetup(); }
    });
    on('#iv-step-back', 'click', () => {
      if (s.busy || s.step === 0) return;
      s.step -= 1; renderSetup();
    });
  }
  async function startInterviewFromSetup() {
    const s = state.setup;
    if (s.busy) return;
    if (!s.resumeParsed || !s.jobParsed) { toast('Parse a resume and a job description first.', 'warn'); return; }
    const repos = s.repos
      .map((repo) => ({
        name: (repo.name || '').trim(),
        url: (repo.url || '').trim(),
        path: (repo.path || '').trim(),
        ref: (repo.ref || '').trim() || 'auto',
        scope: (repo.scope || '').trim(),
      }))
      .filter((repo) => repo.name || repo.url || repo.path);
    s.busy = true;
    renderSetupBody();
    try {
      const session = await api('/api/session/start', {
        body: {
          resume: { path: s.resumeParsed.path || s.resumeInputPath, pages: (s.pages || '').trim(), review_path: (s.reviewPath || '').trim() },
          job: { path: s.jobParsed.path || s.jobInputPath },
          repos,
          mode: s.mode,
          fetch: !!s.fetch,
        },
      });
      state.session = session;
      state.interviewId = session.id;
      state.draft = { question: '', answer: '' };
      state.sessionStartedAt = Date.now() - Math.round((session.start_seconds || 0) * 1000);
      localStorage.setItem('evident-session', session.id);
      state.setup = freshSetup();
      toast('Brief ready. ' + ((session.brief && session.brief.plan) || []).length + ' planned area(s).', 'good');
      go('#/interview/' + encodeURIComponent(session.id));
    } catch (error) {
      s.busy = false;
      if (error.data && error.data.needs_pages) { s.step = 0; s.needsPages = true; s.pageError = error.message; s.pagePlan = error.data.plan || null; }
      toast(error.message, 'bad');
      renderSetup();
    }
  }
  function pageNew() {
    renderSetup();
  }

  // -------------------------------------------------------------- interview
  let answerPrefetchTimer = null;
  let answerPrefetchController = null;
  let answerPrefetchSession = '';
  function stopServerPrefetch() {
    const sid = answerPrefetchSession;
    answerPrefetchSession = '';
    answerPrefetchController = null;
    if (!sid) return;
    api(`/api/session/${encodeURIComponent(sid)}/cancelprefetch`, { body: {} }).catch(() => {});
  }
  function clearAnswerPrefetch(cancelServer = false) {
    if (answerPrefetchTimer) { clearTimeout(answerPrefetchTimer); answerPrefetchTimer = null; }
    if (answerPrefetchController) {
      try { answerPrefetchController.abort(); } catch (error) { /* already done */ }
      answerPrefetchController = null;
    }
    if (cancelServer) stopServerPrefetch();
    else answerPrefetchSession = '';
  }
  function scheduleAnswerPrefetch() {
    clearAnswerPrefetch(true);
    const session = state.session;
    if (!session || state.busy || !session.question) return;
    const model = state.meta && state.meta.model;
    if (!model || !model.configured) return;
    const text = (state.draft.answer || '').trim();
    if (!text) return;
    const sid = session.id;
    // Start the reader while the candidate types, so a matching submit reads
    // the validated cache. A changed answer cancels the old request on the
    // server, so stale model work stops instead of finishing unused.
    answerPrefetchTimer = setTimeout(() => {
      answerPrefetchTimer = null;
      if (!state.session || state.session.id !== sid || state.busy) return;
      if ((state.draft.answer || '').trim() !== text) return;
      const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
      answerPrefetchController = controller;
      answerPrefetchSession = sid;
      api(`/api/session/${encodeURIComponent(sid)}/prefetch`, {
        body: { answer: text },
        signal: controller ? controller.signal : undefined,
      }).catch(() => {});
    }, 900);
  }
  function stopTimer() {
    if (state.timerId) { clearInterval(state.timerId); state.timerId = null; }
  }
  function fmtElapsed(ms) {
    const total = Math.max(0, Math.floor(ms / 1000));
    const minutes = String(Math.floor(total / 60)).padStart(2, '0');
    const seconds = String(total % 60).padStart(2, '0');
    return `${minutes}:${seconds}`;
  }
  function startTimer() {
    stopTimer();
    const tick = () => {
      const node = $('#iv-timer');
      if (!node) return;
      node.textContent = fmtElapsed(Date.now() - (state.sessionStartedAt || Date.now()));
    };
    tick();
    state.timerId = setInterval(tick, 1000);
  }
  async function pageInterview(sid, seq) {
    stopTimer();
    clearAnswerPrefetch(true);
    let session;
    try {
      session = await api('/api/session/' + encodeURIComponent(sid));
    } catch (error) {
      if (seq !== routeSeq) return;
      state.session = null;
      state.interviewId = '';
      $('#view').innerHTML = `<div class="empty"><strong>This interview session is not open.</strong><p class="muted mt-1">${esc(error.message)}</p><div class="row mt-3" style="justify-content:center;"><a class="btn primary" href="#/new">Start a new interview</a><a class="btn outline" href="#/runs">Browse runs</a></div></div>`;
      return;
    }
    if (seq !== routeSeq) return;
    if (!state.session || state.session.id !== sid) {
      state.session = session;
      state.interviewId = sid;
      state.draft = { question: '', answer: '' };
      const spent = (session.start_seconds || 0) * 1000 + (session.turns || []).reduce((sum, turn) => sum + (turn.seconds || 0) * 1000, 0);
      state.sessionStartedAt = Date.now() - Math.round(spent);
    } else {
      state.session = Object.assign({}, state.session, session);
      state.interviewId = sid;
    }
    localStorage.setItem('evident-session', sid);
    const meta = PAGE_META.interview;
    setPageTitle(meta.title + (session.candidate ? ' · ' + session.candidate : ''), meta.subtitle);
    if (session.status === 'finished') {
      $('#view').innerHTML = `<div class="card" style="max-width:680px;margin:40px auto;text-align:center;padding:34px 26px;">
        <div class="verdict-hero" style="justify-content:center;">${icon('checkCircle', 26)}<div><div class="report-title">This interview is finished</div><p class="muted mt-1">The report is saved${session.run_id ? ' as ' + esc(session.run_id) : ''}.</p></div></div>
        <div class="row mt-3" style="justify-content:center;">${session.run_id ? `<a class="btn primary" href="#/report/${encodeURIComponent(session.run_id)}">${icon('brief', 15)} Open report</a>` : ''}<a class="btn outline" href="#/new">Start another interview</a><a class="btn ghost" href="#/runs">Runs</a></div>
      </div>`;
      return;
    }
    renderInterview();
    startTimer();
  }
  function interviewRailHtml(session) {
    const brief = session.brief || {};
    const plan = brief.plan || [];
    const repos = (brief.ingestion && brief.ingestion.repositories) || {};
    const role = brief.role || {};
    const repoRows = Object.entries(repos).map(([name, info]) => `<div style="padding:7px 0;border-bottom:1px solid var(--border);"><div style="font-size:12.5px;font-weight:550;overflow-wrap:anywhere;">${esc(name)}</div><div class="mono muted">${esc((info && info.branch) || '?')} @ ${esc(String((info && info.commit) || '').slice(0, 8))}</div></div>`).join('');
    return `<div class="rail">
      <div class="rail-card">
        <div class="rail-title">Brief</div>
        <div class="kv"><span class="k">Candidate</span><span class="v">${esc(session.candidate || 'Candidate')}</span></div>
        <div class="kv"><span class="k">Role</span><span class="v">${esc(role.title || 'General')}${role.id ? ' · ' + esc(role.id) : ''}</span></div>
        <div class="kv"><span class="k">Mode</span><span class="v">${esc(modeLabel(session.mode))}</span></div>
        <div class="kv"><span class="k">Repositories</span><span class="v">${Object.keys(repos).length}</span></div>
        ${repoRows}
        <details class="json-details mt-2"><summary>Full summary</summary><p class="muted mt-2" style="font-size:12px;">${esc(brief.summary || '')}</p></details>
      </div>
      <div class="rail-card">
        <div class="rail-title">Question plan</div>
        ${plan.length ? plan.map((step) => `<div class="plan-item"><span class="plan-dot"></span><div><div class="p-area">${esc((step.area || '').replace(/_/g, ' '))}</div><div>${esc(step.focus || '')}</div></div></div>`).join('') : '<p class="muted" style="font-size:12px;">No plan entries were produced. Questions still come from the code and the brief.</p>'}
      </div>
      <div class="rail-card">
        <div class="rail-title">Evidence discipline</div>
        <p class="muted" style="font-size:12px;">A level is earned from rubric coverage in the answer, not from length or confidence. Weak answers get one follow-up on the same probe before the plan moves on.</p>
      </div>
      <div class="finish-box">
        <div><strong>Save and score</strong><p class="muted" style="font-size:12px;">Finish when the interview is done. The report uses only recorded turns and the brief.</p></div>
        <button type="button" class="btn primary" id="iv-finish-rail" ${state.busy ? 'disabled' : ''}>${state.busy === 'finish' ? '<span class="spinner"></span> Building report…' : icon('checkCircle', 15) + ' Finish interview'}</button>
      </div>
    </div>`;
  }
  function renderInterview() {
    const session = state.session;
    const view = $('#view');
    if (!session) return;
    const turns = session.turns || [];
    const maxQ = session.max_questions || 10;
    const ctx = { kind: 'session', id: session.id };
    const brief = session.brief || {};
    const role = brief.role || {};
    const plan = brief.plan || [];
    const suggestion = session.suggestion;
    const pendingQuestion = session.question;
    const busy = state.busy;

    const turnHtml = turns.map((turn) => {
      const ctxTurn = { kind: 'session', id: session.id };
      return `<div class="msg q">
          <div class="msg-head"><span class="msg-who accent">Question ${esc(turn.number)}</span>${turn.area ? `<span class="badge">${esc(String(turn.area).replace(/_/g, ' '))}</span>` : ''}${turn.project ? `<span class="badge accent">${esc(turn.project)}</span>` : ''}${readerBadge(turn)}</div>
          <div class="msg-text">${esc(turn.question)}</div>
        </div>
        <div class="msg a">
          <div class="msg-head"><span class="msg-who info">Candidate answer</span></div>
          <div class="msg-text">${turn.answer ? esc(turn.answer) : '<span class="muted">No answer was recorded.</span>'}</div>
          <div class="assessment"><div class="a-head">${icon('sparkles', 12)} Assessment</div><div class="break">${esc(turn.assessment || 'No assessment text.')}</div>${turn.follow_up ? `<div class="followup">${icon('zap', 13)}<span><strong>Follow-up:</strong> ${esc(turn.follow_up)}</span></div>` : ''}</div>
          ${evidenceChips(turn.evidence, ctxTurn, 3)}
        </div>`;
    }).join('');

    let actionHtml = '';
    if (pendingQuestion) {
      const activeSuggestion = suggestion && suggestion.question ? suggestion : null;
      const sameAsSuggested = activeSuggestion && activeSuggestion.question === pendingQuestion;
      actionHtml = `<div class="msg q">
          <div class="msg-head"><span class="msg-who accent">Question ${turns.length + 1}</span>${activeSuggestion && activeSuggestion.area ? `<span class="badge">${esc(String(activeSuggestion.area).replace(/_/g, ' '))}</span>` : ''}${activeSuggestion && activeSuggestion.project ? `<span class="badge accent">${esc(activeSuggestion.project)}</span>` : ''}<span class="badge accent">Awaiting answer</span></div>
          <div class="msg-text">${esc(pendingQuestion)}</div>
          ${sameAsSuggested ? `<div class="msg-reason">${icon('info', 14)}<span>${esc(activeSuggestion.reason || '')}</span></div>${evidenceChips(activeSuggestion.evidence, ctx, 3)}` : '<div class="msg-reason">' + icon('info', 14) + '<span>Question asked by the interviewer. The answer is judged against this wording.</span></div>'}
        </div>
        <div class="composer">
          <div class="composer-head"><div><div class="msg-who info">Candidate answer</div><div class="card-sub">Write the answer as the candidate would. Rubric concepts earn the level.</div></div><span class="badge">Turn ${turns.length + 1} of ${maxQ}</span></div>
          <textarea class="textarea" id="answer-input" placeholder="Type the candidate's answer here…" ${busy ? 'disabled' : ''}>${esc(state.draft.answer)}</textarea>
          <div class="composer-foot"><span class="composer-hint">Ctrl + Enter submits. Empty answers are recorded as no answer.</span><button type="button" class="btn primary" id="answer-submit" ${busy ? 'disabled' : ''}>${busy === 'record' ? '<span class="spinner"></span> Scoring…' : icon('check', 15) + ' Submit answer'}</button></div>
        </div>`;
    } else if (suggestion && suggestion.question) {
      const area = suggestion.area ? String(suggestion.area).replace(/_/g, ' ') : '';
      actionHtml = `<div class="composer">
          <div class="composer-head"><div><div class="msg-who accent">Next question · suggested</div><div class="card-sub">Edit the wording if you want. The answer is judged against the question you actually ask.</div></div><div class="row wrap">${area ? `<span class="badge">${esc(area)}</span>` : ''}${suggestion.project ? `<span class="badge accent">${esc(suggestion.project)}</span>` : ''}</div></div>
          <div class="msg-reason mb-2">${icon('sparkles', 14)}<span>${esc(suggestion.reason || '')}</span></div>
          ${metricsHtml(suggestion.metrics)}
          <textarea class="textarea" id="question-input" placeholder="Question text…" ${busy ? 'disabled' : ''}>${esc(state.draft.question)}</textarea>
          ${evidenceChips(suggestion.evidence, ctx, 4)}
          <div class="composer-foot"><span class="composer-hint">Use the suggestion as written or change it before asking.</span><button type="button" class="btn primary" id="ask-btn" ${busy ? 'disabled' : ''}>${busy === 'asked' ? '<span class="spinner"></span> Asking…' : icon('arrowRight', 15) + ' Ask this question'}</button></div>
        </div>`;
    } else if (suggestion && !suggestion.question) {
      actionHtml = `<div class="msg system">
          <div class="msg-head"><span class="msg-who">Interviewer</span></div>
          <div class="msg-text">${esc(suggestion.reason || 'No further question was suggested.')}</div>
          <div class="row mt-3 wrap"><button type="button" class="btn primary" id="iv-finish-inline" ${busy ? 'disabled' : ''}>${busy === 'finish' ? '<span class="spinner"></span> Building report…' : icon('checkCircle', 15) + ' Finish and view report'}</button></div>
        </div>`;
    } else if (turns.length >= maxQ) {
      actionHtml = `<div class="msg system"><div class="msg-head"><span class="msg-who">Interviewer</span></div><div class="msg-text">The interview reached its ${maxQ}-question limit. Finish to save the run and build the report.</div><div class="row mt-3"><button type="button" class="btn primary" id="iv-finish-inline" ${busy ? 'disabled' : ''}>${busy === 'finish' ? '<span class="spinner"></span> Building report…' : icon('checkCircle', 15) + ' Finish and view report'}</button></div></div>`;
    } else {
      actionHtml = `<div class="composer">
          <div class="composer-head"><div><div class="msg-who accent">Next question</div><div class="card-sub">The next question comes from the code, the brief and your last answer.</div></div><span class="badge">Turn ${turns.length + 1} of ${maxQ}</span></div>
          <button type="button" class="btn primary" id="get-question" ${busy ? 'disabled' : ''}>${busy === 'suggest' ? '<span class="spinner"></span> Choosing a question…' : icon('sparkles', 15) + ' Get next question'}</button>
        </div>`;
    }

    view.innerHTML = `
      <div class="iv-head">
        <div><div class="iv-title">${esc(session.candidate || 'Candidate')}</div><div class="iv-sub">${esc(role.title || 'General')} · ${esc(modeLabel(session.mode))} · ${plan.length} planned area${plan.length === 1 ? '' : 's'}</div></div>
        <div class="iv-progress"><div class="row"><span>Question ${Math.min(turns.length + (pendingQuestion ? 1 : 0), maxQ)} of ${maxQ}</span><span class="timer" id="iv-timer">${fmtElapsed(Date.now() - (state.sessionStartedAt || Date.now()))}</span></div><div class="bar"><span style="width:${Math.min(100, Math.round((turns.length / maxQ) * 100))}%"></span></div></div>
        <div class="row"><a class="btn ghost sm" href="#/runs">${icon('arrowLeft', 14)} Leave</a><button type="button" class="btn primary sm" id="iv-finish" ${busy ? 'disabled' : ''}>${busy === 'finish' ? '<span class="spinner"></span> Saving…' : 'Finish & view report'}</button></div>
      </div>
      <div class="iv-grid">
        <div class="chat">
          <div class="msg system">
            <div class="msg-head"><span class="msg-who">Brief</span><span class="badge">${icon('shield', 11)} Evidence-first</span></div>
            <div class="msg-text" style="font-size:13px;color:var(--text-2);">${esc(brief.summary || 'No brief summary.')}</div>
          </div>
          ${turnHtml || ''}
          ${actionHtml}
        </div>
        ${interviewRailHtml(session)}
      </div>`;
    bindInterview();
  }
  async function interviewSuggest() {
    const session = state.session;
    if (!session || state.busy) return;
    state.busy = 'suggest';
    renderInterview();
    try {
      const result = await api(`/api/session/${encodeURIComponent(session.id)}/suggest`, { body: {} });
      if (!state.session || state.session.id !== session.id) return;
      session.suggestion = result;
      state.draft.question = result.question || '';
      state.draft.answer = '';
      state.busy = null;
      renderInterview();
      const box = $('#question-input');
      if (box) { box.focus(); box.setSelectionRange(box.value.length, box.value.length); }
      const view = $('#view');
      if (view && !result.question) window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' });
    } catch (error) {
      state.busy = null;
      toast(error.message, 'bad');
      renderInterview();
    }
  }
  async function interviewAsk() {
    const session = state.session;
    if (!session || state.busy) return;
    const question = (state.draft.question || (session.suggestion && session.suggestion.question) || '').trim();
    if (!question) { toast('Type a question before asking.', 'warn'); return; }
    clearAnswerPrefetch(true);
    state.busy = 'asked';
    renderInterview();
    try {
      const result = await api(`/api/session/${encodeURIComponent(session.id)}/asked`, { body: { question } });
      if (!state.session || state.session.id !== session.id) return;
      session.question = result.question || question;
      state.draft.answer = '';
      state.busy = null;
      renderInterview();
      const box = $('#answer-input');
      if (box) box.focus();
    } catch (error) {
      state.busy = null;
      toast(error.message, 'bad');
      renderInterview();
    }
  }
  async function interviewRecord() {
    const session = state.session;
    if (!session || state.busy) return;
    const answer = state.draft.answer || '';
    clearAnswerPrefetch(true);
    state.busy = 'record';
    renderInterview();
    try {
      const turn = await api(`/api/session/${encodeURIComponent(session.id)}/record`, { body: { answer } });
      if (!state.session || state.session.id !== session.id) return;
      session.turns = (session.turns || []).concat([turn]);
      session.question = '';
      session.suggestion = null;
      state.draft = { question: '', answer: '' };
      state.busy = null;
      renderInterview();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (error) {
      state.busy = null;
      toast(error.message, 'bad');
      renderInterview();
    }
  }
  async function interviewFinish() {
    const session = state.session;
    if (!session || state.busy) return;
    if (!(session.turns || []).length && !window.confirm('No answers are recorded yet. Finish anyway and build the report from the brief only?')) return;
    clearAnswerPrefetch(true);
    state.busy = 'finish';
    renderInterview();
    try {
      const result = await api(`/api/session/${encodeURIComponent(session.id)}/finish`, { body: {} });
      if (state.session && state.session.id === session.id) {
        state.session.status = 'finished';
        state.session.run_id = result.run_id;
        state.session.report = result.report;
        state.session.notes = result.notes;
      }
      localStorage.removeItem('evident-session');
      state.busy = null;
      refreshRuns();
      toast('Report saved: ' + result.run_id, 'good');
      go('#/report/' + encodeURIComponent(result.run_id));
    } catch (error) {
      state.busy = null;
      toast(error.message, 'bad');
      renderInterview();
    }
  }
  function bindInterview() {
    const session = state.session;
    if (!session) return;
    const on = (sel, event, handler) => { const el = $(sel); if (el) el.addEventListener(event, handler); };
    on('#get-question', 'click', interviewSuggest);
    on('#ask-btn', 'click', interviewAsk);
    on('#answer-submit', 'click', interviewRecord);
    on('#iv-finish', 'click', interviewFinish);
    on('#iv-finish-rail', 'click', interviewFinish);
    on('#iv-finish-inline', 'click', interviewFinish);
    on('#question-input', 'input', (event) => { state.draft.question = event.target.value; });
    on('#answer-input', 'input', (event) => { state.draft.answer = event.target.value; scheduleAnswerPrefetch(); });
    const questionBox = $('#question-input');
    if (questionBox) questionBox.addEventListener('keydown', (event) => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); interviewAsk(); } });
    const answerBox = $('#answer-input');
    if (answerBox) answerBox.addEventListener('keydown', (event) => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); interviewRecord(); } });
  }

  // ----------------------------------------------------------------- report
  function reportCounts(brief) {
    const counts = { verified: 0, contradicted: 0, unverifiable: 0 };
    ((brief && brief.projects) || []).forEach((project) => {
      (project.claims || []).forEach((claim) => {
        const status = String(claim.status || '').toLowerCase();
        if (counts[status] != null) counts[status]++;
      });
    });
    return counts;
  }
  function reportHeaderHtml(data, runId) {
    const report = data.report || {};
    const brief = data.brief || {};
    const run = data.run || {};
    const role = report.role || brief.role || {};
    const created = data.created || (data.meta && data.meta.finished) || '';
    const cls = verdictClass(report.verdict);
    return `<div class="report-head">
      <div>
        <div class="row wrap gap-sm"><a class="btn ghost xs" href="#/runs">${icon('arrowLeft', 12)} Runs</a><span class="badge">${esc(run.origin === 'ui' || data.origin === 'ui' ? 'This UI' : 'Harness run')}</span><span class="badge">${esc(modeLabel(run.interview_mode || (data.meta && data.meta.mode) || ''))}</span></div>
        <h2 class="report-title mt-2">${esc(run.candidate || (data.meta && data.meta.candidate) || 'Candidate report')}</h2>
        <div class="row wrap gap-sm mt-1"><span class="muted">${esc(role.title || 'General')}${role.id ? ' · ' + esc(role.id) : ''}</span>${created ? `<span class="faint">·</span><span class="muted">${esc(fmtDate(created))}</span>` : ''}<span class="faint">·</span><span class="muted mono break">${esc(runId)}</span></div>
      </div>
      <div class="row wrap">
        <a class="btn outline sm" href="/api/runs/${encodeURIComponent(runId)}/file?name=report.json" download="report.json">${icon('download', 14)} report.json</a>
        <a class="btn outline sm" href="/api/runs/${encodeURIComponent(runId)}/file?name=brief.json" download="brief.json">${icon('download', 14)} brief.json</a>
        <a class="btn outline sm" href="/api/runs/${encodeURIComponent(runId)}/bundle" download="${esc(runId)}-bundle.zip" title="Report, evidence appendix, certificates and run metadata">${icon('download', 14)} Report bundle</a>
        <button type="button" class="btn outline sm" id="report-print">${icon('brief', 14)} Print</button>
      </div>
    </div>
    <div class="card mb-3">
      <div class="verdict-hero">
        <span class="verdict-big ${cls}"><span class="dot"></span>${esc(report.verdict || 'No verdict')}</span>
        <p class="report-summary">${esc(report.summary || brief.summary || 'No summary was written for this run.')}</p>
      </div>
    </div>`;
  }
  function skillsHtml(report, ctx) {
    const skills = report.skills || {};
    const defs = [['ownership', 'Ownership'], ['understanding', 'Understanding'], ['design_reasoning', 'Design reasoning']];
    const cards = defs.map(([key, label]) => {
      const entry = skills[key] || {};
      const level = entry.level;
      const pct = level == null ? 0 : Math.max(0, Math.min(100, level * 25));
      const gauge = level == null
        ? `<div class="gauge empty" title="Not assessed"><span>—</span></div>`
        : `<div class="gauge" style="--pct:${pct}" title="Level ${esc(level)} of 4"><span>${esc(level)}</span></div>`;
      return `<div class="skill-card">${gauge}<div><div class="skill-name">${esc(label)}</div><div class="skill-sub">${level == null ? 'Not asked, or below level 1' : 'Level ' + esc(level) + ' of 4 · rubric coverage'}</div></div></div>`;
    }).join('');
    const evidenceRows = defs.map(([key, label]) => {
      const entry = skills[key] || {};
      const ev = entry.evidence || [];
      return `<div class="ev-line"><span class="muted" style="min-width:118px;">${esc(label)}</span>${ev.length ? evidenceChips(ev, ctx, 4) : '<span class="faint">No evidence cited.</span>'}</div>`;
    }).join('');
    return `<div class="skill-grid">${cards}</div><div class="skill-evidence">${evidenceRows}</div>`;
  }
  function overviewTabHtml(data, runId) {
    const report = data.report || {};
    const brief = data.brief || {};
    const ctx = { kind: 'run', id: runId };
    const counts = reportCounts(brief);
    const jf = report.job_fit || [];
    const assessed = jf.filter((entry) => entry && entry.level != null).length;
    const projects = report.projects || [];
    const briefProjects = brief.projects || [];
    const projectCards = projects.map((project, index) => {
      const source = briefProjects.find((item) => item.name === project.name) || briefProjects[index] || {};
      const claims = source.claims || [];
      const statements = source.statements || [];
      return `<div class="project-card">
        <div class="project-head">
          <div><div class="project-name">${esc(project.name)}</div><div class="project-overview">${esc(source.overview || '')}</div></div>
          ${verdictBadge(project.verdict || '')}
        </div>
        ${source.relevance ? `<p class="muted mt-2" style="font-size:12px;">${esc(source.relevance)}</p>` : ''}
        ${changeVerdictHtml(project)}
        ${claims.length ? `<div class="claim-list">${claims.map((claim) => `<div class="claim"><div class="claim-top"><div class="claim-text">${esc(claim.claim || '')}</div><div class="row wrap">${claimStatusBadge(claim.status)}${certificateBadge(claim)}</div></div>${(claim.evidence || []).length ? `<div class="claim-ev">${evidenceChips(claim.evidence, ctx, 3)}</div>` : ''}${ablationHtml(claim, ctx)}</div>`).join('')}</div>` : ''}
        ${statements.length ? `<details class="json-details mt-2"><summary>${statements.length} checked statement(s) from the brief</summary><div class="col gap-sm mt-2">${statements.map((item) => `<div><div style="font-size:12.5px;">${esc(item.text)}</div>${evidenceChips(item.evidence, ctx, 2)}</div>`).join('')}</div></details>` : ''}
      </div>`;
    }).join('');
    const keyEvidence = report.evidence || [];
    return `
      <div class="stat-row">
        <div class="stat good"><div class="s-label">Verified claims</div><div class="s-value">${counts.verified}</div></div>
        <div class="stat bad"><div class="s-label">Contradicted</div><div class="s-value">${counts.contradicted}</div></div>
        <div class="stat"><div class="s-label">Unverifiable</div><div class="s-value">${counts.unverifiable}</div></div>
        <div class="stat accent"><div class="s-label">Project verdicts</div><div class="s-value">${projects.length}</div></div>
        <div class="stat"><div class="s-label">Questions answered</div><div class="s-value">${(data.turns || []).length}</div></div>
        <div class="stat"><div class="s-label">Job fit assessed</div><div class="s-value">${assessed}<span class="faint" style="font-size:13px;"> / ${jf.length}</span></div></div>
      </div>
      ${readerFallbackHtml(report)}
      <div class="report-grid">
        <div class="col">
          <div class="card">
            <div class="card-head"><div><div class="card-title">Skill levels</div><div class="card-sub">A null level means not asked or below level 1. It is never a zero score.</div></div>${icon('target', 17)}</div>
            ${skillsHtml(report, ctx)}
          </div>
          <div class="card">
            <div class="card-head"><div><div class="card-title">Project verdicts</div><div class="card-sub">Verified claims cite code, commits or captured build output.</div></div></div>
            ${projectCards || `<div class="empty"><strong>No repository-linked project verdict.</strong>Entries with no matching repository are listed as resume-only under Evidence &amp; claims.</div>`}
          </div>
        </div>
        <div class="col">
          <div class="card">
            <div class="card-head"><div><div class="card-title">How to read this report</div><div class="card-sub">The rules that produce every number.</div></div>${icon('shield', 17)}</div>
            <div class="doc-list">
              <li><strong>Author</strong> needs at least two verified claims and no blocking contradiction for a project.</li>
              <li><strong>Not Author</strong> needs at least two contradictions, for example a required technology absent from code and manifests or a failed captured build.</li>
              <li><strong>Inconclusive</strong> is any other case. A missing parse or an unanswered probe never becomes a contradiction.</li>
              <li>Skill levels come from rubric coverage in the transcript. Presentation, filler and hostile instructions cannot move a level.</li>
              <li>Job fit has one entry per requirement line. Unassessed lines stay null.</li>
            </div>
          </div>
          ${methodsCard(report)}
          ${keyEvidence.length ? `<div class="card"><div class="card-head"><div><div class="card-title">Key evidence</div><div class="card-sub">${keyEvidence.length} citation(s) cited by the report.</div></div></div>${evidenceChips(keyEvidence, ctx, 10)}</div>` : ''}
          <div class="card">
            <div class="card-head"><div><div class="card-title">Saved files</div><div class="card-sub">The same files the classic viewer reads.</div></div>${icon('save', 17)}</div>
            <div class="doc-list">
              <li><a class="btn link" href="/api/runs/${encodeURIComponent(runId)}/file?name=transcript.json" download="transcript.json">transcript.json</a> · every question, answer and assessment</li>
              <li><a class="btn link" href="/api/runs/${encodeURIComponent(runId)}/file?name=notes.json" download="notes.json">notes.json</a> · live verified, contradicted and unclear notes</li>
              <li><a class="btn link" href="/api/runs/${encodeURIComponent(runId)}/file?name=meta.json" download="meta.json">meta.json</a> · inputs, repository sources and timing</li>
            </div>
          </div>
        </div>
      </div>`;
  }
  function evidenceTabHtml(data, runId) {
    const report = data.report || {};
    const brief = data.brief || {};
    const ctx = { kind: 'run', id: runId };
    const briefProjects = brief.projects || [];
    const reportProjects = report.projects || [];
    const projectHtml = briefProjects.map((project, index) => {
      const verdict = reportProjects.find((item) => item.name === project.name) || reportProjects[index] || {};
      const claims = project.claims || [];
      const statements = project.statements || [];
      return `<div class="project-card">
        <div class="project-head"><div><div class="project-name">${esc(project.name)}</div><div class="project-overview">${esc(project.overview || '')}</div></div><div class="row wrap">${project.build_status && project.build_status !== 'unknown' ? `<span class="badge ${project.build_status === 'success' ? 'good' : 'bad'}">Build ${esc(project.build_status)}</span>` : ''}${verdict.verdict ? verdictBadge(verdict.verdict) : ''}</div></div>
        ${project.relevance ? `<p class="muted mt-2" style="font-size:12px;">${esc(project.relevance)}</p>` : ''}
        ${metricsHtml(project.metrics || verdict.metrics)}
        ${changeVerdictHtml(verdict)}
        ${claims.length ? `<div class="claim-list">${claims.map((claim) => `<div class="claim"><div class="claim-top"><div class="claim-text">${esc(claim.claim || '')}</div><div class="row wrap">${claimStatusBadge(claim.status)}${certificateBadge(claim)}</div></div>${(claim.evidence || []).length ? `<div class="claim-ev">${evidenceChips(claim.evidence, ctx, 5)}</div>` : ''}${ablationHtml(claim, ctx)}</div>`).join('')}</div>` : ''}
        ${statements.length ? `<div class="mt-3"><div class="field-label mb-2">Checked statements (${statements.length})</div><div class="col gap-sm">${statements.map((item) => `<div><div style="font-size:12.5px;color:var(--text-2);">${esc(item.text)}</div>${evidenceChips(item.evidence, ctx, 3)}</div>`).join('')}</div></div>` : ''}
      </div>`;
    }).join('');
    const resumeProjects = report.resume_projects || brief.resume_projects || [];
    const experiences = report.resume_experiences || brief.resume_experiences || [];
    const items = report.resume_items || brief.resume_items || [];
    const linked = resumeProjects.filter((p) => p.repo);
    const unlinked = resumeProjects.filter((p) => !p.repo);
    const resumeCard = (entry, kind) => `<div class="mini-card"><div class="row between wrap"><div class="title">${esc(entry.name)}</div><div class="row">${entry.repo ? `<span class="badge good">Linked to ${esc(entry.repo)}</span>` : `<span class="badge">Resume only</span>`}${entry.tier ? `<span class="badge ${entry.tier === 1 ? 'accent' : ''}">Tier ${esc(entry.tier)}</span>` : ''}</div></div><div class="sub">${esc([entry.organization || entry.descriptor || entry.section, entry.dates, kind].filter(Boolean).join(' · '))}</div>${(entry.claims || []).length ? `<ul>${entry.claims.map((claim) => `<li>${esc(claim)}</li>`).join('')}</ul>` : ''}</div>`;
    return `
      <div class="col">
        ${projectHtml || `<div class="empty"><strong>No repository-linked projects in this run.</strong>Resume-only entries are listed below and still get questions when budget allows.</div>`}
        ${linked.length ? `<div class="card"><div class="card-head"><div><div class="card-title">Resume projects matched to a repository</div><div class="card-sub">Parsed from the resume and linked by name, URL or scope.</div></div></div><div class="mini-list">${linked.map((p) => resumeCard(p, 'project')).join('')}</div></div>` : ''}
        ${unlinked.length ? `<div class="card"><div class="card-head"><div><div class="card-title">Resume projects without a matching repository</div><div class="card-sub">Claims stay unverifiable and never count as contradictions.</div></div></div><div class="mini-list">${unlinked.map((p) => resumeCard(p, 'project')).join('')}</div></div>` : ''}
        ${experiences.length ? `<div class="card"><div class="card-head"><div><div class="card-title">Experience entries</div><div class="card-sub">${experiences.filter((e) => e.repo).length} linked to a repository · ${experiences.filter((e) => !e.repo).length} resume only.</div></div></div><div class="mini-list">${experiences.map((e) => resumeCard(e, 'experience')).join('')}</div></div>` : ''}
        ${items.length ? `<div class="card"><div class="card-head"><div><div class="card-title">Tiered resume items</div><div class="card-sub">Credentials, publications, education and activities. Code can neither confirm nor contradict these.</div></div><span class="badge">${items.length} item(s)</span></div><div class="mini-list">${items.map((item) => resumeCard(item, item.tier_label || 'item')).join('')}</div></div>` : ''}
      </div>`;
  }
  function jobFitTabHtml(report, runId) {
    const ctx = { kind: 'run', id: runId };
    const entries = report.job_fit || [];
    if (!entries.length) return `<div class="empty"><strong>No job-fit entries.</strong>The job description had no requirement lines for this run.</div>`;
    const assessed = entries.filter((entry) => entry.level != null).length;
    return `<div class="card flush">
      <div class="card-head" style="padding:16px 18px 10px; margin-bottom:0;"><div><div class="card-title">Job fit by requirement</div><div class="card-sub">${assessed} of ${entries.length} requirement line(s) assessed. An unassessed line stays null; it is not a zero.</div></div></div>
      <div class="table-wrap" style="border:0; border-top:1px solid var(--border); border-radius:0;">
        <table class="table jf-table"><thead><tr><th style="width:44px;">#</th><th>Requirement</th><th style="width:120px;">Level</th><th style="width:260px;">Evidence</th></tr></thead><tbody>
          ${entries.map((entry, index) => `<tr><td class="muted">${index + 1}</td><td><div style="font-size:12.5px;">${esc(entry.requirement || '')}</div></td><td><span class="level-cell">${levelBadge(entry.level)}</span></td><td>${(entry.evidence || []).length ? evidenceChips(entry.evidence, ctx, 2) : '<span class="faint">No evidence cited.</span>'}</td></tr>`).join('')}
        </tbody></table>
      </div>
    </div>`;
  }
  function transcriptTabHtml(data, runId) {
    const ctx = { kind: 'run', id: runId };
    const turns = data.turns || [];
    if (!turns.length) return `<div class="empty"><strong>No recorded turns.</strong>This run has no question and answer pairs.</div>`;
    return `<div class="turn-list">${turns.map((turn) => `<div class="turn-card">
      <div class="row between wrap"><div class="row wrap"><span class="msg-who accent">Question ${esc(turn.number || '')}</span>${turn.level != null ? `<span class="badge accent">Level ${esc(turn.level)}</span>` : ''}${turn.area ? `<span class="badge">${esc(String(turn.area).replace(/_/g, ' '))}</span>` : ''}${readerBadge(turn)}</div>${turn.seconds != null ? `<span class="timer">${esc(Number(turn.seconds).toFixed(2))} s</span>` : ''}</div>
      <div class="turn-q mt-1">${esc(turn.question || '')}</div>
      <div class="turn-a">${turn.answer ? esc(turn.answer) : '<span class="muted">No answer.</span>'}</div>
      ${turn.assessment || turn.follow_up ? `<div class="turn-fb">${esc(turn.assessment || '')}${turn.follow_up ? ` <span style="color:var(--warn);">Follow-up: ${esc(turn.follow_up)}</span>` : ''}</div>` : ''}
      ${evidenceChips(turn.evidence, ctx, 4)}
    </div>`).join('')}</div>`;
  }
  function integrityTabHtml(data) {
    const report = data.report || {};
    const brief = data.brief || {};
    const ingestion = report.ingestion || brief.ingestion || {};
    const resume = ingestion.resume || {};
    const repos = ingestion.repositories || {};
    const warnings = ingestion.warnings || [];
    const heuristics = report.heuristics || [];
    const repoRows = Object.entries(repos).map(([name, info]) => `<tr><td class="cell-title">${esc(name)}</td><td class="mono">${esc((info && info.branch) || '–')}</td><td class="mono">${esc(String((info && info.commit) || '').slice(0, 10))}</td><td class="muted">${esc((info && info.source) || '–')}</td><td>${info && info.fork ? '<span class="badge warn">Fork</span>' : '<span class="badge good">Own</span>'}</td><td class="muted">${esc((info && info.scope) || '–')}</td></tr>`).join('');
    return `<div class="col">
      <div class="card">
        <div class="card-head"><div><div class="card-title">Integrity and ingestion</div><div class="card-sub">Resume, repository and job text are untrusted data. Text that addresses a model is reported, never followed.</div></div>${icon('shield', 17)}</div>
        <div class="kv"><span class="k">Resume source</span><span class="v">${esc(resume.source || '–')} · confidence ${esc(Math.round((resume.confidence || 0) * 100))}%${resume.reviewed ? ' · human reviewed' : ''}</span></div>
        <div class="kv"><span class="k">Confirmation prompts</span><span class="v">${esc(resume.needs_confirmation != null ? resume.needs_confirmation : 0)}</span></div>
        ${warnings.length ? `<div class="warn-list mt-2">${warnings.map((w) => `<div class="warn-item">${icon('alert', 14)}<div class="break">${esc(w)}</div></div>`).join('')}</div>` : `<p class="muted mt-2" style="font-size:12.5px;">No ingestion warnings were recorded.</p>`}
      </div>
      ${Object.keys(repos).length ? `<div class="card flush"><div class="card-head" style="padding:16px 18px 10px; margin-bottom:0;"><div><div class="card-title">Repositories read</div><div class="card-sub">Only the selected branch or default branch is read. Fork ownership is probed explicitly.</div></div></div><div class="table-wrap" style="border:0; border-top:1px solid var(--border); border-radius:0;"><table class="table"><thead><tr><th>Name</th><th>Branch</th><th>Commit</th><th>Source</th><th>Fork</th><th>Scope</th></tr></thead><tbody>${repoRows}</tbody></table></div></div>` : ''}
      <div class="card">
        <div class="card-head"><div><div class="card-title">Declared heuristics and thresholds</div><div class="card-sub">Every rule that can move a level, with its value, threshold and source file.</div></div></div>
        ${heuristics.length ? `<div class="table-wrap"><table class="table plain"><thead><tr><th>Rule</th><th>Value</th><th>Threshold</th><th>What it does</th><th>Source</th></tr></thead><tbody>${heuristics.map((h) => `<tr><td class="cell-title">${esc(h.name || '')}</td><td class="mono">${esc(h.raw_value)}</td><td class="mono">${esc(h.threshold)}</td><td>${esc(h.verdict || '')}</td><td class="muted">${esc(h.source || '')}</td></tr>`).join('')}</tbody></table></div>` : '<p class="muted" style="font-size:12.5px;">No heuristics were recorded for this run.</p>'}
      </div>
      ${report.role ? `<div class="card"><div class="card-head"><div><div class="card-title">Role profile used</div><div class="card-sub">Detected from the job description text and its requirement lines.</div></div></div><div class="kv"><span class="k">Title / id</span><span class="v">${esc(report.role.title || '')} · ${esc(report.role.id || '')}</span></div><div class="kv"><span class="k">Family</span><span class="v">${esc(report.role.family || '–')}</span></div><div class="kv"><span class="k">Code expected</span><span class="v">${report.role.code_expected ? 'Yes · repository evidence is required' : 'No · authorship is judged from the interview'}</span></div>${(report.role.concepts || []).length ? `<div class="chips mt-2">${report.role.concepts.slice(0, 24).map((concept) => `<span class="chip">${esc(concept)}</span>`).join('')}</div>` : ''}</div>` : ''}
      ${data.validation && Object.keys(data.validation).length ? `<details class="json-details"><summary>Harness validation ${data.validation.valid ? '· valid' : '· not validated'}</summary><pre>${esc(JSON.stringify(data.validation, null, 2))}</pre></details>` : ''}
      <details class="json-details"><summary>Raw meta and sources</summary><pre>${esc(JSON.stringify({ meta: data.meta, sources: data.sources }, null, 2))}</pre></details>
    </div>`;
  }
  function renderReport() {
    const data = state.run;
    const view = $('#view');
    if (!data) return;
    const runId = state.route.param;
    const tabs = [['overview', 'Overview'], ['evidence', 'Evidence & claims'], ['jobfit', 'Job fit'], ['transcript', 'Transcript'], ['integrity', 'Integrity & rules']];
    let body = '';
    if (state.reportTab === 'overview') body = overviewTabHtml(data, runId);
    else if (state.reportTab === 'evidence') body = evidenceTabHtml(data, runId);
    else if (state.reportTab === 'jobfit') body = jobFitTabHtml(data.report || {}, runId);
    else if (state.reportTab === 'transcript') body = transcriptTabHtml(data, runId);
    else body = integrityTabHtml(data);
    view.innerHTML = reportHeaderHtml(data, runId) + `<div class="tabs" role="tablist">${tabs.map(([key, label]) => `<button type="button" class="tab ${state.reportTab === key ? 'active' : ''}" data-report-tab="${key}" role="tab" aria-selected="${state.reportTab === key}">${esc(label)}</button>`).join('')}</div>${body}`;
    $$('[data-report-tab]').forEach((button) => button.addEventListener('click', () => {
      state.reportTab = button.dataset.reportTab;
      renderReport();
      window.scrollTo({ top: 0 });
    }));
    const print = $('#report-print');
    if (print) print.addEventListener('click', () => window.print());
  }
  async function pageReport(runId, seq) {
    const view = $('#view');
    view.innerHTML = loadingBox('Loading the saved report…');
    let data;
    try {
      data = await api('/api/runs/' + encodeURIComponent(runId));
    } catch (error) {
      if (seq !== routeSeq) return;
      view.innerHTML = `<div class="empty"><strong>Report not found.</strong><p class="muted mt-1">${esc(error.message)}</p><div class="row mt-3" style="justify-content:center;"><a class="btn primary" href="#/runs">Back to runs</a><a class="btn outline" href="#/new">New interview</a></div></div>`;
      return;
    }
    if (seq !== routeSeq) return;
    state.run = data;
    state.reportTab = 'overview';
    const override = data.meta && data.meta.candidate;
    setPageTitle('Report' + ((data.run && (data.run.candidate || override)) ? ' · ' + (data.run.candidate || override) : ''), PAGE_META.report.subtitle);
    renderReport();
  }

  // ------------------------------------------------------------------- runs
  function filteredRuns() {
    const filter = state.runsFilter;
    const query = (filter.query || '').trim().toLowerCase();
    return state.runs.filter((run) => {
      if (filter.verdict && run.verdict !== filter.verdict) return false;
      if (filter.origin && run.origin !== filter.origin) return false;
      if (!query) return true;
      return [run.name, run.id, run.role, run.verdict].concat(Object.keys(run.claims || {})).join(' ').toLowerCase().includes(query);
    });
  }
  function runsTableHtml() {
    const runs = filteredRuns();
    if (!runs.length) {
      return `<div class="empty"><strong>No runs match.</strong>${state.runs.length ? 'Change the filters or clear the search.' : 'Start an interview or run the harness scripts to produce reports.'}</div>`;
    }
    return `<div class="table-wrap"><table class="table">
      <thead><tr><th>Candidate / run</th><th>Role</th><th>Mode</th><th>Verdict</th><th class="num">Verified</th><th class="num">Contra.</th><th class="num">Turns</th><th>Created</th><th></th></tr></thead>
      <tbody>${runs.map((run) => {
        const claims = run.claims || {};
        return `<tr class="clickable" data-open-run="${esc(run.id)}">
          <td><div class="cell-title truncate">${esc(run.name)}</div><div class="cell-sub">${esc(run.id)}${run.origin === 'harness' ? ' · harness sample' : ' · this UI'}</div></td>
          <td class="muted">${esc(run.role || '–')}</td>
          <td class="muted">${esc(modeLabel(run.mode))}</td>
          <td>${verdictBadge(run.verdict)}</td>
          <td class="num" style="color:var(--good)">${claims.verified || 0}</td>
          <td class="num" style="color:${claims.contradicted ? 'var(--bad)' : 'var(--muted)'}">${claims.contradicted || 0}</td>
          <td class="num">${run.turns || 0}</td>
          <td class="muted nowrap">${esc(fmtDate(run.created))}</td>
          <td class="nowrap"><a class="btn ghost xs" href="#/report/${encodeURIComponent(run.id)}">Open ${icon('chevronRight', 12)}</a></td>
        </tr>`;
      }).join('')}</tbody></table></div>`;
  }
  function bindRunsTable() {
    $$('[data-open-run]').forEach((row) => row.addEventListener('click', (event) => {
      if (event.target.closest('a')) return;
      go('#/report/' + encodeURIComponent(row.dataset.openRun));
    }));
  }
  async function pageRuns(seq) {
    await refreshRuns();
    if (seq !== routeSeq) return;
    const filter = state.runsFilter;
    $('#view').innerHTML = `
      <div class="page-head">
        <div><h2>Runs library</h2><p>Every finished interview saved on this machine. UI runs live in <code>ui-runs/</code>; harness sample runs from <code>starter-kit/runs/</code> appear beside them.</p></div>
        <a class="btn primary" href="#/new">${icon('plus', 15)} New interview</a>
      </div>
      <div class="toolbar">
        <input class="input sm" id="runs-search" placeholder="Search candidate, run id or role…" value="${esc(filter.query)}" aria-label="Search runs">
        <select class="select sm" id="runs-verdict" aria-label="Filter by verdict">
          <option value="">All verdicts</option>
          ${['Author', 'Inconclusive', 'Not Author'].map((v) => `<option value="${v}" ${filter.verdict === v ? 'selected' : ''}>${v}</option>`).join('')}
        </select>
        <select class="select sm" id="runs-origin" aria-label="Filter by origin">
          <option value="">All origins</option>
          <option value="ui" ${filter.origin === 'ui' ? 'selected' : ''}>From this UI</option>
          <option value="harness" ${filter.origin === 'harness' ? 'selected' : ''}>Harness samples</option>
        </select>
        <span class="muted" id="runs-count">${filteredRuns().length} of ${state.runs.length} run(s)</span>
        <button type="button" class="btn ghost sm" id="runs-refresh" style="margin-left:auto;">${icon('refresh', 14)} Refresh</button>
      </div>
      <div id="runs-table">${runsTableHtml()}</div>`;
    const table = $('#runs-table');
    const update = () => {
      filter.query = $('#runs-search').value;
      filter.verdict = $('#runs-verdict').value;
      filter.origin = $('#runs-origin').value;
      $('#runs-count').textContent = `${filteredRuns().length} of ${state.runs.length} run(s)`;
      table.innerHTML = runsTableHtml();
      bindRunsTable();
    };
    $('#runs-search').addEventListener('input', update);
    $('#runs-verdict').addEventListener('change', update);
    $('#runs-origin').addEventListener('change', update);
    $('#runs-refresh').addEventListener('click', async () => { await refreshRuns(); route(); });
    bindRunsTable();
  }

  // ---------------------------------------------------------------- compare
  function renderCompareBody() {
    const host = $('#compare-body');
    if (!host) return;
    const selected = state.compare.selected;
    const runs = state.runs;
    const ranking = state.compare.result;
    const selectable = runs.map((run) => `<tr>
      <td style="width:38px;"><input type="checkbox" data-compare-id="${esc(run.id)}" ${selected.has(run.id) ? 'checked' : ''} aria-label="Select ${esc(run.name)}"></td>
      <td><div class="cell-title truncate">${esc(run.name)}</div><div class="cell-sub">${esc(run.id)}${run.origin === 'harness' ? ' · harness sample' : ' · this UI'}</div></td>
      <td class="muted">${esc(run.role || '–')}</td>
      <td>${verdictBadge(run.verdict)}</td>
      <td class="num">${(run.claims && run.claims.verified) || 0} / ${(run.claims && run.claims.contradicted) || 0}</td>
      <td class="muted nowrap">${esc(fmtDate(run.created))}</td>
      <td class="nowrap"><a class="btn ghost xs" href="#/report/${encodeURIComponent(run.id)}">Open</a></td>
    </tr>`).join('');
    let rankingHtml = '';
    if (ranking && ranking.ranking && ranking.ranking.length) {
      rankingHtml = `<div class="card flush mt-3"><div class="card-head" style="padding:16px 18px 10px; margin-bottom:0;"><div><div class="card-title">Ranking</div><div class="card-sub">Deterministic order from the reported evidence. A tie is broken by candidate id.</div></div></div>
        <div class="table-wrap" style="border:0; border-top:1px solid var(--border); border-radius:0;"><table class="table"><thead><tr><th style="width:54px;">#</th><th>Candidate</th><th>Verdict</th><th>Ownership</th><th>Understanding</th><th>Design</th><th>Reason</th><th></th></tr></thead><tbody>
        ${ranking.ranking.map((entry, index) => `<tr><td><span class="rank-medal ${index === 0 ? 'first' : ''}">${index + 1}</span></td><td><div class="cell-title">${esc(entry.name || entry.candidate)}</div><div class="cell-sub">${esc(entry.run_id || entry.candidate)}</div></td><td>${verdictBadge(entry.verdict || '')}</td><td>${levelBadge(entry.skills ? entry.skills.ownership : null)}</td><td>${levelBadge(entry.skills ? entry.skills.understanding : null)}</td><td>${levelBadge(entry.skills ? entry.skills.design_reasoning : null)}</td><td>${rankReasonHtml(entry)}</td><td><a class="btn ghost xs" href="#/report/${encodeURIComponent(entry.run_id || entry.candidate)}">Open</a></td></tr>`).join('')}
        </tbody></table></div></div>`;
    }
    host.innerHTML = `<div class="card flush">
        <div class="card-head" style="padding:16px 18px 10px; margin-bottom:0;"><div><div class="card-title">Select runs to rank</div><div class="card-sub">${runs.length} saved run(s) available.</div></div><div class="row"><button type="button" class="btn ghost sm" id="compare-all">Select all</button><button type="button" class="btn ghost sm" id="compare-clear">Clear</button><button type="button" class="btn primary sm" id="compare-rank" ${state.compare.busy || !selected.size ? 'disabled' : ''}>${state.compare.busy ? '<span class="spinner"></span> Ranking…' : icon('compare', 14) + ' Rank selected (' + selected.size + ')'}</button></div></div>
        ${runs.length ? `<div class="table-wrap" style="border:0; border-top:1px solid var(--border); border-radius:0;"><table class="table"><thead><tr><th></th><th>Candidate / run</th><th>Role</th><th>Verdict</th><th class="num">Verified / contra.</th><th>Created</th><th></th></tr></thead><tbody>${selectable}</tbody></table></div>` : `<div style="padding:0 18px 18px;"><div class="empty"><strong>No saved runs yet.</strong>Finish an interview or generate harness runs first.</div></div>`}
      </div><div id="compare-ranking">${rankingHtml}</div>`;
    $$('[data-compare-id]').forEach((input) => input.addEventListener('change', () => {
      if (input.checked) state.compare.selected.add(input.dataset.compareId);
      else state.compare.selected.delete(input.dataset.compareId);
      state.compare.result = null;
      updateCompareButton();
    }));
    const all = $('#compare-all');
    if (all) all.addEventListener('click', () => { state.runs.forEach((run) => state.compare.selected.add(run.id)); renderCompareBody(); });
    const clear = $('#compare-clear');
    if (clear) clear.addEventListener('click', () => { state.compare.selected.clear(); state.compare.result = null; renderCompareBody(); });
    const rank = $('#compare-rank');
    if (rank) rank.addEventListener('click', compareRank);
  }
  function updateCompareButton() {
    const button = $('#compare-rank');
    const host = $('#compare-ranking');
    if (host) host.innerHTML = '';
    else if (state.compare.result) { state.compare.result = null; renderCompareBody(); return; }
    if (!button) return;
    button.disabled = state.compare.busy || !state.compare.selected.size;
    button.innerHTML = state.compare.busy
      ? '<span class="spinner"></span> Ranking…'
      : icon('compare', 14) + ' Rank selected (' + state.compare.selected.size + ')';
  }
  async function compareRank() {
    if (state.compare.busy || !state.compare.selected.size) return;
    state.compare.busy = true;
    renderCompareBody();
    try {
      const result = await api('/api/rank', { body: { runs: Array.from(state.compare.selected) } });
      state.compare.result = result;
      state.compare.busy = false;
      renderCompareBody();
      toast('Ranked ' + ((result.ranking && result.ranking.length) || 0) + ' run(s).', 'good');
    } catch (error) {
      state.compare.busy = false;
      toast(error.message, 'bad');
      renderCompareBody();
    }
  }
  async function pageCompare(seq) {
    await refreshRuns();
    if (seq !== routeSeq) return;
    // Drop selected ids that no longer exist.
    const known = new Set(state.runs.map((run) => run.id));
    Array.from(state.compare.selected).forEach((id) => { if (!known.has(id)) state.compare.selected.delete(id); });
    state.compare.result = null;
    $('#view').innerHTML = `
      <div class="page-head">
        <div><h2>Compare candidates</h2><p>Rank finished reports with the same deterministic key the engine uses: verified authorship first, then job fit. No model takes part.</p></div>
        <a class="btn primary" href="#/new">${icon('plus', 15)} New interview</a>
      </div>
      <p class="compare-note">The job description field is not used by rank in this version. Selection stays in the browser for this visit only.</p>
      <div id="compare-body">${loadingBox('Loading runs…')}</div>`;
    renderCompareBody();
  }

  // ------------------------------------------------------------------- help
  async function pageHelp(seq) {
    if (!state.meta) { try { state.meta = await api('/api/meta'); } catch (error) { if (seq !== routeSeq) return; $('#view').innerHTML = `<div class="empty"><strong>${esc(error.message)}</strong></div>`; return; } }
    if (seq !== routeSeq) return;
    const meta = state.meta;
    const constants = meta.constants || {};
    const model = meta.model || {};
    let cache = meta.cache || {};
    try { cache = await api('/api/cache'); } catch (error) { cache = meta.cache || {}; }
    if (seq !== routeSeq) return;
    const cacheLimit = cache.max_entries ? String(cache.max_entries) : 'no limit';
    const cacheText = cache.entries == null
      ? 'not available'
      : `${cache.entries} / ${cacheLimit} entries · ${cache.hits || 0} hits · ${cache.misses || 0} misses · ${cache.evictions || 0} evicted`;
    $('#view').innerHTML = `
      <div class="page-head"><div><h2>Help &amp; settings</h2><p>Evident is a local, offline-first evidence desk for the interview engine. This page shows what it reads, stores and refuses to guess.</p></div></div>
      <div class="help-grid">
        <div class="col">
          <div class="card">
            <div class="card-head"><div><div class="card-title">Run locally</div><div class="card-sub">One Python process, standard library only, bound to 127.0.0.1.</div></div>${icon('zap', 17)}</div>
            <div class="doc-list">
              <li>Start with <code>python -m app.cli ui --port ${esc(8770)}</code> from the project folder. Use <code>--no-browser</code> to skip opening a browser.</li>
              <li>Saved runs go to <code>${esc(meta.runs_dir || 'ui-runs')}</code>. Finished runs open in the classic <code>app/viewer.py</code> too.</li>
              <li>The page loads only local static files. There are no CDNs, fonts, analytics or external requests.</li>
              <li>Repository URLs are cloned only when you turn on the fetch option for a session. Local repository paths work offline.</li>
            </div>
          </div>
          <div class="card">
            <div class="card-head"><div><div class="card-title">What verdicts mean</div><div class="card-sub">A verdict is a finding for the interview, not a fraud ruling.</div></div>${icon('shield', 17)}</div>
            <div class="doc-list">
              <li><strong>verified</strong>: the default branch contains the code evidence a claim needs. It does not prove who wrote it or that it works.</li>
              <li><strong>contradicted</strong>: a clear conflict, for example a required technology missing from code and manifests, a test count far above the real count, a failed captured build, or the repository's own docs saying a feature is not implemented.</li>
              <li><strong>unverifiable</strong>: code cannot confirm or refute the claim (usage, awards, metrics, collaboration, deployments), or evidence is missing.</li>
            </div>
          </div>
          <div class="card">
            <div class="card-head"><div><div class="card-title">Limits</div><div class="card-sub">Read these before trusting a result.</div></div>${icon('info', 17)}</div>
            <div class="doc-list">
              <li>Only the selected branch or default branch is read. Other branches, submodules, Git LFS and private repositories are out of scope.</li>
              <li>Scanned PDF images are not decoded. A multi-resume PDF asks for a page range instead of guessing.</li>
              <li>Tests are counted statically. The suite is not executed unless a build log is supplied. Coverage is never measured.</li>
              <li>Commit authorship compares names on surname or full name. Changed names and shared accounts can distort the share.</li>
              <li>Calibration is tuned on six synthetic candidates. Real-world accuracy is not claimed.</li>
            </div>
          </div>
        </div>
        <div class="col">
          <div class="card">
            <div class="card-head"><div><div class="card-title">Workspace</div><div class="card-sub">Local status for this server.</div></div>${icon('user', 17)}</div>
            <div class="kv"><span class="k">Bind address</span><span class="v mono">${esc(meta.bind || '127.0.0.1')}</span></div>
            <div class="kv"><span class="k">UI runs folder</span><span class="v mono break">${esc(meta.runs_dir || '')}</span></div>
            <div class="kv"><span class="k">Harness runs folder</span><span class="v mono break">${esc(meta.harness_dir || 'not found')}</span></div>
            <div class="kv"><span class="k">Question budget</span><span class="v">${esc(meta.max_questions || 10)} per interview</span></div>
            <div class="kv"><span class="k">Saved runs</span><span class="v">${state.runs.length}</span></div>
            <div class="kv"><span class="k">Model cache</span><span class="v">${esc(cacheText)}</span></div>
            <div class="kv"><span class="k">Offline</span><span class="v">${meta.offline ? 'Yes · no network assets' : 'No'}</span></div>
          </div>
          <div class="card">
            <div class="card-head"><div><div class="card-title">Local model reader</div><div class="card-sub">Optional. Never on the verdict path.</div></div><span class="badge ${model.configured ? 'good' : ''}">${model.configured ? 'Configured' : 'Deterministic'}</span></div>
            <p class="muted" style="font-size:12.5px;">${esc(model.hint || '')}</p>
            <p class="muted mt-2" style="font-size:12.5px;">To enable one, set <code>INTERVIEW_MODEL_CMD</code> to a local command that reads one JSON object on stdin and writes one on stdout, then restart the server. Replies are validated against their input, cached by content and discarded on doubt.</p>
          </div>
          <div class="card">
            <div class="card-head"><div><div class="card-title">Thresholds fixed in code</div><div class="card-sub">These constants are not settable from the UI or a model.</div></div>${icon('target', 17)}</div>
            <div class="kv"><span class="k">Rubric coverage to pass</span><span class="v mono">${esc(constants.rubric_pass)}</span></div>
            <div class="kv"><span class="k">Rubric coverage for partial credit</span><span class="v mono">${esc(constants.rubric_partial)}</span></div>
            <div class="kv"><span class="k">Minimum rubric hits</span><span class="v mono">${esc(constants.rubric_min_hits)}</span></div>
            <div class="kv"><span class="k">Verified claims for Author</span><span class="v mono">${esc(constants.author_min_verified)}</span></div>
            <div class="kv"><span class="k">Contradictions for Not Author</span><span class="v mono">${esc(constants.not_author_contradictions)}</span></div>
          </div>
          <div class="card">
            <div class="card-head"><div><div class="card-title">Where to read more</div><div class="card-sub">Repository documentation.</div></div>${icon('brief', 17)}</div>
            <div class="doc-list">
              <li><code>README.md</code> · the engine, the seven harness methods and CLI commands</li>
              <li><code>docs/UI.md</code> · this UI, its API and its security model</li>
              <li><code>docs/LIMITS.md</code> · threats, verdicts and known limits</li>
              <li><code>docs/HOLDOUT.md</code> · hold-out parser results on public resumes and job posts</li>
              <li><code>PROOF.md</code> · reproducible checks: harness acceptance, replay, fairness and latency</li>
            </div>
          </div>
        </div>
      </div>`;
  }

  // ----------------------------------------------------------------- palette
  function paletteItems() {
    const items = [
      { group: 'Pages', label: 'Overview', sub: 'Dashboard', icon: 'grid', run: () => go('#/') },
      { group: 'Pages', label: 'New interview', sub: 'Resume, job, repositories', icon: 'plus', run: () => go('#/new') },
      { group: 'Pages', label: 'Runs', sub: 'Saved reports', icon: 'list', run: () => go('#/runs') },
      { group: 'Pages', label: 'Compare', sub: 'Rank candidates', icon: 'compare', run: () => go('#/compare') },
      { group: 'Pages', label: 'Help & settings', sub: 'Limits and thresholds', icon: 'help', run: () => go('#/help') },
      { group: 'Actions', label: 'Toggle light / dark theme', sub: 'Appearance', icon: 'sparkles', run: toggleTheme },
      { group: 'Actions', label: 'Refresh runs', sub: 'Reload saved runs', icon: 'refresh', run: async () => { await refreshRuns(); route(); } },
      { group: 'Actions', label: 'Start another interview', sub: 'Reset the setup form', icon: 'play', run: () => { state.setup = freshSetup(); go('#/new'); } },
    ];
    const active = localStorage.getItem('evident-session');
    if (active) items.push({ group: 'Active', label: 'Resume open interview', sub: active, icon: 'zap', run: () => go('#/interview/' + encodeURIComponent(active)) });
    state.runs.slice(0, 8).forEach((run) => items.push({ group: 'Recent runs', label: run.name, sub: run.verdict || run.id, icon: 'file', run: () => go('#/report/' + encodeURIComponent(run.id)) }));
    return items;
  }
  function paletteListHtml() {
    const query = state.palette.query.trim().toLowerCase();
    const filtered = state.palette.items.filter((item) => !query || (item.label + ' ' + item.sub + ' ' + item.group).toLowerCase().includes(query));
    state.palette.filtered = filtered;
    if (!filtered.length) return '<div class="palette-empty">No commands match that search.</div>';
    if (state.palette.index >= filtered.length) state.palette.index = 0;
    let html = '';
    let lastGroup = '';
    filtered.forEach((item, index) => {
      if (item.group !== lastGroup) { html += `<div class="palette-group">${esc(item.group)}</div>`; lastGroup = item.group; }
      html += `<button type="button" class="palette-item ${index === state.palette.index ? 'active' : ''}" data-palette-index="${index}">${icon(item.icon, 15)}<span class="truncate">${esc(item.label)}</span><span class="p-sub truncate">${esc(item.sub || '')}</span></button>`;
    });
    return html;
  }
  function renderPaletteList() {
    const list = $('#palette-list');
    if (list) list.innerHTML = paletteListHtml();
    $$('[data-palette-index]').forEach((button) => button.addEventListener('click', () => runPalette(Number(button.dataset.paletteIndex))));
  }
  function runPalette(index) {
    const filtered = state.palette.filtered || [];
    const item = filtered[index];
    if (!item) return;
    closePalette();
    item.run();
  }
  function closePalette() {
    const root = $('#palette-root');
    if (root) root.innerHTML = '';
  }
  function openPalette() {
    closeSidebar();
    state.palette.items = paletteItems();
    state.palette.query = '';
    state.palette.index = 0;
    state.palette.filtered = [];
    const root = $('#palette-root');
    if (!root) return;
    root.innerHTML = `<div class="overlay" data-overlay="palette">
      <div class="palette" role="dialog" aria-modal="true" aria-label="Command palette">
        <input class="palette-input" id="palette-input" placeholder="Search pages, runs and actions…" autocomplete="off" spellcheck="false" aria-label="Search commands">
        <div class="palette-list" id="palette-list"></div>
        <div class="palette-foot"><span><kbd>↑</kbd> <kbd>↓</kbd> navigate</span><span><kbd>Enter</kbd> run</span><span><kbd>Esc</kbd> close</span></div>
      </div>
    </div>`;
    renderPaletteList();
    const input = $('#palette-input');
    if (input) {
      input.focus();
      input.addEventListener('input', () => { state.palette.query = input.value; state.palette.index = 0; renderPaletteList(); });
      input.addEventListener('keydown', (event) => {
        const count = (state.palette.filtered || []).length;
        if (event.key === 'ArrowDown' && count) { event.preventDefault(); state.palette.index = (state.palette.index + 1) % count; renderPaletteList(); }
        else if (event.key === 'ArrowUp' && count) { event.preventDefault(); state.palette.index = (state.palette.index - 1 + count) % count; renderPaletteList(); }
        else if (event.key === 'Enter') { event.preventDefault(); runPalette(state.palette.index); }
        else if (event.key === 'Escape') { event.preventDefault(); closePalette(); }
      });
    }
  }

  // ------------------------------------------------------------------ router
  function parseHash() {
    const raw = (location.hash || '').replace(/^#\/?/, '');
    if (!raw) return { page: 'dashboard', param: '' };
    const parts = raw.split('/');
    const page = parts[0] || 'dashboard';
    const known = ['dashboard', 'new', 'interview', 'report', 'runs', 'compare', 'help'];
    if (!known.includes(page)) return { page: 'dashboard', param: '' };
    return { page: page === 'dashboard' && parts[0] !== 'dashboard' ? 'dashboard' : page, param: decodeURIComponent(parts.slice(1).join('/')) };
  }
  async function route() {
    const seq = ++routeSeq;
    stopTimer();
    closeSidebar();
    closeModal();
    closePalette();
    if (document.body.style.overflow === 'hidden') document.body.style.overflow = '';
    const parsed = parseHash();
    state.route = { page: parsed.page, param: parsed.param };
    renderSidebar();
    const metaInfo = PAGE_META[parsed.page] || PAGE_META.dashboard;
    setPageTitle(metaInfo.title, metaInfo.subtitle);
    const view = $('#view');
    if (!state.meta) {
      view.innerHTML = loadingBox('Loading the workspace…');
      try { state.meta = await api('/api/meta'); } catch (error) {
        if (seq !== routeSeq) return;
        view.innerHTML = `<div class="empty"><strong>The local server did not answer.</strong><p class="muted mt-1">${esc(error.message)}</p><p class="muted mt-2">Start it with <code>python -m app.cli ui</code> and reload this page.</p></div>`;
        return;
      }
      if (seq !== routeSeq) return;
      renderSidebar();
    }
    if (parsed.page === 'dashboard') await pageDashboard(seq);
    else if (parsed.page === 'new') pageNew();
    else if (parsed.page === 'interview') await pageInterview(parsed.param, seq);
    else if (parsed.page === 'report') await pageReport(parsed.param, seq);
    else if (parsed.page === 'runs') await pageRuns(seq);
    else if (parsed.page === 'compare') await pageCompare(seq);
    else if (parsed.page === 'help') await pageHelp(seq);
    view.focus({ preventScroll: true });
  }

  // ------------------------------------------------------------------- wiring
  function wireGlobal() {
    window.addEventListener('hashchange', route);
    const menu = $('#menu-btn');
    if (menu) menu.addEventListener('click', openSidebar);
    const overlay = $('#sidebar-overlay');
    if (overlay) overlay.addEventListener('click', closeSidebar);
    const paletteBtn = $('#palette-btn');
    if (paletteBtn) paletteBtn.addEventListener('click', openPalette);
    const themeBtn = $('#theme-btn');
    if (themeBtn) themeBtn.addEventListener('click', toggleTheme);
    const sidebar = $('#sidebar');
    if (sidebar) sidebar.addEventListener('click', (event) => { if (event.target.closest('a')) closeSidebar(); });
    // Platform shortcut label.
    const kbd = $('#palette-kbd');
    if (kbd) kbd.textContent = /Mac|iPhone|iPad/i.test(navigator.platform || '') ? '⌘K' : 'Ctrl K';
    document.addEventListener('keydown', (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        if ($('#palette-input')) closePalette(); else openPalette();
        return;
      }
      if (event.key === 'Escape') {
        if ($('#palette-input')) { closePalette(); return; }
        if ($('#modal-root') && $('#modal-root').innerHTML) { closeModal(); document.body.style.overflow = ''; return; }
        closeSidebar();
      }
    });
    document.addEventListener('click', (event) => {
      const closeBtn = event.target.closest('[data-close-modal]');
      if (closeBtn) { closeModal(); document.body.style.overflow = ''; return; }
      const modalOverlay = event.target.closest('[data-overlay="modal"]');
      if (modalOverlay && event.target === modalOverlay) { closeModal(); document.body.style.overflow = ''; return; }
      const paletteOverlay = event.target.closest('[data-overlay="palette"]');
      if (paletteOverlay && event.target === paletteOverlay) { closePalette(); return; }
      const chip = event.target.closest('[data-ev]');
      if (chip) {
        event.preventDefault();
        try {
          const ev = JSON.parse(chip.dataset.ev || '{}');
          const ctx = JSON.parse(chip.dataset.ctx || '{}');
          openEvidence(ev, ctx);
        } catch (error) { toast('Could not read that evidence link.', 'bad'); }
      }
    });
  }
  async function boot() {
    applyTheme();
    renderSidebar();
    wireGlobal();
    const view = $('#view');
    view.innerHTML = loadingBox('Loading the workspace…');
    try {
      state.meta = await api('/api/meta');
    } catch (error) {
      view.innerHTML = `<div class="empty"><strong>The local server did not answer.</strong><p class="muted mt-1">${esc(error.message)}</p><p class="muted mt-2">Start it with <code>python -m app.cli ui</code> and reload this page.</p></div>`;
      return;
    }
    await refreshRuns();
    route();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
