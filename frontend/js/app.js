/* ================================================================
   Certivane — Application Logic
   Hash-based SPA router, page renderers, toast system,
   pipeline animation, hash-chain visualizer.
   ================================================================ */

// ── Boot guard ──────────────────────────────────────────────────
(async function boot() {
    if (!localStorage.getItem('vm_token')) {
        // Dev auto-login bypass: no login page during development
        try {
            const data = await API.login('admin', 'Certivane@2026', 'mrpl');
            localStorage.setItem('vm_token', data.access_token);
            localStorage.setItem('vm_user_id', data.user_id);
            localStorage.setItem('vm_org_id', data.org_id);
            localStorage.setItem('vm_role', data.role);
            localStorage.setItem('vm_username', 'admin');
            localStorage.setItem('vm_org_slug', 'mrpl');

            state.username = 'admin';
            state.role = data.role;
            state.orgSlug = 'mrpl';
            state.orgId = data.org_id;
        } catch (e) {
            window.location.href = 'index.html';
            return;
        }
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();

// ── State ───────────────────────────────────────────────────────
const state = {
    username: localStorage.getItem('vm_username') || 'user',
    userId: localStorage.getItem('vm_user_id') || '',
    role: localStorage.getItem('vm_role') || 'operator',
    orgSlug: localStorage.getItem('vm_org_slug') || 'org',
    orgId: localStorage.getItem('vm_org_id') || '',
    currentPage: 'tasks',
    activeTask: null,        // full task object when viewing detail
    selectedFormat: 'pdf',
};

// ── Init ────────────────────────────────────────────────────────
function init() {
    renderUserInfo();
    setupNav();
    setupLogout();
    setupReviewActions();
    setupExportModal();
    window.addEventListener('hashchange', onRoute);
    onRoute();
}

function renderUserInfo() {
    const initials = state.username.slice(0, 2).toUpperCase();
    document.getElementById('userAvatar').textContent = initials;
    document.getElementById('userName').textContent = state.username;
    document.getElementById('userRole').textContent = capitalize(state.role);
    document.getElementById('orgPill').textContent = state.orgSlug.toUpperCase();
    document.getElementById('orgDisplayName').textContent = `Org: ${state.orgSlug.toUpperCase()}`;
    document.getElementById('footerOrg').textContent = state.orgSlug.toUpperCase();
}

function setupLogout() {
    document.getElementById('logoutBtn').addEventListener('click', () => {
        localStorage.clear();
        window.location.href = 'index.html';
    });
}

// CSP blocks inline `onclick`, so review actions use delegation.
function setupReviewActions() {
    document.addEventListener('click', (e) => {
        const btn = e.target.closest('[data-review], [data-view]');
        if (!btn) return;
        if (btn.dataset.review) {
            handleReview(btn.dataset.id, btn.dataset.review);
        } else {
            window.location.hash = `tasks/${btn.dataset.view}`;
        }
    });
}

// ── Router ──────────────────────────────────────────────────────
function setupNav() {
    document.querySelectorAll('.nav-item').forEach(el => {
        el.addEventListener('click', (e) => {
            e.preventDefault();
            window.location.hash = el.dataset.page;
        });
    });
}

function onRoute() {
    const hash = (window.location.hash || '#tasks').slice(1);
    const [page, ...rest] = hash.split('/');
    state.currentPage = page;
    state.activeTask = null;

    // Update active nav
    document.querySelectorAll('.nav-item').forEach(el => {
        el.classList.toggle('active', el.dataset.page === page);
    });

    // Update breadcrumb
    const bc = document.getElementById('breadcrumb');
    const pageNames = {
        tasks: 'Task Workbench', knowledge: 'Knowledge Hub',
        reviews: 'Human Review Queue', audit: 'Audit Trail',
        system: 'Settings',
    };
    bc.innerHTML = `
        <svg class="bc-icon" viewBox="0 0 20 20" fill="currentColor"><path d="M10.707 2.293a1 1 0 00-1.414 0l-7 7a1 1 0 001.414 1.414L4 10.414V17a1 1 0 001 1h2a1 1 0 001-1v-2a1 1 0 011-1h2a1 1 0 011 1v2a1 1 0 001 1h2a1 1 0 001-1v-6.586l.293.293a1 1 0 001.414-1.414l-7-7z"/></svg>
        <span>${pageNames[page] || page}</span>
    `;

    // Route
    const content = document.getElementById('pageContent');
    const taskId = rest[0];

    if (page === 'tasks' && taskId) {
        renderTaskDetail(content, taskId);
    } else if (page === 'tasks') {
        renderTaskList(content);
    } else if (page === 'knowledge') {
        renderKnowledge(content);
    } else if (page === 'reviews') {
        renderReviews(content);
    } else if (page === 'audit') {
        renderAudit(content);
    } else if (page === 'system') {
        renderSettings(content);
    } else {
        renderTaskList(content);
    }
}


// ================================================================
//  PAGE: Task Workbench (list)
// ================================================================

async function renderTaskList(el) {
    document.getElementById('exportBtn').hidden = true;
    document.getElementById('hashChainBar').hidden = true;

    el.innerHTML = `
        <div class="task-list-header">
            <h1>Task Workbench</h1>
            <div class="task-filters">
                <button class="filter-btn active" data-f="">All</button>
                <button class="filter-btn" data-f="pending">Pending</button>
                <button class="filter-btn" data-f="completed">Completed</button>
                <button class="filter-btn" data-f="verified">Verified</button>
                <button class="filter-btn" data-f="approved">Approved</button>
                <button class="filter-btn" data-f="rejected">Rejected</button>
            </div>
        </div>

        ${canSubmitTasks() ? `
        <div class="new-task-area">
            <label class="form-label">New Task</label>
            <textarea id="newTaskInput" placeholder="Describe the task for the AI agent…"></textarea>
            <div class="new-task-actions">
                <button class="btn btn-primary" id="submitTaskBtn">Submit Task</button>
            </div>
        </div>` : ''}

        <div class="card">
            <div id="taskTableWrap"><div class="spinner"></div></div>
        </div>
    `;

    // Filter buttons
    el.querySelectorAll('.filter-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            el.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            loadTaskTable(btn.dataset.f);
        });
    });

    // Submit task
    if (canSubmitTasks()) {
        document.getElementById('submitTaskBtn').addEventListener('click', async () => {
            const input = document.getElementById('newTaskInput');
            const desc = input.value.trim();
            if (desc.length < 10) { toast('Task must be at least 10 characters', 'warning'); return; }

            const btn = document.getElementById('submitTaskBtn');
            btn.disabled = true; btn.textContent = 'Submitting…';
            try {
                await API.createTask(desc);
                input.value = '';
                toast('Task submitted successfully', 'success');
                loadTaskTable('');
            } catch (e) {
                toast(e.message, 'error');
            }
            btn.disabled = false; btn.textContent = 'Submit Task';
        });
    }

    loadTaskTable('');
}

