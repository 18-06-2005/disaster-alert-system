// ============================================================
// DisasterAlert — main.js (full rewrite)
// ============================================================

let currentUser = null;
let currentAlertFilter = 'all';
let allAlertsCache = [];
let selectedSmsContactId = null;
let smsContactsCache = [];

// ============================================================
// INIT
// ============================================================
document.addEventListener('DOMContentLoaded', function () {
    checkLoginStatus();
    // Periodic refresh
    setInterval(() => { if (currentUser) refreshActiveTabs(); }, 30000);
});

function refreshActiveTabs() {
    loadDashboardStats();
    if (isTabActive('alerts'))  loadAlerts();
    if (isTabActive('family'))  loadFamilySafety();
    if (isTabActive('sms'))     loadSmsMessages();
    if (isTabActive('history')) loadHistory();
    updateUnreadBadge();
}

function isTabActive(name) {
    const el = document.getElementById(name + 'Tab');
    return el && el.classList.contains('active');
}

// ============================================================
// AUTH
// ============================================================
function checkLoginStatus() {
    const userId = localStorage.getItem('userId');
    const userName = localStorage.getItem('userName');
    if (userId && userName) {
        currentUser = { id: userId, name: userName };
        showDashboard();
    } else {
        showLogin();
    }
}

function showLogin() {
    document.getElementById('loginSection').style.display = 'flex';
    document.getElementById('dashboardSection').style.display = 'none';
    document.getElementById('userInfo').style.display = 'none';
}

function showDashboard() {
    document.getElementById('loginSection').style.display = 'none';
    const dash = document.getElementById('dashboardSection');
    dash.style.display = 'flex';
    dash.classList.add('dashboard-layout');
    
    document.getElementById('userName').textContent = currentUser.name;
    // Set avatar initials
    const initials = currentUser.name.split(' ').map(w => w[0]).join('').toUpperCase().slice(0, 2);
    document.getElementById('userAvatar').textContent = initials;

    showTab('overview');
}

async function handleLogin(event) {
    event.preventDefault();
    const btn = document.getElementById('loginBtn');
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin" style="margin-right:8px"></i>Signing in...';

    const email = document.getElementById('loginEmail').value;
    const password = document.getElementById('loginPassword').value;

    try {
        const resp = await fetch('/api/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email, password })
        });
        const data = await resp.json();
        if (resp.ok) {
            localStorage.setItem('userId', data.user_id);
            localStorage.setItem('userName', data.name);
            currentUser = { id: data.user_id, name: data.name };
            showDashboard();
        } else {
            showToast(data.error || 'Invalid credentials', 'error');
        }
    } catch (e) {
        showToast('Connection error: ' + e.message, 'error');
    } finally {
        btn.disabled = false;
        btn.innerHTML = '<i class="fas fa-sign-in-alt" style="margin-right:8px"></i>Sign In';
    }
}

function logout() {
    localStorage.removeItem('userId');
    localStorage.removeItem('userName');
    currentUser = null;
    allAlertsCache = [];
    showLogin();
}

// ============================================================
// TAB NAVIGATION
// ============================================================
function showTab(tabName, clickedBtn) {
    document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
    document.querySelectorAll('.tab-btn, .nav-item').forEach(b => b.classList.remove('active'));

    const panel = document.getElementById(tabName + 'Tab');
    if (panel) panel.classList.add('active');
    
    if (clickedBtn) clickedBtn.classList.add('active');
    else {
        const targetBtn = document.getElementById('tab-' + tabName);
        if (targetBtn) targetBtn.classList.add('active');
    }

    const loaders = {
        overview: loadOverviewData,
        alerts:   loadAlerts,
        sms:      loadSmsMessages,
        history:  loadHistory,
        members:  loadFamilyMembers,
        profile:  loadProfile
    };
    if (loaders[tabName]) loaders[tabName]();
}

async function loadOverviewData() {
    await loadDashboardStats();
    const container = document.getElementById('overviewAlerts');
    if (!container) return;
    container.innerHTML = '<div class="loading"></div>';
    try {
        const resp = await fetch('/api/disasters');
        const disasters = await resp.json();
        if (!Array.isArray(disasters) || disasters.length === 0) {
            container.innerHTML = '<div class="empty-state">No recent alerts.</div>';
            return;
        }
        // Show only top 3 for overview
        container.innerHTML = disasters.slice(0, 3).map(d => `
            <div class="alert-card severity-${(d.severity || '').toLowerCase()}" style="margin-bottom:12px">
                <div class="alert-header">
                    <div style="font-weight:600">${disasterIcon(d.disaster_type)} ${d.title}</div>
                    <div style="font-size:11px;opacity:0.7">${formatLocalTime(d.detected_at)}</div>
                </div>
            </div>
        `).join('');
    } catch (e) { container.innerHTML = 'Error loading preview.'; }
}

