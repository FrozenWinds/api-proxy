/**
 * Dashboard client for api-proxy.
 *
 * Features:
 * - Auto-refresh every 5 seconds (pauses when detail panel is open)
 * - Filter by method, path substring, status code
 * - Pagination (50 entries per page)
 * - Click-to-view detail overlay with request/response headers and bodies
 * - Collapsible sections in the detail view
 * - Stats header updates
 */

// ── State ──────────────────────────────────────────────────────
const state = {
    entries: [],
    total: 0,
    page: 1,
    pageSize: 50,
    autoRefreshTimer: null,
    autoRefreshEnabled: true,
    detailOpen: false,
};

// ── DOM references ─────────────────────────────────────────────
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

const dom = {
    tbody: $('#log-tbody'),
    pageInfo: $('#page-info'),
    btnPrev: $('#btn-prev'),
    btnNext: $('#btn-next'),
    btnRefresh: $('#btn-refresh'),
    btnClearFilters: $('#btn-clear-filters'),
    filterPath: $('#filter-path'),
    filterMethod: $('#filter-method'),
    filterStatus: $('#filter-status'),
    autoRefreshCheck: $('#auto-refresh'),
    overlay: $('#detail-overlay'),
    closeDetail: $('#btn-close-detail'),

    statTotal: $('#stat-total'),
    statSuccess: $('#stat-success'),
    statErrors: $('#stat-errors'),
    statAvgDur: $('#stat-avg-dur'),

    detailId: $('#detail-id'),
    detailTime: $('#detail-time'),
    detailDuration: $('#detail-duration'),
    detailTargetUrl: $('#detail-target-url'),
    detailStatus: $('#detail-status-code'),
    detailReqHeaders: $('#detail-req-headers-content'),
    detailReqBody: $('#detail-req-body-content'),
    detailRespHeaders: $('#detail-resp-headers-content'),
    detailRespBody: $('#detail-resp-body-content'),
};

// ── Utilities ──────────────────────────────────────────────────

