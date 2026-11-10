// frontend/js/main.js

// ---------------------------------------------------------------------
// 0. UTILITY DI BASE
// ---------------------------------------------------------------------
function escapeHtml(value) {
    if (value === null || value === undefined) return '';
    return String(value).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function getAuthHeader(includeJson = true) {
    const token = localStorage.getItem('access_token');
    const headers = {};
    if (token) headers['Authorization'] = `Bearer ${token}`;
    if (includeJson) headers['Content-Type'] = 'application/json';
    return headers;
}

function getPillClass(stato) {
    if (!stato) return 'none';
    const s = String(stato).toLowerCase().trim();
    if (['attivo', 'in uso', 'ok', 'sicura', 'risolta', 'disponibile'].includes(s)) return 'ok';
    if (['in attesa', 'in riparazione', 'da verificare', 'warn', 'aperta', 'pendente'].includes(s)) return 'warn';
    if (['dismesso', 'smarrito', 'mancante', 'bad', 'errore', 'non attivo'].includes(s)) return 'bad';
    return 'none';
}

async function apiFetch(url, options = {}) {
    const opts = { ...options };
    opts.headers = { ...getAuthHeader(), ...(options.headers || {}) };
    if (opts.body instanceof FormData) delete opts.headers['Content-Type'];

    const res = await fetch(url, opts);
    if (res.status === 401) {
        logout(); 
        throw new Error('Sessione scaduta. Effettua di nuovo il login.');
    }
    return res;
}

// ---------------------------------------------------------------------
// 1. DARK MODE
// ---------------------------------------------------------------------
window.toggleDarkMode = function() {
    document.body.classList.toggle('dark-mode');
    localStorage.setItem('darkMode', document.body.classList.contains('dark-mode') ? 'enabled' : 'disabled');
};

function ripristinaDarkMode() {
    if (localStorage.getItem('darkMode') === 'enabled') document.body.classList.add('dark-mode');
}

// ---------------------------------------------------------------------
// 2. AUTH E ROUTING
// ---------------------------------------------------------------------
const PAGINE_PUBBLICHE = ['#login', '#attivazione', '#password-dimenticata', '#cambio-password'];
const PAGINE_ADMIN = ['#admin-utenti', '#admin-dispositivi', '#admin-notifiche', '#admin-nuovo-utente', '#admin-utente-dispositivi', '#admin-dispositivo-dettaglio'];
const PAGINE_DIPENDENTE = ['#dipendente', '#dispositivo-form', '#richiesta-credenziali', '#richiesta-dispositivo'];

function checkAuthAndRole() {
    const token = localStorage.getItem('access_token');
    const role = localStorage.getItem('userRole');
    const hash = window.location.hash || '#login';

    if (PAGINE_PUBBLICHE.includes(hash)) return { token, role, hash };
    if (!token) { window.location.hash = '#login'; return null; }
    if (PAGINE_ADMIN.includes(hash) && role !== 'admin') { window.location.hash = '#dipendente'; return null; }
    if (PAGINE_DIPENDENTE.includes(hash) && role === 'admin') { window.location.hash = '#admin-utenti'; return null; }

    return { token, role, hash };
}

function logout() {
    localStorage.removeItem('access_token');
    localStorage.removeItem('currentUser');
    localStorage.removeItem('userRole');
    
    const loginUser = document.getElementById('login-user');
    const loginPass = document.getElementById('login-pass');
    const loginError = document.getElementById('login-error');
    if (loginUser) loginUser.value = '';
    if (loginPass) loginPass.value = '';
    if (loginError) loginError.style.display = 'none';

    window.location.hash = '#login';
}
window.logout = logout;

function aggiornaHeaderUtente() {
    const username = localStorage.getItem('currentUser') || 'Utente';
    const initials = username.substring(0, 2).toUpperCase();
    
    document.querySelectorAll('[data-user-avatar]').forEach(el => el.textContent = initials);
    document.querySelectorAll('[data-user-name]').forEach(el => {
        if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') el.value = username;
        else el.textContent = username;
    });
}

// ---------------------------------------------------------------------
// 3. LOGIN
// ---------------------------------------------------------------------
async function aviatFetchLogin(username, password, errorDiv) {
    try {
        const response = await fetch('/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password })
        });

        const textData = await response.text();
        let data = {};
        try { data = JSON.parse(textData); } catch { throw new Error('Errore interno del server.'); }

        if (response.ok) {
            localStorage.setItem("access_token", data.access_token);
            localStorage.setItem("currentUser", username);
            localStorage.setItem("userRole", data.role);
            window.location.hash = data.role === 'admin' ? "#admin-utenti" : "#dipendente";
        } else if (errorDiv) {
            errorDiv.textContent = data.error || 'Credenziali non valide.';
            errorDiv.style.display = 'block';
        }
    } catch (error) {
        if (errorDiv) {
            errorDiv.textContent = error.message || 'Impossibile connettersi al server.';
            errorDiv.style.display = 'block';
        }
    }
}

