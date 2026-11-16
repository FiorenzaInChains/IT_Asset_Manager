// ====================================================================
// NEXUS DEVICE HUB - MAIN JAVASCRIPT LOGIC (FULLY DYNAMIC)
// ====================================================================

console.log("Nexus JS: Avviato correttamente");

// Helper per le chiamate API con fallback sicuro
async function apiFetch(url, options = {}) {
    const defaultHeaders = { 'Content-Type': 'application/json' };
    options.headers = { ...defaultHeaders, ...options.headers };
    try {
        const response = await fetch(url, options);
        return response;
    } catch (err) {
        console.warn("apiFetch offline o non disponibile:", url);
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
        const displayName = userData.fullname || userData.username || 'ADMIN';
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
    updateDashboardStats();
}
window.updateUserInfo = updateUserInfo;

// Aggiorna i badge delle notifiche non lette
function updateNotificationBadges() {
    const localNotifs = JSON.parse(localStorage.getItem('nexus_dynamic_notifications') || '[]');
    const unreadCount = localNotifs.filter(n => n.unread !== false).length;

    document.querySelectorAll('.admin-notif-badge').forEach(badge => {
        badge.textContent = unreadCount > 0 ? unreadCount : '';
    });
}

// Aggiorna le statistiche dinamiche nella dashboard admin
function updateDashboardStats() {
    const localUsers = JSON.parse(localStorage.getItem('nexus_dynamic_users') || '[]');
    const baseUsersCount = 2; // admin + mario.rossi
    const totalUsers = baseUsersCount + localUsers.length;

    const totalUsersEl = document.getElementById('stat-total-users');
    const secureUsersEl = document.getElementById('stat-secure-users');
    if (totalUsersEl) totalUsersEl.textContent = totalUsers;
    if (secureUsersEl) secureUsersEl.textContent = totalUsers;

    const localAssets = JSON.parse(localStorage.getItem('nexus_dynamic_assets') || '[]');
    const baseAssetsCount = 1;
    const totalAssets = baseAssetsCount + localAssets.length;

    const invTot = document.getElementById('inv-stat-tot');
    const invUso = document.getElementById('inv-stat-uso');
    const invRip = document.getElementById('inv-stat-rip');
    const invErr = document.getElementById('inv-stat-err');

    if (invTot) invTot.textContent = totalAssets;
    if (invUso) invUso.textContent = totalAssets; // Semplificato dinamico
    if (invRip) invRip.textContent = '0';
    if (invErr) invErr.textContent = localAssets.filter(a => a.serial === 'Mancante').length;
}

// Logout
function logout() {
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
function populateAdminDipendentiSelect() {
    const select = document.getElementById('nd-dipendente');
    if (!select) return;

    const baseUsers = [
        { username: 'admin', fullname: 'Amministratore di Sistema' },
        { username: 'mario.rossi', fullname: 'Mario Rossi' }
    ];
    const localUsers = JSON.parse(localStorage.getItem('nexus_dynamic_users') || '[]');
    const allUsers = [...baseUsers, ...localUsers];

    select.innerHTML = '<option value="">-- Nessuno (in magazzino) --</option>' + 
        allUsers.map(u => `<option value="${u.username}">${u.fullname || u.username}</option>`).join('');
}

// Caricamento utenti admin dinamico
async function loadAdminUsers() {
    const tbody = document.getElementById('admin-utenti-list');
    if (!tbody) return;

    const baseUsers = [
        { username: 'admin', fullname: 'Amministratore di Sistema', devicesCount: 1 },
        { username: 'mario.rossi', fullname: 'Mario Rossi', devicesCount: 2 }
    ];

    const localDynamicUsers = JSON.parse(localStorage.getItem('nexus_dynamic_users') || '[]');
    const allUsers = [...baseUsers, ...localDynamicUsers];

    try {
        const res = await apiFetch('/users');
        if (!res.ok) throw new Error();
        const data = await res.json();
        const users = Array.isArray(data) ? data : (data.users || allUsers);
        renderUsersTable(tbody, users);
    } catch (e) {
        renderUsersTable(tbody, allUsers);
    }
}

function renderUsersTable(tbody, users) {
    tbody.innerHTML = users.map(u => `
        <tr>
            <td><b>${u.username}</b></td>
            <td>${u.fullname || u.name || '-'}</td>
            <td><span class="pill ok">Attivo</span></td>
            <td><span class="pill ok">Sicura</span></td>
            <td>${u.devicesCount || 0} dispositivi</td>
            <td><a href="#admin-utente-dispositivi" class="btn small sec">Visualizza beni</a></td>
        </tr>
    `).join('');
}

// Caricamento inventario admin con supporto beni dinamici
async function loadAdminInventory() {
    const tbody = document.getElementById('admin-inventario-list');
    if (!tbody) return;

    const baseDevices = [
        { name: 'MacBook Pro 16', cat: 'Notebook', model: 'M3 Pro', serial: 'C02G901NMD6R', stato: 'In uso', owner: 'mario.rossi' }
    ];
    const localDynamicAssets = JSON.parse(localStorage.getItem('nexus_dynamic_assets') || '[]');
    const allDevices = [...baseDevices, ...localDynamicAssets];

    try {
        const res = await apiFetch('/assets');
        if (res.ok) {
            const devices = await res.json();
            const finalDevices = Array.isArray(devices) && devices.length > 0 ? devices : allDevices;
            renderInventoryTable(tbody, finalDevices);
            updateDashboardStats();
            return;
        }
    } catch (e) {
        renderInventoryTable(tbody, allDevices);
        updateDashboardStats();
    }
}

function renderInventoryTable(tbody, devices) {
    tbody.innerHTML = devices.map((d, index) => `
        <tr>
            <td><b>${d.name}</b></td>
            <td>${d.cat}</td>
            <td>${d.model}</td>
            <td>${d.serial || '<span class="pill bad">Mancante</span>'}</td>
            <td><span class="pill ${d.stato === 'In uso' ? 'ok' : 'warn'}">${d.stato}</span></td>
            <td>${d.owner || '<i>In magazzino</i>'}</td>
            <td><a href="#admin-dispositivo-dettaglio" class="btn small sec">Dettagli</a></td>
        </tr>
    `).join('');
}

// Dispositivi area dipendente
async function loadEmployeeDevices() {
    const tbody = document.getElementById('dipendente-dispositivi-list');
    if (!tbody) return;

    const user = JSON.parse(localStorage.getItem('nexus_user') || '{}');
    const username = user.username || 'mario.rossi';

    const baseDevices = [
        { name: 'MacBook Pro 16', cat: 'Notebook', model: 'M3 Pro', serial: 'C02G901NMD6R', stato: 'In uso', owner: username }
    ];
    const localAssets = JSON.parse(localStorage.getItem('nexus_dynamic_assets') || '[]');
    const myDevices = [...baseDevices, ...localAssets.filter(a => a.owner === username || a.owner === 'Dipendente')];

    try {
        const res = await apiFetch('/assets/my');
        if (res.ok) {
            const devices = await res.json();
            const finalDevs = Array.isArray(devices) && devices.length > 0 ? devices : myDevices;
            renderEmployeeDevicesTable(tbody, finalDevs);
            return;
        }
    } catch (e) {
        renderEmployeeDevicesTable(tbody, myDevices);
    }
}

function renderEmployeeDevicesTable(tbody, devices) {
    tbody.innerHTML = devices.map(d => `
        <tr>
            <td><b>${d.name}</b></td>
            <td>${d.cat}</td>
            <td>${d.model}</td>
            <td>${d.serial || '<span class="pill bad">Mancante</span>'}</td>
            <td><span class="pill ${d.stato === 'In uso' ? 'ok' : 'warn'}">${d.stato}</span></td>
            <td><a href="#dispositivo-form" class="btn small sec">Modifica</a></td>
        </tr>
    `).join('');
}

// Caricamento notifiche admin dinamiche
function loadAdminNotifications() {
    const container = document.getElementById('admin-notifiche-container');
    if (!container) return;

    const notifs = JSON.parse(localStorage.getItem('nexus_dynamic_notifications') || '[]');

    if (notifs.length === 0) {
        container.innerHTML = '<p style="color: var(--text-muted); padding: 16px;">Nessuna notifica presente.</p>';
        return;
    }

    container.innerHTML = notifs.map(n => `
        <div class="notif ${n.unread !== false ? 'unread' : ''}" style="display: flex; justify-content: space-between; align-items: center; padding: 16px; border-bottom: 1px solid var(--border-color, #eee);">
            <div>
                <b>${n.text || n.message}</b>
                <div class="meta" style="font-size: 12px; color: var(--text-muted);">ID: ${n.id} · Timestamp: ${new Date().toLocaleDateString()}</div>
            </div>
            <div style="display: flex; gap: 8px;">
                <button class="btn small" style="background-color: #10b981; color: white;" onclick="resolveNotification('${n.id}', 'approvata')">Approva</button>
                <button class="btn small" style="background-color: #ef4444; color: white;" onclick="resolveNotification('${n.id}', 'rifiutata')">Rifiuta</button>
            </div>
        </div>
    `).join('');
}

// Gestione approvazione / rifiuto notifiche
function resolveNotification(id, action) {
    let notifs = JSON.parse(localStorage.getItem('nexus_dynamic_notifications') || '[]');
    const notif = notifs.find(n => n.id === id);

    if (notif && action === 'approvata') {
        if (notif.id.startsWith('ASSET-')) {
            let serialeInput = prompt("Inserisci il numero seriale del dispositivo da approvare:", "");
            if (serialeInput === null) return;

            const localAssets = JSON.parse(localStorage.getItem('nexus_dynamic_assets') || '[]');
            let deviceName = 'Dispositivo Richiesto';
            if (notif.text.includes(':')) {
                const parts = notif.text.split(':');
                if (parts.length > 1) {
                    deviceName = parts[1].split('(')[0].trim();
                }
            }

            localAssets.push({
                name: deviceName,
                cat: 'Notebook',
                model: 'Standard',
                serial: serialeInput.trim() !== '' ? serialeInput.trim() : 'Mancante',
                stato: 'In uso',
                owner: notif.author || 'Dipendente'
            });
            localStorage.setItem('nexus_dynamic_assets', JSON.stringify(localAssets));
        } 
        else if (notif.id.startsWith('CRED-') || notif.id.startsWith('FORGOT-')) {
            let tempPass = prompt("Inserisci la nuova password temporanea generata per l'utente:", "TEMP-" + Math.floor(1000 + Math.random() * 9000));
            if (tempPass === null) return;
            alert(`Richiesta approvata con successo.\nNuova password temporanea: ${tempPass}`);
        }
    }

    notifs = notifs.filter(n => n.id !== id);
    localStorage.setItem('nexus_dynamic_notifications', JSON.stringify(notifs));

    loadAdminNotifications();
    updateNotificationBadges();
    updateDashboardStats();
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

    // 1. Login form dinamico
    const loginForm = document.getElementById('login-form');
    if (loginForm) {
        loginForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const username = document.getElementById('login-user').value.trim();
            const password = document.getElementById('login-pass').value;
            const errorDiv = document.getElementById('login-error');

            // Controllo dinamico utenti locali o admin standard
            if (username === 'admin') {
                const adminData = { username: 'admin', fullname: 'Amministratore di Sistema', role: 'admin' };
                localStorage.setItem('nexus_user', JSON.stringify(adminData));
                updateUserInfo(adminData);
                window.location.hash = '#admin-utenti';
                return;
            }

            const localUsers = JSON.parse(localStorage.getItem('nexus_dynamic_users') || '[]');
            const foundUser = localUsers.find(u => u.username === username);

            if (foundUser || username === 'mario.rossi') {
                const userData = foundUser || { username: 'mario.rossi', fullname: 'Mario Rossi', role: 'employee' };
                localStorage.setItem('nexus_user', JSON.stringify(userData));
                updateUserInfo(userData);
                window.location.hash = '#dipendente';
                return;
            }

            try {
                const res = await apiFetch('/login', {
                    method: 'POST',
                    body: JSON.stringify({ username, password })
                });
                if (!res.ok) throw new Error('Credenziali non valide');
                const data = await res.json();
                localStorage.setItem('nexus_user', JSON.stringify(data));
                updateUserInfo(data);
                window.location.hash = data.role === 'admin' ? '#admin-utenti' : '#dipendente';
            } catch (err) {
                if (errorDiv) {
                    errorDiv.textContent = 'Credenziali non valide o utente inesistente.';
                    errorDiv.style.display = 'block';
                }
            }
        });
    }

    // 2. Recupero password dinamico (#password-dimenticata)
    const forgotForm = document.getElementById('forgot-form');
    if (forgotForm) {
        forgotForm.addEventListener('submit', (e) => {
            e.preventDefault();
            const username = document.getElementById('forgot-username').value;
            const reason = document.getElementById('forgot-reason').value;
            const reqId = 'FORGOT-' + Math.floor(1000 + Math.random() * 9000);

            const notifs = JSON.parse(localStorage.getItem('nexus_dynamic_notifications') || '[]');
            notifs.unshift({
                id: reqId,
                text: `Richiesta recupero password per [${username}]. Motivo: ${reason || 'Nessun dettaglio'}`,
                unread: true,
                author: username
            });
            localStorage.setItem('nexus_dynamic_notifications', JSON.stringify(notifs));

            const toggleEl = document.getElementById('forgot-sent');
            if (toggleEl) toggleEl.checked = true;
            updateNotificationBadges();
        });
    }

    // 3. Nuovo utente admin dinamico (#admin-nuovo-utente-form)
    const newUserForm = document.getElementById('admin-nuovo-utente-form');
    if (newUserForm) {
        newUserForm.addEventListener('submit', (e) => {
            e.preventDefault();
            const username = document.getElementById('new-user-username').value;
            const fullname = document.getElementById('new-user-fullname').value;
            const email = document.getElementById('new-user-email').value;
            const successBox = document.getElementById('new-user-success');
            const activationCodeSpan = document.getElementById('new-user-activation-code');

            const tempCode = 'TEMP-' + Math.floor(1000 + Math.random() * 9000);

            const localDynamicUsers = JSON.parse(localStorage.getItem('nexus_dynamic_users') || '[]');
            localDynamicUsers.push({ username, fullname, email, devicesCount: 0 });
            localStorage.setItem('nexus_dynamic_users', JSON.stringify(localDynamicUsers));

            if (successBox && activationCodeSpan) {
                activationCodeSpan.textContent = tempCode;
                successBox.style.display = 'block';
            }
            newUserForm.reset();
            updateDashboardStats();
        });
    }

    // 4. Admin - Nuovo dispositivo diretto (#admin-nuovo-dispositivo-form)
    const adminNewDispForm = document.getElementById('admin-nuovo-dispositivo-form');
    if (adminNewDispForm) {
        adminNewDispForm.addEventListener('submit', (e) => {
            e.preventDefault();
            const name = document.getElementById('nd-name').value;
            const cat = document.getElementById('nd-cat').value;
            const model = document.getElementById('nd-model').value;
            const serial = document.getElementById('nd-serial').value || 'Mancante';
            const stato = document.getElementById('nd-stato').value;
            const owner = document.getElementById('nd-dipendente').value || 'In magazzino';

            const localAssets = JSON.parse(localStorage.getItem('nexus_dynamic_assets') || '[]');
            localAssets.push({ name, cat, model, serial, stato, owner });
            localStorage.setItem('nexus_dynamic_assets', JSON.stringify(localAssets));

            const msg = document.getElementById('nuovo-dispositivo-message');
            if (msg) {
                msg.textContent = 'Dispositivo aggiunto con successo all\'inventario!';
                msg.style.color = 'var(--success-fg)';
            }
            adminNewDispForm.reset();
            loadAdminInventory();
            updateDashboardStats();
        });
    }

    // 5. Richiesta cambio credenziali dipendente (#form-richiesta-credenziali)
    const reqCredForm = document.getElementById('form-richiesta-credenziali');
    if (reqCredForm) {
        reqCredForm.addEventListener('submit', (e) => {
            e.preventDefault();
            const user = JSON.parse(localStorage.getItem('nexus_user') || '{}');
            const username = user.username || 'Dipendente';
            const reasonInput = document.getElementById('req-cred-reason');
            const reason = reasonInput ? reasonInput.value : '';
            const reqId = 'CRED-' + Math.floor(1000 + Math.random() * 9000);

            const notifs = JSON.parse(localStorage.getItem('nexus_dynamic_notifications') || '[]');
            notifs.unshift({
                id: reqId,
                text: `Richiesta cambio credenziali da parte di [${username}]. Motivo: ${reason || 'Nessun dettaglio'}`,
                unread: true,
                author: username
            });
            localStorage.setItem('nexus_dynamic_notifications', JSON.stringify(notifs));

            const resIdEl = document.getElementById('res-cred-id');
            if (resIdEl) resIdEl.textContent = reqId;

            const toggleEl = document.getElementById('richiesta-credenziali-sent');
            if (toggleEl) toggleEl.checked = true;

            updateNotificationBadges();
        });
    }
});