function formatLocalTime(isoStr) {
    if (!isoStr) return "";
    const date = new Date(isoStr);
    return date.toLocaleString([], { 
        month: 'short', 
        day: 'numeric', 
        hour: '2-digit', 
        minute: '2-digit' 
    });
}

// ============================================================
// DASHBOARD STATS
// ============================================================
async function loadDashboardStats() {
    if (!currentUser) return;
    try {
        const [disastersRes, familyRes, smsRes] = await Promise.all([
            fetch('/api/disasters'),
            fetch(`/api/family-safety?user_id=${currentUser.id}`),
            fetch(`/api/sms?user_id=${currentUser.id}`)
        ]);
        const disasters = await disastersRes.json();
        const family = await familyRes.json();
        const smsData = await smsRes.json();

        document.getElementById('statDisasters').textContent = Array.isArray(disasters) ? disasters.length : '—';
        document.getElementById('statFamily').textContent = Array.isArray(family) ? family.length : '—';
        const safe = Array.isArray(family) ? family.filter(m => m.is_safe === 'Safe').length : 0;
        document.getElementById('statSafe').textContent = safe;
        const sent = Array.isArray(smsData) ? smsData.filter(s => s.direction === 'out').length : 0;
        document.getElementById('statSms').textContent = sent;
    } catch (e) { /* silent */ }
}

async function updateUnreadBadge() {
    if (!currentUser) return;
    try {
        const resp = await fetch(`/api/alerts?user_id=${currentUser.id}`);
        const alerts = await resp.json();
        if (!Array.isArray(alerts)) return;
        const unread = alerts.filter(a => !a.read).length;
        const badge = document.getElementById('unreadBadge');
        const notifBadge = document.getElementById('notifCount');
        if (unread > 0) {
            badge.textContent = unread;
            badge.style.display = 'inline';
            notifBadge.textContent = unread;
            notifBadge.style.display = 'flex';
        } else {
            badge.style.display = 'none';
            notifBadge.style.display = 'none';
        }
    } catch (e) { /* silent */ }
}

// ============================================================
// LIVE ALERTS
// ============================================================
async function loadAlerts() {
    const container = document.getElementById('alertsList');
    container.innerHTML = '<div class="loading"></div>';
    try {
        const resp = await fetch('/api/disasters');
        const disasters = await resp.json();
        if (!Array.isArray(disasters) || disasters.length === 0) {
            container.innerHTML = '<div class="empty-state"><i class="fas fa-check-circle"></i>No active alerts at this time. Stay safe!</div>';
            return;
        }
        container.innerHTML = disasters.map(d => `
            <div class="alert-card severity-${(d.severity || '').toLowerCase()}">
                <div class="alert-header">
                    <div class="alert-title">
                        ${disasterIcon(d.disaster_type)} ${d.title}
                    </div>
                    <div class="alert-time">${formatLocalTime(d.detected_at)}</div>
                </div>
                <div class="alert-body">
                    <p>${d.description || 'Disaster event detected.'}</p>
                    <div class="alert-location"><i class="fas fa-map-marker-alt"></i> ${d.location_name}</div>
                    <div class="alert-meta">
                        <span class="severity-pill ${(d.severity || '').toLowerCase()}">${d.severity}</span>
                        ${d.magnitude ? `<span style="font-size:12px;color:var(--text-muted)"><i class="fas fa-wave-square" style="margin-right:4px"></i>M${d.magnitude}</span>` : ''}
                        <span style="font-size:12px;color:var(--text-muted)"><i class="fas fa-circle-dot" style="margin-right:4px"></i>${d.radius_km} km radius</span>
                        <span style="font-size:12px;color:var(--text-muted)"><i class="fas fa-database" style="margin-right:4px"></i>${d.source || 'System'}</span>
                    </div>
                </div>
            </div>
        `).join('');
    } catch (e) {
        container.innerHTML = '<div class="empty-state"><i class="fas fa-wifi"></i>Could not load alerts. Check connection.</div>';
    }
}

function disasterIcon(type) {
    const icons = {
        earthquake: '🌍',
        flood: '🌊',
        cyclone: '🌪️',
        wildfire: '🔥',
        landslide: '⛰️',
        heatwave: '☀️',
        volcano: '🌋',
        other: '⚠️'
    };
    return icons[(type || '').toLowerCase()] || '⚠️';
}