// ---------------------------------------------------------------------
// 4. UTENTI (Admin)
// ---------------------------------------------------------------------
let utentiCache = [];

async function caricaUtenti() {
    const tbody = document.getElementById('admin-utenti-list');
    if (!tbody) return;
    try {
        const res = await apiFetch('/users');
        if (!res.ok) throw new Error('Errore recupero utenti');
        const utenti = await res.json();
        utentiCache = utenti;
        disegnaTabellaUtenti(utenti);
        
        const totali = utenti.length;
        const attivi = utenti.filter(u => u.is_active).length;
        const inAttesa = totali - attivi;
        const map = { 'stat-total-users': totali, 'stat-secure-users': attivi, 'stat-fix-users': 0, 'stat-pending-users': inAttesa };
        Object.entries(map).forEach(([id, val]) => {
            const el = document.getElementById(id);
            if (el) el.textContent = val;
        });

        // Popola la select dei dipendenti nell'inventario admin
        popolaSelectDipendenti(utenti);

    } catch (err) { console.error('Errore utenti:', err); }
}

function popolaSelectDipendenti(utenti) {
    const sel = document.getElementById('nd-dipendente');
    if (!sel) return;
    
    sel.innerHTML = '<option value="">-- Nessuno (in magazzino) --</option>';
    
    utenti.filter(u => u.role !== 'admin').forEach(u => {
        const opt = document.createElement('option');
        opt.value = u.username;
        opt.textContent = `${u.full_name} (${u.username})`;
        sel.appendChild(opt);
    });
}

