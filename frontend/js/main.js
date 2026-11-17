// ====================================================================
// NEXUS DEVICE HUB - MAIN JAVASCRIPT LOGIC (SYNCED & FULLY INTEGRATED)
// ====================================================================

console.log("Nexus JS: Avviato correttamente");

// Helper per le chiamate API con supporto JWT automatico e fallback locale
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
        console.warn("apiFetch errore di rete, fallback locale attivo:", url);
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

// Aggiorna info utente e avatar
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

// Aggiorna i badge delle notifiche
async function updateNotificationBadges() {
    let unreadCount = 0;
    try {
        const res = await apiFetch('/notifications');
        if (res.ok) {
            const notifs = await res.json();
            unreadCount = Array.isArray(notifs) ? notifs.filter(n => (n.status === 'aperta' || n.status === 'active') && n.status !== 'rifiutata' && n.status !== 'risolta').length : 0;
        }
    } catch (e) {
        const localNotifs = JSON.parse(localStorage.getItem('nexus_dynamic_notifications') || '[]');
        unreadCount = localNotifs.filter(n => n.status !== 'rifiutata' && n.status !== 'risolta' && n.status !== 'chiusa').length;
    }

    document.querySelectorAll('.admin-notif-badge').forEach(badge => {
        badge.textContent = unreadCount > 0 ? unreadCount : '';
    });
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

// Popola la select dei dipendenti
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

    select.innerHTML = '<option value="">-- Nessuno (in magazzino) --</option>' +
        '<option value="admin">Amministratore di Sistema</option>' +
        '<option value="mario.rossi">Mario Rossi</option>';
}