// ============================================================
// FAMILY SAFETY
// ============================================================
async function loadFamilySafety() {
    const container = document.getElementById('familySafetyList');
    container.innerHTML = '<div class="loading"></div>';
    try {
        const resp = await fetch(`/api/family-safety?user_id=${currentUser.id}`);
        const family = await resp.json();
        if (!Array.isArray(family) || family.length === 0) {
            container.innerHTML = '<div class="empty-state"><i class="fas fa-users"></i>No family members added yet.<br>Go to <strong>Manage Family</strong> to add them.</div>';
            return;
        }

        const statusClass = s => {
            if (!s || s === 'Unknown') return 'unknown';
            return s.toLowerCase().replace(/\s+/g, '-');
        };
        const statusLabel = s => {
            if (!s || s === 'Unknown') return '<i class="fas fa-question-circle"></i> No update';
            if (s === 'Safe') return '<i class="fas fa-check-circle"></i> Safe';
            return '<i class="fas fa-exclamation-triangle"></i> Not Safe';
        };

        container.innerHTML = family.map(m => `
            <div class="family-card">
                <div class="family-card-header">
                    <div class="family-name"><i class="fas fa-user-circle" style="color:var(--accent);margin-right:8px"></i>${m.name}</div>
                    <span class="status-badge ${statusClass(m.is_safe)}">${statusLabel(m.is_safe)}</span>
                </div>
                <div class="family-details">
                    <div class="detail-item">
                        <span class="detail-label">Email</span>
                        <span class="detail-value">${m.email}</span>
                    </div>
                    <div class="detail-item">
                        <span class="detail-label">Phone</span>
                        <span class="detail-value">${m.phone || '—'}</span>
                    </div>
                    <div class="detail-item">
                        <span class="detail-label">Location</span>
                        <span class="detail-value">${m.location_name}</span>
                    </div>
                    <div class="detail-item">
                        <span class="detail-label">Last Updated</span>
                        <span class="detail-value">${timeAgo(m.last_updated)}</span>
                    </div>
                </div>
                <div class="safety-actions">
                    <button class="btn-safety btn-safe" onclick="updateSafetyStatus(${m.id}, 'Safe')">
                        <i class="fas fa-check-circle"></i> Mark Safe
                    </button>
                    <button class="btn-safety btn-not-safe" onclick="updateSafetyStatus(${m.id}, 'Not Safe')">
                        <i class="fas fa-exclamation-triangle"></i> Mark Not Safe
                    </button>
                </div>
            </div>
        `).join('');
    } catch (e) {
        container.innerHTML = '<div class="empty-state"><i class="fas fa-wifi"></i>Error loading family safety data.</div>';
    }
}

async function updateSafetyStatus(memberId, status) {
    try {
        const resp = await fetch('/api/safety-status', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ family_member_id: memberId, is_safe: status })
        });
        const result = await resp.json();
        if (resp.ok) {
            showToast(`Status updated to "${status}"`, 'success');
            loadFamilySafety();
            loadDashboardStats();
        } else {
            showToast('Error: ' + (result.error || 'Unknown'), 'error');
        }
    } catch (e) {
        showToast('Network error: ' + e.message, 'error');
    }
}

// ============================================================
// SMS MESSAGES
// ============================================================
async function loadSmsStatus() {
    try {
        const resp = await fetch('/api/settings/status');
        const data = await resp.json();
        const dot = document.getElementById('smsDot');
        const txt = document.getElementById('smsModeText');
        if (!dot || !txt) return;
        const sms = data.sms || {};
        const gsmOk = sms.gsm?.ready;
        const traccarOk = sms.traccar?.ready;
        if (gsmOk) {
            dot.className = 'sms-status-dot active';
            txt.innerHTML = `<strong style="color:var(--green)">GSM Modem Active</strong> — Real SMS (${sms.gsm.port})`;
        } else if (traccarOk) {
            dot.className = 'sms-status-dot active';
            txt.innerHTML = `<strong style="color:var(--green)">Traccar Gateway Active</strong> — Android App`;
        } else {
            dot.className = 'sms-status-dot inactive';
            txt.innerHTML = `<strong style="color:var(--text-muted)">In-App SMS</strong> — Messages stored locally (no real SMS config).`;
        }
    } catch (e) { /* silent */ }
}

async function loadSmsMessages() {
    loadSmsStatus();
    const contactsEl = document.getElementById('smsContacts');
    contactsEl.innerHTML = '<div class="loading"></div>';
    try {
        const resp = await fetch(`/api/family-safety?user_id=${currentUser.id}`);
        smsContactsCache = await resp.json();
        if (!Array.isArray(smsContactsCache) || smsContactsCache.length === 0) {
            contactsEl.innerHTML = '<div style="color:var(--text-muted);font-size:13px;padding:12px 0;">No family members yet.</div>';
            return;
        }
        contactsEl.innerHTML = smsContactsCache.map(m => `
            <div class="sms-contact ${selectedSmsContactId == m.id ? 'active' : ''}" id="sms-contact-${m.id}" onclick="selectSmsContact(${m.id}, '${escHtml(m.name)}', '${escHtml(m.is_safe || 'Unknown')}')">
                <div class="sms-contact-avatar">${m.name.charAt(0).toUpperCase()}</div>
                <div>
                    <div class="sms-contact-name">${m.name}</div>
                    <div class="sms-contact-status">${m.is_safe === 'Safe' ? '✅ Safe' : m.is_safe === 'Not Safe' ? '🆘 Not Safe' : '❓ Unknown'}</div>
                </div>
            </div>
        `).join('');
        // Reload selected conversation if one was open
        if (selectedSmsContactId) {
            const m = smsContactsCache.find(x => x.id == selectedSmsContactId);
            if (m) selectSmsContact(m.id, m.name, m.is_safe || 'Unknown');
        }
    } catch (e) {
        contactsEl.innerHTML = '<div style="color:var(--red);font-size:13px;">Error loading contacts.</div>';
    }
}