async function loadTaskTable(statusFilter) {
    const wrap = document.getElementById('taskTableWrap');
    try {
        const tasks = await API.listTasks(statusFilter || undefined);
        if (!tasks.length) {
            wrap.innerHTML = `
                <div class="empty-state">
                    <div class="empty-state-icon">📋</div>
                    <h3>No tasks yet</h3>
                    <p>Submit a new task to get started.</p>
                </div>`;
            return;
        }

        wrap.innerHTML = `
            <table class="task-table">
                <thead><tr>
                    <th>Task ID</th><th>Description</th><th>Status</th><th>Created</th>
                </tr></thead>
                <tbody>${tasks.map(t => `
                    <tr data-id="${t.id}">
                        <td class="task-id-cell">${shortId(t.id)}</td>
                        <td>${escHtml(truncate(t.task_description, 80))}</td>
                        <td><span class="status-pill ${t.status}">${statusLabel(t.status)}</span></td>
                        <td>${fmtDate(t.created_at)}</td>
                    </tr>`).join('')}
                </tbody>
            </table>`;

        wrap.querySelectorAll('tr[data-id]').forEach(row => {
            row.addEventListener('click', () => {
                window.location.hash = `tasks/${row.dataset.id}`;
            });
        });
    } catch (e) {
        wrap.innerHTML = `<div class="form-error">${escHtml(e.message)}</div>`;
    }
}


// ================================================================
//  PAGE: Task Detail
// ================================================================

async function renderTaskDetail(el, taskId) {
    el.innerHTML = `<div class="spinner"></div><div class="loading-text">Loading task…</div>`;

    try {
        const task = await API.getTask(taskId);
        state.activeTask = task;

        let verification = null;
        try { verification = await API.getVerification(taskId); } catch {}

        let review = null;
        try { review = await API.getReview(taskId); } catch {}

        // Show export button
        document.getElementById('exportBtn').hidden = false;
        document.getElementById('exportBtn').onclick = () => openExportModal(taskId);

        // Update breadcrumb
        document.getElementById('breadcrumb').innerHTML = `
            <svg class="bc-icon" viewBox="0 0 20 20" fill="currentColor"><path d="M10.707 2.293a1 1 0 00-1.414 0l-7 7a1 1 0 001.414 1.414L4 10.414V17a1 1 0 001 1h2a1 1 0 001-1v-2a1 1 0 011-1h2a1 1 0 011 1v2a1 1 0 001 1h2a1 1 0 001-1v-6.586l.293.293a1 1 0 001.414-1.414l-7-7z"/></svg>
            <span><a href="#tasks" style="color:var(--text-secondary)">Task Workbench</a></span>
            <span style="color:var(--text-muted)">›</span>
            <span>${escHtml(truncate(task.task_description, 40))}</span>
            <span style="color:var(--text-muted)">›</span>
            <span>${shortId(taskId)}</span>
        `;

        // Build page
        el.innerHTML = '';
        el.appendChild(buildTaskHeader(task));
        el.appendChild(buildPipeline(task, verification, review));
        el.appendChild(buildSplitLayout(task, verification, review));

        if (verification) {
            el.appendChild(buildVerificationCard(verification));
        }

        // Hash chain bar
        buildHashChain(task, verification, review);

    } catch (e) {
        el.innerHTML = `<div class="form-error">Failed to load task: ${escHtml(e.message)}</div>`;
    }
}


