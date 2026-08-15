/**
 * Voice Agent Management Portal
 * Main Application JavaScript
 */

// ============================================
// Configuration
// ============================================
const CONFIG = {
    API_BASE_URL: 'http://localhost:8000',
    DEFAULT_PAGE_SIZE: 10,
    REFRESH_INTERVAL: 30000, // 30 seconds
};

// ============================================
// State Management
// ============================================
const state = {
    currentPage: 'dashboard',
    calls: {
        items: [],
        total: 0,
        page: 1,
        limit: 10,
        filters: {}
    },
    logs: {
        items: [],
        total: 0,
        page: 1,
        limit: 10
    },
    dnc: {
        items: [],
        total: 0,
        page: 1,
        limit: 10
    },
    documents: {
        items: [],
        total: 0,
        page: 1,
        limit: 10
    },
    stats: null,
    systemStatus: null,
    eventTypes: []
};

// ============================================
// Utility Functions
// ============================================
const utils = {
    formatPhoneNumber: (phone) => {
        if (!phone) return '-';
        // Format E.164 to readable format
        const cleaned = phone.replace(/\D/g, '');
        if (cleaned.length === 11 && cleaned.startsWith('1')) {
            return `+1 (${cleaned.slice(1, 4)}) ${cleaned.slice(4, 7)}-${cleaned.slice(7)}`;
        }
        return phone;
    },
    
    formatDate: (dateString) => {
        if (!dateString) return '-';
        // Add local start of day to avoid timezone offset shifts in JS Date parsing
        const date = new Date(dateString + 'T00:00:00');
        return date.toLocaleDateString('en-US', {
            month: 'short',
            day: 'numeric',
            year: 'numeric'
        });
    },
    
    formatDateTime: (dateString) => {
        if (!dateString) return '-';
        const date = new Date(dateString);
        return date.toLocaleString('en-US', {
            month: 'short',
            day: 'numeric',
            year: 'numeric',
            hour: '2-digit',
            minute: '2-digit'
        });
    },
    
    formatDuration: (seconds) => {
        if (!seconds) return '-';
        const mins = Math.floor(seconds / 60);
        const secs = seconds % 60;
        return `${mins}m ${secs}s`;
    },
    
    formatRelativeTime: (dateString) => {
        if (!dateString) return '-';
        const date = new Date(dateString);
        const now = new Date();
        const diffMs = now - date;
        const diffMins = Math.floor(diffMs / 60000);
        const diffHours = Math.floor(diffMs / 3600000);
        const diffDays = Math.floor(diffMs / 86400000);
        
        if (diffMins < 1) return 'Just now';
        if (diffMins < 60) return `${diffMins}m ago`;
        if (diffHours < 24) return `${diffHours}h ago`;
        if (diffDays < 7) return `${diffDays}d ago`;
        return date.toLocaleDateString();
    },
    
    getStatusClass: (status) => {
        const statusMap = {
            'initiated': 'status-initiated',
            'ringing': 'status-ringing',
            'connected': 'status-connected',
            'in_progress': 'status-in_progress',
            'completed': 'status-completed',
            'failed': 'status-failed',
            'no_answer': 'status-no_answer',
            'busy': 'status-busy',
            'voicemail': 'status-voicemail',
            'transferred': 'status-transferred',
            'escalated': 'status-escalated',
            'dnc_blocked': 'status-dnc_blocked',
            'policy_blocked': 'status-policy_blocked'
        };
        return statusMap[status] || 'status-initiated';
    },
    
    sanitizeHTML: (str) => {
        if (!str) return '';
        const div = document.createElement('div');
        div.textContent = str;
        return div.innerHTML;
    },
    
    debounce: (func, wait) => {
        let timeout;
        return function executedFunction(...args) {
            const later = () => {
                clearTimeout(timeout);
                func(...args);
            };
            clearTimeout(timeout);
            timeout = setTimeout(later, wait);
        };
    }
};

// ============================================
// API Client
// ============================================
const api = {
    async request(endpoint, options = {}) {
        const url = `${CONFIG.API_BASE_URL}${endpoint}`;
        const defaultOptions = {
            headers: {
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            }
        };
        
        try {
            const response = await fetch(url, { ...defaultOptions, ...options });
            
            if (!response.ok) {
                const error = await response.json().catch(() => ({ detail: 'Unknown error' }));
                throw new Error(error.detail || `HTTP ${response.status}`);
            }
            
            if (response.status === 204) {
                return null;
            }
            
            return await response.json();
        } catch (error) {
            console.error('API Error:', error);
            throw error;
        }
    },

    async get(endpoint) {
        return this.request(endpoint, { method: 'GET' });
    },
    
    async post(endpoint, data = {}) {
        return this.request(endpoint, {
            method: 'POST',
            body: JSON.stringify(data)
        });
    },
    
    async put(endpoint, data = {}) {
        return this.request(endpoint, {
            method: 'PUT',
            body: JSON.stringify(data)
        });
    },
    
    async delete(endpoint) {
        return this.request(endpoint, { method: 'DELETE' });
    },
    
    // Health & System
    health: () => api.request('/health'),
    getSystemConfig: () => api.request('/api/v1/system/config'),
    getDetailedHealth: () => api.request('/api/v1/system/health/detailed'),
    getKillSwitch: () => api.request('/api/v1/system/kill-switch'),
    setKillSwitch: (action) => api.request(`/api/v1/system/kill-switch/${action}`, { method: 'POST' }),
    
    // Calls
    getCalls: (params = {}) => {
        const queryString = new URLSearchParams(params).toString();
        return api.request(`/api/v1/calls?${queryString}`);
    },
    getCallStats: (hours = 24) => api.request(`/api/v1/calls/stats?hours=${hours}`),
    getCallDetails: (id) => api.request(`/api/v1/calls/${id}`),
    getCallByCorrelation: (correlationId) => api.request(`/api/v1/calls/by-correlation/${correlationId}`),
    makeOutboundCall: (data) => api.request('/api/v1/calls/outbound', {
        method: 'POST',
        body: JSON.stringify(data)
    }),
    retryCall: (id) => api.request(`/api/v1/calls/${id}/retry`, { method: 'POST' }),
    
    // Logs
    getLogs: (params = {}) => {
        const queryString = new URLSearchParams(params).toString();
        return api.request(`/api/v1/logs?${queryString}`);
    },
    getRecentLogs: (minutes = 60) => api.request(`/api/v1/logs/recent?minutes=${minutes}`),
    getLogsByCorrelation: (correlationId) => api.request(`/api/v1/logs/by-correlation/${correlationId}`),
    getEventTypes: () => api.request('/api/v1/logs/event-types'),
    
    // DNC
    getDNCList: (params = {}) => {
        const queryString = new URLSearchParams(params).toString();
        return api.request(`/api/v1/dnc?${queryString}`);
    },
    checkDNC: (phone) => api.request(`/api/v1/dnc/check/${phone}`),
    addToDNC: (data) => api.request('/api/v1/dnc', {
        method: 'POST',
        body: JSON.stringify(data)
    }),
    removeFromDNC: (phone) => api.request(`/api/v1/dnc/${phone}`, { method: 'DELETE' }),
    
    // Knowledge Base
    getDocuments: (params = {}) => {
        const queryString = new URLSearchParams(params).toString();
        return api.request(`/api/v1/knowledge-base/documents?${queryString}`);
    },
    getSourceTags: () => api.request('/api/v1/knowledge-base/source-tags'),
    uploadDocument: (formData) => {
        return fetch(`${CONFIG.API_BASE_URL}/api/v1/knowledge-base/documents/upload`, {
            method: 'POST',
            body: formData
        }).then(r => r.json());
    },
    deleteDocument: (id) => api.request(`/api/v1/knowledge-base/documents/${id}`, { method: 'DELETE' }),
    queryKnowledgeBase: (data) => api.request('/api/v1/knowledge-base/query', {
        method: 'POST',
        body: JSON.stringify(data)
    })
};

