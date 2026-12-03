// ====================================================================
// NEXUS DEVICE HUB - MAIN JAVASCRIPT LOGIC (ALLINEATO A routes.py + COOKIE HTTPONLY & CSRF)
// ====================================================================

console.log("Nexus JS: Avviato correttamente");

let refreshPromise = null;

const BASE_CATEGORIES = ['Notebook', 'Smartphone', 'Monitor', 'Tablet', 'Stampante'];

function escapeHtml(value) {
    if (value === null || value === undefined) return '';
    return String(value)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function getCookie(name) {
    const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const match = document.cookie.match(new RegExp(`(?:^|; )${escaped}=([^;]*)`));
    return match ? decodeURIComponent(match[1]) : null;
}

function hasCookieSession() {
    return Boolean(getCookie('csrf_access_token') || getCookie('csrf_refresh_token'));
}

function getStoredUser() {
    try {
        return JSON.parse(localStorage.getItem('nexus_user') || 'null');
    } catch (e) {
        return null;
    }
}

function formatDateTime(isoStr) {
    if (!isoStr) return '-';
    const normalized = /Z|[+-]\d{2}:\d{2}$/.test(isoStr) ? isoStr : `${isoStr}Z`;
    const date = new Date(normalized);
    if (Number.isNaN(date.getTime())) return escapeHtml(isoStr);
    return date.toLocaleString('it-IT');
}

function formatDateInput(isoStr) {
    if (!isoStr) return '';
    return String(isoStr).slice(0, 10);
}

function formatWarrantyCell(warrantyUntil) {
    if (!warrantyUntil) {
        return '<span class="pill none">N/D</span>';
    }
    const dateStr = formatDateInput(warrantyUntil);
    const todayStr = new Date().toISOString().slice(0, 10);
    if (dateStr >= todayStr) {
        return `<span class="pill ok" title="Scade il ${escapeHtml(dateStr)}">Valida (${escapeHtml(dateStr)})</span>`;
    }
    return `<span class="pill bad" title="Scaduta il ${escapeHtml(dateStr)}">Scaduta (${escapeHtml(dateStr)})</span>`;
}

function matchesWarrantyFilter(device, filterValue) {
    if (!filterValue) return true;
    const dateStr = formatDateInput(device?.warranty_until);
    const todayStr = new Date().toISOString().slice(0, 10);
    if (filterValue === 'valid') return Boolean(dateStr && dateStr >= todayStr);
    if (filterValue === 'expired') return Boolean(dateStr && dateStr < todayStr);
    if (filterValue === 'none') return !dateStr;
    return true;
}

function getDeletedCategories() {
    try {
        const deleted = JSON.parse(localStorage.getItem('nexus_deleted_categories') || '[]');
        return Array.isArray(deleted) ? deleted.map(c => String(c).trim().toLowerCase()) : [];
    } catch (e) {
        return [];
    }
}

function getCategories() {
    let custom = [];
    try {
        custom = JSON.parse(localStorage.getItem('nexus_custom_categories') || '[]');
    } catch (e) {
        custom = [];
    }

    const deletedSet = new Set(getDeletedCategories());
    const activeBase = BASE_CATEGORIES.filter(c => !deletedSet.has(c.toLowerCase()));

    const merged = [...activeBase, ...(Array.isArray(custom) ? custom : [])];
    const seen = new Set();
    const result = [];
    for (const cat of merged) {
        const clean = String(cat).trim();
        const key = clean.toLowerCase();
        if (clean && !seen.has(key)) {
            seen.add(key);
            result.push(clean);
        }
    }
    return result;
}

function saveCustomCategory(catName) {
    const clean = String(catName || '').trim();
    if (!clean) return false;

    const deleted = getDeletedCategories().filter(c => c !== clean.toLowerCase());
    localStorage.setItem('nexus_deleted_categories', JSON.stringify(deleted));

    const all = getCategories();
    if (all.some(c => c.toLowerCase() === clean.toLowerCase())) {
        return false;
    }

    let custom = [];
    try {
        custom = JSON.parse(localStorage.getItem('nexus_custom_categories') || '[]');
    } catch (e) {
        custom = [];
    }
    custom.push(clean);
    localStorage.setItem('nexus_custom_categories', JSON.stringify(custom));
    return true;
}

function renderCategoriesManager() {
    const container = document.getElementById('admin-categories-list');
    const deleteSelect = document.getElementById('delete-cat-select');
    const categories = getCategories();

    if (deleteSelect) {
        const current = deleteSelect.value;
        deleteSelect.innerHTML = categories
            .map(cat => `<option value="${escapeHtml(cat)}">${escapeHtml(cat)}</option>`)
            .join('');
        if (current && categories.includes(current)) {
            deleteSelect.value = current;
        }
    }

    if (!container) return;

    container.innerHTML = categories.map(cat => {
        const safeCat = escapeHtml(cat);
        return `
            <span class="pill none" style="gap: 6px; padding: 4px 10px;">
                ${safeCat}
                <button type="button"
                    title="Elimina categoria"
                    onclick="deleteCategory('${safeCat}')"
                    style="background:none; border:none; color:var(--danger-fg); cursor:pointer; font-weight:700; font-size:14px; line-height:1;">&times;</button>
            </span>
        `;
    }).join('');
}

function deleteSelectedCategory() {
    const deleteSelect = document.getElementById('delete-cat-select');
    if (!deleteSelect || !deleteSelect.value) return;
    deleteCategory(deleteSelect.value);
}
window.deleteSelectedCategory = deleteSelectedCategory;

function deleteCategory(catName) {
    const clean = String(catName || '').trim();
    const msg = document.getElementById('nuova-categoria-message');
    const categories = getCategories();

    if (categories.length <= 1) {
        if (msg) {
            msg.textContent = 'Deve rimanere almeno una categoria disponibile.';
            msg.style.color = 'var(--warn-fg)';
        }
        return;
    }

    const devices = window.currentAdminDevices || [];
    const inUseCount = devices.filter(
        d => String(d.asset_type || '').trim().toLowerCase() === clean.toLowerCase()
    ).length;

    if (inUseCount > 0 && !confirm(`La categoria "${clean}" è usata da ${inUseCount} dispositivi esistenti. Vuoi comunque rimuoverla dall'elenco delle categorie?`)) {
        return;
    }

    let custom = [];
    try {
        custom = JSON.parse(localStorage.getItem('nexus_custom_categories') || '[]');
    } catch (e) {
        custom = [];
    }
    custom = (Array.isArray(custom) ? custom : []).filter(c => String(c).trim().toLowerCase() !== clean.toLowerCase());
    localStorage.setItem('nexus_custom_categories', JSON.stringify(custom));

    if (BASE_CATEGORIES.some(c => c.toLowerCase() === clean.toLowerCase())) {
        const deleted = getDeletedCategories();
        if (!deleted.includes(clean.toLowerCase())) {
            deleted.push(clean.toLowerCase());
            localStorage.setItem('nexus_deleted_categories', JSON.stringify(deleted));
        }
    }

    syncCategorySelects();
    renderCategoriesManager();
    if (msg) {
        msg.textContent = `Categoria "${clean}" eliminata.`;
        msg.style.color = 'var(--success-fg)';
    }
}
window.deleteCategory = deleteCategory;

function syncCategorySelects() {
    const categories = getCategories();

    const filterSelectIds = ['dipendente-filter-cat', 'admin-inv-cat'];
    filterSelectIds.forEach(id => {
        const sel = document.getElementById(id);
        if (!sel) return;
        const current = sel.value;
        sel.innerHTML = '<option value="">Tutte</option>' +
            categories.map(c => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join('');
        sel.value = current;
    });

    const formSelectIds = ['dispositivo-form-cat', 'nd-cat'];
    formSelectIds.forEach(id => {
        const sel = document.getElementById(id);
        if (!sel) return;
        const current = sel.value;
        sel.innerHTML = categories.map(c => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join('');
        if (current && categories.includes(current)) {
            sel.value = current;
        }
    });

    renderCategoriesManager();
}

function toggleAddCategoryBox(forceState) {
    const box = document.getElementById('admin-nuova-categoria-box');
    const msg = document.getElementById('nuova-categoria-message');
    if (!box) return;
    const shouldOpen = typeof forceState === 'boolean' ? forceState : !box.classList.contains('open');
    box.classList.toggle('open', shouldOpen);
    if (shouldOpen) {
        renderCategoriesManager();
    } else if (msg) {
        msg.textContent = '';
    }
}
window.toggleAddCategoryBox = toggleAddCategoryBox;

function getStatusPillClass(status) {
    switch (status) {
        case 'In uso':
            return 'ok';
        case 'Da verificare':
        case 'In riparazione':
            return 'warn';
        case 'Dismesso':
            return 'bad';
        case 'In magazzino':
        default:
            return 'none';
    }
}

function showBoxMessage(elOrId, text, type = 'info') {
    const el = typeof elOrId === 'string' ? document.getElementById(elOrId) : elOrId;
    if (!el) {
        if (text && type !== 'info') alert(text);
        return;
    }

    if (!text) {
        el.style.display = 'none';
        el.textContent = '';
        return;
    }

    const styles = {
        error: { bg: 'var(--danger-bg)', fg: 'var(--danger-fg)', border: 'var(--danger-fg)' },
        success: { bg: 'var(--success-bg)', fg: 'var(--success-fg)', border: 'var(--success-fg)' },
        warn: { bg: 'var(--warn-bg)', fg: 'var(--warn-fg)', border: 'var(--warn-fg)' },
        info: { bg: 'var(--soft)', fg: '#1F2937', border: 'var(--line)' }
    };
    const s = styles[type] || styles.info;

    el.textContent = text;
    el.style.display = 'block';
    el.style.background = s.bg;
    el.style.color = s.fg;
    el.style.borderColor = s.border;
}

function clearSession() {
    // Pulizia dati UI locali (nessun token JWT viene salvato in localStorage)
    localStorage.removeItem('nexus_token');
    localStorage.removeItem('nexus_refresh_token');
    localStorage.removeItem('nexus_user');
    sessionStorage.removeItem('nexus_selected_user');
    sessionStorage.removeItem('nexus_selected_asset_id');
}

// Rinnovo automatico sessione tramite refresh_token HttpOnly + CSRF (token rotation)
async function refreshAccessToken() {
    if (refreshPromise) return refreshPromise;

    const csrfRefresh = getCookie('csrf_refresh_token');
    if (!csrfRefresh) return false;

    refreshPromise = (async () => {
        try {
            const res = await fetch('/auth/refresh', {
                method: 'POST',
                credentials: 'same-origin',
                headers: { 'X-CSRF-TOKEN': csrfRefresh }
            });
            return res.ok;
        } catch (e) {
            return false;
        } finally {
            refreshPromise = null;
        }
    })();

    return refreshPromise;
}

// Helper chiamate API con cookie HttpOnly, protezione CSRF automatica, FormData e refresh su 401
async function apiFetch(url, options = {}, isRetry = false) {
    const isFormData = options.body instanceof FormData;
    const method = (options.method || 'GET').toUpperCase();
    const headers = { ...(options.headers || {}) };

    if (!isFormData && !headers['Content-Type']) {
        headers['Content-Type'] = 'application/json';
    }

    const isAuthPublic = (
        url.startsWith('/login')
        || url.startsWith('/auth/activate')
        || url.startsWith('/auth/forgot-password')
        || url.startsWith('/auth/refresh')
    );

    if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && !headers['X-CSRF-TOKEN']) {
        const csrfToken = url.startsWith('/auth/refresh')
            ? getCookie('csrf_refresh_token')
            : getCookie('csrf_access_token');
        if (csrfToken) {
            headers['X-CSRF-TOKEN'] = csrfToken;
        }
    }

    const response = await fetch(url, {
        ...options,
        credentials: 'same-origin',
        headers
    });

    if (response.status === 401 && !isRetry && !isAuthPublic) {
        const refreshed = await refreshAccessToken();
        if (refreshed) {
            const retryHeaders = { ...(options.headers || {}) };
            if (!isFormData && !retryHeaders['Content-Type']) {
                retryHeaders['Content-Type'] = 'application/json';
            }
            if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
                const freshCsrf = getCookie('csrf_access_token');
                if (freshCsrf) {
                    retryHeaders['X-CSRF-TOKEN'] = freshCsrf;
                }
            }
            return fetch(url, {
                ...options,
                credentials: 'same-origin',
                headers: retryHeaders
            });
        }

        clearSession();
        window.location.hash = '#login';
        return response;
    }

    // Guardia backend enforce_password_change(): 403 con must_change_password=true
    if (response.status === 403 && !url.startsWith('/auth/change-password')) {
        const cloned = response.clone();
        const errData = await cloned.json().catch(() => null);
        if (errData && errData.must_change_password) {
            const user = getStoredUser() || {};
            user.must_change_password = true;
            localStorage.setItem('nexus_user', JSON.stringify(user));
            window.location.hash = '#cambio-password';
        }
    }

    return response;
}

// Gestione Dark Mode Persistent
function toggleDarkMode() {
    document.body.classList.toggle('dark-mode');
    const isDark = document.body.classList.contains('dark-mode');
    localStorage.setItem('nexus_dark_mode', isDark ? 'enabled' : 'disabled');
}
window.toggleDarkMode = toggleDarkMode;

// Aggiorna info utente, avatar e badge notifiche (solo admin)
function updateUserInfo(userData) {
    const user = userData || getStoredUser();
    if (user) {
        const displayName = user.full_name || user.fullname || user.username || 'Utente';
        const initials = displayName.substring(0, 2).toUpperCase();

        document.querySelectorAll('[data-user-name]').forEach(el => {
            if (el.tagName === 'INPUT') {
                el.value = user.username || '';
            } else {
                el.textContent = displayName;
            }
        });

        document.querySelectorAll('[data-user-avatar]').forEach(el => {
            el.textContent = initials;
        });

        if (user.role === 'admin' && !user.must_change_password) {
            updateNotificationBadges();
        } else {
            document.querySelectorAll('.admin-notif-badge').forEach(badge => {
                badge.textContent = '';
            });
        }
    }
}
window.updateUserInfo = updateUserInfo;

// Aggiorna i badge delle notifiche aperte (solo Admin)
async function updateNotificationBadges() {
    const user = getStoredUser();
    if (!user || user.role !== 'admin' || user.must_change_password) return;

    let unreadCount = 0;
    try {
        const res = await apiFetch('/notifications?status=aperta');
        if (res.ok) {
            const notifs = await res.json();
            unreadCount = Array.isArray(notifs) ? notifs.length : 0;
        }
    } catch (e) {
        unreadCount = 0;
    }

    document.querySelectorAll('.admin-notif-badge').forEach(badge => {
        badge.textContent = unreadCount > 0 ? String(unreadCount) : '';
    });
}

// Logout lato server (revoca token + cancellazione cookie HttpOnly) + pulizia locale
async function logout() {
    if (hasCookieSession() || getStoredUser()) {
        try {
            await apiFetch('/auth/logout', { method: 'POST' });
        } catch (e) {}
    }
    clearSession();
    window.location.hash = '#login';
}
window.logout = logout;

// Menu Esporta
function toggleExportDropdown() {
    const menu = document.getElementById('export-menu');
    if (menu) {
        menu.style.display = menu.style.display === 'block' ? 'none' : 'block';
    }
}
window.toggleExportDropdown = toggleExportDropdown;

window.addEventListener('click', (e) => {
    if (!e.target.closest('.export-dropdown')) {
        const menu = document.getElementById('export-menu');
        if (menu) menu.style.display = 'none';
    }
});

// Router dinamico delle viste
function handleRouting() {
    const hash = window.location.hash || '#login';
    const user = getStoredUser();
    const sessionActive = hasCookieSession();

    const publicRoutes = new Set(['#login', '#password-dimenticata', '#attivazione', '#cambio-password']);

    if ((!user || !sessionActive) && !publicRoutes.has(hash)) {
        window.location.hash = '#login';
        return;
    }

    // Cambio password obbligatorio al primo accesso (Admin e Dipendente)
    if (user && sessionActive && user.must_change_password && hash !== '#cambio-password' && hash !== '#login') {
        window.location.hash = '#cambio-password';
        return;
    }

    // Blocco rotte Admin per utenti non admin
    if (user && user.role !== 'admin' && hash.startsWith('#admin-')) {
        window.location.hash = '#dipendente';
        return;
    }

    updateUserInfo(user);
    syncCategorySelects();

    if (hash === '#admin-utenti') {
        loadAdminUsers();
    } else if (hash === '#admin-utente-dispositivi') {
        loadAdminUserAssets();
    } else if (hash === '#admin-dispositivi') {
        loadAdminInventory();
        populateAdminDipendentiSelect();
    } else if (hash === '#admin-dispositivo-dettaglio') {
        loadAdminDeviceDetail();
    } else if (hash === '#admin-notifiche') {
        loadAdminNotifications();
    } else if (hash === '#admin-audit') {
        loadAuditLogs();
    } else if (hash === '#dipendente') {
        loadEmployeeDevices();
    } else if (hash === '#dispositivo-form') {
        checkEmployeeDeviceInUse();
    } else if (hash === '#richiesta-riparazione') {
        loadEmployeeRepairDevices();
    } else if (hash === '#richiesta-credenziali') {
        const reqUser = document.getElementById('req-cred-username');
        if (reqUser && user) reqUser.value = user.username || '';
    }
}

window.addEventListener('hashchange', handleRouting);

// Popola la select dei dipendenti (solo utenti attivi, come richiesto da routes.py)
async function populateAdminDipendentiSelect(selectedUsername = '') {
    const select = document.getElementById('nd-dipendente');
    if (!select) return;

    try {
        const res = await apiFetch('/users');
        if (res.ok) {
            const users = await res.json();
            const activeUsers = (Array.isArray(users) ? users : []).filter(u => u.is_active);
            select.innerHTML = '<option value="">-- Nessuno (in magazzino) --</option>' +
                activeUsers.map(u => {
                    const label = escapeHtml(u.full_name || u.username);
                    const uname = escapeHtml(u.username);
                    return `<option value="${uname}">${label} (${uname})</option>`;
                }).join('');
            select.value = selectedUsername || '';
        }
    } catch (e) {}
}

// Caricamento utenti admin + statistiche + azioni
async function loadAdminUsers() {
    const tbody = document.getElementById('admin-utenti-list');
    if (!tbody) return;

    try {
        const res = await apiFetch('/users');
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.error || 'Impossibile caricare gli utenti');
        }
        const data = await res.json();
        const users = Array.isArray(data) ? data : (data.items || []);

        const totalEl = document.getElementById('stat-total-users');
        const secureEl = document.getElementById('stat-secure-users');
        const fixEl = document.getElementById('stat-fix-users');
        const pendingEl = document.getElementById('stat-pending-users');

        if (totalEl) totalEl.textContent = users.length;
        if (secureEl) secureEl.textContent = users.filter(u => u.is_active && !u.must_change_password).length;
        if (fixEl) fixEl.textContent = users.filter(u => u.is_active && u.must_change_password).length;
        if (pendingEl) pendingEl.textContent = users.filter(u => !u.is_active && !u.gdpr_erased_at).length;

        if (users.length === 0) {
            tbody.innerHTML = '<tr><td colspan="6" style="text-align:center; color:var(--text-muted);">Nessun utente presente.</td></tr>';
            return;
        }

        const currentUser = getStoredUser() || {};

        tbody.innerHTML = users.map(u => {
            const isErased = Boolean(u.gdpr_erased_at);

            let statusPill = u.is_active
                ? '<span class="pill ok">Attivo</span>'
                : '<span class="pill warn">In attesa</span>';

            let securityPill = '<span class="pill ok">Sicura</span>';
            if (!u.is_active) {
                securityPill = '<span class="pill none">Da attivare</span>';
            } else if (u.must_change_password) {
                securityPill = '<span class="pill warn">Cambio richiesto</span>';
            }

            if (isErased) {
                statusPill = '<span class="pill bad">Anonimizzato GDPR</span>';
                securityPill = '<span class="pill none">Dati rimossi</span>';
            }

            const resetBtn = isErased
                ? ''
                : `<button type="button" class="btn small sec" onclick="resetAdminUserPassword(${u.id}, '${escapeHtml(u.username)}')">Reset PWD</button>`;

            const deactivateBtn = (!isErased && u.is_active && u.username !== currentUser.username)
                ? `<button type="button" class="btn small" style="background-color:#ef4444; color:#fff;" onclick="deactivateAdminUser(${u.id}, '${escapeHtml(u.username)}', ${u.devices_count || 0})">Disattiva</button>`
                : '';

            const gdprBtn = (!isErased && u.username !== currentUser.username)
                ? `<button type="button" class="btn small sec" style="border-color:#C5221F; color:#C5221F;" onclick="gdprEraseAdminUser(${u.id}, '${escapeHtml(u.username)}', ${u.devices_count || 0})">Anonimizza GDPR</button>`
                : '';

            return `
                <tr>
                    <td><b>${escapeHtml(u.username)}</b>${u.role === 'admin' ? ' <span class="pill none">admin</span>' : ''}</td>
                    <td>${escapeHtml(u.full_name || '-')}</td>
                    <td>${statusPill}</td>
                    <td>${securityPill}</td>
                    <td>${u.devices_count || 0} dispositivi</td>
                    <td style="display:flex; gap:6px; flex-wrap:wrap;">
                        <button type="button" class="btn small sec" onclick="viewUserAssets(${u.id}, '${escapeHtml(u.username)}')">Visualizza beni</button>
                        ${resetBtn}
                        ${deactivateBtn}
                        ${gdprBtn}
                    </td>
                </tr>
            `;
        }).join('');
    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; color:var(--text-muted);">${escapeHtml(e.message || 'Impossibile caricare gli utenti dal server.')}</td></tr>`;
    }
}

