// ====================================================================
// NEXUS DEVICE HUB - MAIN JAVASCRIPT LOGIC (BACKEND INTEGRATED)
// ====================================================================

console.log("Nexus JS: Avviato correttamente");

// Helper per le chiamate API con supporto JWT automatico
async function apiFetch(url, options = {}) {
    const defaultHeaders = { 'Content-Type': 'application/json' };
    const token = localStorage.getItem('nexus_token');
    
    if (token) {
        defaultHeaders['Authorization'] = `Bearer ${token}`;
    }

    options.headers = { ...defaultHeaders, ...(options.headers || {}) };
    
    try {
        const response = await fetch(url, options);
        return response;
    } catch (err) {
        console.warn("apiFetch errore di rete o server non disponibile:", url);
        throw err;
    }
}

// Gestione Dark Mode Persistent
function toggleDarkMode() {
    document.body.classList.toggle('dark-mode');
    const isDark = document.body.classList.contains('dark-mode');
    localStorage.setItem('nexus_dark_mode', isDark ? 'enabled' : 'disabled');
}
window.toggleDarkMode = toggleDarkMode;

// Aggiorna info utente e avatar ovunque nell'app
function updateUserInfo(userData) {
    if (!userData) {
        const saved = localStorage.getItem('nexus_user');
        if (saved) {
            try { userData = JSON.parse(saved); } catch(e) {}
        }
    }
    if (userData) {
        const displayName = userData.full_name || userData.fullname || userData.username || 'ADMIN';
        const initials = displayName.charAt(0).toUpperCase() + (displayName.charAt(1) ? displayName.charAt(1).toUpperCase() : '');

        document.querySelectorAll('[data-user-name]').forEach(el => {
            if (el.tagName === 'INPUT') {
                el.value = userData.username || '';
            } else {
                el.textContent = displayName;
            }
        });
        
        document.querySelectorAll('[data-user-avatar]').forEach(el => {
            el.textContent = initials.length > 1 ? initials.substring(0, 2) : initials;
        });
    }
    updateNotificationBadges();
}
window.updateUserInfo = updateUserInfo;

// Aggiorna i badge delle notifiche tramite API
async function updateNotificationBadges() {
    try {
        const res = await apiFetch('/notifications');
        if (res.ok) {
            const notifs = await res.json();
            const unreadCount = Array.isArray(notifs) ? notifs.filter(n => n.status === 'aperta' || n.unread !== false).length : 0;
            document.querySelectorAll('.admin-notif-badge').forEach(badge => {
                badge.textContent = unreadCount > 0 ? unreadCount : '';
            });
        }
    } catch (e) {
        // Fallback localStorage se offline
        const localNotifs = JSON.parse(localStorage.getItem('nexus_dynamic_notifications') || '[]');
        const unreadCount = localNotifs.filter(n => n.unread !== false).length;
        document.querySelectorAll('.admin-notif-badge').forEach(badge => {
            badge.textContent = unreadCount > 0 ? unreadCount : '';
        });
    }
}

// Logout
function logout() {
    localStorage.removeItem('nexus_token');
    localStorage.removeItem('nexus_user');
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
    const user = JSON.parse(localStorage.getItem('nexus_user') || 'null');

    if (!user && hash !== '#login' && hash !== '#password-dimenticata' && hash !== '#attivazione' && hash !== '#cambio-password') {
        window.location.hash = '#login';
        return;
    }

    updateUserInfo(user);

    if (hash === '#admin-utenti') {
        loadAdminUsers();
    } else if (hash === '#admin-dispositivi') {
        loadAdminInventory();
        populateAdminDipendentiSelect();
    } else if (hash === '#dipendente') {
        loadEmployeeDevices();
    } else if (hash === '#admin-notifiche') {
        loadAdminNotifications();
    }
}

window.addEventListener('hashchange', handleRouting);

// Popola la select dei dipendenti nel form admin nuovo dispositivo
async function populateAdminDipendentiSelect() {
    const select = document.getElementById('nd-dipendente');
    if (!select) return;

    try {
        const res = await apiFetch('/users');
        if (res.ok) {
            const users = await res.json();
            select.innerHTML = '<option value="">-- Nessuno (in magazzino) --</option>' + 
                users.map(u => `<option value="${u.username}">${u.full_name || u.fullname || u.username}</option>`).join('');
            return;
        }
    } catch (e) {}

    // Fallback statico/locale
    select.innerHTML = '<option value="">-- Nessuno (in magazzino) --</option>' +
        '<option value="admin">Amministratore di Sistema</option>' +
        '<option value="mario.rossi">Mario Rossi</option>';
}