// ============================================
// Toast Notifications
// ============================================
const toast = {
    container: document.getElementById('toastContainer'),
    
    show(message, type = 'info', title = '') {
        const toastEl = document.createElement('div');
        toastEl.className = `toast ${type}`;
        
        const icons = {
            success: 'fa-check-circle',
            error: 'fa-exclamation-circle',
            warning: 'fa-exclamation-triangle',
            info: 'fa-info-circle'
        };
        
        toastEl.innerHTML = `
            <i class="fas ${icons[type]} toast-icon"></i>
            <div class="toast-content">
                ${title ? `<div class="toast-title">${title}</div>` : ''}
                <div class="toast-message">${message}</div>
            </div>
            <button class="toast-close" onclick="this.parentElement.remove()">
                <i class="fas fa-times"></i>
            </button>
        `;
        
        this.container.appendChild(toastEl);
        
        setTimeout(() => {
            toastEl.style.opacity = '0';
            toastEl.style.transform = 'translateX(100%)';
            setTimeout(() => toastEl.remove(), 300);
        }, 5000);
    },
    
    success(message, title) { this.show(message, 'success', title); },
    error(message, title) { this.show(message, 'error', title); },
    warning(message, title) { this.show(message, 'warning', title); },
    info(message, title) { this.show(message, 'info', title); }
};

// ============================================
// Loading Overlay
// ============================================
const loading = {
    overlay: document.getElementById('loadingOverlay'),
    
    show() { this.overlay.classList.add('active'); },
    hide() { this.overlay.classList.remove('active'); }
};

// ============================================
// Navigation
// ============================================
const navigation = {
    init() {
        // Sidebar toggle
        document.getElementById('sidebarToggle').addEventListener('click', () => {
            document.getElementById('sidebar').classList.toggle('collapsed');
        });
        
        // Navigation items
        document.querySelectorAll('.nav-item').forEach(item => {
            item.addEventListener('click', (e) => {
                e.preventDefault();
                const page = item.dataset.page;
                this.navigateTo(page);
            });
        });
        
        // Initial navigation based on hash
        const hash = window.location.hash.slice(1);
        if (hash) {
            this.navigateTo(hash);
        }
    },
    
    navigateTo(page) {
        // Update active nav item
        document.querySelectorAll('.nav-item').forEach(item => {
            item.classList.remove('active');
            if (item.dataset.page === page) {
                item.classList.add('active');
            }
        });
        
        // Hide all pages
        document.querySelectorAll('.page').forEach(p => p.classList.add('hidden'));
        
        // Show target page
        const targetPage = document.getElementById(`${page}-page`);
        if (targetPage) {
            targetPage.classList.remove('hidden');
        }
        
        // Update page title
        const titles = {
            'dashboard': 'Dashboard',
            'calls': 'Call Sessions',
            'make-call': 'Make Outbound Call',
            'logs': 'Audit Logs',
            'dnc': 'Do Not Call List',
            'knowledge': 'Knowledge Base',
            'system': 'System Status'
        };
        document.getElementById('pageTitle').textContent = titles[page] || 'Dashboard';
        
        // Update hash
        window.location.hash = page;
        state.currentPage = page;
        
        // Load page data
        this.loadPageData(page);
    },
    
    loadPageData(page) {
        switch(page) {
            case 'dashboard':
                dashboard.load();
                break;
            case 'calls':
                calls.load();
                break;
            case 'logs':
                logs.load();
                break;
            case 'dnc':
                dnc.load();
                break;
            case 'knowledge':
                knowledge.load();
                break;
            case 'system':
                system.load();
                break;
            case 'consultations':
                consultations.loadConsultations();
                break;
        }
    }
};

// ============================================
// Dashboard Module
// ============================================
const dashboard = {
    async load() {
        loading.show();
        try {
            await Promise.all([
                this.loadStats(),
                this.loadRecentCalls(),
                this.loadRecentLogs()
            ]);
        } catch (error) {
            toast.error('Failed to load dashboard data');
        } finally {
            loading.hide();
        }
    },
    
    async loadStats() {
        const hours = document.getElementById('statsPeriod')?.value || 24;
        const stats = await api.getCallStats(hours);
        state.stats = stats;
        
        document.getElementById('statTotalCalls').textContent = stats.total_calls || 0;
        document.getElementById('statConnected').textContent = stats.connected_calls || 0;
        document.getElementById('statEscalated').textContent = stats.escalated_calls || 0;
        document.getElementById('statFailed').textContent = stats.failed_calls || 0;
        
        document.getElementById('connectionRate').textContent = `${stats.connection_rate?.toFixed(1) || 0}%`;
        document.getElementById('escalationRate').textContent = `${stats.escalation_rate?.toFixed(1) || 0}%`;
        document.getElementById('completedCalls').textContent = stats.completed_calls || 0;
    },
    
    async loadRecentCalls() {
        const response = await api.getCalls({ limit: 5 });
        const container = document.getElementById('recentCalls');
        
        if (!response.items || response.items.length === 0) {
            container.innerHTML = '<div class="empty-state">No recent calls</div>';
            return;
        }
        
        container.innerHTML = response.items.map(call => `
            <div class="recent-call-item" onclick="calls.showDetails('${call.id}')">
                <div class="call-info">
                    <span class="call-phone">${utils.formatPhoneNumber(call.phone_e164)}</span>
                    <span class="call-meta">${call.contact_name || 'Unknown'} • ${call.direction}</span>
                </div>
                <span class="status-badge ${utils.getStatusClass(call.status)}">${call.status}</span>
            </div>
        `).join('');
    },
    
    async loadRecentLogs() {
        const response = await api.getRecentLogs(60);
        const container = document.getElementById('recentAuditLogs');
        
        if (!response.items || response.items.length === 0) {
            container.innerHTML = '<div class="empty-state">No recent logs</div>';
            return;
        }
        
        container.innerHTML = response.items.slice(0, 5).map(log => `
            <div class="audit-log-item">
                <span class="audit-log-time">${utils.formatRelativeTime(log.created_at)}</span>
                <span class="audit-log-event">${log.event_type}</span>
                <span class="audit-log-details">${JSON.stringify(log.details).slice(0, 80)}...</span>
            </div>
        `).join('');
    },
    
    init() {
        document.getElementById('statsPeriod')?.addEventListener('change', () => {
            this.loadStats();
        });
    }
};