function viewUserAssets(userId, username) {
    sessionStorage.setItem('nexus_selected_user', JSON.stringify({ id: userId, username }));
    window.location.hash = '#admin-utente-dispositivi';
}
window.viewUserAssets = viewUserAssets;

async function loadAdminUserAssets() {
    const tbody = document.getElementById('admin-utente-dispositivi-list');
    const titleEl = document.getElementById('admin-utente-disp-title');
    if (!tbody) return;

    let selected = null;
    try {
        selected = JSON.parse(sessionStorage.getItem('nexus_selected_user') || 'null');
    } catch (e) {}

    if (!selected || !selected.id) {
        if (titleEl) titleEl.textContent = 'Dispositivi utente';
        tbody.innerHTML = '<tr><td colspan="5" style="text-align:center; color:var(--text-muted);">Seleziona un utente dal pannello Utenti.</td></tr>';
        return;
    }

    if (titleEl) titleEl.textContent = `Dispositivi di ${selected.username}`;

    try {
        const res = await apiFetch(`/users/${selected.id}/assets`);
        const data = await res.json().catch(() => ([]));
        if (!res.ok) throw new Error(data.error || 'Errore nel caricamento dispositivi');

        if (!Array.isArray(data) || data.length === 0) {
            tbody.innerHTML = '<tr><td colspan="5" style="text-align:center; color:var(--text-muted);">Nessun dispositivo assegnato a questo utente.</td></tr>';
            return;
        }

        tbody.innerHTML = data.map(d => `
            <tr>
                <td><b>${escapeHtml(d.name)}</b></td>
                <td>${escapeHtml(d.asset_type)}</td>
                <td>${escapeHtml(d.model)}</td>
                <td>${d.serial_number ? escapeHtml(d.serial_number) : '<span class="pill bad">Mancante</span>'}</td>
                <td><span class="pill ${getStatusPillClass(d.status)}">${escapeHtml(d.status)}</span></td>
            </tr>
        `).join('');
    } catch (err) {
        tbody.innerHTML = `<tr><td colspan="5" style="text-align:center; color:var(--danger-fg);">${escapeHtml(err.message)}</td></tr>`;
    }
}