// Caricamento utenti admin da backend (/users)
async function loadAdminUsers() {
    const tbody = document.getElementById('admin-utenti-list');
    if (!tbody) return;

    try {
        const res = await apiFetch('/users');
        if (!res.ok) throw new Error('Errore caricamento utenti');
        const users = await res.json();
        
        tbody.innerHTML = users.map(u => `
            <tr>
                <td><b>${u.username}</b></td>
                <td>${u.full_name || u.fullname || '-'}</td>
                <td><span class="pill ${u.is_active ? 'ok' : 'warn'}">${u.is_active ? 'Attivo' : 'In attesa'}</span></td>
                <td><span class="pill ok">Sicura</span></td>
                <td>${u.devices_count || 0} dispositivi</td>
                <td><a href="#admin-utente-dispositivi" class="btn small sec">Visualizza beni</a></td>
            </tr>
        `).join('');
    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; color:var(--text-muted);">Impossibile caricare gli utenti dal server.</td></tr>`;
    }
}

// Caricamento inventario admin da backend (/assets)
async function loadAdminInventory() {
    const tbody = document.getElementById('admin-inventario-list');
    if (!tbody) return;

    try {
        const res = await apiFetch('/assets');
        if (res.ok) {
            const devices = await res.json();
            renderInventoryTable(tbody, devices);
            updateDashboardStats(devices);
            return;
        }
    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; color:var(--text-muted);">Impossibile connettersi al server inventario.</td></tr>`;
    }
}

function renderInventoryTable(tbody, devices) {
    tbody.innerHTML = devices.map(d => `
        <tr>
            <td><b>${d.name}</b></td>
            <td>${d.asset_type || d.cat}</td>
            <td>${d.model}</td>
            <td>${d.serial_number || d.serial || '<span class="pill bad">Mancante</span>'}</td>
            <td><span class="pill ${(d.status || d.stato) === 'In uso' ? 'ok' : 'warn'}">${d.status || d.stato}</span></td>
            <td>${d.assigned_to || d.owner || '<i>In magazzino</i>'}</td>
            <td><a href="#admin-dispositivo-dettaglio" class="btn small sec">Dettagli</a></td>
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
    if (invUso) invUso.textContent = devices.filter(d => (d.status || d.stato) === 'In uso').length;
    if (invRip) invRip.textContent = devices.filter(d => (d.status || d.stato) === 'In riparazione').length;
    if (invErr) invErr.textContent = devices.filter(d => !d.serial_number && !d.serial).length;
}

// Dispositivi area dipendente (/assets)
async function loadEmployeeDevices() {
    const tbody = document.getElementById('dipendente-dispositivi-list');
    if (!tbody) return;

    try {
        const res = await apiFetch('/assets');
        if (res.ok) {
            const devices = await res.json();
            renderEmployeeDevicesTable(tbody, devices);
            return;
        }
    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; color:var(--text-muted);">Impossibile caricare i dispositivi.</td></tr>`;
    }
}

function renderEmployeeDevicesTable(tbody, devices) {
    tbody.innerHTML = devices.map(d => `
        <tr>
            <td><b>${d.name}</b></td>
            <td>${d.asset_type || d.cat}</td>
            <td>${d.model}</td>
            <td>${d.serial_number || d.serial || '<span class="pill bad">Mancante</span>'}</td>
            <td><span class="pill ${(d.status || d.stato) === 'In uso' ? 'ok' : 'warn'}">${d.status || d.stato}</span></td>
            <td><a href="#dispositivo-form" class="btn small sec">Modifica</a></td>
        </tr>
    `).join('');
}