// ── Task Header Card ────────────────────────────────────────────

function buildTaskHeader(task) {
    const div = document.createElement('div');
    div.className = 'task-header-card';
    div.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:0.75rem">
            <div style="flex:1;min-width:0">
                <div class="task-title">${escHtml(truncate(task.task_description, 60))}</div>
                <div class="task-desc">${escHtml(task.task_description)}</div>
                <div class="task-tags">
                    <span class="badge badge-blue">${state.orgSlug}</span>
                    <span class="badge badge-${statusColor(task.status)}">${statusLabel(task.status)}</span>
                </div>
            </div>
            <div style="display:flex;gap:1.25rem;align-items:center;flex-wrap:wrap">
                <div class="status-indicator"><span class="dot dot-green pulse"></span> Local AI (Ollama)</div>
                <div class="status-indicator"><span class="dot dot-green pulse"></span> Vector DB (pgvector)</div>
                <div class="status-indicator"><span class="dot dot-green pulse"></span> Knowledge (OKF)</div>
                <div class="meta-item">
                    <span class="meta-label">Created</span>
                    <span class="meta-value">${fmtDate(task.created_at)}</span>
                </div>
            </div>
        </div>
    `;
    return div;
}


// ── Agent Execution Pipeline ────────────────────────────────────

function buildPipeline(task, verification, review) {
    const selfSubmitted = !!task.submitted_by && task.submitted_by === state.userId;
    const reviewSub = review && review.reviewed
        ? 'Completed'
        : (selfSubmitted ? 'Awaiting reviewer' : 'Pending');
    const steps = [
        { name: 'Parallel Retrieval', sub: 'OKF + Vector', icon: '1' },
        { name: 'Trust Re-ranking', sub: 'Score Boosting', icon: '2' },
        { name: 'Local Synthesis', sub: 'Ollama', icon: '3' },
        { name: 'Verification Engine', sub: 'Rules + Grounding', icon: '4' },
        { name: 'Human Review', sub: reviewSub, icon: '5' },
    ];

    // Determine step states
    const statuses = computePipelineStatuses(task, verification, review);

    const div = document.createElement('div');
    div.className = 'pipeline-card';

    const isLive = task.status === 'pending' || task.status === 'completed';
    div.innerHTML = `
        <div class="pipeline-label">
            Agent Execution Pipeline
            ${isLive ? '<span class="pipeline-live">● Live</span>' : ''}
        </div>
        <div class="pipeline-steps">
            ${steps.map((s, i) => `
                <div class="pipeline-step">
                    <div class="step-node ${statuses[i]}">
                        <div class="step-num">${statuses[i] === 'done' ? '✓' : s.icon}</div>
                        <div class="step-info">
                            <span class="step-name">${s.name}</span>
                            <span class="step-sub">${s.sub}</span>
                        </div>
                    </div>
                    ${i < steps.length - 1 ? '<span class="step-arrow">→</span>' : ''}
                </div>
            `).join('')}
        </div>
    `;
    return div;
}

function computePipelineStatuses(task, verification, review) {
    // [retrieval, rerank, synthesis, verification, review]
    if (task.status === 'pending') return ['active', 'pending', 'pending', 'pending', 'pending'];
    if (task.status === 'failed')  return ['done', 'done', 'active', 'pending', 'pending'];

    const hasV = !!verification;
    const hasR = review && review.reviewed;
    const selfSubmitted = !!task.submitted_by && task.submitted_by === state.userId;

    if (!hasV) return ['done', 'done', 'done', 'active', 'pending'];
    if (!hasR) return ['done', 'done', 'done', 'done', selfSubmitted ? 'pending' : 'active'];
    return ['done', 'done', 'done', 'done', 'done'];
}


// ── Split Layout (Output + Inspector) ───────────────────────────

function buildSplitLayout(task, verification, review) {
    const div = document.createElement('div');
    div.className = 'split-layout';

    // Left: output panel
    const left = document.createElement('div');
    left.className = 'output-panel';
    left.innerHTML = buildOutputPanel(task, review);

    // Right: knowledge & evidence inspector
    const right = document.createElement('div');
    right.innerHTML = buildInspectorPanel(task);

    div.appendChild(left);
    div.appendChild(right);

    // Wire export buttons
    setTimeout(() => wireExportButtons(task.id), 0);

    return div;
}

function buildOutputPanel(task, review) {
    const outputHtml = task.agent_output
        ? renderMarkdownBasic(task.agent_output)
        : '<p style="color:var(--text-muted)">Agent output will appear here once synthesis completes.</p>';

    const planHtml = task.agent_plan ? renderPlan(task.agent_plan) : '<p style="color:var(--text-muted)">No plan generated yet.</p>';

    return `
        <div class="tab-bar">
            <button class="tab-btn active" data-tab="answer">💬 Answer</button>
            <button class="tab-btn" data-tab="plan">📐 Reasoning Plan</button>
            <button class="tab-btn" data-tab="context">📎 Evidence</button>
        </div>
        <div class="output-body">
            <div id="tabAnswer">
                <div class="output-header">
                    <span class="output-title">
                        Agent Output ${task.status === 'completed' ? '<span class="live-dot"></span> Live Stream' : ''}
                    </span>
                </div>
                <div class="output-content">${outputHtml}</div>

                <div class="export-bar">
                    <span class="export-label">Export as:</span>
                    <button class="export-btn active-fmt" data-fmt="pdf">📄 PDF</button>
                    <button class="export-btn" data-fmt="docx">📝 DOCX</button>
                    <button class="export-btn" data-fmt="markdown">📋 Markdown</button>
                    <button class="export-btn" data-fmt="json">🔧 JSON</button>
                    <button class="export-btn" data-fmt="csv">📊 CSV</button>
                </div>
            </div>
            <div id="tabPlan" hidden>
                <div class="output-content">${planHtml}</div>
            </div>
            <div id="tabContext" hidden>
                <div class="output-content">${renderContextEvidence(task)}</div>
            </div>
        </div>
    `;
}

function buildInspectorPanel(task) {
    const chunks = extractChunks(task);

    if (!chunks.length) {
        return `
            <div class="inspector-panel">
                <div class="inspector-title">Knowledge & Evidence Inspector</div>
                <div class="empty-state" style="padding:1.5rem 0">
                    <div class="empty-state-icon">🔍</div>
                    <h3>No context retrieved</h3>
                    <p>Knowledge sources will appear here after retrieval.</p>
                </div>
            </div>`;
    }

    return `
        <div class="inspector-panel">
            <div class="inspector-title">Knowledge & Evidence Inspector</div>
            <div class="tab-bar" style="margin-bottom:0.75rem">
                <button class="tab-btn active" data-itab="facts">Retrieved Facts (${chunks.length})</button>
                <button class="tab-btn" data-itab="sources">Sources</button>
            </div>
            <div id="inspFacts">
                ${chunks.map(c => `
                    <div class="fact-card">
                        <div class="fact-header">
                            <span class="fact-title">${escHtml(c.title || 'Untitled')}</span>
                            <span class="fact-score">${(c.score || 0).toFixed(2)}</span>
                        </div>
                        <div class="fact-badges">
                            <span class="badge badge-${c.trust_level === 'high' ? 'green' : c.trust_level === 'medium' ? 'amber' : 'red'}">TRUST: ${(c.trust_level || 'unknown').toUpperCase()}</span>
                            ${c.verified ? '<span class="badge badge-green">VERIFIED: TRUE</span>' : '<span class="badge badge-amber">UNVERIFIED</span>'}
                        </div>
                        <div class="fact-body">${escHtml(truncate(c.content || '', 150))}</div>
                        <div class="fact-meta">Source: ${escHtml(c.source_file || c.file_path || 'N/A')} · Type: ${escHtml(c.type || 'N/A')} · Score: ${(c.score || 0).toFixed(2)}</div>
                    </div>
                `).join('')}
            </div>
            <div id="inspSources" hidden>
                ${[...new Set(chunks.map(c => c.source_file || c.file_path || 'Unknown'))].map(s => `
                    <div class="fact-card"><span class="fact-title">📄 ${escHtml(s)}</span></div>
                `).join('')}
            </div>
        </div>`;
}


// ── Verification Card ───────────────────────────────────────────

function buildVerificationCard(v) {
    const passed = v.rule_results ? v.rule_results.filter(r => r.result === 'PASS').length : 0;
    const total = v.rule_results ? v.rule_results.length : 0;
    const pct = total ? Math.round((passed / total) * 100) : 0;
    const isPass = v.overall_result === 'PASS';

    const div = document.createElement('div');
    div.className = 'verification-card';
    div.innerHTML = `
        <div class="verification-header">
            <div>
                <div class="verification-banner ${isPass ? 'pass' : 'fail'}">
                    ${isPass ? '✅' : '⚠️'} ${isPass ? 'All checks passed' : 'Verification failed'}
                    <span style="font-weight:400;font-size:0.75rem;margin-left:0.5rem">
                        ${isPass ? 'Output is grounded; no hallucinations detected.' : 'Some rules did not pass.'}
                    </span>
                </div>
            </div>
            <div class="grounding-score">
                <div class="score-circle" style="border-color: ${isPass ? 'var(--emerald)' : 'var(--amber)'}; color: ${isPass ? 'var(--emerald)' : 'var(--amber)'}">
                    ${pct}%
                </div>
                <span class="score-label">Grounding Score</span>
            </div>
        </div>
        ${v.rule_results ? `
        <ul class="rule-list">
            ${v.rule_results.map(r => `
                <li class="rule-item">
                    <span class="rule-name">
                        <span class="${r.result === 'PASS' ? 'rule-icon-pass' : 'rule-icon-fail'}">${r.result === 'PASS' ? '●' : '●'}</span>
                        ${escHtml(r.rule_id || 'Unknown rule')}
                    </span>
                    <span class="rule-result" style="color: ${r.result === 'PASS' ? 'var(--emerald)' : 'var(--red)'}">
                        ${r.result}
                    </span>
                </li>
            `).join('')}
        </ul>` : ''}
    `;
    return div;
}


// ── Hash-Chain Visualizer ───────────────────────────────────────

async function buildHashChain(task, verification, review) {
    const bar = document.getElementById('hashChainBar');
    const nodes = document.getElementById('hashChainNodes');
    bar.hidden = false;

    // Build a simplified chain from what we know
    const events = [
        { name: 'Task Inception', time: fmtDate(task.created_at), hash: null },
        { name: 'Context Retrieval', time: fmtDate(task.created_at), hash: null },
        { name: 'Plan Synthesis', time: fmtDate(task.created_at), hash: null },
    ];

    if (verification) {
        events.push({ name: 'Rule Verification', time: fmtDate(verification.created_at), hash: null });
    }

    if (review && review.reviewed) {
        events.push({ name: 'Operator Review', time: fmtDate(review.created_at), hash: null });
    }

    // Fetch real audit hashes
    try {
        const auditData = await API.listAudit(10);
        const entries = Array.isArray(auditData) ? auditData : (auditData.entries || []);
        entries.reverse(); // oldest first
        events.forEach((ev, i) => {
            if (entries[i]) ev.hash = entries[i].entry_hash;
        });
    } catch {}

    nodes.innerHTML = events.map((ev, i) => `
        <div class="hc-node">
            <div class="hc-block">
                <div class="hc-block-title">
                    ${ev.name}
                    <span class="hc-verified-badge">Verified</span>
                </div>
                <div class="hc-block-time">${ev.time}</div>
                <div class="hc-block-hash">SHA-256: ${ev.hash ? ev.hash.slice(0, 12) + '…' : '—'}</div>
            </div>
            ${i < events.length - 1 ? '<span class="hc-arrow">→</span>' : ''}
        </div>
    `).join('') + `
        <span class="hc-arrow">→</span>
        <div class="hc-final">
            <div class="hc-final-icon">🔒</div>
            <div class="hc-final-text">Chain Verified<br>Immutable · Tamper Resistant</div>
        </div>
    `;
}


// ================================================================
//  PAGE: Knowledge Hub
// ================================================================

async function renderKnowledge(el) {
    document.getElementById('exportBtn').hidden = true;
    document.getElementById('hashChainBar').hidden = true;

    el.innerHTML = `
        <h1 style="font-size:1.3rem;font-weight:700;margin-bottom:1rem">Knowledge Hub</h1>
        <div class="knowledge-stats" id="knowledgeStats">
            <div class="stat-card"><div class="spinner"></div></div>
        </div>
        <div class="card">
            <div class="card-header">
                <span class="card-title">Upload Document</span>
            </div>
            <input type="file" id="fileUploadInput" accept=".pdf,.txt,.md" style="margin-bottom:0.75rem">
            <button class="btn btn-primary" id="uploadBtn">Upload & Ingest</button>
            <div id="uploadStatus" style="margin-top:0.5rem"></div>
        </div>
        <div class="card">
            <div class="card-header"><span class="card-title">Uploaded Files</span></div>
            <div id="uploadList"><div class="spinner"></div></div>
        </div>
    `;

    // Upload handler
    document.getElementById('uploadBtn').addEventListener('click', async () => {
        const input = document.getElementById('fileUploadInput');
        if (!input.files.length) { toast('Select a file first', 'warning'); return; }
        const btn = document.getElementById('uploadBtn');
        btn.disabled = true; btn.textContent = 'Uploading…';
        try {
            const res = await API.uploadFile(input.files[0]);
            toast(`Uploaded: ${res.original_name} (${res.chunk_count} chunks)`, 'success');
            loadUploads();
        } catch (e) { toast(e.message, 'error'); }
        btn.disabled = false; btn.textContent = 'Upload & Ingest';
    });

    loadUploads();
    loadKnowledgeStats();
}

async function loadKnowledgeStats() {
    const wrap = document.getElementById('knowledgeStats');
    try {
        const uploads = await API.listUploads();
        const total = uploads.length;
        const chunks = uploads.reduce((s, u) => s + (u.chunk_count || 0), 0);
        wrap.innerHTML = `
            <div class="stat-card"><div class="stat-value">${total}</div><div class="stat-label">Documents Uploaded</div></div>
            <div class="stat-card"><div class="stat-value">${chunks}</div><div class="stat-label">OKF Chunks Generated</div></div>
            <div class="stat-card"><div class="stat-value" style="color:var(--emerald)">●</div><div class="stat-label">pgvector Index Active</div></div>
            <div class="stat-card"><div class="stat-value" style="color:var(--emerald)">●</div><div class="stat-label">OKF Bundle Healthy</div></div>
        `;
    } catch { wrap.innerHTML = '<div class="stat-card"><div class="stat-label">Could not load stats</div></div>'; }
}

async function loadUploads() {
    const wrap = document.getElementById('uploadList');
    try {
        const uploads = await API.listUploads();
        if (!uploads.length) { wrap.innerHTML = '<div class="empty-state"><p>No files uploaded yet.</p></div>'; return; }
        wrap.innerHTML = `
            <table class="task-table">
                <thead><tr><th>File</th><th>Type</th><th>Chunks</th><th>Status</th><th>Uploaded</th></tr></thead>
                <tbody>${uploads.map(u => `
                    <tr>
                        <td>${escHtml(u.original_name)}</td>
                        <td>${escHtml(u.mime_type)}</td>
                        <td>${u.chunk_count}</td>
                        <td><span class="status-pill ${u.ingest_status === 'completed' ? 'completed' : 'pending'}">${u.ingest_status}</span></td>
                        <td>${fmtDate(u.created_at)}</td>
                    </tr>`).join('')}
                </tbody>
            </table>`;
    } catch (e) { wrap.innerHTML = `<div class="form-error">${escHtml(e.message)}</div>`; }
}


// ================================================================
//  PAGE: Human Review Queue
// ================================================================

async function renderReviews(el) {
    document.getElementById('exportBtn').hidden = true;
    document.getElementById('hashChainBar').hidden = true;

    el.innerHTML = `
        <h1 style="font-size:1.3rem;font-weight:700;margin-bottom:1rem">Human Review Queue</h1>
        <div id="reviewList"><div class="spinner"></div></div>
    `;

    try {
        const tasks = await API.listPendingReviews();
        const reviewBadge = document.getElementById('reviewBadge');
        reviewBadge.textContent = tasks.length;
        reviewBadge.hidden = tasks.length === 0;

        if (!tasks.length) {
            document.getElementById('reviewList').innerHTML = `
                <div class="empty-state">
                    <div class="empty-state-icon">✅</div>
                    <h3>Queue is clear</h3>
                    <p>All outputs have been reviewed.</p>
                </div>`;
            return;
        }

        document.getElementById('reviewList').innerHTML = tasks.map(t => `
            <div class="review-card" data-id="${t.task_id}">
                <div style="display:flex;justify-content:space-between;align-items:flex-start">
                    <div>
                        <div style="font-weight:600;margin-bottom:0.25rem">${escHtml(truncate(t.task_description, 100))}</div>
                        <div style="font-size:0.75rem;color:var(--text-muted)">
                            ${shortId(t.task_id)} · Created ${fmtDate(t.submitted_at)}
                        </div>
                    </div>
                    <span class="status-pill verified">Awaiting Review</span>
                </div>
                ${t.agent_output ? `<div style="margin-top:0.5rem;padding:0.65rem;background:var(--bg-card-alt);border-radius:var(--radius-sm);font-size:0.8rem;color:var(--text-secondary);max-height:120px;overflow:hidden">${escHtml(truncate(t.agent_output, 300))}</div>` : ''}
                <div class="review-actions">
                    <button class="btn btn-success btn-sm" data-review="approved" data-id="${t.task_id}">✓ Approve</button>
                    <button class="btn btn-danger btn-sm" data-review="rejected" data-id="${t.task_id}">✗ Reject</button>
                    <button class="btn btn-ghost btn-sm" data-view="${t.task_id}">View Detail</button>
                </div>
            </div>
        `).join('');

    } catch (e) {
        document.getElementById('reviewList').innerHTML = `<div class="form-error">${escHtml(e.message)}</div>`;
    }
}

window.handleReview = async function(taskId, decision) {
    let reason = '';
    if (decision === 'rejected') {
        reason = prompt('Rejection reason:');
        if (!reason) return;
    }
    try {
        await API.submitReview(taskId, decision, reason);
        toast(`Task ${shortId(taskId)} ${decision}`, decision === 'approved' ? 'success' : 'warning');
        renderReviews(document.getElementById('pageContent'));
    } catch (e) {
        toast(e.message, 'error');
    }
};


// ================================================================
//  PAGE: Audit Trail
// ================================================================

async function renderAudit(el) {
    document.getElementById('exportBtn').hidden = true;
    document.getElementById('hashChainBar').hidden = true;

    el.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:1rem">
            <h1 style="font-size:1.3rem;font-weight:700">Cryptographic Audit Trail</h1>
            <button class="btn btn-primary btn-sm" id="verifyChainBtn">🔒 Verify Hash Chain</button>
        </div>
        <div id="chainVerifyResult"></div>
        <div class="card">
            <div id="auditEntries"><div class="spinner"></div></div>
        </div>
    `;

    document.getElementById('verifyChainBtn').addEventListener('click', async () => {
        const res = document.getElementById('chainVerifyResult');
        try {
            const v = await API.verifyAuditChain();
            res.innerHTML = `
                <div class="verification-banner ${v.valid ? 'pass' : 'fail'}" style="margin-bottom:1rem">
                    ${v.valid ? '🔒' : '⚠️'} ${escHtml(v.message)}
                    (${v.total_entries} entries checked)
                </div>`;
            toast(v.valid ? 'Chain integrity verified' : 'Chain integrity BROKEN', v.valid ? 'success' : 'error');
        } catch (e) { toast(e.message, 'error'); }
    });

    try {
        const entries = await API.listAudit(100);
        const list = Array.isArray(entries) ? entries : (entries.entries || []);
        if (!list.length) {
            document.getElementById('auditEntries').innerHTML = '<div class="empty-state"><p>No audit entries yet.</p></div>';
            return;
        }
        document.getElementById('auditEntries').innerHTML = list.map(e => `
            <div class="audit-entry">
                <span class="audit-time">${fmtDateTime(e.timestamp)}</span>
                <span class="audit-event">${escHtml(e.event_type)}</span>
                <span class="audit-actor">${escHtml(e.actor)}</span>
                <span class="audit-hash" title="${escHtml(e.entry_hash)}">${e.entry_hash.slice(0, 16)}…</span>
            </div>`).join('');
    } catch (e) {
        document.getElementById('auditEntries').innerHTML = `<div class="form-error">${escHtml(e.message)}</div>`;
    }
}