async function resetAdminUserPassword(userId, username) {
    if (!confirm(`Vuoi azzerare la password di "${username}" e generare un nuovo codice di attivazione?`)) {
        return;
    }

    try {
        const res = await apiFetch(`/users/${userId}/reset`, { method: 'POST' });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            showBoxMessage('admin-utenti-action-msg', data.error || 'Errore durante il reset password.', 'error');
            return;
        }

        showBoxMessage(
            'admin-utenti-action-msg',
            `Password azzerata per "${username}". Nuovo codice di attivazione: ${data.activation_code}`,
            'success'
        );
        loadAdminUsers();
    } catch (e) {
        showBoxMessage('admin-utenti-action-msg', 'Errore di connessione durante il reset.', 'error');
    }
}
window.resetAdminUserPassword = resetAdminUserPassword;

async function deactivateAdminUser(userId, username, devicesCount) {
    if (!confirm(`Sei sicuro di voler disattivare l'utente "${username}"?`)) {
        return;
    }

    let payload = {};
    if (devicesCount > 0) {
        const choice = prompt(
            `L'utente "${username}" ha ${devicesCount} dispositivi assegnati.\n` +
            `Inserisci lo username a cui riassegnarli, oppure lascia vuoto e premi OK per spostarli in magazzino:`,
            ''
        );
        if (choice === null) return;
        const target = choice.trim();
        payload = target ? { reassign_to: target } : { unassign_assets: true };
    }

    try {
        let res = await apiFetch(`/users/${userId}/deactivate`, {
            method: 'PATCH',
            body: JSON.stringify(payload)
        });
        let data = await res.json().catch(() => ({}));

        if (res.status === 409) {
            const choice = prompt(
                `${data.error}\n\nInserisci lo username destinatario oppure lascia vuoto per spostare i beni in magazzino:`,
                ''
            );
            if (choice === null) return;
            const target = choice.trim();
            payload = target ? { reassign_to: target } : { unassign_assets: true };

            res = await apiFetch(`/users/${userId}/deactivate`, {
                method: 'PATCH',
                body: JSON.stringify(payload)
            });
            data = await res.json().catch(() => ({}));
        }

        if (!res.ok) {
            showBoxMessage('admin-utenti-action-msg', data.error || 'Errore durante la disattivazione.', 'error');
            return;
        }

        showBoxMessage('admin-utenti-action-msg', data.message || `Utente "${username}" disattivato.`, 'success');
        loadAdminUsers();
    } catch (e) {
        showBoxMessage('admin-utenti-action-msg', 'Errore di connessione.', 'error');
    }
}
window.deactivateAdminUser = deactivateAdminUser;

async function gdprEraseAdminUser(userId, username, devicesCount) {
    if (!confirm(
        `ATTENZIONE (Art. 17 GDPR): vuoi anonimizzare definitivamente i dati personali di "${username}"?\n` +
        `L'operazione è irreversibile: username, nome ed email saranno sostituiti in modo anonimo.`
    )) {
        return;
    }

    let payload = {};
    if (devicesCount > 0) {
        const choice = prompt(
            `L'utente "${username}" ha ${devicesCount} dispositivi assegnati.\n` +
            `Inserisci lo username a cui riassegnarli, oppure lascia vuoto e premi OK per spostarli in magazzino:`,
            ''
        );
        if (choice === null) return;
        const target = choice.trim();
        payload = target ? { reassign_to: target } : { unassign_assets: true };
    }

    try {
        let res = await apiFetch(`/users/${userId}/gdpr-erase`, {
            method: 'DELETE',
            body: JSON.stringify(payload)
        });
        let data = await res.json().catch(() => ({}));

        if (res.status === 409) {
            const choice = prompt(
                `${data.error}\n\nInserisci lo username destinatario oppure lascia vuoto per spostare i beni in magazzino:`,
                ''
            );
            if (choice === null) return;
            const target = choice.trim();
            payload = target ? { reassign_to: target } : { unassign_assets: true };

            res = await apiFetch(`/users/${userId}/gdpr-erase`, {
                method: 'DELETE',
                body: JSON.stringify(payload)
            });
            data = await res.json().catch(() => ({}));
        }

        if (!res.ok) {
            showBoxMessage('admin-utenti-action-msg', data.error || 'Errore durante l\'anonimizzazione GDPR.', 'error');
            return;
        }

        showBoxMessage('admin-utenti-action-msg', data.message || `Utente "${username}" anonimizzato.`, 'success');
        loadAdminUsers();
    } catch (e) {
        showBoxMessage('admin-utenti-action-msg', 'Errore di connessione.', 'error');
    }
}
window.gdprEraseAdminUser = gdprEraseAdminUser;