// Caricamento notifiche admin da backend (/notifications)
async function loadAdminNotifications() {
    const container = document.getElementById('admin-notifiche-container');
    if (!container) return;

    try {
        const res = await apiFetch('/notifications');
        if (res.ok) {
            const notifs = await res.json();
            if (!Array.isArray(notifs) || notifs.length === 0) {
                container.innerHTML = '<p style="color: var(--text-muted); padding: 16px;">Nessuna notifica presente.</p>';
                return;
            }

            container.innerHTML = notifs.map(n => `
                <div class="notif ${n.status === 'aperta' ? 'unread' : ''}" style="display: flex; justify-content: space-between; align-items: center; padding: 16px; border-bottom: 1px solid var(--border-color, #eee);">
                    <div>
                        <b>[${n.type}] ${n.message}</b>
                        <div class="meta" style="font-size: 12px; color: var(--text-muted);">ID: ${n.id} · Stato: ${n.status}</div>
                    </div>
                    <div style="display: flex; gap: 8px;">
                        <button class="btn small" style="background-color: #10b981; color: white;" onclick="resolveNotification(${n.id}, 'approvata')">Approva</button>
                        <button class="btn small" style="background-color: #ef4444; color: white;" onclick="resolveNotification(${n.id}, 'rifiutata')">Rifiuta</button>
                    </div>
                </div>
            `).join('');
        }
    } catch (e) {
        container.innerHTML = '<p style="color: var(--text-muted); padding: 16px;">Errore di caricamento notifiche dal server.</p>';
    }
}

// Gestione risoluzione notifica tramite API
async function resolveNotification(id, action) {
    if (action === 'approvata') {
        let serialeInput = prompt("Inserisci il numero seriale del dispositivo o la password temporanea (se richiesto):", "");
        if (serialeInput === null) return;
    }

    try {
        const res = await apiFetch(`/notifications/${id}/resolve`, {
            method: 'PUT'
        });
        if (res.ok) {
            alert('Notifica gestita con successo.');
            loadAdminNotifications();
            updateNotificationBadges();
        } else {
            alert('Errore durante la gestione della notifica.');
        }
    } catch (err) {
        alert('Errore di connessione al server.');
    }
}
window.resolveNotification = resolveNotification;

// Inizializzazione globale DOM & Event Listeners
document.addEventListener('DOMContentLoaded', () => {
    if (localStorage.getItem('nexus_dark_mode') === 'enabled') {
        document.body.classList.add('dark-mode');
    }

    handleRouting();

    // Export links setup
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

    // 1. Login form con autenticazione reale (/login)
    const loginForm = document.getElementById('login-form');
    if (loginForm) {
        loginForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const username = document.getElementById('login-user').value.trim();
            const password = document.getElementById('login-pass').value;
            const errorDiv = document.getElementById('login-error');

            try {
                const res = await apiFetch('/login', {
                    method: 'POST',
                    body: JSON.stringify({ username, password })
                });

                if (!res.ok) {
                    const errData = await res.json().catch(() => ({}));
                    throw new Error(errData.error || 'Credenziali non valide');
                }

                const data = await res.json();
                localStorage.setItem('nexus_token', data.access_token);
                
                const userInfo = { username, role: data.role };
                localStorage.setItem('nexus_user', JSON.stringify(userInfo));
                updateUserInfo(userInfo);

                if (data.role === 'admin') {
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

    // 2. Nuovo utente admin (#admin-nuovo-utente-form)
    const newUserForm = document.getElementById('admin-nuovo-utente-form');
    if (newUserForm) {
        newUserForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const username = document.getElementById('new-user-username').value;
            const full_name = document.getElementById('new-user-fullname').value;
            const email = document.getElementById('new-user-email').value;
            const successBox = document.getElementById('new-user-success');
            const activationCodeSpan = document.getElementById('new-user-activation-code');

            try {
                const res = await apiFetch('/users', {
                    method: 'POST',
                    body: JSON.stringify({ username, full_name, email, role: 'dipendente' })
                });
                if (!res.ok) throw new Error('Errore creazione utente');
                const data = await res.json();

                if (successBox && activationCodeSpan) {
                    activationCodeSpan.textContent = data.activation_code;
                    successBox.style.display = 'block';
                }
                newUserForm.reset();
                loadAdminUsers();
            } catch (err) {
                alert('Errore durante la creazione dell\'utente.');
            }
        });
    }

    // 3. Admin - Nuovo dispositivo diretto (#admin-nuovo-dispositivo-form)
    const adminNewDispForm = document.getElementById('admin-nuovo-dispositivo-form');
    if (adminNewDispForm) {
        adminNewDispForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const name = document.getElementById('nd-name').value;
            const asset_type = document.getElementById('nd-cat').value;
            const model = document.getElementById('nd-model').value;
            const serial_number = document.getElementById('nd-serial').value || null;
            const status = document.getElementById('nd-stato').value;
            const assigned_to = document.getElementById('nd-dipendente').value || null;

            try {
                const res = await apiFetch('/assets', {
                    method: 'POST',
                    body: JSON.stringify({
                        name,
                        asset_type,
                        model,
                        serial_number,
                        serial_missing: !serial_number,
                        status,
                        assigned_to
                    })
                });

                if (!res.ok) throw new Error('Errore salvataggio dispositivo');

                const msg = document.getElementById('nuovo-dispositivo-message');
                if (msg) {
                    msg.textContent = 'Dispositivo aggiunto con successo!';
                    msg.style.color = 'var(--success-fg)';
                }
                adminNewDispForm.reset();
                loadAdminInventory();
            } catch (err) {
                alert('Impossibile aggiungere il dispositivo.');
            }
        });
    }
});