async function selectSmsContact(memberId, memberName, memberStatus) {
    selectedSmsContactId = memberId;
    // Highlight selected
    document.querySelectorAll('.sms-contact').forEach(el => el.classList.remove('active'));
    const contactEl = document.getElementById(`sms-contact-${memberId}`);
    if (contactEl) contactEl.classList.add('active');

    const main = document.getElementById('smsMain');
    main.innerHTML = '<div class="loading"></div>';

    try {
        const resp = await fetch(`/api/sms?user_id=${currentUser.id}&family_member_id=${memberId}`);
        const messages = await resp.json();

        const statusBadge = memberStatus === 'Safe' ? '<span class="status-badge safe"><i class="fas fa-check-circle"></i> Safe</span>'
            : memberStatus === 'Not Safe' ? '<span class="status-badge not-safe"><i class="fas fa-exclamation-triangle"></i> Not Safe</span>'
            : '<span class="status-badge unknown">Unknown</span>';

        let threadHtml = '';
        if (!Array.isArray(messages) || messages.length === 0) {
            threadHtml = '<div style="text-align:center;padding:30px;color:var(--text-muted);font-size:13px;"><i class="fas fa-comment-slash" style="font-size:24px;margin-bottom:8px;display:block;"></i>No messages yet. Alerts will appear here when disasters are detected.</div>';
        } else {
            const sorted = messages; // Oldest at top, Newest at bottom
            threadHtml = sorted.map(msg => {
                const date = new Date(msg.created_at);
                const localTime = date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
                return `
                    <div class="sms-bubble ${msg.direction}">
                        <div>${escHtml(msg.body)}</div>
                        <div class="sms-bubble-time">${msg.direction === 'out' ? '📤 Sent' : '📨 Reply'} · ${localTime}</div>
                    </div>
                `;
            }).join('');
        }

        main.innerHTML = `
            <div class="sms-main-header">
                <div>
                    <div style="font-size:17px;font-weight:700;color:var(--text-primary)">${memberName}</div>
                    <div style="margin-top:4px;">${statusBadge}</div>
                </div>
            </div>
            <div class="sms-thread" id="smsThread">${threadHtml}</div>
            <div style="padding: 18px 24px; background: rgba(0,0,0,0.22); border-top: 1px solid var(--border);">
                <div style="font-size: 11px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.8px; margin-bottom: 10px; font-weight:700">Send Alert / Message</div>
                <div class="sms-reply-row">
                    <input type="text" class="sms-reply-input" id="smsSendInput" placeholder="Write a message to your family..." onkeypress="if(event.key === 'Enter'){ sendSmsOutward(${memberId}); }">
                    <button class="btn-primary" onclick="sendSmsOutward(${memberId})" style="border-radius:12px; height:46px; padding:0 24px;">
                        <i class="fas fa-paper-plane"></i> Send
                    </button>
                </div>
            </div>
        `;
        // Scroll to bottom after render
        setTimeout(() => {
            const thread = document.getElementById('smsThread');
            if (thread) thread.scrollTop = thread.scrollHeight;
        }, 50);
    } catch (e) {

        main.innerHTML = '<div class="empty-state"><i class="fas fa-wifi"></i>Error loading messages.</div>';
    }
}

function smsEnterKey(event, memberId) {
    if (event.key === 'Enter') sendSmsReply(memberId);
}

function smsOutwardEnterKey(event, memberId) {
    if (event.key === 'Enter') sendSmsOutward(memberId);
}

async function sendSmsOutward(memberId) {
    const input = document.getElementById('smsSendInput');
    if (!input) return;
    const msg = input.value.trim();
    if (!msg) return;

    try {
        const resp = await fetch('/api/sms/send-to-family', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ family_member_id: memberId, message: msg, user_id: currentUser.id })
        });
        const data = await resp.json();
        if (resp.ok) {
            input.value = '';
            showToast(data.message || 'Alert sent!', 'success');
            const m = smsContactsCache.find(x => x.id == memberId);
            selectSmsContact(memberId, m ? m.name : 'Member', m ? m.is_safe : 'Unknown');
            loadDashboardStats();
        } else {
            showToast('Error: ' + (data.error || 'Could not send'), 'error');
        }
    } catch (e) {
        showToast('Network error: ' + e.message, 'error');
    }
}