// Caricamento inventario admin da backend (GET /assets)
async function loadAdminInventory() {
    const tbody = document.getElementById('admin-inventario-list');
    if (!tbody) return;

    const q = (document.getElementById('admin-inv-q')?.value || '').trim();
    const cat = (document.getElementById('admin-inv-cat')?.value || '').trim();
    const stato = (document.getElementById('admin-inv-stato')?.value || '').trim();
    const warrantyFilter = (document.getElementById('admin-inv-warranty')?.value || '').trim();

    const params = new URLSearchParams();
    if (q) params.set('q', q);
    if (cat) params.set('asset_type', cat);
    if (stato) params.set('status', stato);

    const url = params.toString() ? `/assets?${params.toString()}` : '/assets';

    try {
        const res = await apiFetch(url);
        const data = await res.json().catch(() => ([]));
        if (!res.ok) throw new Error(data.error || 'Impossibile caricare l\'inventario');

        const allDevices = Array.isArray(data) ? data : (data.items || []);
        window.currentAdminDevices = allDevices;
        syncCategorySelects();

        const devices = allDevices.filter(d => matchesWarrantyFilter(d, warrantyFilter));

        renderInventoryTable(tbody, devices);
        updateDashboardStats(devices);
    } catch (err) {
        tbody.innerHTML = `<tr><td colspan="8" style="text-align:center; color:var(--danger-fg);">${escapeHtml(err.message)}</td></tr>`;
    }
}

function renderInventoryTable(tbody, devices) {
    if (!devices || devices.length === 0) {
        tbody.innerHTML = '<tr><td colspan="8" style="text-align:center; color:var(--text-muted);">Nessun dispositivo presente.</td></tr>';
        return;
    }

    tbody.innerHTML = devices.map(d => `
        <tr>
            <td><b>${escapeHtml(d.name)}</b></td>
            <td>${escapeHtml(d.asset_type)}</td>
            <td>${escapeHtml(d.model)}</td>
            <td>${d.serial_number ? escapeHtml(d.serial_number) : '<span class="pill bad">Mancante</span>'}</td>
            <td>${formatWarrantyCell(d.warranty_until)}</td>
            <td><span class="pill ${getStatusPillClass(d.status)}">${escapeHtml(d.status)}</span></td>
            <td>${d.assigned_to ? escapeHtml(d.assigned_to) : '<span style="color:var(--text-muted);">In magazzino</span>'}</td>
            <td style="display: flex; gap: 6px; flex-wrap: wrap;">
                <button type="button" class="btn small sec" onclick="viewAdminDeviceDetail(${d.id})">Dettagli</button>
                <button type="button" class="btn small sec" onclick="openAdminEditDevice(${d.id})">Modifica</button>
                <button type="button" class="btn small" style="background-color: #ef4444; color: white;" onclick="deleteAdminDevice(${d.id})">Elimina</button>
            </td>
        </tr>
    `).join('');
}

function updateDashboardStats(devices) {
    if (!Array.isArray(devices)) return;
    const invTot = document.getElementById('inv-stat-tot');
    const invUso = document.getElementById('inv-stat-uso');
    const invRip = document.getElementById('inv-stat-rip');
    const invErr = document.getElementById('inv-stat-err');

    if (invTot) invTot.textContent = devices.length;
    if (invUso) invUso.textContent = devices.filter(d => d.status === 'In uso').length;
    if (invRip) invRip.textContent = devices.filter(d => d.status === 'In riparazione').length;
    if (invErr) invErr.textContent = devices.filter(d => d.serial_missing || !d.serial_number).length;
}

function viewAdminDeviceDetail(id) {
    sessionStorage.setItem('nexus_selected_asset_id', String(id));
    window.location.hash = '#admin-dispositivo-dettaglio';
}
window.viewAdminDeviceDetail = viewAdminDeviceDetail;

async function loadAdminDeviceDetail() {
    const assetId = sessionStorage.getItem('nexus_selected_asset_id');
    const setField = (id, text) => {
        const el = document.getElementById(id);
        if (el) el.textContent = text || '-';
    };

    if (!assetId) {
        setField('det-name', 'Seleziona un dispositivo dall\'inventario');
        return;
    }

    try {
        const res = await apiFetch(`/assets/${assetId}`);
        const d = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(d.error || 'Impossibile caricare il dettaglio');

        setField('det-tag', d.asset_tag || '-');
        setField('det-name', d.name || '-');
        setField('det-cat', d.asset_type || '-');
        setField('det-brand', d.brand || '-');
        setField('det-status', d.status || '-');
        setField('det-model', d.model || '-');
        setField('det-serial', d.serial_number || 'Mancante');
        setField('det-warranty', d.warranty_until ? formatDateInput(d.warranty_until) : 'Non impostata');
        setField('det-assigned', d.assigned_to || 'In magazzino');
    } catch (err) {
        setField('det-name', err.message);
    }
}

async function openAdminEditDevice(id) {
    const devices = window.currentAdminDevices || [];
    const d = devices.find(item => Number(item.id) === Number(id));
    if (!d) return;

    syncCategorySelects();

    const toggleCheckbox = document.getElementById('toggle-nuovo-disp-css');
    if (toggleCheckbox) toggleCheckbox.checked = true;

    document.getElementById('nd-id').value = d.id;
    document.getElementById('nd-name').value = d.name || '';
    document.getElementById('nd-cat').value = d.asset_type || 'Notebook';
    const brandInput = document.getElementById('nd-brand');
    if (brandInput) brandInput.value = d.brand || '';
    document.getElementById('nd-model').value = d.model || '';
    document.getElementById('nd-serial').value = d.serial_number || '';
    const warrantyInput = document.getElementById('nd-warranty');
    if (warrantyInput) warrantyInput.value = formatDateInput(d.warranty_until);
    document.getElementById('nd-stato').value = d.status || 'In uso';

    await populateAdminDipendentiSelect(d.assigned_to || '');

    const msg = document.getElementById('nuovo-dispositivo-message');
    if (msg) msg.textContent = '';

    document.getElementById('admin-nuovo-dispositivo-box')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}
window.openAdminEditDevice = openAdminEditDevice;

// Eliminazione dispositivo (DELETE /assets/<id>)
async function deleteAdminDevice(id) {
    if (!confirm("Sei sicuro di voler eliminare questo dispositivo dall'inventario?")) {
        return;
    }

    try {
        const res = await apiFetch(`/assets/${id}`, { method: 'DELETE' });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            alert(data.error || 'Errore durante l\'eliminazione del dispositivo.');
            return;
        }
        loadAdminInventory();
        updateNotificationBadges();
    } catch (e) {
        alert('Errore di connessione durante l\'eliminazione.');
    }
}
window.deleteAdminDevice = deleteAdminDevice;

// Dispositivi area dipendente (GET /assets)
async function loadEmployeeDevices() {
    const tbody = document.getElementById('dipendente-dispositivi-list');
    if (!tbody) return;

    const q = (document.getElementById('dipendente-filter-q')?.value || '').trim();
    const cat = (document.getElementById('dipendente-filter-cat')?.value || '').trim();
    const stato = (document.getElementById('dipendente-filter-stato')?.value || '').trim();
    const warrantyFilter = (document.getElementById('dipendente-filter-warranty')?.value || '').trim();

    const params = new URLSearchParams();
    if (q) params.set('q', q);
    if (cat) params.set('asset_type', cat);
    if (stato) params.set('status', stato);

    const url = params.toString() ? `/assets?${params.toString()}` : '/assets';

    try {
        const res = await apiFetch(url);
        const data = await res.json().catch(() => ([]));
        if (!res.ok) throw new Error(data.error || 'Impossibile caricare i dispositivi');

        const allDevices = Array.isArray(data) ? data : (data.items || []);
        syncCategorySelects();
        window.currentEmployeeDevices = allDevices;

        const devices = allDevices.filter(d => matchesWarrantyFilter(d, warrantyFilter));
        renderEmployeeDevicesTable(tbody, devices);
    } catch (err) {
        tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; color:var(--danger-fg);">${escapeHtml(err.message)}</td></tr>`;
    }
}