// ============================================
// Calls Module
// ============================================
const calls = {
    async load() {
        loading.show();
        try {
            await this.fetchCalls();
            this.setupFilters();
        } catch (error) {
            toast.error('Failed to load calls');
        } finally {
            loading.hide();
        }
    },
    
    async fetchCalls() {
        const params = {
            limit: state.calls.limit,
            offset: (state.calls.page - 1) * state.calls.limit,
            ...state.calls.filters
        };
        
        // Remove empty filters
        Object.keys(params).forEach(key => {
            if (!params[key]) delete params[key];
        });
        
        const response = await api.getCalls(params);
        state.calls.items = response.items || [];
        state.calls.total = response.total || 0;
        
        this.renderCalls();
        this.updatePagination();
    },
    
    renderCalls() {
        const tbody = document.getElementById('callsTableBody');
        
        if (state.calls.items.length === 0) {
            tbody.innerHTML = '<tr><td colspan="9" class="text-center">No calls found</td></tr>';
            return;
        }
        
        tbody.innerHTML = state.calls.items.map(call => `
            <tr>
                <td>${utils.formatPhoneNumber(call.phone_e164)}</td>
                <td>${call.contact_name || '-'}</td>
                <td><span class="status-badge ${utils.getStatusClass(call.status)}">${call.status}</span></td>
                <td>${call.disposition || '-'}</td>
                <td>${call.direction}</td>
                <td><span class="channel-badge ${call.channel}">${call.channel}</span></td>
                <td>${utils.formatDuration(call.duration_seconds)}</td>
                <td>${utils.formatRelativeTime(call.created_at)}</td>
                <td>
                    <button class="btn btn-sm btn-secondary" onclick="calls.showDetails('${call.id}')">
                        <i class="fas fa-eye"></i>
                    </button>
                </td>
            </tr>
        `).join('');
    },
    
    updatePagination() {
        const hasMore = (state.calls.page * state.calls.limit) < state.calls.total;
        document.getElementById('prevPage').disabled = state.calls.page === 1;
        document.getElementById('nextPage').disabled = !hasMore;
        document.getElementById('currentPage').textContent = state.calls.page;
    },
    
    setupFilters() {
        const applyFilters = utils.debounce(() => {
            state.calls.filters = {
                phone_filter: document.getElementById('phoneFilter').value,
                status_filter: document.getElementById('statusFilter').value,
                disposition_filter: document.getElementById('dispositionFilter').value,
                direction_filter: document.getElementById('directionFilter').value,
                channel_filter: document.getElementById('channelFilter').value,
                date_from: document.getElementById('dateFrom').value,
                date_to: document.getElementById('dateTo').value
            };
            state.calls.page = 1;
            this.fetchCalls();
        }, 300);
        
        ['phoneFilter', 'statusFilter', 'dispositionFilter', 'directionFilter', 'channelFilter', 'dateFrom', 'dateTo']
            .forEach(id => {
                document.getElementById(id)?.addEventListener('change', applyFilters);
                document.getElementById(id)?.addEventListener('input', applyFilters);
            });
        
        document.getElementById('resetFilters')?.addEventListener('click', () => {
            ['phoneFilter', 'statusFilter', 'dispositionFilter', 'directionFilter', 'channelFilter', 'dateFrom', 'dateTo']
                .forEach(id => document.getElementById(id).value = '');
            state.calls.filters = {};
            state.calls.page = 1;
            this.fetchCalls();
        });
        
        document.getElementById('prevPage')?.addEventListener('click', () => {
            if (state.calls.page > 1) {
                state.calls.page--;
                this.fetchCalls();
            }
        });
        
        document.getElementById('nextPage')?.addEventListener('click', () => {
            const hasMore = (state.calls.page * state.calls.limit) < state.calls.total;
            if (hasMore) {
                state.calls.page++;
                this.fetchCalls();
            }
        });
    },
    
    async showDetails(callId) {
        loading.show();
        try {
            const call = await api.getCallDetails(callId);
            this.renderCallDetails(call);
            document.getElementById('callDetailModal').classList.add('active');
        } catch (error) {
            toast.error('Failed to load call details');
        } finally {
            loading.hide();
        }
    },
    
    renderCallDetails(call) {
        const body = document.getElementById('callDetailBody');
        
        const canRetry = ['no_answer', 'call_failed', 'no_response', 'voicemail_left'].includes(call.disposition);
        document.getElementById('retryCallBtn').style.display = canRetry ? 'flex' : 'none';
        document.getElementById('retryCallBtn').onclick = () => this.retryCall(call.id);
        
        body.innerHTML = `
            <div class="call-detail-grid">
                <div class="call-detail-section">
                    <h4>Call Information</h4>
                    <div class="detail-row">
                        <span class="detail-label">Phone Number</span>
                        <span class="detail-value">${utils.formatPhoneNumber(call.phone_e164)}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Contact Name</span>
                        <span class="detail-value">${call.contact_name || '-'}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Status</span>
                        <span class="detail-value"><span class="status-badge ${utils.getStatusClass(call.status)}">${call.status}</span></span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Disposition</span>
                        <span class="detail-value">${call.disposition || '-'}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Direction</span>
                        <span class="detail-value">${call.direction}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Duration</span>
                        <span class="detail-value">${utils.formatDuration(call.duration_seconds)}</span>
                    </div>
                </div>
                
                <div class="call-detail-section">
                    <h4>Attempt Information</h4>
                    <div class="detail-row">
                        <span class="detail-label">Correlation ID</span>
                        <span class="detail-value" style="font-size:0.75rem">${call.voice_trigger_id}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Attempt Number</span>
                        <span class="detail-value">${call.attempt_number} / ${call.max_attempts}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Was Connected</span>
                        <span class="detail-value">${call.was_connected ? 'Yes' : 'No'}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Voicemail Left</span>
                        <span class="detail-value">${call.voicemail_left ? 'Yes' : 'No'}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Transferred</span>
                        <span class="detail-value">${call.was_transferred ? 'Yes' : 'No'}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Escalation Required</span>
                        <span class="detail-value">${call.escalation_required ? 'Yes' : 'No'}</span>
                    </div>
                </div>
            </div>
            
            ${call.transcript ? `
                <div style="margin-top:1.5rem">
                    <h4>Transcript</h4>
                    <div class="transcript-box">${utils.sanitizeHTML(call.transcript)}</div>
                </div>
            ` : ''}
            
            ${call.recording_url ? `
                <div style="margin-top:1.5rem">
                    <h4>Recording</h4>
                    <audio controls src="${call.recording_url}" style="width:100%"></audio>
                </div>
            ` : ''}
        `;
    },
    
    async retryCall(callId) {
        loading.show();
        try {
            const result = await api.retryCall(callId);
            if (result.success) {
                toast.success('Call retry initiated successfully');
                document.getElementById('callDetailModal').classList.remove('active');
                this.fetchCalls();
            } else {
                toast.error(result.error || 'Failed to retry call');
            }
        } catch (error) {
            toast.error('Failed to retry call');
        } finally {
            loading.hide();
        }
    }
};

// ============================================
// Outbound Call Module
// ============================================
const outboundCall = {
    init() {
        const form = document.getElementById('outboundCallForm');
        form?.addEventListener('submit', (e) => {
            e.preventDefault();
            this.submit();
        });
    },
    
    async submit() {
        loading.show();
        try {
            const contextValue = document.getElementById('callContext').value.trim();
            let context = {};
            if (contextValue) {
                try {
                    context = JSON.parse(contextValue);
                } catch {
                    toast.error('Invalid JSON in context field');
                    loading.hide();
                    return;
                }
            }
            
            const data = {
                contact: {
                    phone_e164: document.getElementById('callPhone').value,
                    name: document.getElementById('callName').value || null,
                    call_window_start: document.getElementById('callWindowStart').value || null,
                    call_window_end: document.getElementById('callWindowEnd').value || null,
                    timezone: document.getElementById('callTimezone').value
                },
                policy: {
                    max_attempts: parseInt(document.getElementById('maxAttempts').value),
                    retry_interval_minutes: parseInt(document.getElementById('retryInterval').value),
                    timebox_hours: parseInt(document.getElementById('timeboxHours').value)
                },
                context: context,
                skip_validation: false
            };
            
            const result = await api.makeOutboundCall(data);
            
            if (result.success) {
                toast.success(`Call initiated! Correlation ID: ${result.voice_trigger_id}`, 'Success');
                document.getElementById('outboundCallForm').reset();
            } else {
                toast.error(result.error || 'Failed to initiate call');
            }
        } catch (error) {
            toast.error(error.message || 'Failed to initiate call');
        } finally {
            loading.hide();
        }
    }
};