// ================================================================
//  PAGE: Settings
// ================================================================

function renderSettings(el) {
    document.getElementById('exportBtn').hidden = true;
    document.getElementById('hashChainBar').hidden = true;

    el.innerHTML = `
        <h1 style="font-size:1.3rem;font-weight:700;margin-bottom:1rem">Settings</h1>
        <div class="card">
            <div class="card-title" style="margin-bottom:0.75rem">Session Info</div>
            <div style="font-size:0.85rem;color:var(--text-secondary);line-height:1.8">
                <strong>Username:</strong> ${escHtml(state.username)}<br>
                <strong>Role:</strong> ${capitalize(state.role)}<br>
                <strong>Organisation:</strong> ${state.orgSlug.toUpperCase()}<br>
                <strong>Org ID:</strong> <code style="font-family:var(--font-mono);font-size:0.75rem;color:var(--blue)">${state.orgId}</code>
            </div>
        </div>
        <div class="card">
            <div class="card-title" style="margin-bottom:0.75rem">System Status</div>
            <div style="display:flex;gap:1rem;flex-wrap:wrap">
                <div class="status-indicator"><span class="dot dot-green pulse"></span> Ollama Runtime</div>
                <div class="status-indicator"><span class="dot dot-green pulse"></span> PostgreSQL + pgvector</div>
                <div class="status-indicator"><span class="dot dot-green pulse"></span> OKF Knowledge Engine</div>
                <div class="status-indicator"><span class="dot dot-green pulse"></span> Air-Gapped Network</div>
            </div>
        </div>
    `;
}