async function sendSmsReply(memberId) {
    const input = document.getElementById('smsReplyInput');
    if (!input) return;
    const msg = input.value.trim();
    if (!msg) return;

    try {
        const resp = await fetch('/api/sms/reply', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ family_member_id: memberId, message: msg, user_id: currentUser.id })
        });
        const data = await resp.json();
        if (resp.ok) {
            input.value = '';
            showToast(data.message || 'Reply sent!', 'success');
            const m = smsContactsCache.find(x => x.id == memberId);
            selectSmsContact(memberId, m ? m.name : 'Member', data.is_safe || 'Unknown');
            loadDashboardStats();
        } else {
            showToast('Error: ' + (data.error || 'Could not send'), 'error');
        }
    } catch (e) {
        showToast('Network error: ' + e.message, 'error');
    }
}

async function updateSafetyStatus(memberId, isSafe) {
    try {
        const resp = await fetch(`/api/safety-check/${memberId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ is_safe: isSafe })
        });
        const data = await resp.json();
        if (resp.ok) {
            showToast(`${isSafe} status updated!`, 'success');
            loadFamilySafety();
            loadDashboardStats();
            // If in SMS tab, refresh thread
            if (selectedSmsContactId == memberId) {
                const m = smsContactsCache.find(x => x.id == memberId);
                selectSmsContact(memberId, m ? m.name : 'Member', isSafe);
            }
        } else {
            showToast('Error: ' + (data.error || 'Failed'), 'error');
        }
    } catch (e) {
        showToast('Network error: ' + e.message, 'error');
    }
}

// ============================================================
// ALERT HISTORY
// ============================================================
async function loadHistory() {
    const container = document.getElementById('historyList');
    container.innerHTML = '<div class="loading"></div>';
    try {
        const url = currentAlertFilter === 'all'
            ? `/api/alerts?user_id=${currentUser.id}`
            : `/api/alerts?user_id=${currentUser.id}&type=${currentAlertFilter}`;
        const resp = await fetch(url);
        allAlertsCache = await resp.json();

        if (!Array.isArray(allAlertsCache) || allAlertsCache.length === 0) {
            container.innerHTML = '<div class="empty-state"><i class="fas fa-bell-slash"></i>No alert history found.</div>';
            return;
        }
        container.innerHTML = allAlertsCache.map(a => `
            <div class="alert-card severity-${(a.severity || '').toLowerCase()} ${a.read ? '' : 'unread'}">
                <div class="alert-header">
                    <div class="alert-title">
                        ${a.alert_type === 'family_alert' ? '👨‍👩‍👧‍👦 Family Alert' : '🔔 Personal Alert'}
                        ${a.family_member_name ? ` — <span style="color:var(--accent)">${a.family_member_name}</span>` : ''}
                    </div>
                    <div class="alert-time">${formatLocalTime(a.sent_at)}</div>
                </div>
                <div class="alert-body">
                    <p>${a.message}</p>
                    <div class="alert-meta">
                        <div class="alert-location"><i class="fas fa-map-marker-alt"></i> ${a.disaster_location}</div>
                        <span class="severity-pill ${(a.severity || '').toLowerCase()}">${a.severity}</span>
                        ${!a.read ? `<button onclick="markRead(${a.id})" class="btn-refresh" style="padding:4px 12px;font-size:12px;">Mark Read</button>` : '<span style="font-size:11px;color:var(--text-muted)">✓ Read</span>'}
                    </div>
                </div>
            </div>
        `).join('');
    } catch (e) {
        container.innerHTML = '<div class="empty-state"><i class="fas fa-wifi"></i>Could not load history.</div>';
    }
}

function filterAlerts(type, btn) {
    currentAlertFilter = type;
    document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    loadHistory();
}

async function markRead(alertId) {
    try {
        await fetch(`/api/alerts/${alertId}/read`, { method: 'PUT' });
        loadHistory();
        updateUnreadBadge();
    } catch (e) {
        showToast('Error marking read: ' + e.message, 'error');
    }
}

// ============================================================
// MANAGE FAMILY MEMBERS
// ============================================================
async function loadFamilyMembers() {
    const container = document.getElementById('familyMembersList');
    container.innerHTML = '<div class="loading"></div>';
    try {
        const resp = await fetch(`/api/family-members?user_id=${currentUser.id}`);
        const members = await resp.json();
        if (!Array.isArray(members) || members.length === 0) {
            container.innerHTML = '<div class="empty-state"><i class="fas fa-user-plus"></i>No family members yet. Click <strong>Add Member</strong> above.</div>';
            return;
        }
        const statusClass = s => (s || 'Unknown').toLowerCase().replace(/\s+/g, '-');
        const statusLabel = s => !s || s === 'Unknown' ? 'No update' : s;
        container.innerHTML = members.map(m => `
            <div class="member-card">
                <div class="member-info">
                    <h3><i class="fas fa-user-circle" style="color:var(--accent);margin-right:8px"></i>${m.name}</h3>
                    <p><strong>Email:</strong> ${m.email}</p>
                    <p><strong>Phone:</strong> ${m.phone || '—'}</p>
                    <p><strong>Location:</strong> ${m.location_name}</p>
                    <p><strong>Safety:</strong> <span class="status-badge ${statusClass(m.is_safe)}">${statusLabel(m.is_safe)}</span></p>
                </div>
                <div class="member-actions">
                    <button class="btn-edit" onclick="openEditModal(${m.id}, '${escHtml(m.name)}', '${escHtml(m.email)}', '${escHtml(m.phone || '')}', '${escHtml(m.location_name)}', ${m.latitude}, ${m.longitude})">
                        <i class="fas fa-edit"></i> Edit
                    </button>
                    <button class="btn-delete" onclick="deleteMember(${m.id})">
                        <i class="fas fa-trash"></i> Delete
                    </button>
                </div>
            </div>
        `).join('');
    } catch (e) {
        container.innerHTML = '<div class="empty-state"><i class="fas fa-wifi"></i>Could not load members.</div>';
    }
}

// ============================================================
// PROFILE
// ============================================================
async function loadProfile() {
    const container = document.getElementById('profileContent');
    container.innerHTML = '<div class="loading"></div>';
    try {
        const resp = await fetch(`/api/profile?user_id=${currentUser.id}`);
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.error || 'Error');
        container.innerHTML = `
            <div class="profile-section">
                <h3><i class="fas fa-user"></i> Personal Information</h3>
                <div class="profile-row"><span class="label">Name</span><span class="value">${data.name}</span></div>
                <div class="profile-row"><span class="label">Email</span><span class="value">${data.email}</span></div>
                <div class="profile-row"><span class="label">Phone Number</span><span class="value">${data.phone || 'Not provided'}</span></div>
                <div class="profile-row"><span class="label">Account ID</span><span class="value">#${data.id}</span></div>
                <div class="profile-row"><span class="label">Member Since</span><span class="value">${formatDate(data.created_at)}</span></div>
            </div>
            <div class="profile-section">
                <h3><i class="fas fa-map-marker-alt"></i> Registered Location</h3>
                <div class="profile-row"><span class="label">Location Name</span><span class="value">${data.location_name}</span></div>
                <div class="profile-row"><span class="label">Latitude</span><span class="value">${data.latitude}</span></div>
                <div class="profile-row"><span class="label">Longitude</span><span class="value">${data.longitude}</span></div>
            </div>
        `;
    } catch (e) {
        container.innerHTML = `
            <div class="profile-section">
                <h3><i class="fas fa-user"></i> Personal Information</h3>
                <div class="profile-row"><span class="label">Name</span><span class="value">${currentUser.name}</span></div>
                <div class="profile-row"><span class="label">Account ID</span><span class="value">#${currentUser.id}</span></div>
            </div>
        `;
    }
}

// ============================================================
// ADD / EDIT MEMBER MODAL
// ============================================================
let editMode = false;

function showAddMemberModal() {
    editMode = false;
    document.getElementById('modalTitle').textContent = 'Add Family Member';
    document.getElementById('modalSubmitBtn').innerHTML = '<i class="fas fa-user-plus"></i> Add Family Member';
    document.getElementById('editMemberId').value = '';
    document.getElementById('addMemberForm').reset();
    document.getElementById('addMemberModal').style.display = 'block';
}

function openEditModal(id, name, email, phone, location, lat, lon) {
    editMode = true;
    document.getElementById('modalTitle').textContent = 'Edit Family Member';
    document.getElementById('modalSubmitBtn').innerHTML = '<i class="fas fa-save"></i> Save Changes';
    document.getElementById('editMemberId').value = id;
    document.getElementById('memberName').value = name;
    document.getElementById('memberEmail').value = email;
    document.getElementById('memberPhone').value = phone;
    document.getElementById('memberLocation').value = location;
    document.getElementById('memberLat').value = lat;
    document.getElementById('memberLon').value = lon;
    document.getElementById('addMemberModal').style.display = 'block';
}

function closeAddMemberModal() {
    document.getElementById('addMemberModal').style.display = 'none';
    document.getElementById('addMemberForm').reset();
    editMode = false;
}

function getLocationForMember() {
    if (!navigator.geolocation) {
        showToast('Geolocation not supported', 'error');
        return;
    }
    navigator.geolocation.getCurrentPosition(async pos => {
        const lat = pos.coords.latitude;
        const lon = pos.coords.longitude;
        document.getElementById('memberLat').value = lat;
        document.getElementById('memberLon').value = lon;
        try {
            const resp = await fetch(`https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lon}`);
            const data = await resp.json();
            if (data.display_name) document.getElementById('memberLocation').value = data.display_name;
        } catch (e) {
            document.getElementById('memberLocation').value = `${lat}, ${lon}`;
        }
    }, err => showToast('Could not get location: ' + err.message, 'error'));
}

async function handleAddMember(event) {
    event.preventDefault();
    const submitBtn = document.getElementById('modalSubmitBtn');
    submitBtn.disabled = true;

    const memberId = document.getElementById('editMemberId').value;
    const payload = {
        user_id: currentUser.id,
        name: document.getElementById('memberName').value,
        email: document.getElementById('memberEmail').value,
        phone: document.getElementById('memberPhone').value,
        location_name: document.getElementById('memberLocation').value,
        latitude: parseFloat(document.getElementById('memberLat').value),
        longitude: parseFloat(document.getElementById('memberLon').value)
    };

    try {
        let resp, result;
        if (editMode && memberId) {
            resp = await fetch(`/api/family-members/${memberId}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
        } else {
            resp = await fetch('/api/family-members', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
        }
        result = await resp.json();
        if (resp.ok) {
            closeAddMemberModal();
            loadFamilyMembers();
            loadDashboardStats();
            showToast(editMode ? 'Family member updated!' : 'Family member added!', 'success');
        } else {
            showToast('Error: ' + (result.error || 'Unknown'), 'error');
        }
    } catch (e) {
        showToast('Error: ' + e.message, 'error');
    } finally {
        submitBtn.disabled = false;
    }
}