// ============================================
// Logs Module
// ============================================
const logs = {
    async load() {
        loading.show();
        try {
            await Promise.all([
                this.fetchLogs(),
                this.loadEventTypes()
            ]);
            this.setupFilters();
        } catch (error) {
            toast.error('Failed to load logs');
        } finally {
            loading.hide();
        }
    },
    
    async fetchLogs() {
        const params = {
            limit: state.logs.limit,
            offset: (state.logs.page - 1) * state.logs.limit,
            voice_trigger_id: document.getElementById('logCorrelationFilter')?.value || undefined,
            event_type: document.getElementById('logEventTypeFilter')?.value || undefined,
            date_from: document.getElementById('logDateFrom')?.value || undefined,
            date_to: document.getElementById('logDateTo')?.value || undefined
        };
        
        // Remove empty params
        Object.keys(params).forEach(key => {
            if (!params[key]) delete params[key];
        });
        
        const response = await api.getLogs(params);
        state.logs.items = response.items || [];
        state.logs.total = response.total || 0;
        
        this.renderLogs();
        this.updatePagination();
    },
    
    renderLogs() {
        const tbody = document.getElementById('logsTableBody');
        
        if (state.logs.items.length === 0) {
            tbody.innerHTML = '<tr><td colspan="4" class="text-center">No logs found</td></tr>';
            return;
        }
        
        tbody.innerHTML = state.logs.items.map(log => `
            <tr>
                <td>${utils.formatDateTime(log.created_at)}</td>
                <td><span class="status-badge status-initiated">${log.event_type}</span></td>
                <td>${log.voice_trigger_id || '-'}</td>
                <td style="font-family:monospace;font-size:0.75rem;max-width:300px;overflow:hidden;text-overflow:ellipsis">
                    ${JSON.stringify(log.details)}
                </td>
            </tr>
        `).join('');
    },
    
    updatePagination() {
        const hasMore = (state.logs.page * state.logs.limit) < state.logs.total;
        document.getElementById('logsPrevPage').disabled = state.logs.page === 1;
        document.getElementById('logsNextPage').disabled = !hasMore;
        document.getElementById('logsCurrentPage').textContent = state.logs.page;
    },
    
    async loadEventTypes() {
        try {
            const types = await api.getEventTypes();
            state.eventTypes = types;
            
            const select = document.getElementById('logEventTypeFilter');
            select.innerHTML = '<option value="">All Event Types</option>' + 
                types.map(t => `<option value="${t}">${t}</option>`).join('');
        } catch (error) {
            console.error('Failed to load event types:', error);
        }
    },
    
    setupFilters() {
        const applyFilters = utils.debounce(() => {
            state.logs.page = 1;
            this.fetchLogs();
        }, 300);
        
        ['logCorrelationFilter', 'logEventTypeFilter', 'logDateFrom', 'logDateTo']
            .forEach(id => {
                document.getElementById(id)?.addEventListener('change', applyFilters);
            });
        
        document.getElementById('logsPrevPage')?.addEventListener('click', () => {
            if (state.logs.page > 1) {
                state.logs.page--;
                this.fetchLogs();
            }
        });
        
        document.getElementById('logsNextPage')?.addEventListener('click', () => {
            const hasMore = (state.logs.page * state.logs.limit) < state.logs.total;
            if (hasMore) {
                state.logs.page++;
                this.fetchLogs();
            }
        });
        
        document.getElementById('refreshLogs')?.addEventListener('click', () => {
            this.fetchLogs();
        });
    }
};

// ============================================
// DNC Module
// ============================================
const dnc = {
    async load() {
        loading.show();
        try {
            await this.fetchDNCList();
            this.setupFilters();
            this.setupEventListeners();
        } catch (error) {
            toast.error('Failed to load DNC list');
        } finally {
            loading.hide();
        }
    },
    
    async fetchDNCList() {
        const params = {
            limit: state.dnc.limit,
            offset: (state.dnc.page - 1) * state.dnc.limit,
            phone_filter: document.getElementById('dncPhoneFilter')?.value || undefined
        };
        
        Object.keys(params).forEach(key => {
            if (!params[key]) delete params[key];
        });
        
        const response = await api.getDNCList(params);
        state.dnc.items = response.items || [];
        state.dnc.total = response.total || 0;
        
        this.renderDNCList();
        this.updatePagination();
    },
    
    renderDNCList() {
        const tbody = document.getElementById('dncTableBody');
        
        if (state.dnc.items.length === 0) {
            tbody.innerHTML = '<tr><td colspan="5" class="text-center">No DNC entries found</td></tr>';
            return;
        }
        
        tbody.innerHTML = state.dnc.items.map(entry => `
            <tr>
                <td>${utils.formatPhoneNumber(entry.phone_e164)}</td>
                <td>${entry.reason || '-'}</td>
                <td>${entry.source || '-'}</td>
                <td>${utils.formatDateTime(entry.created_at)}</td>
                <td>
                    <button class="btn btn-sm btn-danger" onclick="dnc.remove('${entry.phone_e164}')">
                        <i class="fas fa-trash"></i>
                    </button>
                </td>
            </tr>
        `).join('');
    },
    
    updatePagination() {
        const hasMore = (state.dnc.page * state.dnc.limit) < state.dnc.total;
        document.getElementById('dncPrevPage').disabled = state.dnc.page === 1;
        document.getElementById('dncNextPage').disabled = !hasMore;
        document.getElementById('dncCurrentPage').textContent = state.dnc.page;
    },
    
    setupFilters() {
        document.getElementById('dncPhoneFilter')?.addEventListener('input', 
            utils.debounce(() => {
                state.dnc.page = 1;
                this.fetchDNCList();
            }, 300)
        );
        
        document.getElementById('dncPrevPage')?.addEventListener('click', () => {
            if (state.dnc.page > 1) {
                state.dnc.page--;
                this.fetchDNCList();
            }
        });
        
        document.getElementById('dncNextPage')?.addEventListener('click', () => {
            const hasMore = (state.dnc.page * state.dnc.limit) < state.dnc.total;
            if (hasMore) {
                state.dnc.page++;
                this.fetchDNCList();
            }
        });
    },
    
    setupEventListeners() {
        // Add DNC modal
        document.getElementById('addDncBtn')?.addEventListener('click', () => {
            document.getElementById('addDncModal').classList.add('active');
        });
        
        document.querySelector('#addDncModal .modal-close')?.addEventListener('click', () => {
            document.getElementById('addDncModal').classList.remove('active');
        });
        
        document.getElementById('cancelAddDnc')?.addEventListener('click', () => {
            document.getElementById('addDncModal').classList.remove('active');
        });
        
        document.getElementById('confirmAddDnc')?.addEventListener('click', () => {
            this.addEntry();
        });
        
        // Check DNC
        document.getElementById('checkDncBtn')?.addEventListener('click', () => {
            this.checkNumber();
        });
    },
    
    async addEntry() {
        const phone = document.getElementById('dncPhone').value;
        if (!phone) {
            toast.error('Phone number is required');
            return;
        }
        
        loading.show();
        try {
            await api.addToDNC({
                phone_e164: phone,
                reason: document.getElementById('dncReason').value,
                source: document.getElementById('dncSource').value
            });
            toast.success('Number added to DNC list');
            document.getElementById('addDncModal').classList.remove('active');
            document.getElementById('addDncForm').reset();
            this.fetchDNCList();
        } catch (error) {
            toast.error(error.message || 'Failed to add to DNC');
        } finally {
            loading.hide();
        }
    },
    
    async remove(phone) {
        if (!confirm(`Remove ${phone} from DNC list?`)) return;
        
        loading.show();
        try {
            await api.removeFromDNC(phone);
            toast.success('Number removed from DNC list');
            this.fetchDNCList();
        } catch (error) {
            toast.error(error.message || 'Failed to remove from DNC');
        } finally {
            loading.hide();
        }
    },
    
    async checkNumber() {
        const phone = document.getElementById('dncPhoneFilter').value;
        if (!phone) {
            toast.error('Enter a phone number to check');
            return;
        }
        
        loading.show();
        try {
            const result = await api.checkDNC(phone);
            if (result.is_blocked) {
                toast.warning(`Number is on DNC list. Reason: ${result.reason || 'N/A'}`, 'Blocked');
            } else {
                toast.success('Number is NOT on DNC list', 'Clear');
            }
        } catch (error) {
            toast.error('Failed to check DNC status');
        } finally {
            loading.hide();
        }
    }
};