function renderEmployeeDevicesTable(tbody, devices) {
    if (!devices || devices.length === 0) {
        tbody.innerHTML = '<tr><td colspan="7" style="text-align:center; color:var(--text-muted);">Nessun dispositivo trovato.</td></tr>';
        return;
    }

    tbody.innerHTML = devices.map(d => `
        <tr>
            <td><b>${escapeHtml(d.name)}</b></td>
            <td>${escapeHtml(d.asset_type)}</td>
            <td>${escapeHtml(d.model)}</td>
            <td>${d.serial_number ? escapeHtml(d.serial_number) : '<span class="pill bad">Mancante</span>'}</td>
            <td>${formatWarrantyCell(d.warranty_until)}</td>
            <td><span class="pill ${getStatusPillClass(d.status)}">${escapeHtml(d.status)}</span></td>
            <td><button type="button" class="btn small sec" onclick="openEditDeviceById(${d.id})">Modifica</button></td>
        </tr>
    `).join('');
}

// Controllo lato dipendente se il dispositivo selezionato/inserito è già "In uso"
function checkEmployeeDeviceInUse() {
    const warningEl = document.getElementById('dispositivo-form-inuse-warning');
    if (!warningEl) return;

    const currentId = document.getElementById('dispositivo-form-id')?.value.trim() || '';
    const serialVal = (document.getElementById('dispositivo-form-serial')?.value || '').trim().toLowerCase();
    const selectedStatus = document.getElementById('dispositivo-form-stato')?.value || '';
    const devices = window.currentEmployeeDevices || [];

    const matchingBySerial = serialVal
        ? devices.find(d => String(d.serial_number || '').trim().toLowerCase() === serialVal && String(d.id) !== String(currentId))
        : null;

    const currentDevice = currentId
        ? devices.find(d => String(d.id) === String(currentId))
        : null;

    if (matchingBySerial && matchingBySerial.status === 'In uso') {
        showBoxMessage(
            warningEl,
            `Attenzione: il dispositivo con seriale "${matchingBySerial.serial_number}" (${matchingBySerial.name}) risulta già registrato e attualmente "In uso".`,
            'warn'
        );
    } else if (matchingBySerial) {
        showBoxMessage(
            warningEl,
            `Attenzione: esiste già un tuo dispositivo con seriale "${matchingBySerial.serial_number}" (stato: ${matchingBySerial.status}).`,
            'warn'
        );
    } else if (currentDevice && currentDevice.status === 'In uso' && selectedStatus === 'In uso') {
        showBoxMessage(
            warningEl,
            `Nota: il dispositivo selezionato "${currentDevice.name}" è attualmente già nello stato "In uso".`,
            'info'
        );
    } else {
        showBoxMessage(warningEl, '');
    }
}

function resetEmployeeDeviceForm() {
    const idEl = document.getElementById('dispositivo-form-id');
    const nameEl = document.getElementById('dispositivo-form-name');
    const catEl = document.getElementById('dispositivo-form-cat');
    const brandEl = document.getElementById('dispositivo-form-brand');
    const modelEl = document.getElementById('dispositivo-form-model');
    const serialEl = document.getElementById('dispositivo-form-serial');
    const missingEl = document.getElementById('dispositivo-form-missing');
    const statoEl = document.getElementById('dispositivo-form-stato');
    const stoppedEl = document.getElementById('dispositivo-form-stopped');
    const titleEl = document.getElementById('dispositivo-form-title');

    if (idEl) idEl.value = '';
    if (nameEl) nameEl.value = '';
    if (catEl) catEl.value = 'Notebook';
    if (brandEl) brandEl.value = '';
    if (modelEl) modelEl.value = '';
    if (serialEl) serialEl.value = '';
    if (missingEl) missingEl.checked = false;
    if (statoEl) statoEl.value = 'In uso';
    if (stoppedEl) stoppedEl.checked = false;
    if (titleEl) titleEl.textContent = 'Nuovo dispositivo';

    showBoxMessage('dispositivo-form-msg', '');
    showBoxMessage('dispositivo-form-inuse-warning', '');
}
window.resetEmployeeDeviceForm = resetEmployeeDeviceForm;

function openEditDeviceById(deviceId) {
    const devices = window.currentEmployeeDevices || [];
    const index = devices.findIndex(item => Number(item.id) === Number(deviceId));
    if (index >= 0) openEditDevice(index);
}
window.openEditDeviceById = openEditDeviceById;

// Pre-compilazione form modifica dipendente (la garanzia resta modificabile solo dall'Admin)
function openEditDevice(index) {
    const devices = window.currentEmployeeDevices || [];
    const d = devices[index];
    if (!d) return;

    syncCategorySelects();

    document.getElementById('dispositivo-form-id').value = d.id || '';
    document.getElementById('dispositivo-form-name').value = d.name || '';
    document.getElementById('dispositivo-form-cat').value = d.asset_type || 'Notebook';
    const brandEl = document.getElementById('dispositivo-form-brand');
    if (brandEl) brandEl.value = d.brand || '';
    document.getElementById('dispositivo-form-model').value = d.model || '';
    document.getElementById('dispositivo-form-serial').value = d.serial_number || '';
    document.getElementById('dispositivo-form-missing').checked = !!d.serial_missing;
    document.getElementById('dispositivo-form-stato').value = d.status || 'In uso';

    const stoppedEl = document.getElementById('dispositivo-form-stopped');
    if (stoppedEl) stoppedEl.checked = false;

    const titleEl = document.getElementById('dispositivo-form-title');
    if (titleEl) titleEl.textContent = 'Modifica dispositivo: ' + (d.name || '');

    showBoxMessage('dispositivo-form-msg', '');
    window.location.hash = '#dispositivo-form';
    checkEmployeeDeviceInUse();
}
window.openEditDevice = openEditDevice;

// Caricamento dispositivi nel form Richiesta Riparazione (#richiesta-riparazione)
async function loadEmployeeRepairDevices() {
    const select = document.getElementById('req-rip-asset');
    if (!select) return;

    const toggle = document.getElementById('richiesta-riparazione-sent');
    if (toggle) toggle.checked = false;
    showBoxMessage('req-rip-msg', '');
    showBoxMessage('req-rip-device-status-msg', '');

    try {
        const res = await apiFetch('/assets');
        const data = await res.json().catch(() => ([]));
        if (!res.ok) throw new Error(data.error || 'Impossibile caricare i tuoi dispositivi');

        const devices = Array.isArray(data) ? data : (data.items || []);
        window.currentEmployeeDevices = devices;

        select.innerHTML = '<option value="">-- Seleziona un dispositivo --</option>' +
            devices.map(d => {
                const sn = d.serial_number ? ` · SN: ${escapeHtml(d.serial_number)}` : ' · Seriale mancante';
                return `<option value="${d.id}">${escapeHtml(d.name)} (${escapeHtml(d.model)}${sn}) [${escapeHtml(d.status)}]</option>`;
            }).join('');
    } catch (err) {
        showBoxMessage('req-rip-msg', err.message, 'error');
    }
}

// Caricamento notifiche admin (GET /notifications?status=aperta)
async function loadAdminNotifications() {
    const container = document.getElementById('admin-notifiche-container');
    if (!container) return;

    try {
        const res = await apiFetch('/notifications?status=aperta');
        const data = await res.json().catch(() => ([]));
        if (!res.ok) throw new Error(data.error || 'Impossibile caricare le notifiche');

        const activeNotifs = Array.isArray(data) ? data : [];
        window.currentAdminNotifications = activeNotifs;

        if (activeNotifs.length === 0) {
            container.innerHTML = '<p style="color: var(--text-muted); padding: 16px;">Nessuna notifica presente.</p>';
            return;
        }

        container.innerHTML = activeNotifs.map(n => {
            const isRepair = String(n.type || '').toLowerCase().includes('riparazione');
            const acceptLabel = isRepair ? 'Accetta (In riparazione)' : 'Approva';

            return `
                <div class="notif unread">
                    <div>
                        <b>[${escapeHtml(n.type)}] ${escapeHtml(n.message)}</b>
                        <div class="meta">
                            ID: ${n.id} · Priorità: ${escapeHtml(n.priority || 'normale')}
                            ${n.asset_name ? ` · Dispositivo: ${escapeHtml(n.asset_name)}` : ''}
                            ${n.created_by ? ` · Utente: ${escapeHtml(n.created_by)}` : ''}
                            · ${formatDateTime(n.created_at)}
                        </div>
                    </div>
                    <div style="display: flex; gap: 8px;">
                        <button type="button" class="btn small" style="background-color: #10b981; color: white;" onclick="resolveNotification(${n.id}, 'approvata', '${escapeHtml(n.type)}')">${acceptLabel}</button>
                        <button type="button" class="btn small" style="background-color: #ef4444; color: white;" onclick="resolveNotification(${n.id}, 'rifiutata', '${escapeHtml(n.type)}')">Rifiuta</button>
                    </div>
                </div>
            `;
        }).join('');
    } catch (err) {
        container.innerHTML = `<p style="color: var(--danger-fg); padding: 16px;">${escapeHtml(err.message)}</p>`;
    }
}