async function deleteMember(memberId) {
    if (!confirm('Are you sure you want to remove this family member?')) return;
    try {
        const resp = await fetch(`/api/family-members/${memberId}`, { method: 'DELETE' });
        if (resp.ok) {
            loadFamilyMembers();
            loadDashboardStats();
            showToast('Family member removed.', 'info');
        } else {
            showToast('Could not delete member.', 'error');
        }
    } catch (e) {
        showToast('Error: ' + e.message, 'error');
    }
}

// ============================================================
// REFRESH HELPERS
// ============================================================
function refreshAlerts() { loadAlerts(); updateUnreadBadge(); }
function refreshFamilySafety() { loadFamilySafety(); }

// ============================================================
// TOAST NOTIFICATIONS
// ============================================================
function showToast(msg, type = 'info') {
    const icons = { success: 'fa-check-circle', error: 'fa-times-circle', info: 'fa-info-circle' };
    const container = document.getElementById('toastContainer');
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.innerHTML = `<i class="fas ${icons[type] || icons.info} toast-icon"></i><div class="toast-msg">${msg}</div>`;
    container.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateX(60px)';
        toast.style.transition = 'all 0.3s ease';
        setTimeout(() => toast.remove(), 300);
    }, 3500);
}

// ============================================================
// UTILITIES
// ============================================================
function timeAgo(isoStr) {
    if (!isoStr) return '—';
    const diff = (Date.now() - new Date(isoStr).getTime()) / 1000;
    if (diff < 60) return 'Just now';
    if (diff < 3600) return `${Math.floor(diff/60)}m ago`;
    if (diff < 86400) return `${Math.floor(diff/3600)}h ago`;
    if (diff < 604800) return `${Math.floor(diff/86400)}d ago`;
    return new Date(isoStr).toLocaleDateString();
}