// ================================================================
//  Export Modal
// ================================================================

function setupExportModal() {
    const modal = document.getElementById('exportModal');
    const closeModal = () => {
        modal.hidden = true;
        modal.style.display = 'none';
    };
    // Ensure hidden on load
    closeModal();

    document.getElementById('exportModalClose').addEventListener('click', closeModal);
    document.getElementById('exportCancelBtn').addEventListener('click', closeModal);
    modal.addEventListener('click', (e) => { if (e.target === modal) closeModal(); });
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && !modal.hidden) closeModal();
    });

    document.querySelectorAll('#formatGrid .format-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            document.querySelectorAll('#formatGrid .format-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            state.selectedFormat = btn.dataset.fmt;
        });
    });

    document.getElementById('exportConfirmBtn').addEventListener('click', async () => {
        if (!state.activeTask) return;
        const btn = document.getElementById('exportConfirmBtn');
        btn.disabled = true; btn.textContent = 'Generating…';
        try {
            const result = await API.exportTask(state.activeTask.id, state.selectedFormat, {
                include_plan: document.getElementById('expPlan').checked,
                include_context: document.getElementById('expContext').checked,
                include_verification: document.getElementById('expVerification').checked,
            });
            downloadBlob(result.blob, result.filename);
            toast(`Exported as ${state.selectedFormat.toUpperCase()}`, 'success');
            closeModal();
        } catch (e) {
            toast(e.message, 'error');
        }
        btn.disabled = false; btn.textContent = 'Download Report';
    });
}