// ============================================
// Knowledge Base Module
// ============================================
const knowledge = {
    currentFile: null,
    
    async load() {
        this.setupTabs();
        this.setupUpload();
        this.setupQuery();
        await this.loadDocuments();
        await this.loadSourceTags();
    },
    
    setupTabs() {
        document.querySelectorAll('.kb-tab').forEach(tab => {
            tab.addEventListener('click', () => {
                const tabId = tab.dataset.tab;
                
                // Update active tab
                document.querySelectorAll('.kb-tab').forEach(t => t.classList.remove('active'));
                tab.classList.add('active');
                
                // Show content
                document.querySelectorAll('.kb-tab-content').forEach(c => c.classList.remove('active'));
                document.getElementById(`${tabId}-tab`).classList.add('active');
            });
        });
    },
    
    async loadDocuments() {
        loading.show();
        try {
            const sourceTag = document.getElementById('docSourceTagFilter')?.value;
            const params = {
                limit: state.documents.limit,
                offset: (state.documents.page - 1) * state.documents.limit
            };
            if (sourceTag) params.source_tag = sourceTag;
            
            const response = await api.getDocuments(params);
            state.documents.items = response.items || [];
            state.documents.total = response.total || 0;
            
            this.renderDocuments();
            this.updatePagination();
        } catch (error) {
            toast.error('Failed to load documents');
        } finally {
            loading.hide();
        }
    },
    
    renderDocuments() {
        const tbody = document.getElementById('documentsTableBody');
        
        if (state.documents.items.length === 0) {
            tbody.innerHTML = '<tr><td colspan="5" class="text-center">No documents found</td></tr>';
            return;
        }
        
        tbody.innerHTML = state.documents.items.map(doc => `
            <tr>
                <td>${doc.title || doc.source}</td>
                <td><span class="status-badge status-initiated">${doc.document_type}</span></td>
                <td>${doc.source_tag}</td>
                <td>${utils.formatDateTime(doc.created_at)}</td>
                <td>
                    <button class="btn btn-sm btn-danger" onclick="knowledge.deleteDoc('${doc.id}')">
                        <i class="fas fa-trash"></i>
                    </button>
                </td>
            </tr>
        `).join('');
    },
    
    updatePagination() {
        const hasMore = (state.documents.page * state.documents.limit) < state.documents.total;
        document.getElementById('docsPrevPage').disabled = state.documents.page === 1;
        document.getElementById('docsNextPage').disabled = !hasMore;
        document.getElementById('docsCurrentPage').textContent = state.documents.page;
    },
    
    async loadSourceTags() {
        try {
            const tags = await api.getSourceTags();
            const select = document.getElementById('docSourceTagFilter');
            if (select) {
                const currentVal = select.value;
                select.innerHTML = '<option value="">All Source Tags</option>' + 
                    tags.map(t => `<option value="${t}">${t}</option>`).join('');
                select.value = currentVal;
            }
            
            // Update KB query source tag options
            const kbSelect = document.getElementById('kbQuerySourceTag');
            if (kbSelect) {
                const currentVal = kbSelect.value;
                kbSelect.innerHTML = '<option value="">All</option>' + 
                    tags.map(t => `<option value="${t}">${t}</option>`).join('');
                kbSelect.value = currentVal;
            }
            
            // Update upload source tag options
            const uploadSelect = document.getElementById('uploadSourceTag');
            if (uploadSelect) {
                const currentVal = uploadSelect.value;
                uploadSelect.innerHTML = tags.map(t => `<option value="${t}">${t}</option>`).join('') +
                    '<option value="uploaded_document">uploaded_document</option>';
                if (currentVal) uploadSelect.value = currentVal;
            }
        } catch (error) {
            console.error('Failed to load source tags:', error);
        }
    },
    
    setupUpload() {
        const uploadArea = document.getElementById('uploadArea');
        const fileInput = document.getElementById('fileInput');
        
        uploadArea?.addEventListener('click', () => fileInput?.click());
        
        uploadArea?.addEventListener('dragover', (e) => {
            e.preventDefault();
            uploadArea.classList.add('dragover');
        });
        
        uploadArea?.addEventListener('dragleave', () => {
            uploadArea.classList.remove('dragover');
        });
        
        uploadArea?.addEventListener('drop', (e) => {
            e.preventDefault();
            uploadArea.classList.remove('dragover');
            const files = e.dataTransfer.files;
            if (files.length > 0) {
                this.handleFileSelect(files[0]);
            }
        });
        
        fileInput?.addEventListener('change', (e) => {
            if (e.target.files.length > 0) {
                this.handleFileSelect(e.target.files[0]);
            }
        });
        
        document.getElementById('removeFile')?.addEventListener('click', () => {
            this.currentFile = null;
            document.getElementById('fileInfo').style.display = 'none';
            document.getElementById('uploadBtn').disabled = true;
            fileInput.value = '';
        });
        
        document.getElementById('uploadForm')?.addEventListener('submit', (e) => {
            e.preventDefault();
            this.uploadFile();
        });
        
        // Filter change
        document.getElementById('docSourceTagFilter')?.addEventListener('change', () => {
            state.documents.page = 1;
            this.loadDocuments();
        });
        
        document.getElementById('docsPrevPage')?.addEventListener('click', () => {
            if (state.documents.page > 1) {
                state.documents.page--;
                this.loadDocuments();
            }
        });
        
        document.getElementById('docsNextPage')?.addEventListener('click', () => {
            const hasMore = (state.documents.page * state.documents.limit) < state.documents.total;
            if (hasMore) {
                state.documents.page++;
                this.loadDocuments();
            }
        });
        
        document.getElementById('refreshDocs')?.addEventListener('click', () => {
            this.loadDocuments();
        });
    },
    
    handleFileSelect(file) {
        const allowedTypes = ['.pdf', '.txt', '.docx', '.md', '.markdown'];
        const ext = '.' + file.name.split('.').pop().toLowerCase();
        
        if (!allowedTypes.includes(ext)) {
            toast.error('Invalid file type. Allowed: PDF, TXT, DOCX, MD');
            return;
        }
        
        this.currentFile = file;
        document.getElementById('selectedFileName').textContent = file.name;
        document.getElementById('fileInfo').style.display = 'flex';
        document.getElementById('uploadBtn').disabled = false;
    },
    
    async uploadFile() {
        if (!this.currentFile) return;
        
        loading.show();
        const progressEl = document.getElementById('uploadProgress');
        const progressFill = document.getElementById('progressFill');
        
        try {
            progressEl.style.display = 'block';
            progressFill.style.width = '30%';
            
            const formData = new FormData();
            formData.append('file', this.currentFile);
            formData.append('source_tag', document.getElementById('uploadSourceTag').value);
            
            const metadataValue = document.getElementById('uploadMetadata').value.trim();
            if (metadataValue) {
                try {
                    JSON.parse(metadataValue); // Validate
                    formData.append('metadata', metadataValue);
                } catch {
                    toast.error('Invalid JSON in metadata');
                    loading.hide();
                    return;
                }
            }
            
            progressFill.style.width = '60%';
            
            const result = await api.uploadDocument(formData);
            
            progressFill.style.width = '100%';
            
            if (result.success) {
                toast.success(`Document uploaded! ${result.chunks_added} chunks added to namespace: ${result.namespace}`);
                document.getElementById('uploadForm').reset();
                this.currentFile = null;
                document.getElementById('fileInfo').style.display = 'none';
                document.getElementById('uploadBtn').disabled = true;
                progressEl.style.display = 'none';
                progressFill.style.width = '0%';
                this.loadDocuments();
            } else {
                toast.error(result.errors?.join(', ') || 'Upload failed');
            }
        } catch (error) {
            toast.error(error.message || 'Failed to upload document');
        } finally {
            loading.hide();
            setTimeout(() => {
                progressEl.style.display = 'none';
                progressFill.style.width = '0%';
            }, 1000);
        }
    },
    
    async deleteDoc(docId) {
        if (!confirm('Delete this document?')) return;
        
        loading.show();
        try {
            await api.deleteDocument(docId);
            toast.success('Document deleted');
            this.loadDocuments();
        } catch (error) {
            toast.error('Failed to delete document');
        } finally {
            loading.hide();
        }
    },
    
    setupQuery() {
        document.getElementById('kbQueryForm')?.addEventListener('submit', (e) => {
            e.preventDefault();
            this.queryKB();
        });
    },
    
    async queryKB() {
        loading.show();
        try {
            const query = document.getElementById('kbQuery').value;
            const k = parseInt(document.getElementById('kbQueryK').value);
            const sourceTag = document.getElementById('kbQuerySourceTag').value;
            const minScore = parseFloat(document.getElementById('kbQueryMinScore').value);
            
            const result = await api.queryKnowledgeBase({
                query,
                k,
                source_tag: sourceTag || undefined,
                min_score: minScore
            });
            
            this.renderQueryResults(result);
        } catch (error) {
            toast.error('Failed to query knowledge base');
        } finally {
            loading.hide();
        }
    },
    
    renderQueryResults(result) {
        const container = document.getElementById('queryResults');
        const list = document.getElementById('resultsList');
        
        container.style.display = 'block';
        
        if (!result.results || result.results.length === 0) {
            list.innerHTML = '<div class="empty-state">No results found</div>';
            return;
        }
        
        list.innerHTML = result.results.map(r => `
            <div class="result-item">
                <div class="result-header">
                    <span class="result-source">${r.source} (${r.source_tag})</span>
                    <span class="result-score">Score: ${(r.score * 100).toFixed(1)}%</span>
                </div>
                <div class="result-content">${utils.sanitizeHTML(r.content)}</div>
            </div>
        `).join('');
    }
};