function formatDate(isoStr) {
    if (!isoStr) return '—';
    return new Date(isoStr).toLocaleDateString('en-IN', { year: 'numeric', month: 'long', day: 'numeric' });
}

function escHtml(str) {
    return String(str || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}

// Close modal on outside click
window.onclick = function (event) {
    const modal = document.getElementById('addMemberModal');
    if (event.target === modal) closeAddMemberModal();
};

// ============================================================
// SETTINGS TAB
// ============================================================
async function loadSettings() {
    loadManualSafetyList();
    const container = document.getElementById('settingsStatus');
    if (!container) return;
    try {
        const resp = await fetch('/api/settings/status');
        const d = await resp.json();
        const sms = d.sms || {};
        const email = d.email || {};

        const statusBadge = (ready, label) =>
            ready
            ? `<span style="background:#14532d;color:#86efac;padding:3px 10px;border-radius:20px;font-size:12px;font-weight:600">✅ ${label}</span>`
            : `<span style="background:#2d1515;color:#fca5a5;padding:3px 10px;border-radius:20px;font-size:12px;font-weight:600">❌ ${label}</span>`;

        container.innerHTML = `
            <div class="settings-card">
                <div class="settings-card-icon" style="background:linear-gradient(135deg,#7c3aed,#4f46e5)"><i class="fas fa-sms"></i></div>
                <div class="settings-card-body">
                    <div class="settings-card-title">SMS Mobile API</div>
                    <div>${statusBadge(sms.smsmobileapi?.ready, sms.smsmobileapi?.ready ? 'Active' : 'Not Configured')}</div>
                    <div style="font-size:12px;color:var(--text-muted);margin-top:4px">Sending via Android Phone Gateway</div>
                </div>
            </div>
            <div class="settings-card">
                <div class="settings-card-icon" style="background:linear-gradient(135deg,#0369a1,#0ea5e9)"><i class="fas fa-broadcast-tower"></i></div>
                <div class="settings-card-body">
                    <div class="settings-card-title">GSM Modem</div>
                    <div>${statusBadge(sms.gsm?.ready, sms.gsm?.ready ? 'Connected' : 'Not Connected')}</div>
                    <div style="font-size:12px;color:var(--text-muted);margin-top:4px">Port: ${sms.gsm?.port || 'Not set'} — Works without internet</div>
                </div>
            </div>

            <div class="settings-card">
                <div class="settings-card-icon" style="background:linear-gradient(135deg,#065f46,#10b981)"><i class="fas fa-satellite-dish"></i></div>
                <div class="settings-card-body">
                    <div class="settings-card-title">Disaster Data</div>
                    <div>${statusBadge(true, d.disasters?.source?.includes('live') ? 'Live Feed' : 'Demo Mode')}</div>
                    <div style="font-size:12px;color:var(--text-muted);margin-top:4px">Source: ${d.disasters?.source || 'Unknown'}</div>
                </div>
            </div>
        `;
    } catch (e) {
        container.innerHTML = `<div class="empty-state"><i class="fas fa-plug"></i>Could not load settings status.</div>`;
    }
}

async function testSms() {
    const phone = document.getElementById('testSmsPhone').value.trim();
    if (!phone) { showToast('Enter a phone number first', 'error'); return; }
    const btn = document.getElementById('testSmsBtn');
    const result = document.getElementById('testSmsResult');
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Sending...';
    result.innerHTML = '';
    try {
        const resp = await fetch('/api/test/sms/send', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ phone })
        });
        const data = await resp.json();
        if (data.success) {
            result.innerHTML = `<span style="color:#22c55e">✅ SMS sent successfully to ${phone}</span>`;
            showToast('SMS sent!', 'success');
        } else {
            const attempts = (data.attempts || []).map(a => `${a.method}: ${a.status}${a.error ? ' — ' + a.error : ''}`).join('<br>');
            result.innerHTML = `<span style="color:#ef4444">❌ ${data.error}</span><br><small style="color:var(--text-muted)">${attempts}</small>`;
        }
    } catch (e) {
        result.innerHTML = `<span style="color:#ef4444">Error: ${e.message}</span>`;
    } finally {
        btn.disabled = false;
        btn.innerHTML = '<i class="fas fa-paper-plane"></i> Send Test SMS';
    }
}