function escapeHtml(str) {
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

function formatTime(iso) {
    if (!iso) return '-';
    try {
        const d = new Date(iso);
        return d.toLocaleTimeString('en-US', {
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit',
            hour12: false,
        });
    } catch {
        return iso;
    }
}

function formatDate(iso) {
    if (!iso) return '-';
    try {
        const d = new Date(iso);
        return d.toLocaleString('en-US', {
            year: 'numeric', month: 'short', day: 'numeric',
            hour: '2-digit', minute: '2-digit', second: '2-digit',
            hour12: false,
        });
    } catch {
        return iso;
    }
}

function formatDur(ms) {
    if (ms == null) return '-';
    if (ms < 1000) return `${ms}ms`;
    return `${(ms / 1000).toFixed(1)}s`;
}

function statusClass(code) {
    if (!code || code === 0) return 'status-0';
    if (code < 200) return 'status-2xx';
    if (code < 300) return 'status-2xx';
    if (code < 400) return 'status-2xx';
    if (code < 500) return 'status-4xx';
    return 'status-5xx';
}

function truncatePath(p, max = 50) {
    if (!p) return '';
    if (p.length <= max) return p;
    return '…' + p.slice(-(max - 1));
}

function getFilters() {
    return {
        path: dom.filterPath.value.trim(),
        method: dom.filterMethod.value,
        status: dom.filterStatus.value.trim(),
    };
}

function debounce(fn, delay) {
    let timer;
    return (...args) => {
        clearTimeout(timer);
        timer = setTimeout(() => fn(...args), delay);
    };
}

// ── Fetch logs ─────────────────────────────────────────────────

async function fetchLogs() {
    const filters = getFilters();
    const params = new URLSearchParams({
        limit: state.pageSize,
        offset: (state.page - 1) * state.pageSize,
    });
    if (filters.method) params.set('method', filters.method);
    if (filters.path) params.set('path', filters.path);
    if (filters.status) params.set('status', filters.status);

    try {
        const resp = await fetch(`/api/logs?${params}`);
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const data = await resp.json();

        state.entries = data.entries || [];
        state.total = data.total || 0;
        renderTable();
        updatePagination();
    } catch (err) {
        console.error('Failed to fetch logs:', err);
    }
}

async function fetchStats() {
    try {
        const resp = await fetch('/api/stats');
        if (!resp.ok) return;
        const stats = await resp.json();
        dom.statTotal.textContent = stats.total;
        dom.statSuccess.textContent = stats.success;
        dom.statErrors.textContent = stats.errors;
        dom.statAvgDur.textContent = stats.avg_duration_ms;
    } catch {
        // silent
    }
}

// ── Render ─────────────────────────────────────────────────────

function renderTable() {
    if (state.entries.length === 0) {
        dom.tbody.innerHTML = `<tr class="empty-row"><td colspan="7">No matching requests found.</td></tr>`;
        return;
    }

    dom.tbody.innerHTML = state.entries.map(e => {
        const sc = e.status_code || 0;
        const rowClass = statusClass(sc);

        return `<tr onclick="openDetail('${escapeHtml(e.id)}')">
            <td>${escapeHtml(formatTime(e.received_at))}</td>
            <td><span class="method-badge method-${escapeHtml(e.method)}">${escapeHtml(e.method)}</span></td>
            <td class="path-text" title="${escapeHtml(e.path || '')}">${escapeHtml(truncatePath(e.path || ''))}</td>
            <td class="path-text" title="${escapeHtml(e.target_url || '')}">${escapeHtml(truncatePath(e.target_url || '', 60))}</td>
            <td><span class="status-badge ${rowClass}">${sc}</span></td>
            <td class="dur-text">${formatDur(e.duration_ms)}</td>
            <td><button class="btn btn-small" onclick="event.stopPropagation(); openDetail('${escapeHtml(e.id)}')">View</button></td>
        </tr>`;
    }).join('');
}

function updatePagination() {
    const totalPages = Math.max(1, Math.ceil(state.total / state.pageSize));
    dom.pageInfo.textContent = `Page ${state.page} of ${totalPages} (${state.total} total)`;
    dom.btnPrev.disabled = state.page <= 1;
    dom.btnNext.disabled = state.page >= totalPages;
}

// ── Pagination controls ───────────────────────────────────────

function prevPage() {
    if (state.page > 1) {
        state.page--;
        fetchLogs();
    }
}

function nextPage() {
    const totalPages = Math.ceil(state.total / state.pageSize);
    if (state.page < totalPages) {
        state.page++;
        fetchLogs();
    }
}

// ── Detail overlay ────────────────────────────────────────────

async function openDetail(id) {
    if (state.detailOpen) return;
    state.detailOpen = true;

    // Pause auto-refresh while viewing detail
    stopAutoRefresh();

    dom.overlay.classList.remove('hidden');

    try {
        const resp = await fetch(`/api/logs/${id}`);
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const entry = await resp.json();

        dom.detailId.textContent = `ID: ${entry.id || '-'}`;
        dom.detailTime.textContent = `Time: ${formatDate(entry.received_at)}`;
        dom.detailDuration.textContent = `Duration: ${formatDur(entry.duration_ms)}`;
        dom.detailTargetUrl.textContent = `Target: ${entry.target_url || '-'}`;
        dom.detailStatus.textContent = `${entry.status_code || 0}`;
        dom.detailStatus.className = statusClass(entry.status_code);

        // Pretty-print JSON bodies if possible
        dom.detailReqHeaders.textContent = formatJson(entry.request_headers);
        dom.detailReqBody.textContent = formatBody(entry.request_body);
        dom.detailRespHeaders.textContent = formatJson(entry.response_headers);
        dom.detailRespBody.textContent = formatBody(entry.response_body);

        // Reset all sections to expanded
        $$('.detail-content').forEach(el => {
            el.style.display = '';
            const toggle = el.closest('.detail-section')?.querySelector('.section-toggle');
            if (toggle) toggle.textContent = '▼ ' + toggle.textContent.slice(2);
        });
    } catch (err) {
        dom.detailReqHeaders.textContent = `Error loading detail: ${err}`;
        dom.detailReqBody.textContent = '';
        dom.detailRespHeaders.textContent = '';
        dom.detailRespBody.textContent = '';
    }
}

function closeDetail() {
    state.detailOpen = false;
    dom.overlay.classList.add('hidden');
    // Resume auto-refresh if enabled
    if (state.autoRefreshEnabled) {
        startAutoRefresh();
    }
}

function formatJson(data) {
    if (!data) return '(empty)';
    try {
        if (typeof data === 'string') {
            data = JSON.parse(data);
        }
        return JSON.stringify(data, null, 2);
    } catch {
        return String(data);
    }
}

function formatBody(body) {
    if (!body) return '(empty)';
    // Try to pretty-print JSON
    if (typeof body === 'string') {
        try {
            const parsed = JSON.parse(body);
            return JSON.stringify(parsed, null, 2);
        } catch {
            return body;
        }
    }
    return String(body);
}

// ── Auto-refresh ──────────────────────────────────────────────

function startAutoRefresh() {
    stopAutoRefresh();
    state.autoRefreshTimer = setInterval(() => {
        if (!state.detailOpen) {
            fetchLogs();
            fetchStats();
        }
    }, 5000);
}

function stopAutoRefresh() {
    if (state.autoRefreshTimer) {
        clearInterval(state.autoRefreshTimer);
        state.autoRefreshTimer = null;
    }
}

// ── Init ──────────────────────────────────────────────────────

function clearFilters() {
    dom.filterPath.value = '';
    dom.filterMethod.value = '';
    dom.filterStatus.value = '';
    state.page = 1;
    fetchLogs();
    fetchStats();
}

function init() {
    // Initial load
    fetchLogs();
    fetchStats();

    // Auto-refresh
    startAutoRefresh();

    // Auto-refresh toggle
    dom.autoRefreshCheck.addEventListener('change', () => {
        state.autoRefreshEnabled = dom.autoRefreshCheck.checked;
        if (state.autoRefreshEnabled) {
            startAutoRefresh();
        } else {
            stopAutoRefresh();
        }
    });

    // Refresh button
    dom.btnRefresh.addEventListener('click', () => {
        fetchLogs();
        fetchStats();
    });

    // Clear filters
    dom.btnClearFilters.addEventListener('click', clearFilters);

    // Pagination
    dom.btnPrev.addEventListener('click', prevPage);
    dom.btnNext.addEventListener('click', nextPage);

    // Filter changes with debounce
    const debouncedFetch = debounce(() => {
        state.page = 1;
        fetchLogs();
        fetchStats();
    }, 300);

    dom.filterPath.addEventListener('input', debouncedFetch);
    dom.filterMethod.addEventListener('change', () => {
        state.page = 1;
        fetchLogs();
        fetchStats();
    });
    dom.filterStatus.addEventListener('input', debouncedFetch);

    // Close detail
    dom.closeDetail.addEventListener('click', closeDetail);
    dom.overlay.addEventListener('click', (e) => {
        if (e.target === dom.overlay) closeDetail();
    });

    // Keyboard shortcuts
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && state.detailOpen) {
            closeDetail();
        }
    });

    // ── Collapsible sections in detail ─────────────────────
    document.addEventListener('click', (e) => {
        const toggle = e.target.closest('.section-toggle');
        if (!toggle) return;
        const targetId = toggle.dataset.target;
        const content = document.getElementById(targetId);
        if (!content) return;
        const isHidden = content.style.display === 'none';
        content.style.display = isHidden ? '' : 'none';
        toggle.textContent = (isHidden ? '▼' : '▶') + ' ' + toggle.textContent.slice(2);
    });

    // ── Copy button handler ──────────────────────────────
    document.addEventListener('click', async (e) => {
        const btn = e.target.closest('.copy-btn');
        if (!btn) return;
        const targetId = btn.dataset.copyTarget;
        const target = document.getElementById(targetId);
        if (!target) return;

        const text = target.textContent;
        try {
            await navigator.clipboard.writeText(text);
            const orig = btn.textContent;
            btn.textContent = '✅';
            btn.style.opacity = '1';
            setTimeout(() => {
                btn.textContent = orig;
                // Reset opacity only if not hovering
                if (!btn.matches(':hover')) {
                    btn.style.opacity = '';
                }
            }, 1200);
        } catch {
            // Fallback for older browsers
            const ta = document.createElement('textarea');
            ta.value = text;
            ta.style.position = 'fixed';
            ta.style.opacity = '0';
            document.body.appendChild(ta);
            ta.select();
            document.execCommand('copy');
            document.body.removeChild(ta);
        }
    });
}

// Wait for DOM
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
} else {
    init();
}