// ============================================
// System Module
// ============================================
const system = {
    async load() {
        loading.show();
        try {
            await Promise.all([
                this.loadStatus(),
                this.loadKillSwitch()
            ]);
        } catch (error) {
            toast.error('Failed to load system status');
        } finally {
            loading.hide();
        }
    },
    
    async loadStatus() {
        try {
            const health = await api.health();
            const detailed = await api.getDetailedHealth();
            const config = await api.getSystemConfig();
            
            // Update status badges
            const getStatusClass = (status) => {
                if (status === 'healthy' || status === 'configured') return 'healthy';
                if (status === 'unhealthy') return 'unhealthy';
                return 'warning';
            };
            
            document.getElementById('apiStatusBadge').className = `status-badge ${getStatusClass('healthy')}`;
            document.getElementById('apiStatusBadge').textContent = 'Online';
            
            if (detailed.components) {
                const db = detailed.components.database;
                document.getElementById('dbStatusBadge').className = `status-badge ${getStatusClass(db?.status)}`;
                document.getElementById('dbStatusBadge').textContent = db?.status === 'healthy' ? 'Healthy' : db?.status || 'Unknown';
                
                const redis = detailed.components.redis;
                document.getElementById('redisStatusBadge').className = `status-badge ${getStatusClass(redis?.status)}`;
                document.getElementById('redisStatusBadge').textContent = redis?.status === 'healthy' ? 'Healthy' : redis?.status || 'Not Configured';
                
                const vector = detailed.components.vector_store;
                document.getElementById('vectorStatusBadge').className = `status-badge ${getStatusClass(vector?.status)}`;
                document.getElementById('vectorStatusBadge').textContent = vector?.status === 'healthy' ? 'Healthy' : vector?.status || 'Unknown';
                
                const livekit = detailed.components.livekit;
                document.getElementById('livekitStatusBadge').className = `status-badge ${getStatusClass(livekit?.status)}`;
                document.getElementById('livekitStatusBadge').textContent = livekit?.status === 'configured' ? 'Configured' : livekit?.status || 'Not Configured';
            }
            
            // Render config
            const configList = document.getElementById('configList');
            configList.innerHTML = `
                <div class="call-detail-section">
                    <h4>Application</h4>
                    <div class="detail-row">
                        <span class="detail-label">Name</span>
                        <span class="detail-value">${config.app_name}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Version</span>
                        <span class="detail-value">${config.app_version}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Environment</span>
                        <span class="detail-value">${config.environment}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Tenant ID</span>
                        <span class="detail-value">${config.tenant_id}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Organization</span>
                        <span class="detail-value">${config.org_name}</span>
                    </div>
                </div>
                <div class="call-detail-section" style="margin-top:1rem">
                    <h4>RAG Configuration</h4>
                    <div class="detail-row">
                        <span class="detail-label">Chunk Size</span>
                        <span class="detail-value">${config.rag?.chunk_size}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Chunk Overlap</span>
                        <span class="detail-value">${config.rag?.chunk_overlap}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Min Score</span>
                        <span class="detail-value">${config.rag?.min_score}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Pinecone Index</span>
                        <span class="detail-value">${config.rag?.pinecone_index}</span>
                    </div>
                </div>
                <div class="call-detail-section" style="margin-top:1rem">
                    <h4>Call Policy Defaults</h4>
                    <div class="detail-row">
                        <span class="detail-label">Max Attempts</span>
                        <span class="detail-value">${config.call_policy?.default_max_attempts}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Retry Interval</span>
                        <span class="detail-value">${config.call_policy?.default_retry_interval_minutes} min</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Timebox</span>
                        <span class="detail-value">${config.call_policy?.default_timebox_hours} hours</span>
                    </div>
                </div>
            `;
            
            // Update sidebar status
            const statusDot = document.querySelector('.status-dot');
            statusDot.classList.add('online');
            document.querySelector('.status-text').textContent = 'Connected';
            
        } catch (error) {
            console.error('Failed to load status:', error);
            document.getElementById('apiStatusBadge').className = 'status-badge unhealthy';
            document.getElementById('apiStatusBadge').textContent = 'Offline';
        }
    },
    
    async loadKillSwitch() {
        try {
            const status = await api.getKillSwitch();
            this.updateKillSwitchUI(status.enabled);
        } catch (error) {
            console.error('Failed to load kill switch:', error);
        }
    },
    
    updateKillSwitchUI(enabled) {
        const indicator = document.getElementById('killSwitchIndicator');
        const state = document.getElementById('killSwitchState');
        const message = document.getElementById('killSwitchMessage');
        
        if (enabled) {
            indicator.className = 'kill-switch-indicator enabled';
            indicator.innerHTML = '<i class="fas fa-ban"></i>';
            state.textContent = 'Kill Switch ENABLED';
            state.style.color = 'var(--danger-color)';
            message.textContent = 'All outbound calls are currently blocked';
        } else {
            indicator.className = 'kill-switch-indicator disabled';
            indicator.innerHTML = '<i class="fas fa-check-circle"></i>';
            state.textContent = 'Kill Switch DISABLED';
            state.style.color = 'var(--success-color)';
            message.textContent = 'Outbound calls are allowed';
        }
    },
    
    init() {
        document.getElementById('refreshSystemStatus')?.addEventListener('click', () => {
            this.load();
        });
        
        document.getElementById('enableKillSwitch')?.addEventListener('click', async () => {
            loading.show();
            try {
                await api.setKillSwitch('enable');
                toast.success('Kill switch enabled - calls blocked');
                this.updateKillSwitchUI(true);
            } catch (error) {
                toast.error('Failed to enable kill switch');
            } finally {
                loading.hide();
            }
        });
        
        document.getElementById('disableKillSwitch')?.addEventListener('click', async () => {
            loading.show();
            try {
                await api.setKillSwitch('disable');
                toast.success('Kill switch disabled - calls allowed');
                this.updateKillSwitchUI(false);
            } catch (error) {
                toast.error('Failed to disable kill switch');
            } finally {
                loading.hide();
            }
        });
    }
};