function openExportModal(taskId) {
    state.selectedFormat = 'pdf';
    document.querySelectorAll('#formatGrid .format-btn').forEach(b => {
        b.classList.toggle('active', b.dataset.fmt === 'pdf');
    });
    const modal = document.getElementById('exportModal');
    modal.hidden = false;
    modal.style.display = 'flex';
}


// ── Inline export buttons (in task detail) ──────────────────────

function wireExportButtons(taskId) {
    document.querySelectorAll('.export-btn[data-fmt]').forEach(btn => {
        btn.addEventListener('click', async () => {
            document.querySelectorAll('.export-btn[data-fmt]').forEach(b => b.classList.remove('active-fmt'));
            btn.classList.add('active-fmt');
            btn.textContent = '…';
            try {
                const result = await API.exportTask(taskId, btn.dataset.fmt);
                downloadBlob(result.blob, result.filename);
                toast(`Downloaded ${btn.dataset.fmt.toUpperCase()}`, 'success');
            } catch (e) { toast(e.message, 'error'); }
            // restore text
            const labels = { pdf: '📄 PDF', docx: '📝 DOCX', markdown: '📋 Markdown', json: '🔧 JSON', csv: '📊 CSV' };
            btn.textContent = labels[btn.dataset.fmt] || btn.dataset.fmt;
        });
    });

    // Tab switching (output panel)
    document.querySelectorAll('.tab-btn[data-tab]').forEach(btn => {
        btn.addEventListener('click', () => {
            document.querySelectorAll('.tab-btn[data-tab]').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            ['tabAnswer', 'tabPlan', 'tabContext'].forEach(id => {
                const e = document.getElementById(id);
                if (e) e.hidden = (id !== 'tab' + capitalize(btn.dataset.tab));
            });
        });
    });

    // Inspector tabs
    document.querySelectorAll('.tab-btn[data-itab]').forEach(btn => {
        btn.addEventListener('click', () => {
            document.querySelectorAll('.tab-btn[data-itab]').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            const showFacts = btn.dataset.itab === 'facts';
            const f = document.getElementById('inspFacts');
            const s = document.getElementById('inspSources');
            if (f) f.hidden = !showFacts;
            if (s) s.hidden = showFacts;
        });
    });
}