// Salvataggio dispositivo da parte del dipendente
document.addEventListener('click', async (e) => {
    const target = e.target;
    if (target && (target.textContent.trim() === 'Salva' || target.innerText?.trim() === 'Salva') && 
        (window.location.hash.includes('dispositivo') || document.getElementById('dispositivo-form'))) {
        
        e.preventDefault();

        const nameInput = document.querySelector('input[name="name"]') || document.querySelector('#dispositivo-form input');
        const catSelect = document.querySelector('select');
        const modelInput = document.getElementById('dispositivo-form-model') || document.querySelector('input[name="model"]');
        const serialInput = document.getElementById('dispositivo-form-serial') || document.querySelector('input[name="serial"]');
        const missingCheckbox = document.getElementById('dispositivo-form-missing');

        const name = nameInput ? nameInput.value : 'Dispositivo';
        const asset_type = catSelect ? catSelect.value : 'Notebook';
        const model = modelInput ? modelInput.value : 'Standard';
        const serial_number = serialInput ? serialInput.value : null;
        const serial_missing = missingCheckbox ? missingCheckbox.checked : false;

        try {
            const res = await apiFetch('/assets', {
                method: 'POST',
                body: JSON.stringify({
                    name,
                    asset_type,
                    model,
                    serial_number: serial_missing ? null : serial_number,
                    serial_missing
                })
            });

            if (res.ok) {
                window.location.hash = '#dipendente';
                loadEmployeeDevices();
            } else {
                alert('Errore durante il salvataggio del dispositivo.');
            }
        } catch (err) {
            alert('Errore di connessione al server.');
        }
    }
});

// Funzione di esportazione file
async function esportaFile(formato) {
    const msgDiv = document.getElementById('import-message');
    const menu = document.getElementById('export-menu');
    if (menu) menu.style.display = 'none';
    
    if (msgDiv) { 
        msgDiv.textContent = 'Generazione in corso...'; 
        msgDiv.style.color = 'var(--text-main)'; 
    }
    
    try {
        const res = await apiFetch(`/assets/export?format=${formato}`);
        if (!res.ok) throw new Error();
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
        if (msgDiv) { msgDiv.textContent = 'Download completato!'; msgDiv.style.color = 'var(--success-fg)'; }
    } catch (err) { 
        if (msgDiv) { msgDiv.textContent = 'Errore di esportazione.'; msgDiv.style.color = 'var(--danger-fg)'; } 
    } finally { 
        if (msgDiv) setTimeout(() => msgDiv.textContent = '', 3000); 
    }
}
window.esportaFile = esportaFile;

// Importazione file tramite API
function importaExcel() {
    const fileInput = document.getElementById('excel-file');
    const msgDiv = document.getElementById('import-message');
    if (!fileInput.files.length) return;

    const file = fileInput.files[0];
    const formData = new FormData();
    formData.append('file', file);

    if (msgDiv) {
        msgDiv.textContent = 'Importazione in corso...';
        msgDiv.style.color = 'var(--text-main)';
    }

    const token = localStorage.getItem('nexus_token');
    
    fetch('/assets/import', { 
        method: 'POST', 
        headers: token ? { 'Authorization': `Bearer ${token}` } : {},
        body: formData 
    })
    .then(res => {
        if (!res.ok) throw new Error('Errore di importazione');
        return res.json();
    })
    .then(() => {
        if (msgDiv) { msgDiv.textContent = 'File importato con successo!'; msgDiv.style.color = 'var(--success-fg)'; }
        fileInput.value = '';
        loadAdminInventory();
    })
    .catch(err => {
        if (msgDiv) { msgDiv.textContent = err.message; msgDiv.style.color = 'var(--danger-fg)'; }
    })
    .finally(() => {
        setTimeout(() => { if (msgDiv) msgDiv.textContent = ''; }, 3000);
    });
}
window.importaExcel = importaExcel;