// Risoluzione notifica (PUT /notifications/<id>/resolve)
async function resolveNotification(id, action, type = '') {
    try {
        let notifType = type;
        if (!notifType && Array.isArray(window.currentAdminNotifications)) {
            const found = window.currentAdminNotifications.find(n => Number(n.id) === Number(id));
            if (found) notifType = found.type || '';
        }

        let insertedSerial = null;
        if (action === 'approvata' && notifType.toLowerCase().includes('seriale')) {
            const inputVal = prompt("Inserisci il numero seriale del dispositivo per completare l'approvazione (lascia vuoto per risolvere senza aggiornare il seriale):", "");
            if (inputVal === null) return;
            insertedSerial = inputVal.trim() || null;
        }

        const payload = { action };
        if (insertedSerial) payload.serial_number = insertedSerial;

        const res = await apiFetch(`/notifications/${id}/resolve`, {
            method: 'PUT',
            body: JSON.stringify(payload)
        });
        const data = await res.json().catch(() => ({}));

        if (!res.ok) {
            alert(data.error || 'Errore durante la gestione della notifica.');
            return;
        }

        loadAdminNotifications();
        updateNotificationBadges();
        loadAdminInventory();
    } catch (err) {
        alert('Errore durante la gestione della notifica.');
    }
}
window.resolveNotification = resolveNotification;

// Audit Log (GET /audit-logs)
async function loadAuditLogs() {
    const tbody = document.getElementById('admin-audit-list');
    if (!tbody) return;

    const actor = (document.getElementById('audit-filter-actor')?.value || '').trim();
    const action = (document.getElementById('audit-filter-action')?.value || '').trim();
    const entity = (document.getElementById('audit-filter-entity')?.value || '').trim();

    const params = new URLSearchParams();
    if (actor) params.set('actor', actor);
    if (action) params.set('action', action);
    if (entity) params.set('entity_type', entity);

    const url = params.toString() ? `/audit-logs?${params.toString()}` : '/audit-logs';

    try {
        const res = await apiFetch(url);
        const data = await res.json().catch(() => ([]));
        if (!res.ok) throw new Error(data.error || 'Impossibile caricare il registro audit');

        const logs = Array.isArray(data) ? data : (data.items || []);
        if (logs.length === 0) {
            tbody.innerHTML = '<tr><td colspan="6" style="text-align:center; color:var(--text-muted);">Nessun evento trovato.</td></tr>';
            return;
        }

        tbody.innerHTML = logs.map(log => {
            const detailsText = log.details || log.before || '-';
            return `
                <tr>
                    <td style="white-space:nowrap;">${escapeHtml(log.timestamp)}</td>
                    <td><b>${escapeHtml(log.actor)}</b></td>
                    <td><span class="pill none">${escapeHtml(log.action)}</span></td>
                    <td>${escapeHtml(log.entity_type)}</td>
                    <td>${log.entity_id !== null && log.entity_id !== undefined ? escapeHtml(log.entity_id) : '-'}</td>
                    <td style="max-width:340px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${escapeHtml(detailsText)}">${escapeHtml(detailsText)}</td>
                </tr>
            `;
        }).join('');
    } catch (err) {
        tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; color:var(--danger-fg);">${escapeHtml(err.message)}</td></tr>`;
    }
}

function bindPasswordStrength(inputId, barId) {
    const input = document.getElementById(inputId);
    const bar = document.getElementById(barId);
    if (!input || !bar) return;

    input.addEventListener('input', () => {
        const val = input.value;
        let score = 0;
        if (val.length >= 10) score += 25;
        if (/[A-Z]/.test(val) && /[a-z]/.test(val)) score += 25;
        if (/\d/.test(val)) score += 25;
        if (/[^A-Za-z0-9]/.test(val)) score += 25;

        bar.style.width = `${score}%`;
        bar.style.background = score < 50 ? '#C5221F' : score < 100 ? '#B06000' : '#137333';
    });
}