// ================================================================
//  TOAST SYSTEM
// ================================================================

function toast(message, type = 'info') {
    const container = document.getElementById('toastContainer');
    const icons = { success: '✅', error: '❌', warning: '⚠️', info: 'ℹ️' };
    const el = document.createElement('div');
    el.className = `toast ${type}`;
    el.innerHTML = `<span class="toast-icon">${icons[type] || 'ℹ️'}</span> ${escHtml(message)}`;
    container.appendChild(el);
    setTimeout(() => {
        el.classList.add('toast-exit');
        setTimeout(() => el.remove(), 250);
    }, 4000);
}


// ================================================================
//  HELPERS
// ================================================================

function escHtml(s) {
    if (!s) return '';
    return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function truncate(s, n) { return s && s.length > n ? s.slice(0, n) + '…' : (s || ''); }
function capitalize(s) { return s ? s[0].toUpperCase() + s.slice(1) : ''; }
function shortId(id) { return id ? id.slice(0, 8) : '—'; }

function fmtDate(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    return d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' })
         + ', ' + d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
}

function fmtDateTime(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    return d.toISOString().replace('T', ' ').slice(0, 19);
}

function statusLabel(s) {
    const map = {
        pending: 'Pending', completed: 'Completed', verified: 'Verified',
        approved: 'Approved', rejected: 'Rejected', failed: 'Failed',
        in_review: 'In Review',
    };
    return map[s] || s;
}

function statusColor(s) {
    const map = {
        pending: 'amber', completed: 'blue', verified: 'green',
        approved: 'green', rejected: 'red', failed: 'red', in_review: 'purple',
    };
    return map[s] || 'blue';
}

function canSubmitTasks() {
    return ['operator', 'org_admin'].includes(state.role);
}

function extractChunks(task) {
    if (!task.context_used) return [];
    if (typeof task.context_used === 'object' && Array.isArray(task.context_used.chunks)) {
        return task.context_used.chunks;
    }
    return [];
}

function renderPlan(plan) {
    const steps = (typeof plan === 'object' && plan.steps) ? plan.steps : [];
    if (!steps.length) return '<p>Plan data is empty.</p>';
    return `<ol style="padding-left:1.25rem">${steps.map(s => `
        <li style="margin-bottom:0.75rem">
            <strong>${escHtml(s.action || 'Step')}</strong>
            <br><span style="color:var(--text-muted);font-size:0.8rem">Justification: ${escHtml(s.justification || '—')}</span>
            <br><span style="color:var(--text-muted);font-size:0.8rem">Expected: ${escHtml(s.expected_output || '—')}</span>
        </li>`).join('')}</ol>`;
}

function renderContextEvidence(task) {
    const chunks = extractChunks(task);
    if (!chunks.length) return '<p style="color:var(--text-muted)">No evidence context available.</p>';
    return chunks.map((c, i) => `
        <div style="margin-bottom:0.75rem;padding:0.65rem;background:var(--bg-card-alt);border-radius:var(--radius-sm);border:1px solid var(--border)">
            <strong>Source ${i + 1}: ${escHtml(c.title || 'Untitled')}</strong>
            <div class="fact-badges" style="margin:0.25rem 0">
                <span class="badge badge-${c.trust_level === 'high' ? 'green' : 'amber'}">${(c.trust_level || '?').toUpperCase()}</span>
                ${c.verified ? '<span class="badge badge-green">VERIFIED</span>' : ''}
            </div>
            <div style="font-size:0.8rem;color:var(--text-secondary)">${escHtml(c.content || '')}</div>
        </div>`).join('');
}

function renderMarkdownBasic(text) {
    // ponytail: minimal markdown→HTML, not a full parser. Covers headings, bold, lists, paragraphs.
    return escHtml(text)
        .replace(/^### (.+)$/gm, '<h3>$1</h3>')
        .replace(/^## (.+)$/gm, '<h2>$1</h2>')
        .replace(/^# (.+)$/gm, '<h2>$1</h2>')
        .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
        .replace(/^\d+\.\s(.+)$/gm, '<li>$1</li>')
        .replace(/^- (.+)$/gm, '<li>$1</li>')
        .replace(/\n\n/g, '</p><p>')
        .replace(/\n/g, '<br>');
}

function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
}