// Ascoltatore globale per salvataggio dispositivo da parte del dipendente
document.addEventListener('click', (e) => {
    const target = e.target;
    if (target && (target.textContent.trim() === 'Salva' || target.innerText?.trim() === 'Salva') && 
        (window.location.hash.includes('dispositivo') || document.getElementById('dispositivo-form'))) {
        
        e.preventDefault();

        const user = JSON.parse(localStorage.getItem('nexus_user') || '{}');
        const username = user.username || 'Dipendente';
        
        const nameInput = document.querySelector('input[name="name"]') || document.querySelector('#dispositivo-form input') || document.querySelector('input');
        const catSelect = document.querySelector('select');
        
        const nameVal = nameInput ? nameInput.value : 'Dispositivo';
        const catVal = catSelect ? catSelect.value : 'Notebook';
        const reqId = 'ASSET-' + Math.floor(1000 + Math.random() * 9000);

        const notifs = JSON.parse(localStorage.getItem('nexus_dynamic_notifications') || '[]');
        notifs.unshift({
            id: reqId,
            text: `Nuova richiesta/modifica dispositivo da [${username}]: ${nameVal} (${catVal})`,
            unread: true,
            author: username
        });
        localStorage.setItem('nexus_dynamic_notifications', JSON.stringify(notifs));

        const resIdEl = document.getElementById('res-disp-id');
        if (resIdEl) resIdEl.textContent = reqId;

        const toggleEl = document.getElementById('richiesta-dispositivo-sent') || document.getElementById('dispositivo-sent');
        if (toggleEl) toggleEl.checked = true;

        updateNotificationBadges();
        window.location.hash = '#dipendente';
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

// Importazione file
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

    fetch('/assets/import', { method: 'POST', body: formData })
    .then(res => {
        if (!res.ok) throw new Error('Errore di importazione');
        return res.json();
    })
    .then(() => {
        if (msgDiv) { msgDiv.textContent = 'File importato con successo!'; msgDiv.style.color = 'var(--success-fg)'; }
        fileInput.value = '';
    })
    .catch(err => {
        if (msgDiv) { msgDiv.textContent = err.message; msgDiv.style.color = 'var(--danger-fg)'; }
    })
    .finally(() => {
        setTimeout(() => { if (msgDiv) msgDiv.textContent = '', 3000; });
    });
}
window.importaExcel = importaExcel;