// ============================================
// Global Event Listeners
// ============================================
document.addEventListener('DOMContentLoaded', () => {
    // Initialize navigation
    navigation.init();
    
    // Initialize modules
    dashboard.init();
    outboundCall.init();
    consultations.init();
    system.init();
    
    // Close modals on outside click
    document.querySelectorAll('.modal').forEach(modal => {
        modal.addEventListener('click', (e) => {
            if (e.target === modal) {
                modal.classList.remove('active');
            }
        });
    });
    
    // Close call detail modal
    document.getElementById('closeCallDetail')?.addEventListener('click', () => {
        document.getElementById('callDetailModal').classList.remove('active');
    });
    
    // Refresh button
    document.getElementById('refreshBtn')?.addEventListener('click', () => {
        navigation.loadPageData(state.currentPage);
        toast.info('Data refreshed');
    });
    
    // Kill switch button in header
    document.getElementById('killSwitchBtn')?.addEventListener('click', () => {
        navigation.navigateTo('system');
    });
    
    // Initial API status check
    api.health()
        .then(() => {
            const statusDot = document.querySelector('.status-dot');
            statusDot.classList.add('online');
            document.querySelector('.status-text').textContent = 'Connected';
        })
        .catch(() => {
            const statusDot = document.querySelector('.status-dot');
            statusDot.classList.add('offline');
            document.querySelector('.status-text').textContent = 'Disconnected';
            toast.error('API is not reachable. Please check if the server is running on localhost:8000', 'Connection Error');
        });
    
    // Auto-refresh dashboard every 30 seconds
    setInterval(() => {
        if (state.currentPage === 'dashboard') {
            dashboard.loadStats();
            dashboard.loadRecentCalls();
        }
    }, CONFIG.REFRESH_INTERVAL);
});