function disegnaTabellaUtenti(utenti) {
    const tbody = document.getElementById('admin-utenti-list');
    if (!tbody) return;
    tbody.innerHTML = '';
    
    if (!utenti.length) {
        tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:var(--text-muted)">Nessun utente.</td></tr>`;
        return;
    }

    utenti.forEach(u => {
        const badgeClass = u.is_active ? 'pill ok' : 'pill none';
        const badgeText = u.is_active ? 'Attivo' : 'In attesa';
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td>${escapeHtml(u.username)}</td>
            <td>${escapeHtml(u.full_name)}</td>
            <td><span class="${badgeClass}">${badgeText}</span></td>
            <td><span class="pill ok">✓ Sicura</span></td>
            <td>${Number(u.devices_count) || 0}</td>
            <td><button class="btn small sec" data-action="manage-user" data-username="${escapeHtml(u.username)}">Gestisci</button></td>
        `;
        tbody.appendChild(tr);
    });

    if (!tbody.dataset.bound) {
        tbody.addEventListener('click', (e) => {
            const btn = e.target.closest('[data-action="manage-user"]');
            if (!btn) return;
            window.location.hash = '#admin-utente-dispositivi';
            caricaDispositiviSpecificoUtente(btn.dataset.username);
        });
        tbody.dataset.bound = '1';
    }
}

async function caricaDispositiviSpecificoUtente(username) {
    const tbody = document.getElementById('admin-utente-dispositivi-list');
    const title = document.getElementById('admin-utente-disp-title');
    if (title) title.textContent = `Dispositivi di ${username}`;
    if (!tbody) return;

    tbody.innerHTML = `<tr><td colspan="5" style="text-align:center;color:var(--text-muted)">Caricamento…</td></tr>`;
    try {
        const res = await apiFetch('/assets');
        if (!res.ok) throw new Error('Errore recupero assets');
        const assets = await res.json();
        const miei = assets.filter(a => a.assigned_to === username);

        if (!miei.length) {
            tbody.innerHTML = `<tr><td colspan="5" style="text-align:center;color:var(--text-muted)">Nessun dispositivo assegnato.</td></tr>`;
            return;
        }

        tbody.innerHTML = '';
        miei.forEach(a => {
            const tr = document.createElement('tr');
            tr.innerHTML = `
                <td>${escapeHtml(a.name)}</td>
                <td>${escapeHtml(a.asset_type)}</td>
                <td>${escapeHtml(a.model)}</td>
                <td>${escapeHtml(a.serial_number) || '<i>Mancante</i>'}</td>
                <td><span class="pill ${getPillClass(a.status)}">${escapeHtml(a.status)}</span></td>
            `;
            tbody.appendChild(tr);
        });
    } catch (err) {
        tbody.innerHTML = `<tr><td colspan="5" style="text-align:center;color:var(--danger-fg)">Errore di caricamento.</td></tr>`;
    }
}

// ---------------------------------------------------------------------
// 5. ASSETS (Dispositivi)
// ---------------------------------------------------------------------
let assetsCache = [];

async function caricaAssets() {
    const adminTbody = document.getElementById('admin-inventario-list');
    const employeeTbody = document.getElementById('dipendente-dispositivi-list');
    if (!adminTbody && !employeeTbody) return;

    try {
        // Se siamo admin, carichiamo anche gli utenti per la select del form
        if (localStorage.getItem("userRole") === 'admin' && utentiCache.length === 0) {
            const resU = await apiFetch('/users');
            if (resU.ok) {
                utentiCache = await resU.json();
                popolaSelectDipendenti(utentiCache);
            }
        }

        const res = await apiFetch('/assets');
        if (!res.ok) throw new Error('Errore recupero assets');
        const assets = await res.json();
        assetsCache = assets;
        disegnaTabellaAssets(assets);

        const tot = assets.length;
        const inUso = assets.filter(a => (a.status || '').toLowerCase() === 'in uso').length;
        const riparazione = assets.filter(a => (a.status || '').toLowerCase().includes('riparazione')).length;
        const serialeMancante = assets.filter(a => !a.serial_number || a.serial_number === "Da verificare").length;
        
        const map = { 'inv-stat-tot': tot, 'inv-stat-uso': inUso, 'inv-stat-rip': riparazione, 'inv-stat-err': serialeMancante };
        Object.entries(map).forEach(([id, val]) => { const el = document.getElementById(id); if (el) el.textContent = val; });

    } catch (err) { console.error('Errore assets:', err); }
}

function disegnaTabellaAssets(assets) {
    const hash = window.location.hash;
    const adminTbody = document.getElementById('admin-inventario-list');
    const employeeTbody = document.getElementById('dipendente-dispositivi-list');

    let lista = assets;
    
    if (hash === '#dipendente') {
        const q = (document.getElementById('dipendente-filter-q')?.value || '').toLowerCase().trim();
        const cat = document.getElementById('dipendente-filter-cat')?.value || '';
        const stato = document.getElementById('dipendente-filter-stato')?.value || '';
        
        lista = assets.filter(a => {
            const matchQ = !q || (a.name || '').toLowerCase().includes(q) || (a.model || '').toLowerCase().includes(q) || (a.serial_number || '').toLowerCase().includes(q);
            return matchQ && (!cat || a.asset_type === cat) && (!stato || a.status === stato);
        });
    }

    if (adminTbody && hash === '#admin-dispositivi') {
        adminTbody.innerHTML = lista.length ? '' : `<tr><td colspan="6" style="text-align:center;color:var(--text-muted)">Nessun dispositivo.</td></tr>`;
        lista.forEach(a => {
            adminTbody.innerHTML += `
                <tr>
                    <td>${escapeHtml(a.name)}</td><td>${escapeHtml(a.asset_type)}</td><td>${escapeHtml(a.model)}</td>
                    <td>${escapeHtml(a.serial_number) || '<i>Mancante</i>'}</td>
                    <td><span class="pill ${getPillClass(a.status)}">${escapeHtml(a.status)}</span></td>
                    <td>${escapeHtml(a.assigned_to) || '<i>Non assegnato</i>'}</td>
                </tr>`;
        });
    }

    if (employeeTbody && hash === '#dipendente') {
        employeeTbody.innerHTML = lista.length ? '' : `<tr><td colspan="6" style="text-align:center;color:var(--text-muted)">Nessun dispositivo trovato.</td></tr>`;
        lista.forEach(a => {
            employeeTbody.innerHTML += `
                <tr>
                    <td>${escapeHtml(a.name)}</td><td>${escapeHtml(a.asset_type)}</td><td>${escapeHtml(a.model)}</td>
                    <td>${escapeHtml(a.serial_number) || '<i>Assente</i>'}</td>
                    <td><span class="pill ${getPillClass(a.status)}">${escapeHtml(a.status)}</span></td>
                    <td><button class="btn sec small" data-action="edit-asset" data-id="${escapeHtml(a.id || '')}">Modifica</button></td>
                </tr>`;
        });

        if (!employeeTbody.dataset.bound) {
            employeeTbody.addEventListener('click', (e) => {
                const btn = e.target.closest('[data-action="edit-asset"]');
                if (btn) precompilaFormDispositivo(btn.dataset.id);
            });
            employeeTbody.dataset.bound = '1';
        }
    }
}

async function precompilaFormDispositivo(id) {
    if (!id) { window.location.hash = '#dispositivo-form'; return; }
    let asset = assetsCache.find(a => String(a.id) === String(id));
    if (!asset) {
        try { const res = await apiFetch(`/assets/${encodeURIComponent(id)}`); if (res.ok) asset = await res.json(); } catch {}
    }
    window.location.hash = '#dispositivo-form';
    if (!asset) return;

    const set = (elId, val) => { const el = document.getElementById(elId); if (el) el.value = val ?? ''; };
    set('dispositivo-form-id', asset.id);
    set('dispositivo-form-name', asset.name);
    set('dispositivo-form-cat', asset.asset_type);
    set('dispositivo-form-model', asset.model);
    set('dispositivo-form-serial', asset.serial_number);
    set('dispositivo-form-stato', asset.status);
    
    const missing = document.getElementById('dispositivo-form-missing');
    if (missing) missing.checked = !asset.serial_number;
    
    const title = document.getElementById('dispositivo-form-title');
    if (title) title.textContent = `Modifica: ${asset.name || ''}`;
}
window.precompilaFormDispositivo = precompilaFormDispositivo;

// ---------------------------------------------------------------------
// 6. NOTIFICHE
// ---------------------------------------------------------------------
async function caricaNotifiche() {
    const container = document.getElementById('admin-notifiche-container');
    if (!container) return;
    try {
        const res = await apiFetch('/notifications');
        if (!res.ok) throw new Error();
        const notifiche = await res.json();

        const aperte = notifiche.filter(n => n.status === 'aperta').length;
        document.querySelectorAll('[id^="admin-badge-notifiche"]').forEach(b => {
            b.textContent = aperte;
            b.style.display = aperte > 0 ? 'inline-block' : 'none';
        });

        container.innerHTML = notifiche.length ? '' : `<p style="text-align:center;color:var(--text-muted)">Nessuna notifica.</p>`;
        notifiche.forEach(n => {
            const isRisolta = n.status === 'risolta';
            container.innerHTML += `
                <div class="notif ${isRisolta ? '' : 'unread'}">
                    <div>
                        <span class="pill ${getPillClass(n.status)}">${escapeHtml(n.type)}</span>
                        <b>${escapeHtml(n.username)}</b> ha inserito <b>${escapeHtml(n.asset_name)}</b> senza seriale.
                        <div class="meta">${escapeHtml(n.created_at || '')} · <span class="pill ${isRisolta ? 'ok' : 'warn'}">${escapeHtml(n.status)}</span></div>
                    </div>
                    <div>${!isRisolta ? `<button class="btn small" data-action="resolve-notif" data-id="${escapeHtml(n.id)}">Segna risolta</button>` : ''}</div>
                </div>`;
        });

        if (!container.dataset.bound) {
            container.addEventListener('click', async (e) => {
                const btn = e.target.closest('[data-action="resolve-notif"]');
                if (btn) await risolviNotifica(btn.dataset.id);
            });
            container.dataset.bound = '1';
        }
    } catch (err) { console.error(err); }
}

async function risolviNotifica(id) {
    try { 
        await apiFetch(`/notifications/${encodeURIComponent(id)}/resolve`, { method: 'PUT' }); 
        caricaNotifiche(); 
    } catch {}
}
window.risolviNotifica = risolviNotifica;

// ---------------------------------------------------------------------
// 7. EXCEL
// ---------------------------------------------------------------------
async function importaExcel() {
    const fileInput = document.getElementById('excel-file');
    const msgDiv = document.getElementById('import-message');
    if (!fileInput || !msgDiv || !fileInput.files[0]) return;

    const formData = new FormData();
    formData.append('file', fileInput.files[0]);
    msgDiv.textContent = 'Caricamento...'; msgDiv.style.color = 'var(--text-main)';

    try {
        const res = await apiFetch('/assets/import', { method: 'POST', body: formData });
        const data = await res.json();
        if (res.ok) {
            msgDiv.textContent = data.message || 'Import completato.';
            msgDiv.style.color = 'var(--success-fg)';
            caricaAssets(); 
        } else {
            msgDiv.textContent = data.error || 'Errore.';
            msgDiv.style.color = 'var(--danger-fg)';
        }
    } catch { 
        msgDiv.textContent = 'Errore di connessione.'; msgDiv.style.color = 'var(--danger-fg)'; 
    }
    finally { 
        fileInput.value = ''; 
        setTimeout(() => msgDiv.textContent = '', 5000); 
    }
}
window.importaExcel = importaExcel;

async function esportaExcel() {
    const msgDiv = document.getElementById('import-message');
    if (msgDiv) { msgDiv.textContent = 'Generazione...'; msgDiv.style.color = 'var(--text-main)'; }
    try {
        const res = await apiFetch('/assets/export');
        if (!res.ok) throw new Error();
        
        const blob = await res.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a'); 
        a.style.display = 'none'; 
        a.href = url; 
        a.download = 'inventario.xlsx';
        document.body.appendChild(a); 
        a.click(); 
        window.URL.revokeObjectURL(url); 
        a.remove();
        
        if (msgDiv) { msgDiv.textContent = 'Download completato!'; msgDiv.style.color = 'var(--success-fg)'; }
    } catch { 
        if (msgDiv) { msgDiv.textContent = 'Errore.'; msgDiv.style.color = 'var(--danger-fg)'; } 
    }
    finally { if (msgDiv) setTimeout(() => msgDiv.textContent = '', 3000); }
}
window.esportaExcel = esportaExcel;

// ---------------------------------------------------------------------
// 8. AVVIO E GESTIONE FORM
// ---------------------------------------------------------------------
document.addEventListener('DOMContentLoaded', () => {
    ripristinaDarkMode();
    aggiornaHeaderUtente();

    if (!checkAuthAndRole()) return;
    
    const hash = window.location.hash;
    if (hash === '#admin-utenti') caricaUtenti();
    if (hash === '#admin-dispositivi' || hash === '#dipendente') caricaAssets();
    if (hash === '#admin-notifiche') caricaNotifiche();

    // Toggle form Admin
    const btnToggle = document.getElementById('toggle-nuovo-dispositivo');
    const boxForm = document.getElementById('admin-nuovo-dispositivo-box');
    if (btnToggle && boxForm) {
        btnToggle.addEventListener('click', () => {
            boxForm.classList.toggle('open');
            if (boxForm.classList.contains('open') && utentiCache.length === 0) {
                caricaUtenti(); // Carica gli utenti per popolare la select
            }
        });
        document.getElementById('annulla-nuovo-dispositivo')?.addEventListener('click', () => {
            boxForm.classList.remove('open');
            document.getElementById('admin-nuovo-dispositivo-form').reset();
        });
    }

    // Form Login
    const loginForm = document.getElementById('login-form');
    if (loginForm) {
        loginForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const err = document.getElementById('login-error');
            if (err) err.style.display = 'none';
            await aviatFetchLogin(document.getElementById('login-user').value.trim(), document.getElementById('login-pass').value, err);
        });
    }

    // Form Ricerca Dipendente
    const searchForm = document.getElementById('dipendente-search-form');
    if (searchForm) {
        searchForm.addEventListener('submit', (e) => { 
            e.preventDefault(); 
            disegnaTabellaAssets(assetsCache); 
        });
    }

    // Form Inserimento Admin (Nuovo Form Inline)
    const adminForm = document.getElementById('admin-nuovo-dispositivo-form');
    if (adminForm) {
        adminForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const msgBox = document.getElementById('nuovo-dispositivo-message');
            msgBox.textContent = "Salvataggio in corso...";
            msgBox.style.color = "var(--text-main)";

            const payload = {
                name: document.getElementById('nd-name').value,
                asset_type: document.getElementById('nd-cat').value,
                model: document.getElementById('nd-model').value,
                serial_number: document.getElementById('nd-serial').value,
                status: document.getElementById('nd-stato').value,
                serial_missing: false, // Possiamo aggiungere il check se serve
                assigned_to: document.getElementById('nd-dipendente').value || null
            };

            try {
                const res = await apiFetch('/assets', {
                    method: 'POST',
                    body: JSON.stringify(payload)
                });
                if (res.ok) {
                    msgBox.textContent = "Dispositivo aggiunto con successo!";
                    msgBox.style.color = "var(--success-fg)";
                    adminForm.reset();
                    caricaAssets();
                    setTimeout(() => { msgBox.textContent = ""; }, 3000);
                } else {
                    const data = await res.json();
                    msgBox.textContent = data.error || "Errore salvataggio.";
                    msgBox.style.color = "var(--danger-fg)";
                }
            } catch (err) { msgBox.textContent = err.message; msgBox.style.color = "var(--danger-fg)"; }
        });
    }

    // Form Salvataggio Dipendente (Modifica)
    const dispForm = document.getElementById('dispositivo-save-form');
    if (dispForm) {
        dispForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const id = document.getElementById('dispositivo-form-id').value; 
            
            const payload = {
                name: document.getElementById('dispositivo-form-name').value,
                asset_type: document.getElementById('dispositivo-form-cat').value,
                model: document.getElementById('dispositivo-form-model').value,
                serial_number: document.getElementById('dispositivo-form-serial').value,
                status: document.getElementById('dispositivo-form-stato').value,
                serial_missing: document.getElementById('dispositivo-form-missing').checked
            };
            
            try {
                const res = await apiFetch(id ? `/assets/${id}` : '/assets', { 
                    method: id ? 'PUT' : 'POST', 
                    body: JSON.stringify(payload) 
                });
                if (res.ok) { 
                    dispForm.reset(); 
                    document.getElementById('dispositivo-form-id').value = ''; 
                    window.location.hash = "#dipendente";
                    caricaAssets();
                } else {
                    const data = await res.json();
                    alert(data.error || 'Errore salvataggio.');
                }
            } catch (err) { alert(err.message); }
        });
    }
});

// ---------------------------------------------------------------------
// 9. ROUTER
// ---------------------------------------------------------------------
window.addEventListener('hashchange', () => {
    if (!checkAuthAndRole()) return;
    const hash = window.location.hash;
    aggiornaHeaderUtente();
    
    if (hash === '#admin-utenti') caricaUtenti();
    if (hash === '#admin-dispositivi' || hash === '#dipendente') caricaAssets();
    if (hash === '#admin-notifiche') caricaNotifiche();
});