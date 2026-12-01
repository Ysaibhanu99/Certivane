/* ================================================================
   Certivane — API Client
   Thin fetch wrapper with auth header injection.
   ================================================================ */

const API_BASE = (window.location.port !== '8000' || window.location.protocol === 'file:')
    ? 'http://localhost:8000'   // dev: Live Server, alternative port, or file://
    : '';                       // prod: served by FastAPI backend on port 8000

const API = {
    _token() { return localStorage.getItem('vm_token'); },

    async _fetch(path, opts = {}) {
        const headers = { ...(opts.headers || {}) };
        const token = this._token();
        if (token) headers['Authorization'] = `Bearer ${token}`;
        if (!(opts.body instanceof FormData)) {
            headers['Content-Type'] = headers['Content-Type'] || 'application/json';
        }

        const res = await fetch(`${API_BASE}${path}`, { ...opts, headers });

        if (res.status === 401) {
            localStorage.clear();
            window.location.href = 'index.html';
            throw new Error('Session expired');
        }

        if (!res.ok) {
            const body = await res.json().catch(() => ({}));
            throw new Error(body.detail || `HTTP ${res.status}`);
        }

        // If the response is a file download, return the blob
        const ct = res.headers.get('content-type') || '';
        if (ct.includes('application/pdf') || ct.includes('application/vnd.') ||
            ct.includes('text/csv') || ct.includes('text/markdown')) {
            return { blob: await res.blob(), filename: _parseFilename(res) };
        }

        return res.json();
    },

    // ── Auth ────────────────────────────────────────────
    login(username, password, org_slug) {
        return this._fetch('/auth/login', {
            method: 'POST',
            body: JSON.stringify({ username, password, org_slug }),
        });
    },

    // ── Tasks ───────────────────────────────────────────
    listTasks(status) {
        const qs = status ? `?status_filter=${status}` : '';
        return this._fetch(`/tasks${qs}`);
    },

    getTask(id) { return this._fetch(`/tasks/${id}`); },

    createTask(description) {
        return this._fetch('/tasks', {
            method: 'POST',
            body: JSON.stringify({ task_description: description }),
        });
    },

    getVerification(taskId) { return this._fetch(`/tasks/${taskId}/verification`); },
    getReview(taskId) { return this._fetch(`/tasks/${taskId}/review`); },

    exportTask(taskId, fmt = 'pdf', opts = {}) {
        const params = new URLSearchParams({ fmt });
        if (opts.include_plan !== undefined) params.set('include_plan', opts.include_plan);
        if (opts.include_context !== undefined) params.set('include_context', opts.include_context);
        if (opts.include_verification !== undefined) params.set('include_verification', opts.include_verification);
        return this._fetch(`/tasks/${taskId}/export?${params}`);
    },

    // ── Reviews ─────────────────────────────────────────
    submitReview(taskId, decision, rejectionReason, overrideReason) {
        const body = { decision };
        if (rejectionReason) body.rejection_reason = rejectionReason;
        if (overrideReason) body.override_reason = overrideReason;
        return this._fetch(`/reviews/${taskId}`, {
            method: 'POST',
            body: JSON.stringify(body),
        });
    },

    listPendingReviews() { return this._fetch('/reviews/pending'); },

    // ── Audit ───────────────────────────────────────────
    listAudit(limit = 50) { return this._fetch(`/audit?limit=${limit}`); },
    verifyAuditChain() { return this._fetch('/audit/verify'); },

    // ── Ingest ──────────────────────────────────────────
    uploadFile(file) {
        const fd = new FormData();
        fd.append('file', file);
        return this._fetch('/ingest/upload', { method: 'POST', body: fd });
    },

    listUploads() { return this._fetch('/ingest/uploads'); },

    // ── Org ─────────────────────────────────────────────
    getOrgInfo() { return this._fetch('/orgs/me'); },
};

function _parseFilename(res) {
    const cd = res.headers.get('content-disposition') || '';
    const match = cd.match(/filename="?([^"]+)"?/);
    return match ? match[1] : 'certivane_export';
}