// ============================================
// Consultations Module
// ============================================
const consultations = {
    items: [],
    page: 1,
    limit: 10,
    filters: {},
    
    init() {
        this.setupEventListeners();
    },
    
    setupEventListeners() {
        // Create consultation button
        document.getElementById('createConsultationBtn')?.addEventListener('click', () => {
            this.showCreateModal();
        });
        
        // Refresh button
        document.getElementById('refreshConsultations')?.addEventListener('click', () => {
            this.loadConsultations();
        });
        
        // Add Holiday button
        document.getElementById('addHolidayBtn')?.addEventListener('click', () => {
            this.showHolidayModal();
        });
        
        // Filters
        ['consultationPhoneFilter', 'consultationStatusFilter', 'consultationDateFrom', 'consultationDateTo']
            .forEach(id => {
                document.getElementById(id)?.addEventListener('change', () => this.applyFilters());
                document.getElementById(id)?.addEventListener('input', () => this.applyFilters());
            });
        
        // Pagination
        document.getElementById('consultationsPrevPage')?.addEventListener('click', () => {
            if (this.page > 1) {
                this.page--;
                this.renderConsultations();
                this.updatePagination();
            }
        });
        
        document.getElementById('consultationsNextPage')?.addEventListener('click', () => {
            const hasMore = (this.page * this.limit) < this.items.length;
            if (hasMore) {
                this.page++;
                this.renderConsultations();
                this.updatePagination();
            }
        });
    },
    
    async loadConsultations() {
        try {
            const phone = document.getElementById('consultationPhoneFilter')?.value || '';
            const status = document.getElementById('consultationStatusFilter')?.value || '';
            const dateFrom = document.getElementById('consultationDateFrom')?.value || '';
            const dateTo = document.getElementById('consultationDateTo')?.value || '';
            
            const params = new URLSearchParams();
            if (phone) params.append('phone_number', phone);
            if (status) params.append('status_filter', status);
            if (dateFrom) params.append('from_date', dateFrom);
            if (dateTo) params.append('to_date', dateTo);
            
            // If they are applying filters, we want to set upcoming_only=false so they can search past/cancelled/all consultations!
            if (phone || status || dateFrom || dateTo) {
                params.append('upcoming_only', 'false');
            } else {
                params.append('upcoming_only', 'true');
            }
            
            params.append('limit', 100); // Fetch a good amount for client side pagination
            
            const list = await api.get(`/api/v1/consultations?${params}`);
            this.items = list || [];
            this.renderConsultations();
            this.updatePagination();
            
            // Load business hours and holidays too
            this.loadBusinessHours();
            this.loadHolidays();
        } catch (error) {
            console.error('Failed to load consultations:', error);
            toast.error('Failed to load consultations');
        }
    },
    
    applyFilters() {
        this.page = 1;
        this.loadConsultations();
    },
    
    renderConsultations() {
        const tbody = document.getElementById('consultationsTableBody');
        if (!tbody) return;
        
        if (this.items.length === 0) {
            tbody.innerHTML = '<tr><td colspan="8" class="text-center">No consultations found</td></tr>';
            return;
        }
        
        const start = (this.page - 1) * this.limit;
        const end = start + this.limit;
        const paginatedItems = this.items.slice(start, end);
        
        tbody.innerHTML = paginatedItems.map(consultation => `
            <tr>
                <td><code>${consultation.consultation_id.substring(0, 12)}...</code></td>
                <td>${utils.formatPhoneNumber(consultation.phone_number)}</td>
                <td>${consultation.topic.substring(0, 30)}${consultation.topic.length > 30 ? '...' : ''}</td>
                <td>${utils.formatDate(consultation.consultation_date)}</td>
                <td>${consultation.start_time}</td>
                <td>${consultation.duration_minutes} min</td>
                <td><span class="status-badge ${this.getStatusClass(consultation.status)}">${consultation.status.toLowerCase()}</span></td>
                <td>
                    <button class="btn btn-sm btn-secondary" title="Edit details" onclick="consultations.showEditModal('${consultation.consultation_id}')">
                        <i class="fas fa-edit"></i>
                    </button>
                    <button class="btn btn-sm btn-danger" title="Cancel/Delete" onclick="consultations.cancelConsultation('${consultation.consultation_id}')">
                        <i class="fas fa-trash"></i>
                    </button>
                </td>
            </tr>
        `).join('');
    },
    
    getStatusClass(status) {
        if (!status) return '';
        const statusMap = {
            'scheduled': 'warning',
            'completed': 'healthy',
            'cancelled': 'unhealthy',
            'rescheduled': 'warning',
            'no_show': 'unhealthy'
        };
        return statusMap[status.toLowerCase()] || '';
    },
    
    updatePagination() {
        const hasMore = (this.page * this.limit) < this.items.length;
        const prevBtn = document.getElementById('consultationsPrevPage');
        const nextBtn = document.getElementById('consultationsNextPage');
        const currentSpan = document.getElementById('consultationsCurrentPage');
        
        if (prevBtn) prevBtn.disabled = this.page === 1;
        if (nextBtn) nextBtn.disabled = !hasMore;
        if (currentSpan) currentSpan.textContent = this.page;
    },
    
    showCreateModal() {
        document.getElementById('consultationModalTitle').textContent = 'Create Consultation';
        document.getElementById('consultationIdField').value = '';
        document.getElementById('consultationForm').reset();
        document.getElementById('consFormStatusGroup').style.display = 'none';
        document.getElementById('consultationModal').classList.add('active');
    },
    
    async showEditModal(consultationId) {
        try {
            const consultation = await api.get(`/api/v1/consultations/${consultationId}`);
            if (!consultation) return;
            
            this.activeItem = consultation; // Store the original item for change-detection
            
            document.getElementById('consultationModalTitle').textContent = 'Edit Consultation';
            document.getElementById('consultationIdField').value = consultation.consultation_id;
            document.getElementById('consFormPhone').value = consultation.phone_number;
            document.getElementById('consFormTopic').value = consultation.topic;
            document.getElementById('consFormDate').value = consultation.consultation_date;
            document.getElementById('consFormTime').value = consultation.start_time;
            document.getElementById('consFormDuration').value = consultation.duration_minutes;
            document.getElementById('consFormNotes').value = consultation.notes || '';
            document.getElementById('consFormStatus').value = consultation.status.toLowerCase();
            
            document.getElementById('consFormStatusGroup').style.display = 'block';
            document.getElementById('consultationModal').classList.add('active');
        } catch (error) {
            console.error('Failed to load consultation:', error);
            toast.error('Failed to load consultation details');
        }
    },
    
    hideModal() {
        document.getElementById('consultationModal').classList.remove('active');
        this.activeItem = null;
    },
    
    async saveConsultation() {
        const id = document.getElementById('consultationIdField').value;
        const phone_number = document.getElementById('consFormPhone').value;
        const topic = document.getElementById('consFormTopic').value;
        const consultation_date = document.getElementById('consFormDate').value;
        const start_time = document.getElementById('consFormTime').value;
        const duration_minutes = parseInt(document.getElementById('consFormDuration').value);
        const notes = document.getElementById('consFormNotes').value;
        const status = document.getElementById('consFormStatus').value;
        
        if (!phone_number || !topic || !consultation_date || !start_time) {
            toast.error('Please fill in all required fields');
            return;
        }
        
        try {
            if (id) {
                // Update mode with change-detection and separate API calls
                const original = this.activeItem;
                if (!original) return;
                
                const timeChanged = (
                    consultation_date !== original.consultation_date ||
                    start_time !== original.start_time ||
                    duration_minutes !== original.duration_minutes
                );
                
                const dataChanged = (
                    phone_number !== original.phone_number ||
                    topic !== original.topic ||
                    notes !== (original.notes || '') ||
                    status !== original.status.toLowerCase()
                );
                
                if (!timeChanged && !dataChanged) {
                    toast.info('No changes detected');
                    this.hideModal();
                    return;
                }
                
                // Call /time if time changed
                if (timeChanged) {
                    await api.put(`/api/v1/consultations/${id}/time`, {
                        consultation_date,
                        start_time,
                        duration_minutes,
                        timezone: 'UTC'
                    });
                }
                
                // Call /data if other data changed
                if (dataChanged) {
                    await api.put(`/api/v1/consultations/${id}/data`, {
                        phone_number,
                        topic,
                        notes,
                        status
                    });
                }
                
                toast.success('Consultation updated successfully');
            } else {
                // Create mode
                const payload = {
                    phone_number,
                    topic,
                    consultation_date,
                    start_time,
                    duration_minutes,
                    timezone: 'UTC',
                    notes
                };
                await api.post('/api/v1/consultations', payload);
                toast.success('Consultation scheduled successfully');
            }
            this.hideModal();
            this.loadConsultations();
        } catch (error) {
            console.error('Failed to save consultation:', error);
            toast.error(error.detail || 'Failed to save consultation details. Ensure slot is available.');
        }
    },
    
    async cancelConsultation(consultationId) {
        const action = prompt('Type "cancel" to mark as Cancelled, or "delete" to permanently delete from database:');
        if (!action) return;
        
        const lowercaseAction = action.toLowerCase().trim();
        if (lowercaseAction !== 'cancel' && lowercaseAction !== 'delete') {
            toast.error('Invalid selection. Action cancelled.');
            return;
        }
        
        try {
            if (lowercaseAction === 'delete') {
                await api.delete(`/api/v1/consultations/${consultationId}?hard_delete=true`);
                toast.success('Consultation permanently deleted from database');
            } else {
                await api.delete(`/api/v1/consultations/${consultationId}`);
                toast.success('Consultation soft-cancelled successfully');
            }
            this.loadConsultations();
        } catch (error) {
            console.error('Failed to cancel/delete consultation:', error);
            toast.error('Failed to perform deletion');
        }
    },
    
    async loadBusinessHours() {
        try {
            const list = await api.get('/api/v1/consultations/business-hours');
            const container = document.getElementById('businessHoursList');
            if (!container) return;
            
            if (!list || list.length === 0) {
                container.innerHTML = '<p class="text-center">No business hours configured</p>';
                return;
            }
            
            const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
            
            // Sort by day of week
            list.sort((a, b) => a.day_of_week - b.day_of_week);
            
            container.innerHTML = list.map(item => `
                <div class="business-hours-item" style="display: flex; justify-content: space-between; align-items: center; padding: 8px 12px; border-bottom: 1px solid var(--border-color);">
                    <strong style="color: var(--text-heading);">${days[item.day_of_week]}</strong>
                    <span style="font-size: 14px; font-weight: 500;">
                        ${item.is_available ? `${item.start_time.substring(0,5)} - ${item.end_time.substring(0,5)}` : '<span class="status-badge unhealthy" style="padding: 2px 6px;">Closed</span>'}
                    </span>
                </div>
            `).join('');
        } catch (error) {
            console.error('Failed to load business hours:', error);
        }
    },
    
    async loadHolidays() {
        try {
            const list = await api.get('/api/v1/consultations/holidays');
            const container = document.getElementById('holidaysList');
            if (!container) return;
            
            if (!list || list.length === 0) {
                container.innerHTML = '<p class="text-center">No holidays configured</p>';
                return;
            }
            
            container.innerHTML = list.map(item => `
                <div class="holiday-item" style="display: flex; justify-content: space-between; align-items: center; padding: 10px 12px; border-bottom: 1px solid var(--border-color);">
                    <div>
                        <strong style="color: var(--text-heading); display: block;">${item.name}</strong>
                        <span style="font-size: 12px; color: var(--text-muted);">${utils.formatDate(item.holiday_date)}</span>
                    </div>
                    <button class="btn btn-sm btn-icon" onclick="consultations.deleteHoliday('${item.id}')" title="Delete holiday" style="color: var(--text-danger); background: none; border: none; cursor: pointer;">
                        <i class="fas fa-trash-alt"></i>
                    </button>
                </div>
            `).join('');
        } catch (error) {
            console.error('Failed to load holidays:', error);
        }
    },
    
    showHolidayModal() {
        document.getElementById('holidayForm').reset();
        document.getElementById('addHolidayModal').classList.add('active');
    },
    
    hideHolidayModal() {
        document.getElementById('addHolidayModal').classList.remove('active');
    },
    
    async saveHoliday() {
        const name = document.getElementById('holidayName').value;
        const holiday_date = document.getElementById('holidayDate').value;
        const notes = document.getElementById('holidayNotes').value;
        
        if (!name || !holiday_date) {
            toast.error('Holiday name and date are required');
            return;
        }
        
        try {
            await api.post('/api/v1/consultations/holidays', {
                name,
                holiday_date,
                notes
            });
            toast.success('Holiday added successfully');
            this.hideHolidayModal();
            this.loadHolidays();
        } catch (error) {
            console.error('Failed to add holiday:', error);
            toast.error(error.detail || 'Failed to add holiday');
        }
    },
    
    async deleteHoliday(holidayId) {
        if (!confirm('Are you sure you want to delete this holiday?')) {
            return;
        }
        
        try {
            await api.delete(`/api/v1/consultations/holidays/${holidayId}`);
            toast.success('Holiday deleted successfully');
            this.loadHolidays();
        } catch (error) {
            console.error('Failed to delete holiday:', error);
            toast.error('Failed to delete holiday');
        }
    }
};

// Export for global access
window.calls = calls;
window.dnc = dnc;
window.knowledge = knowledge;
window.consultations = consultations;