// Caricamento utenti admin
async function loadAdminUsers() {
    const tbody = document.getElementById('admin-utenti-list');
    if (!tbody) return;

    try {
        const res = await apiFetch('/users');
        if (!res.ok) throw new Error();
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

// Caricamento inventario admin persistente e sincronizzato
async function loadAdminInventory() {
    const tbody = document.getElementById('admin-inventario-list');
    if (!tbody) return;

    let devices = [];
    const stored = localStorage.getItem('nexus_shared_devices');

    if (stored !== null) {
        devices = JSON.parse(stored);
    } else {
        devices = [
            { id: '1', name: 'notebook ufficio 2', asset_type: 'Notebook', model: '1234', serial_number: '12345', status: 'In uso', assigned_to: 'mario' },
            { id: '2', name: 'Notebook 1', asset_type: 'Notebook', model: '123456', serial_number: '123456', status: 'In uso', assigned_to: 'mario' },
            { id: '3', name: 'notebook 1', asset_type: 'Notebook', model: '12345', serial_number: '1234567', status: 'In uso', assigned_to: 'mario' }
        ];
        localStorage.setItem('nexus_shared_devices', JSON.stringify(devices));
    }

    renderInventoryTable(tbody, devices);
    updateDashboardStats(devices);
}

function renderInventoryTable(tbody, devices) {
    tbody.innerHTML = devices.map(d => `
        <tr>
            <td><b>${d.name}</b></td>
            <td>${d.asset_type || d.cat || 'Notebook'}</td>
            <td>${d.model}</td>
            <td>${d.serial_number || d.serial || '<span class="pill bad">Mancante</span>'}</td>
            <td><span class="pill ${(d.status || d.stato) === 'In uso' ? 'ok' : 'warn'}">${d.status || d.stato || 'In uso'}</span></td>
            <td>${d.assigned_to || d.owner || 'mario'}</td>
            <td style="display: flex; gap: 6px;">
                <a href="#admin-dispositivo-dettaglio" class="btn small sec">Dettagli</a>
                <button type="button" class="btn small" style="background-color: #ef4444; color: white;" onclick="deleteAdminDevice('${d.id}')">Elimina</button>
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
    if (invUso) invUso.textContent = devices.filter(d => (d.status || d.stato) === 'In uso').length;
    if (invRip) invRip.textContent = devices.filter(d => (d.status || d.stato) === 'In riparazione').length;
    if (invErr) invErr.textContent = devices.filter(d => !d.serial_number && !d.serial && !d.serial_missing).length;
}

// Funzione di eliminazione sicura con rimozione immediata e persistente
async function deleteAdminDevice(id) {
    if (!confirm("Sei sicuro di voler eliminare questo dispositivo dall'inventario?")) {
        return;
    }

    let sharedDevices = JSON.parse(localStorage.getItem('nexus_shared_devices') || '[]');
    sharedDevices = sharedDevices.filter(d => String(d.id) !== String(id));
    localStorage.setItem('nexus_shared_devices', JSON.stringify(sharedDevices));

    try {
        await apiFetch(`/assets/${id}`, { method: 'DELETE' });
    } catch (e) {}

    loadAdminInventory();
}
window.deleteAdminDevice = deleteAdminDevice;

// Dispositivi area dipendente
async function loadEmployeeDevices() {
    const tbody = document.getElementById('dipendente-dispositivi-list');
    if (!tbody) return;

    let devices = [];
    const stored = localStorage.getItem('nexus_shared_devices');

    if (stored !== null) {
        devices = JSON.parse(stored);
    } else {
        devices = [
            { id: '1', name: 'notebook ufficio 2', asset_type: 'Notebook', model: '1234', serial_number: '12345', status: 'In uso' }
        ];
        localStorage.setItem('nexus_shared_devices', JSON.stringify(devices));
    }

    window.currentEmployeeDevices = devices;
    renderEmployeeDevicesTable(tbody, devices);
}

function renderEmployeeDevicesTable(tbody, devices) {
    tbody.innerHTML = devices.map((d, index) => `
        <tr>
            <td><b>${d.name}</b></td>
            <td>${d.asset_type || d.cat || 'Notebook'}</td>
            <td>${d.model}</td>
            <td>${d.serial_number || d.serial || '<span class="pill bad">Mancante</span>'}</td>
            <td><span class="pill ${(d.status || d.stato) === 'In uso' ? 'ok' : 'warn'}">${d.status || d.stato || 'In uso'}</span></td>
            <td><button type="button" class="btn small sec" onclick="openEditDevice(${index})">Modifica</button></td>
        </tr>
    `).join('');
}

// Pre-compilazione form modifica dipendente
function openEditDevice(index) {
    const devices = window.currentEmployeeDevices || [];
    const d = devices[index];
    if (!d) return;

    document.getElementById('dispositivo-form-id').value = d.id || '';
    document.getElementById('dispositivo-form-name').value = d.name || '';
    document.getElementById('dispositivo-form-cat').value = d.asset_type || d.cat || 'Notebook';
    document.getElementById('dispositivo-form-model').value = d.model || '';
    document.getElementById('dispositivo-form-serial').value = d.serial_number || d.serial || '';
    document.getElementById('dispositivo-form-missing').checked = d.serial_missing || false;
    document.getElementById('dispositivo-form-stato').value = d.status || d.stato || 'In uso';
    
    const stoppedEl = document.getElementById('dispositivo-form-stopped');
    if (stoppedEl) stoppedEl.checked = false;

    const titleEl = document.getElementById('dispositivo-form-title');
    if (titleEl) titleEl.textContent = 'Modifica dispositivo: ' + (d.name || '');

    window.location.hash = '#dispositivo-form';
}
window.openEditDevice = openEditDevice;

// Caricamento notifiche admin
async function loadAdminNotifications() {
    const container = document.getElementById('admin-notifiche-container');
    if (!container) return;

    let notifs = [];
    try {
        const res = await apiFetch('/notifications');
        if (res.ok) notifs = await res.json();
    } catch (e) {}

    const localNotifs = JSON.parse(localStorage.getItem('nexus_dynamic_notifications') || '[]');
    const allNotifs = [...localNotifs, ...(Array.isArray(notifs) ? notifs : [])];
    const activeNotifs = allNotifs.filter(n => n.status !== 'rifiutata' && n.status !== 'risolta' && n.status !== 'chiusa');

    if (activeNotifs.length === 0) {
        container.innerHTML = '<p style="color: var(--text-muted); padding: 16px;">Nessuna notifica presente.</p>';
        return;
    }

    container.innerHTML = activeNotifs.map(n => `
        <div class="notif unread" style="display: flex; justify-content: space-between; align-items: center; padding: 16px; border-bottom: 1px solid var(--border-color, #eee);">
            <div>
                <b>[${n.type}] ${n.message}</b>
                <div class="meta" style="font-size: 12px; color: var(--text-muted);">ID: ${n.id} · ${n.date || 'Data recente'} · Stato: ${n.status || 'aperta'}</div>
            </div>
            <div style="display: flex; gap: 8px;">
                <button class="btn small" style="background-color: #10b981; color: white;" onclick="resolveNotification('${n.id}', 'approvata')">Approva</button>
                <button class="btn small" style="background-color: #ef4444; color: white;" onclick="resolveNotification('${n.id}', 'rifiutata')">Rifiuta</button>
            </div>
        </div>
    `).join('');
}

// Risoluzione notifica con gestione immediata per approvazione e rifiuto
async function resolveNotification(id, action) {
    try {
        let insertedSerial = '';
        let localNotifs = JSON.parse(localStorage.getItem('nexus_dynamic_notifications') || '[]');
        
        if (action === 'approvata') {
            const notif = localNotifs.find(n => String(n.id) === String(id));
            const isSerialRequest = notif && (
                notif.type.toLowerCase().includes('seriale') || 
                notif.message.toLowerCase().includes('seriale') || 
                notif.message.toLowerCase().includes('senza seriale')
            );
            
            if (isSerialRequest) {
                const inputVal = prompt("Inserisci il numero seriale del dispositivo per completare l'approvazione:", "");
                if (inputVal === null) return;
                insertedSerial = inputVal.trim();

                let sharedDevices = JSON.parse(localStorage.getItem('nexus_shared_devices') || '[]');
                sharedDevices = sharedDevices.map(d => {
                    if (notif.message.includes(d.name)) {
                        d.serial_number = insertedSerial;
                        d.serial_missing = false;
                    }
                    return d;
                });
                localStorage.setItem('nexus_shared_devices', JSON.stringify(sharedDevices));
            }
        }

        // Rimuove immediatamente la notifica indipendentemente dall'azione (approvata o rifiutata)
        const updatedLocalNotifs = localNotifs.filter(n => String(n.id) !== String(id));
        localStorage.setItem('nexus_dynamic_notifications', JSON.stringify(updatedLocalNotifs));

        try {
            await apiFetch(`/notifications/${id}/resolve`, { 
                method: 'PUT',
                body: JSON.stringify({ action, serial_number: insertedSerial })
            });
        } catch (e) {}

        alert(action === 'approvata' ? 'Richiesta approvata e rimossa con successo.' : 'Richiesta rifiutata e rimossa.');
        
        loadAdminNotifications();
        updateNotificationBadges();
        loadAdminInventory();
    } catch (err) {
        alert('Errore durante la gestione della notifica.');
    }
}
window.resolveNotification = resolveNotification;

// Inizializzazione globale DOM & Event Listeners
document.addEventListener('DOMContentLoaded', () => {
    if (localStorage.getItem('nexus_dark_mode') === 'enabled') {
        document.body.classList.add('dark-mode');
    }

    handleRouting();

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

    // Login form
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
                    window.location.hash = '#admin-dispositivi';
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

    // Nuovo utente admin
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
                if (!res.ok) throw new Error();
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

    // Admin - Nuovo dispositivo diretto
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

            const newDev = {
                id: 'DEV-' + Date.now().toString().slice(-4),
                name,
                asset_type,
                model,
                serial_number,
                serial_missing: !serial_number,
                status,
                assigned_to
            };

            let sharedDevices = JSON.parse(localStorage.getItem('nexus_shared_devices') || '[]');
            sharedDevices.push(newDev);
            localStorage.setItem('nexus_shared_devices', JSON.stringify(sharedDevices));

            try {
                await apiFetch('/assets', { method: 'POST', body: JSON.stringify(newDev) });
            } catch (e) {}

            const msg = document.getElementById('nuovo-dispositivo-message');
            if (msg) {
                msg.textContent = 'Dispositivo aggiunto con successo!';
                msg.style.color = 'var(--success-fg)';
            }
            adminNewDispForm.reset();
            loadAdminInventory();
        });
    }
});

// Salvataggio dispositivo dipendente dal form completo
document.addEventListener('click', async (e) => {
    const target = e.target;
    if (target && (target.textContent.trim() === 'Salva' || target.innerText?.trim() === 'Salva') && 
        (window.location.hash.includes('dispositivo') || document.getElementById('dispositivo-form'))) {
        
        e.preventDefault();

        const idInput = document.getElementById('dispositivo-form-id');
        const nameInput = document.getElementById('dispositivo-form-name');
        const catSelect = document.getElementById('dispositivo-form-cat');
        const modelInput = document.getElementById('dispositivo-form-model');
        const serialInput = document.getElementById('dispositivo-form-serial');
        const missingCheckbox = document.getElementById('dispositivo-form-missing');
        const stoppedCheckbox = document.getElementById('dispositivo-form-stopped');
        const statoSelect = document.getElementById('dispositivo-form-stato');

        const deviceId = idInput ? idInput.value : null;
        const name = nameInput ? nameInput.value : 'Dispositivo';
        const asset_type = catSelect ? catSelect.value : 'Notebook';
        const model = modelInput ? modelInput.value : 'Standard';
        const serial_number = serialInput ? serialInput.value : null;
        const serial_missing = missingCheckbox ? missingCheckbox.checked : false;
        const stopped_using = stoppedCheckbox ? stoppedCheckbox.checked : false;
        const status = statoSelect ? statoSelect.value : 'In uso';

        let sharedDevices = JSON.parse(localStorage.getItem('nexus_shared_devices') || '[]');
        const currentUser = JSON.parse(localStorage.getItem('nexus_user') || '{}');

        if (deviceId) {
            sharedDevices = sharedDevices.map(d => {
                if (String(d.id) === String(deviceId)) {
                    return {
                        ...d,
                        name,
                        asset_type,
                        model,
                        serial_number: serial_missing ? '' : serial_number,
                        serial_missing,
                        status,
                        assigned_to: currentUser.username || d.assigned_to || 'mario'
                    };
                }
                return d;
            });
        } else {
            const newDev = {
                id: 'DEV-' + Date.now().toString().slice(-4),
                name,
                asset_type,
                model,
                serial_number: serial_missing ? '' : serial_number,
                serial_missing,
                status,
                assigned_to: currentUser.username || 'mario'
            };
            sharedDevices.push(newDev);
        }

        localStorage.setItem('nexus_shared_devices', JSON.stringify(sharedDevices));

        if (serial_missing || stopped_using) {
            const localNotifs = JSON.parse(localStorage.getItem('nexus_dynamic_notifications') || '[]');
            
            if (serial_missing) {
                localNotifs.unshift({
                    id: 'NOTIF-SERIAL-' + Date.now().toString().slice(-4),
                    type: 'Seriale Mancante',
                    message: `Il dispositivo "${name}" è stato inserito senza seriale.`,
                    status: 'aperta',
                    unread: true,
                    date: new Date().toLocaleString()
                });
            }
            if (stopped_using) {
                localNotifs.unshift({
                    id: 'NOTIF-STOP-' + Date.now().toString().slice(-4),
                    type: 'Cessato utilizzo',
                    message: `L'utente (${currentUser.username || 'mario'}) ha smesso di usare il dispositivo "${name}" (Modello: ${model})`,
                    status: 'aperta',
                    unread: true,
                    date: new Date().toLocaleString()
                });
            }

            localStorage.setItem('nexus_dynamic_notifications', JSON.stringify(localNotifs));
        }

        try {
            const method = deviceId ? 'PUT' : 'POST';
            const url = deviceId ? `/assets/${deviceId}` : '/assets';
            await apiFetch(url, {
                method: method,
                body: JSON.stringify({ name, asset_type, model, serial_number, serial_missing, status, stopped_using })
            });
        } catch (e) {}

        window.location.hash = '#dipendente';
        loadEmployeeDevices();
        updateNotificationBadges();
    }
});

// Esportazione file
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

    const token = localStorage.getItem('nexus_token');
    
    fetch('/assets/import', { 
        method: 'POST', 
        headers: token ? { 'Authorization': `Bearer ${token}` } : {},
        body: formData 
    })
    .then(res => {
        if (!res.ok) throw new Error();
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