async function triggerAlerts() {
    if (!confirm('This will send real SMS alerts to ALL your family members. Continue?')) return;
    const btn = document.getElementById('triggerAlertsBtn');
    const result = document.getElementById('triggerAlertsResult');
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Sending...';
    result.innerHTML = '';
    try {
        const resp = await fetch('/api/trigger-alerts', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ user_id: currentUser.id })
        });
        const data = await resp.json();
        if (data.success) {
            result.innerHTML = `<span style="color:#22c55e">✅ Alerts sent to ${data.alerts_sent} family member(s) for "${data.disaster}"</span>`;
            showToast(`Alerts sent to ${data.alerts_sent} member(s)!`, 'success');
            loadDashboardStats();
        } else {
            result.innerHTML = `<span style="color:#ef4444">❌ ${data.error}</span>`;
        }
    } catch (e) {
        result.innerHTML = `<span style="color:#ef4444">Error: ${e.message}</span>`;
    } finally {
        btn.disabled = false;
        btn.innerHTML = '<i class="fas fa-exclamation-triangle"></i> Send Alerts to All Family';
    }
}

async function loadManualSafetyList() {
    const container = document.getElementById('manualSafetyList');
    if (!container) return;
    try {
        const resp = await fetch(`/api/family-safety?user_id=${currentUser.id}`);
        const family = await resp.json();
        if (!Array.isArray(family) || family.length === 0) {
            container.innerHTML = '<div style="color:var(--text-muted);font-size:13px">No family members added yet.</div>';
            return;
        }
        container.innerHTML = family.map(m => `
            <div style="display:flex;align-items:center;gap:12px;padding:12px 0;border-bottom:1px solid var(--border)">
                <span style="flex:1;font-weight:600">${m.name}</span>
                <span style="font-size:12px;color:var(--text-muted)">${m.location_name}</span>
                <span class="status-badge ${(m.is_safe||'Unknown').toLowerCase().replace(/\s+/g,'-')}" style="min-width:90px;text-align:center">${m.is_safe||'Unknown'}</span>
                <button class="btn-safety btn-safe" style="padding:5px 12px;font-size:12px" onclick="updateSafetyStatus(${m.id},'Safe');setTimeout(loadManualSafetyList,500)">
                    ✅ Safe
                </button>
                <button class="btn-safety btn-not-safe" style="padding:5px 12px;font-size:12px" onclick="updateSafetyStatus(${m.id},'Not Safe');setTimeout(loadManualSafetyList,500)">
                    🆘 Not Safe
                </button>
            </div>
        `).join('');
    } catch (e) {
        container.innerHTML = '<div style="color:var(--text-muted);font-size:13px">Could not load family list.</div>';
    }
}