// Inizializzazione globale DOM & Event Listeners
document.addEventListener('DOMContentLoaded', () => {
    if (localStorage.getItem('nexus_dark_mode') === 'enabled') {
        document.body.classList.add('dark-mode');
    }

    handleRouting();

    bindPasswordStrength('cambio-password-new', 'cambio-password-strength');
    bindPasswordStrength('attivazione-new', 'attivazione-password-strength');

    // Auto-sincronizzazione tra campo seriale e checkbox "Seriale mancante" (area dipendente)
    const dipSerialInput = document.getElementById('dispositivo-form-serial');
    const dipMissingCheck = document.getElementById('dispositivo-form-missing');
    if (dipSerialInput && dipMissingCheck) {
        dipSerialInput.addEventListener('input', () => {
            if (dipSerialInput.value.trim()) dipMissingCheck.checked = false;
        });
        dipMissingCheck.addEventListener('change', () => {
            if (dipMissingCheck.checked) dipSerialInput.value = '';
            checkEmployeeDeviceInUse();
        });
    }

    const exportMenu = document.getElementById('export-menu');
    if (exportMenu) {
        const links = exportMenu.querySelectorAll('a');
        const formats = ['xlsx', 'ods', 'csv', 'pdf'];
        links.forEach((link, idx) => {
            const fmt = formats[idx] || 'xlsx';
            link.setAttribute('href', '#admin-dispositivi');
            link.onclick = (e) => {
                e.preventDefault();
                esportaFile(fmt);
            };
        });
    }

    // Login form (POST /login con cookie HttpOnly)
    const loginForm = document.getElementById('login-form');
    if (loginForm) {
        loginForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const username = document.getElementById('login-user').value.trim();
            const password = document.getElementById('login-pass').value;
            const errorDiv = document.getElementById('login-error');
            if (errorDiv) errorDiv.style.display = 'none';

            try {
                const res = await apiFetch('/login', {
                    method: 'POST',
                    body: JSON.stringify({ username, password, use_cookies: true })
                });

                const data = await res.json().catch(() => ({}));
                if (!res.ok) {
                    throw new Error(data.error || 'Credenziali non valide');
                }

                // Nessun token salvato in localStorage: i JWT restano protetti nei cookie HttpOnly
                localStorage.removeItem('nexus_token');
                localStorage.removeItem('nexus_refresh_token');

                const userInfo = {
                    username: data.username || username,
                    full_name: data.full_name || null,
                    role: data.role,
                    must_change_password: !!data.must_change_password
                };
                localStorage.setItem('nexus_user', JSON.stringify(userInfo));
                updateUserInfo(userInfo);
                loginForm.reset();

                if (userInfo.must_change_password) {
                    window.location.hash = '#cambio-password';
                } else if (data.role === 'admin') {
                    window.location.hash = '#admin-utenti';
                } else {
                    window.location.hash = '#dipendente';
                }
            } catch (err) {
                if (errorDiv) {
                    errorDiv.textContent = err.message || 'Errore di connessione al server.';
                    errorDiv.style.display = 'block';
                }
            }
        });
    }

    // Cambio password obbligatorio al primo accesso - Admin e Dipendente (POST /auth/change-password)
    const cambioPwdForm = document.getElementById('cambio-password-form');
    if (cambioPwdForm) {
        cambioPwdForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const current_password = document.getElementById('cambio-password-old').value;
            const new_password = document.getElementById('cambio-password-new').value;
            const confirm_password = document.getElementById('cambio-password-conf').value;

            if (new_password !== confirm_password) {
                showBoxMessage('cambio-password-msg', 'Le due nuove password non coincidono.', 'error');
                return;
            }

            if (!hasCookieSession()) {
                showBoxMessage('cambio-password-msg', 'Effettua prima il login con le credenziali iniziali.', 'error');
                return;
            }

            try {
                const res = await apiFetch('/auth/change-password', {
                    method: 'POST',
                    body: JSON.stringify({ current_password, new_password, use_cookies: true })
                });
                const data = await res.json().catch(() => ({}));

                if (!res.ok) {
                    showBoxMessage('cambio-password-msg', data.error || 'Errore durante il cambio password.', 'error');
                    return;
                }

                const user = getStoredUser() || {};
                user.must_change_password = false;
                localStorage.setItem('nexus_user', JSON.stringify(user));

                cambioPwdForm.reset();
                const bar = document.getElementById('cambio-password-strength');
                if (bar) bar.style.width = '0%';

                showBoxMessage('cambio-password-msg', 'Password aggiornata con successo!', 'success');
                setTimeout(() => {
                    showBoxMessage('cambio-password-msg', '');
                    window.location.hash = user.role === 'admin' ? '#admin-utenti' : '#dipendente';
                }, 700);
            } catch (err) {
                showBoxMessage('cambio-password-msg', 'Errore di connessione al server.', 'error');
            }
        });
    }

    // Attivazione account dipendente (POST /auth/activate)
    const attivazioneForm = document.getElementById('attivazione-form');
    if (attivazioneForm) {
        attivazioneForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const username = document.getElementById('attivazione-user').value.trim();
            const code = document.getElementById('attivazione-code').value.trim();
            const password = document.getElementById('attivazione-new').value;
            const confirm = document.getElementById('attivazione-conf').value;

            if (password !== confirm) {
                showBoxMessage('attivazione-msg', 'Le due password non coincidono.', 'error');
                return;
            }

            try {
                const res = await apiFetch('/auth/activate', {
                    method: 'POST',
                    body: JSON.stringify({ username, code, password })
                });
                const data = await res.json().catch(() => ({}));

                if (!res.ok) {
                    showBoxMessage('attivazione-msg', data.error || 'Errore durante l\'attivazione.', 'error');
                    return;
                }

                attivazioneForm.reset();
                const bar = document.getElementById('attivazione-password-strength');
                if (bar) bar.style.width = '0%';

                showBoxMessage('attivazione-msg', data.message || 'Account attivato con successo!', 'success');
                setTimeout(() => {
                    showBoxMessage('attivazione-msg', '');
                    window.location.hash = '#login';
                }, 1200);
            } catch (err) {
                showBoxMessage('attivazione-msg', 'Errore di connessione al server.', 'error');
            }
        });
    }

    // Ricerca dispositivi dipendente
    const dipSearchForm = document.getElementById('dipendente-search-form');
    if (dipSearchForm) {
        dipSearchForm.addEventListener('submit', (e) => {
            e.preventDefault();
            loadEmployeeDevices();
        });
    }

    // Controllo live su seriale/stato nel form dispositivo dipendente ("già in uso")
    document.getElementById('dispositivo-form-serial')?.addEventListener('input', checkEmployeeDeviceInUse);
    document.getElementById('dispositivo-form-stato')?.addEventListener('change', checkEmployeeDeviceInUse);

    // Salvataggio dispositivo dipendente (#dispositivo-form -> POST / PUT /assets)
    const dipSaveBtn = document.querySelector('#dispositivo-form .card button.btn');
    if (dipSaveBtn) {
        dipSaveBtn.addEventListener('click', async (e) => {
            e.preventDefault();

            const deviceId = document.getElementById('dispositivo-form-id')?.value.trim() || '';
            const name = document.getElementById('dispositivo-form-name')?.value.trim() || '';
            const asset_type = document.getElementById('dispositivo-form-cat')?.value || 'Notebook';
            const brand = document.getElementById('dispositivo-form-brand')?.value.trim() || '';
            const model = document.getElementById('dispositivo-form-model')?.value.trim() || '';
            const serialRaw = document.getElementById('dispositivo-form-serial')?.value.trim() || '';
            const serial_missing = !!document.getElementById('dispositivo-form-missing')?.checked;
            const stopped_using = !!document.getElementById('dispositivo-form-stopped')?.checked;
            const status = document.getElementById('dispositivo-form-stato')?.value || 'In uso';

            if (!name || !model) {
                showBoxMessage('dispositivo-form-msg', 'Nome e modello sono obbligatori.', 'error');
                return;
            }

            const payload = {
                name,
                asset_type,
                brand: brand || null,
                model,
                serial_number: serial_missing ? null : (serialRaw || null),
                serial_missing: serial_missing || !serialRaw,
                status,
                stopped_using
            };

            try {
                const method = deviceId ? 'PUT' : 'POST';
                const url = deviceId ? `/assets/${deviceId}` : '/assets';
                const res = await apiFetch(url, {
                    method,
                    body: JSON.stringify(payload)
                });
                const data = await res.json().catch(() => ({}));

                if (!res.ok) {
                    const errText = res.status === 409
                        ? 'Dispositivo già registrato / in uso nel sistema (numero seriale già presente).'
                        : (data.error || 'Errore durante il salvataggio.');
                    showBoxMessage('dispositivo-form-msg', errText, 'error');
                    return;
                }

                resetEmployeeDeviceForm();
                window.location.hash = '#dipendente';
                loadEmployeeDevices();
            } catch (err) {
                showBoxMessage('dispositivo-form-msg', 'Errore di connessione al server.', 'error');
            }
        });
    }

    // Nuovo utente admin (POST /users)
    const newUserForm = document.getElementById('admin-nuovo-utente-form');
    if (newUserForm) {
        newUserForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const username = document.getElementById('new-user-username').value.trim();
            const full_name = document.getElementById('new-user-fullname').value.trim();
            const email = document.getElementById('new-user-email').value.trim();
            const role = document.getElementById('new-user-role')?.value || 'dipendente';

            const successBox = document.getElementById('new-user-success');
            const activationCodeSpan = document.getElementById('new-user-activation-code');
            if (successBox) successBox.style.display = 'none';
            showBoxMessage('new-user-error', '');

            try {
                const res = await apiFetch('/users', {
                    method: 'POST',
                    body: JSON.stringify({ username, full_name, email, role })
                });
                const data = await res.json().catch(() => ({}));

                if (!res.ok) {
                    showBoxMessage('new-user-error', data.error || 'Errore durante la creazione dell\'utente.', 'error');
                    return;
                }

                if (successBox && activationCodeSpan) {
                    activationCodeSpan.textContent = data.activation_code;
                    successBox.style.display = 'block';
                }
                newUserForm.reset();
                loadAdminUsers();
            } catch (err) {
                showBoxMessage('new-user-error', 'Errore durante la creazione dell\'utente.', 'error');
            }
        });
    }

    // Admin - Aggiungi categoria dispositivo
    const newCatForm = document.getElementById('admin-nuova-categoria-form');
    if (newCatForm) {
        newCatForm.addEventListener('submit', (e) => {
            e.preventDefault();
            const input = document.getElementById('new-cat-name');
            const msg = document.getElementById('nuova-categoria-message');
            const catName = (input?.value || '').trim();

            if (!catName) return;

            const added = saveCustomCategory(catName);
            syncCategorySelects();
            renderCategoriesManager();

            if (msg) {
                if (added) {
                    msg.textContent = `Categoria "${catName}" aggiunta con successo!`;
                    msg.style.color = 'var(--success-fg)';
                } else {
                    msg.textContent = `La categoria "${catName}" è già presente.`;
                    msg.style.color = 'var(--warn-fg)';
                }
            }
            newCatForm.reset();
        });
    }

    // Admin - Crea / Modifica dispositivo diretto (POST / PUT /assets)
    const adminNewDispForm = document.getElementById('admin-nuovo-dispositivo-form');
    if (adminNewDispForm) {
        const toggleBtn = document.getElementById('toggle-nuovo-dispositivo');
        const cancelBtn = document.getElementById('annulla-nuovo-dispositivo');
        const resetAdminForm = () => {
            document.getElementById('nd-id').value = '';
            adminNewDispForm.reset();
            const msg = document.getElementById('nuovo-dispositivo-message');
            if (msg) msg.textContent = '';
        };
        if (toggleBtn) toggleBtn.addEventListener('click', resetAdminForm);
        if (cancelBtn) cancelBtn.addEventListener('click', resetAdminForm);

        adminNewDispForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const id = document.getElementById('nd-id')?.value.trim() || '';
            const name = document.getElementById('nd-name').value.trim();
            const asset_type = document.getElementById('nd-cat').value;
            const brand = (document.getElementById('nd-brand')?.value || '').trim();
            const model = document.getElementById('nd-model').value.trim();
            const serialRaw = document.getElementById('nd-serial').value.trim();
            const warranty_until = (document.getElementById('nd-warranty')?.value || '').trim();
            const status = document.getElementById('nd-stato').value;
            const assigned_to = document.getElementById('nd-dipendente').value || null;
            const msg = document.getElementById('nuovo-dispositivo-message');

            const payload = {
                name,
                asset_type,
                brand: brand || null,
                model,
                serial_number: serialRaw || null,
                serial_missing: !serialRaw,
                warranty_until: warranty_until || null,
                status,
                assigned_to
            };

            try {
                const method = id ? 'PUT' : 'POST';
                const url = id ? `/assets/${id}` : '/assets';
                const res = await apiFetch(url, {
                    method,
                    body: JSON.stringify(payload)
                });
                const data = await res.json().catch(() => ({}));

                if (!res.ok) {
                    if (msg) {
                        msg.textContent = data.error || 'Errore durante il salvataggio.';
                        msg.style.color = 'var(--danger-fg)';
                    }
                    return;
                }

                if (msg) {
                    msg.textContent = id ? 'Dispositivo aggiornato con successo!' : 'Dispositivo aggiunto con successo!';
                    msg.style.color = 'var(--success-fg)';
                }
                if (document.getElementById('nd-id')) document.getElementById('nd-id').value = '';
                adminNewDispForm.reset();
                loadAdminInventory();
                updateNotificationBadges();
            } catch (err) {
                if (msg) {
                    msg.textContent = 'Errore di connessione al server.';
                    msg.style.color = 'var(--danger-fg)';
                }
            }
        });
    }

    // Filtri inventario Admin e Audit Log
    const adminInvSearchForm = document.getElementById('admin-inventario-search-form');
    if (adminInvSearchForm) {
        adminInvSearchForm.addEventListener('submit', (e) => {
            e.preventDefault();
            loadAdminInventory();
        });
    }

    const auditSearchForm = document.getElementById('admin-audit-search-form');
    if (auditSearchForm) {
        auditSearchForm.addEventListener('submit', (e) => {
            e.preventDefault();
            loadAuditLogs();
        });
    }

    // Richiesta riparazione dispositivo (#form-richiesta-riparazione)
    const reqRipAssetSelect = document.getElementById('req-rip-asset');
    if (reqRipAssetSelect) {
        reqRipAssetSelect.addEventListener('change', () => {
            const selectedId = reqRipAssetSelect.value;
            const devices = window.currentEmployeeDevices || [];
            const dev = devices.find(d => String(d.id) === String(selectedId));
            if (!dev) {
                showBoxMessage('req-rip-device-status-msg', '');
                return;
            }
            if (dev.status === 'In uso') {
                showBoxMessage('req-rip-device-status-msg', `Il dispositivo "${dev.name}" risulta attualmente "In uso". Inviando la richiesta verrà notificato l'amministratore.`, 'info');
            } else {
                showBoxMessage('req-rip-device-status-msg', `Attenzione: il dispositivo "${dev.name}" è attualmente nello stato "${dev.status}".`, 'warn');
            }
        });
    }

    const reqRipForm = document.getElementById('form-richiesta-riparazione');
    if (reqRipForm) {
        reqRipForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const assetId = document.getElementById('req-rip-asset')?.value || '';
            const reason = document.getElementById('req-rip-reason')?.value.trim() || '';
            const devices = window.currentEmployeeDevices || [];
            const dev = devices.find(d => String(d.id) === String(assetId));

            if (!assetId || !reason) {
                showBoxMessage('req-rip-msg', 'Seleziona un dispositivo e descrivi il problema.', 'error');
                return;
            }

            const assetLabel = dev ? `${dev.name} (${dev.model})` : `Asset #${assetId}`;
            try {
                const res = await apiFetch('/notifications', {
                    method: 'POST',
                    body: JSON.stringify({
                        type: 'Richiesta Riparazione',
                        asset_id: Number(assetId),
                        priority: 'alta',
                        message: `Richiesta riparazione per ${assetLabel}: ${reason}`
                    })
                });
                if (res.status === 404 || res.status === 405) {
                    showBoxMessage('req-rip-msg', 'Endpoint POST /notifications non ancora attivo sul backend (routes.py).', 'warn');
                    return;
                }
                const data = await res.json().catch(() => ({}));
                if (!res.ok) {
                    showBoxMessage('req-rip-msg', data.error || 'Errore nell\'invio della richiesta di riparazione.', 'error');
                    return;
                }
                const idEl = document.getElementById('res-rip-id');
                if (idEl && data.id) idEl.textContent = `RR-${data.id}`;
                reqRipForm.reset();
                showBoxMessage('req-rip-msg', '');
                showBoxMessage('req-rip-device-status-msg', '');
                const toggle = document.getElementById('richiesta-riparazione-sent');
                if (toggle) toggle.checked = true;
            } catch (err) {
                showBoxMessage('req-rip-msg', 'Errore di connessione al server.', 'error');
            }
        });
    }

    // Form richieste
    const forgotForm = document.getElementById('forgot-form');
    if (forgotForm) {
        forgotForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const username = document.getElementById('forgot-username').value.trim();
            const reason = document.getElementById('forgot-reason').value.trim();

            try {
                const res = await apiFetch('/auth/forgot-password', {
                    method: 'POST',
                    body: JSON.stringify({ username, reason })
                });
                if (res.status === 404 || res.status === 405) {
                    showBoxMessage('forgot-msg', 'Recupero automatico non ancora attivo sul server. Contatta l\'amministratore per il reset.', 'warn');
                    return;
                }
                const data = await res.json().catch(() => ({}));
                if (!res.ok) {
                    showBoxMessage('forgot-msg', data.error || 'Impossibile inviare la richiesta.', 'error');
                    return;
                }
                const toggle = document.getElementById('forgot-sent');
                if (toggle) toggle.checked = true;
            } catch (err) {
                showBoxMessage('forgot-msg', 'Errore di connessione al server.', 'error');
            }
        });
    }

    const reqCredForm = document.getElementById('form-richiesta-credenziali');
    if (reqCredForm) {
        reqCredForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const reason = document.getElementById('req-cred-reason').value.trim();
            try {
                const res = await apiFetch('/notifications', {
                    method: 'POST',
                    body: JSON.stringify({ type: 'Cambio Credenziali', message: reason || 'Richiesta cambio credenziali' })
                });
                if (res.status === 404 || res.status === 405) {
                    showBoxMessage('req-cred-msg', 'Invio richieste non ancora attivo sul server. Contatta l\'amministratore.', 'warn');
                    return;
                }
                const data = await res.json().catch(() => ({}));
                if (!res.ok) {
                    showBoxMessage('req-cred-msg', data.error || 'Errore nell\'invio della richiesta.', 'error');
                    return;
                }
                const idEl = document.getElementById('res-cred-id');
                if (idEl && data.id) idEl.textContent = `RC-${data.id}`;
                const toggle = document.getElementById('richiesta-credenziali-sent');
                if (toggle) toggle.checked = true;
            } catch (err) {
                showBoxMessage('req-cred-msg', 'Errore di connessione al server.', 'error');
            }
        });
    }
});

// Esportazione file (GET /assets/export?format=...)
async function esportaFile(formato) {
    const msgDiv = document.getElementById('import-message');
    const menu = document.getElementById('export-menu');
    if (menu) menu.style.display = 'none';

    if (msgDiv) {
        msgDiv.textContent = 'Generazione in corso...';
        msgDiv.style.color = 'var(--text-main)';
    }

    try {
        const res = await apiFetch(`/assets/export?format=${encodeURIComponent(formato)}`);
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.error || 'Errore di esportazione.');
        }

        const blob = await res.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.style.display = 'none';
        a.href = url;
        a.download = `inventario_nexus.${formato}`;
        document.body.appendChild(a);
        a.click();
        window.URL.revokeObjectURL(url);
        a.remove();

        if (msgDiv) {
            msgDiv.textContent = 'Download completato!';
            msgDiv.style.color = 'var(--success-fg)';
        }
    } catch (err) {
        if (msgDiv) {
            msgDiv.textContent = err.message || 'Errore di esportazione.';
            msgDiv.style.color = 'var(--danger-fg)';
        }
    } finally {
        if (msgDiv) setTimeout(() => { msgDiv.textContent = ''; }, 3000);
    }
}
window.esportaFile = esportaFile;

// Esportazione dati personali GDPR dell'utente loggato (GET /users/me/gdpr-export)
async function exportMyGdprData(format = 'json') {
    try {
        // Endpoint da implementare in routes.py: deve restituire SOLO i dati dell'utente corrente
        const res = await apiFetch(`/users/me/gdpr-export?format=${encodeURIComponent(format)}`);
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.error || `Esportazione non riuscita (HTTP ${res.status}).`);
        }

        const blob = await res.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.style.display = 'none';
        a.href = url;
        a.download = `i_miei_dati_nexus.${format}`;
        document.body.appendChild(a);
        a.click();
        window.URL.revokeObjectURL(url);
        a.remove();
    } catch (err) {
        alert(err.message || 'Errore durante l\'esportazione dei dati.');
    }
}
window.exportMyGdprData = exportMyGdprData;

// Importazione file con Pre-validazione preventiva (POST /assets/import)
async function importaExcel() {
    const fileInput = document.getElementById('excel-file');
    const msgDiv = document.getElementById('import-message');
    if (!fileInput || !fileInput.files.length) return;

    const file = fileInput.files[0];
    if (file.size > 5 * 1024 * 1024) {
        if (msgDiv) {
            msgDiv.textContent = 'Il file supera la dimensione massima di 5 MB.';
            msgDiv.style.color = 'var(--danger-fg)';
        }
        fileInput.value = '';
        return;
    }

    const formData = new FormData();
    formData.append('file', file);

    if (msgDiv) {
        msgDiv.textContent = 'Controllo preventivo del file in corso...';
        msgDiv.style.color = 'var(--text-main)';
    }

    try {
        // PASSO 1: Pre-validazione preventiva senza salvare nulla (dry_run=true)
        const checkRes = await apiFetch('/assets/import?dry_run=true', {
            method: 'POST',
            body: formData
        });
        const checkData = await checkRes.json().catch(() => ({}));

        if (!checkRes.ok) {
            throw new Error(checkData.error || 'Errore durante la lettura del file.');
        }

        // Se sono stati riscontrati errori su utenti, campi o seriali:
        if (checkData.errori_count > 0) {
            const anteprima = checkData.errori.slice(0, 4).join('\n• ');
            const altri = checkData.errori_count > 4 ? `\n• ...e altri ${checkData.errori_count - 4} errori.` : '';

            const conferma = confirm(
                `ATTENZIONE: Trovate ${checkData.errori_count} righe con errori su ${checkData.totale_righe} totali:\n\n• ` +
                anteprima + altri +
                `\n\nVuoi procedere comunque importando solo le ${checkData.righe_valide} righe corrette?`
            );

            if (!conferma) {
                if (msgDiv) {
                    msgDiv.textContent = `Importazione annullata. Correggi i ${checkData.errori_count} errori nel file e riprova.`;
                    msgDiv.style.color = 'var(--warn-fg)';
                }
                fileInput.value = '';
                return;
            }
        }

        // PASSO 2: Importazione effettiva
        if (msgDiv) msgDiv.textContent = 'Importazione in corso...';

        const res = await apiFetch('/assets/import', {
            method: 'POST',
            body: formData
        });
        const data = await res.json().catch(() => ({}));

        if (!res.ok) {
            throw new Error(data.error || 'Errore durante l\'importazione.');
        }

        const skipped = Array.isArray(data.errori) && data.errori.length > 0
            ? ` (${data.errori.length} righe saltate)`
            : '';

        if (msgDiv) {
            msgDiv.textContent = (data.message || 'File importato con successo!') + skipped;
            msgDiv.style.color = 'var(--success-fg)';
        }
        fileInput.value = '';
        loadAdminInventory();
        updateNotificationBadges();

    } catch (err) {
        if (msgDiv) {
            msgDiv.textContent = err.message || 'Errore durante l\'importazione.';
            msgDiv.style.color = 'var(--danger-fg)';
        }
        fileInput.value = '';
    } finally {
        if (msgDiv) {
            setTimeout(() => {
                if (msgDiv.textContent.includes('successo')) msgDiv.textContent = '';
            }, 5000);
        }
    }
}
window.importaExcel = importaExcel;