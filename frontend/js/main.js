// frontend/js/main.js

// ---------------------------------------------------------------------
// 0. UTILITY DI BASE
// ---------------------------------------------------------------------

/**
 * Funzione di sicurezza: converte i caratteri speciali HTML in entità.
 * Serve a prevenire attacchi XSS (Cross-Site Scripting) quando inseriamo
 * dati che arrivano dal database (es. nomi utenti o dispositivi) dentro l'HTML.
 */
function escapeHtml(value) {
    if (value === null || value === undefined) return '';
    return String(value).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

/**
 * Restituisce gli header HTTP necessari per le chiamate API.
 * Include il token JWT salvato (se presente) e, di default, imposta il 
 * Content-Type a JSON (tranne quando carichiamo file, es. Excel).
 */
function getAuthHeader(includeJson = true) {
    const token = localStorage.getItem('access_token');
    const headers = {};
    if (token) headers['Authorization'] = `Bearer ${token}`;
    if (includeJson) headers['Content-Type'] = 'application/json';
    return headers;
}

/**
 * Associa uno stato testuale (es. "In uso") a una classe CSS (es. "ok", "warn").
 * Usata per colorare i "badge" (le pillole colorate) nelle tabelle.
 */
function getPillClass(stato) {
    if (!stato) return 'none';
    const s = String(stato).toLowerCase().trim();
    // Stati verdi (positivi)
    if (['attivo', 'in uso', 'ok', 'sicura', 'risolta', 'disponibile'].includes(s)) return 'ok';
    // Stati gialli (in attesa / avvisi)
    if (['in attesa', 'in riparazione', 'da verificare', 'warn', 'aperta', 'pendente'].includes(s)) return 'warn';
    // Stati rossi (negativi / problemi)
    if (['dismesso', 'smarrito', 'mancante', 'bad', 'errore', 'non attivo'].includes(s)) return 'bad';
    return 'none';
}

/**
 * Wrapper (involucro) attorno alla funzione nativa "fetch".
 * Aggiunge in automatico gli header di autenticazione a ogni chiamata API.
 * Intercetta l'errore 401 (Non Autorizzato) e forza il logout se la sessione è scaduta.
 */
async function apiFetch(url, options = {}) {
    const opts = { ...options };
    opts.headers = { ...getAuthHeader(), ...(options.headers || {}) };
    // Se stiamo inviando un file (FormData), NON dobbiamo impostare il Content-Type JSON
    if (opts.body instanceof FormData) delete opts.headers['Content-Type'];

    const res = await fetch(url, opts);
    if (res.status === 401) {
        logout(); // Sessione scaduta -> esce
        throw new Error('Sessione scaduta. Effettua di nuovo il login.');
    }
    return res;
}

// ---------------------------------------------------------------------
// 1. DARK MODE (Modalità Scura)
// ---------------------------------------------------------------------

// Attiva/disattiva la modalità scura e salva la scelta nel browser
window.toggleDarkMode = function() {
    document.body.classList.toggle('dark-mode');
    localStorage.setItem('darkMode', document.body.classList.contains('dark-mode') ? 'enabled' : 'disabled');
};

// All'avvio, controlla se l'utente aveva attivato la modalità scura in precedenza
function ripristinaDarkMode() {
    if (localStorage.getItem('darkMode') === 'enabled') document.body.classList.add('dark-mode');
}

// ---------------------------------------------------------------------
// 2. AUTENTICAZIONE E SICUREZZA
// ---------------------------------------------------------------------

// Definiamo quali pagine sono accessibili senza login (pubbliche)
const PAGINE_PUBBLICHE = ['#login', '#attivazione', '#password-dimenticata', '#cambio-password'];
// Pagine visibili solo all'Admin
const PAGINE_ADMIN = ['#admin-utenti', '#admin-dispositivi', '#admin-notifiche', '#admin-nuovo-utente', '#admin-utente-dispositivi', '#admin-dispositivo-dettaglio'];
// Pagine visibili solo ai dipendenti
const PAGINE_DIPENDENTE = ['#dipendente', '#dispositivo-form', '#richiesta-credenziali', '#richiesta-dispositivo'];

/**
 * Controlla se l'utente è loggato e se ha i permessi per vedere la pagina richiesta.
 * Se un dipendente prova ad andare in una pagina admin, lo rispedisce indietro.
 */
function checkAuthAndRole() {
    const token = localStorage.getItem('access_token');
    const role = localStorage.getItem('userRole');
    const hash = window.location.hash || '#login';

    // Se la pagina è pubblica, lascialo passare
    if (PAGINE_PUBBLICHE.includes(hash)) return { token, role, hash };
    
    // Se non c'è il token, rimanda al login
    if (!token) { window.location.hash = '#login'; return null; }
    
    // Se un non-admin prova ad andare in pagine admin, mandalo nell'area dipendente
    if (PAGINE_ADMIN.includes(hash) && role !== 'admin') { window.location.hash = '#dipendente'; return null; }
    
    // Se un admin finisce in pagine dipendente, mandalo nell'area admin
    if (PAGINE_DIPENDENTE.includes(hash) && role === 'admin') { window.location.hash = '#admin-utenti'; return null; }

    return { token, role, hash }; // Tutto ok
}

/**
 * Esegue il logout: cancella i dati salvati nel browser, svuota i campi 
 * di login per sicurezza e rimanda l'utente alla schermata di accesso.
 */
function logout() {
    const token = localStorage.getItem('access_token');
    // (Opzionale) avvisa il backend di invalidare il token, se esiste un endpoint apposito
    if (token) fetch('/logout', { method: 'POST', headers: { 'Authorization': `Bearer ${token}` } }).catch(() => {});
    
    // Cancella i dati della sessione dal browser
    localStorage.removeItem('access_token');
    localStorage.removeItem('currentUser');
    localStorage.removeItem('userRole');
    
    // Svuota i campi del form di login (per evitare che il browser mostri le vecchie credenziali)
    const loginUser = document.getElementById('login-user');
    const loginPass = document.getElementById('login-pass');
    const loginError = document.getElementById('login-error');
    if (loginUser) loginUser.value = '';
    if (loginPass) loginPass.value = '';
    if (loginError) loginError.style.display = 'none';

    // Torna alla pagina di login
    window.location.hash = '#login';
}
// Rende la funzione accessibile dall'esterno (es. onclick="logout()" nell'HTML)
window.logout = logout;

/**
 * Aggiorna le iniziali e il nome utente nell'header di ogni pagina.
 * Cerca elementi con l'attributo "data-user-avatar" o "data-user-name".
 */
function aggiornaHeaderUtente() {
    const username = localStorage.getItem('currentUser') || 'Utente';
    const initials = username.substring(0, 2).toUpperCase();
    
    // Aggiorna tutti gli avatar (cerchi con le iniziali)
    document.querySelectorAll('[data-user-avatar]').forEach(el => el.textContent = initials);
    // Retrocompatibilità con vecchi ID
    ['dipendente-avatar', 'dipendente-form-avatar', 'cred-avatar', 'disp-avatar', 'admin-avatar'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.textContent = initials;
    });

    // Aggiorna tutti i campi di testo o input con lo username
    document.querySelectorAll('[data-user-name]').forEach(el => {
        if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') el.value = username;
        else el.textContent = username;
    });
}

// ---------------------------------------------------------------------
// 3. LOGIN
// ---------------------------------------------------------------------

/**
 * Invia le credenziali al backend per fare il login.
 * Se la risposta è positiva (200 OK), salva il token e reindirizza l'utente.
 */
async function aviatFetchLogin(username, password, errorDiv) {
    try {
        const response = await fetch('/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password })
        });

        // Legge la risposta come testo (per evitare crash se il server risponde con HTML)
        const textData = await response.text();
        let data = {};
        try { 
            data = JSON.parse(textData); 
        } catch { 
            throw new Error('Errore interno del server: risposta non valida.'); 
        }

        if (response.ok) {
            // Login riuscito: salva i dati nel browser
            localStorage.setItem("access_token", data.access_token);
            localStorage.setItem("currentUser", username);
            localStorage.setItem("userRole", data.role);
            
            // Reindirizza in base al ruolo
            window.location.hash = data.role === 'admin' ? "#admin-utenti" : "#dipendente";
        } else if (errorDiv) {
            // Errore di credenziali: mostra il messaggio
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
// 4. GESTIONE UTENTI (Solo Admin)
// ---------------------------------------------------------------------

// Cache locale per non dover richiedere i dati al server ogni volta
let utentiCache = [];

/**
 * Scarica la lista degli utenti dal backend e aggiorna la tabella.
 */
async function caricaUtenti() {
    const tbody = document.getElementById('users-table-body') || document.getElementById('admin-utenti-list');
    if (!tbody) return;
    try {
        const res = await apiFetch('/users');
        if (!res.ok) throw new Error('Errore nel recupero utenti');
        const utenti = await res.json();
        utentiCache = utenti;
        disegnaTabellaUtenti(utenti);
        
        // Calcola e aggiorna i numeri nelle statistiche in alto
        const totali = utenti.length;
        const attivi = utenti.filter(u => u.is_active).length;
        const inAttesa = totali - attivi;
        const map = { 'stat-total-users': totali, 'stat-secure-users': attivi, 'stat-fix-users': 0, 'stat-pending-users': inAttesa };
        Object.entries(map).forEach(([id, val]) => {
            const el = document.getElementById(id);
            if (el) el.textContent = val;
        });

    } catch (err) { console.error('Errore utenti:', err); }
}

/**
 * Crea fisicamente le righe HTML della tabella utenti.
 */
function disegnaTabellaUtenti(utenti) {
    const tbody = document.getElementById('users-table-body') || document.getElementById('admin-utenti-list');
    if (!tbody) return;
    tbody.innerHTML = '';
    
    // Se non ci sono utenti, mostra un messaggio
    if (!utenti.length) {
        tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:var(--text-muted)">Nessun utente.</td></tr>`;
        return;
    }

    // Per ogni utente, crea una riga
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

    // Aggiunge il "click" ai bottoni "Gestisci" (Event Delegation)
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

/**
 * Mostra i dispositivi assegnati a un utente specifico (cliccando "Gestisci").
 */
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
        // Filtra i dispositivi che appartengono a questo utente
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
// 5. ASSETS (Gestione Dispositivi)
// ---------------------------------------------------------------------

// Cache locale dei dispositivi
let assetsCache = [];

/**
 * Scarica la lista di tutti i dispositivi e aggiorna la tabella corrispondente.
 * Funziona sia per la pagina Admin che per la pagina Dipendente.
 */
async function caricaAssets() {
    const adminTbody = document.getElementById('admin-assets-table-body') || document.getElementById('admin-inventario-list');
    const employeeTbody = document.getElementById('employee-assets-table-body') || document.getElementById('dipendente-dispositivi-list');
    if (!adminTbody && !employeeTbody) return;

    try {
        const res = await apiFetch('/assets');
        if (!res.ok) throw new Error('Errore recupero assets');
        const assets = await res.json();
        assetsCache = assets;
        disegnaTabellaAssets(assets);

        // Statistiche (solo per la pagina inventario)
        const tot = assets.length;
        const inUso = assets.filter(a => (a.status || '').toLowerCase() === 'in uso').length;
        const riparazione = assets.filter(a => (a.status || '').toLowerCase().includes('riparazione')).length;
        const serialeMancante = assets.filter(a => !a.serial_number).length;
        const map = { 'inv-stat-tot': tot, 'inv-stat-uso': inUso, 'inv-stat-rip': riparazione, 'inv-stat-err': serialeMancante };
        Object.entries(map).forEach(([id, val]) => { const el = document.getElementById(id); if (el) el.textContent = val; });

    } catch (err) { console.error('Errore assets:', err); }
}

/**
 * Disegna le righe della tabella dispositivi.
 * Applica anche i filtri di ricerca se siamo nella pagina Dipendente.
 */
function disegnaTabellaAssets(assets) {
    const hash = window.location.hash;
    const adminTbody = document.getElementById('admin-assets-table-body') || document.getElementById('admin-inventario-list');
    const employeeTbody = document.getElementById('employee-assets-table-body') || document.getElementById('dipendente-dispositivi-list');

    let lista = assets;
    
    // Se siamo nella pagina del dipendente, applichiamo i filtri di ricerca
    if (hash === '#dipendente') {
        const q = (document.getElementById('dipendente-filter-q')?.value || '').toLowerCase().trim();
        const cat = document.getElementById('dipendente-filter-cat')?.value || '';
        const stato = document.getElementById('dipendente-filter-stato')?.value || '';
        
        lista = assets.filter(a => {
            const matchQ = !q || (a.name || '').toLowerCase().includes(q) || (a.model || '').toLowerCase().includes(q) || (a.serial_number || '').toLowerCase().includes(q);
            return matchQ && (!cat || a.asset_type === cat) && (!stato || a.status === stato);
        });
    }

    // Disegna la tabella dell'Admin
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

    // Disegna la tabella del Dipendente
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

        // Aggiunge il click al bottone "Modifica"
        if (!employeeTbody.dataset.bound) {
            employeeTbody.addEventListener('click', (e) => {
                const btn = e.target.closest('[data-action="edit-asset"]');
                if (btn) precompilaFormDispositivo(btn.dataset.id);
            });
            employeeTbody.dataset.bound = '1';
        }
    }
}

/**
 * Compila automaticamente il form di modifica dispositivo
 * quando l'utente clicca su "Modifica" in tabella.
 */
async function precompilaFormDispositivo(id) {
    if (!id) { window.location.hash = '#dispositivo-form'; return; }
    
    // Cerca il dispositivo nella cache
    let asset = assetsCache.find(a => String(a.id) === String(id));
    
    // Se non lo trova, lo chiede al server
    if (!asset) {
        try { const res = await apiFetch(`/assets/${encodeURIComponent(id)}`); if (res.ok) asset = await res.json(); } catch {}
    }
    
    // Cambia pagina
    window.location.hash = '#dispositivo-form';
    if (!asset) return;

    // Riempie i campi del form con i dati del dispositivo
    const set = (elId, val) => { const el = document.getElementById(elId); if (el) el.value = val ?? ''; };
    set('dispositivo-form-id', asset.id);
    set('dispositivo-form-name', asset.name);
    set('dispositivo-form-cat', asset.asset_type);
    set('dispositivo-form-model', asset.model);
    set('dispositivo-form-serial', asset.serial_number);
    set('dispositivo-form-stato', asset.status);
    
    // Spunta la casella "seriale mancante" se il dispositivo non ha seriale
    const missing = document.getElementById('dispositivo-form-missing');
    if (missing) missing.checked = !asset.serial_number;
    
    // Cambia il titolo della pagina
    const title = document.getElementById('dispositivo-form-title');
    if (title) title.textContent = `Modifica: ${asset.name || ''}`;
}
// Esporta la funzione per l'HTML
window.precompilaFormDispositivo = precompilaFormDispositivo;

// ---------------------------------------------------------------------
// 6. NOTIFICHE (Solo Admin)
// ---------------------------------------------------------------------

/**
 * Scarica e mostra il centro notifiche nell'area Admin.
 */
async function caricaNotifiche() {
    const container = document.getElementById('admin-notifiche-container');
    if (!container) return;
    try {
        const res = await apiFetch('/notifications');
        if (!res.ok) throw new Error();
        const notifiche = await res.json();

        // Conta quante notifiche non sono ancora state risolte e aggiorna i "badge" numerici
        const aperte = notifiche.filter(n => !n.resolved).length;
        document.querySelectorAll('[id^="admin-badge-notifiche"]').forEach(b => {
            b.textContent = aperte;
            b.style.display = aperte > 0 ? 'inline-block' : 'none';
        });

        // Disegna le notifiche
        container.innerHTML = notifiche.length ? '' : `<p style="text-align:center;color:var(--text-muted)">Nessuna notifica.</p>`;
        notifiche.forEach(n => {
            container.innerHTML += `
                <div class="notif ${n.resolved ? '' : 'unread'}">
                    <div>
                        <span class="pill ${getPillClass(n.type)}">${escapeHtml(n.type)}</span>
                        <b>${escapeHtml(n.username)}</b>: ${escapeHtml(n.message)}
                        <div class="meta">${escapeHtml(n.created_at || '')} · <span class="pill ${n.resolved ? 'ok' : 'warn'}">${n.resolved ? 'risolta' : 'aperta'}</span></div>
                    </div>
                    <div>${!n.resolved ? `<button class="btn small" data-action="resolve-notif" data-id="${escapeHtml(n.id)}">Segna risolta</button>` : ''}</div>
                </div>`;
        });

        // Aggiunge il click ai bottoni "Segna risolta"
        if (!container.dataset.bound) {
            container.addEventListener('click', async (e) => {
                const btn = e.target.closest('[data-action="resolve-notif"]');
                if (btn) await risolviNotifica(btn.dataset.id);
            });
            container.dataset.bound = '1';
        }
    } catch (err) { console.error(err); }
}

/**
 * Segna una specifica notifica come "risolta" e ricarica la lista.
 */
async function risolviNotifica(id) {
    try { 
        await apiFetch(`/notifications/${encodeURIComponent(id)}/resolve`, { method: 'PUT' }); 
        caricaNotifiche(); 
    } catch {}
}
window.risolviNotifica = risolviNotifica;

// ---------------------------------------------------------------------
// 7. EXCEL (Import / Export Inventario)
// ---------------------------------------------------------------------

/**
 * Invia un file Excel al backend per importare nuovi dispositivi.
 * (Legge il file dal tag <input type="file" id="excel-file">)
 */
async function importaExcel() {
    const fileInput = document.getElementById('excel-file');
    const msgDiv = document.getElementById('import-message');
    if (!fileInput || !msgDiv || !fileInput.files[0]) return;

    // Prepara il file per l'invio
    const formData = new FormData();
    formData.append('file', fileInput.files[0]);
    msgDiv.textContent = 'Caricamento...'; msgDiv.style.color = 'var(--text-main)';

    try {
        const res = await apiFetch('/assets/import', { method: 'POST', body: formData });
        const data = await res.json();
        if (res.ok) {
            msgDiv.textContent = data.message || 'Import completato.';
            msgDiv.style.color = 'var(--success-fg)';
            caricaAssets(); // Ricarica la tabella per mostrare i nuovi dati
        } else {
            msgDiv.textContent = data.error || 'Errore.';
            msgDiv.style.color = 'var(--danger-fg)';
        }
    } catch { 
        msgDiv.textContent = 'Errore di connessione.'; msgDiv.style.color = 'var(--danger-fg)'; 
    }
    finally { 
        // Resetta il campo file e cancella il messaggio dopo 5 secondi
        fileInput.value = ''; 
        setTimeout(() => msgDiv.textContent = '', 5000); 
    }
}
window.importaExcel = importaExcel;

/**
 * Scarica il file Excel generato dal backend con tutti i dispositivi.
 */
async function esportaExcel() {
    const msgDiv = document.getElementById('import-message');
    if (msgDiv) { msgDiv.textContent = 'Generazione...'; msgDiv.style.color = 'var(--text-main)'; }
    try {
        const res = await apiFetch('/assets/export');
        if (!res.ok) throw new Error();
        
        // Il server risponde con un file binario (blob). Creiamo un link finto per scaricarlo.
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
// 8. FORM HANDLERS E AVVIO APPLICAZIONE
// ---------------------------------------------------------------------

/**
 * Quando la pagina HTML è completamente caricata, esegue queste istruzioni:
 * 1. Ripristina il tema scuro se salvato.
 * 2. Aggiorna l'header con le iniziali dell'utente.
 * 3. Controlla i permessi.
 * 4. Se siamo in una pagina specifica, carica i dati relativi.
 * 5. Aggancia gli eventi ai form (login, ricerca, richieste, dispositivi).
 */
document.addEventListener('DOMContentLoaded', () => {
    ripristinaDarkMode();
    aggiornaHeaderUtente();

    // Controllo Auth: se non è loggato, la funzione fa il redirect e ferma tutto
    if (!checkAuthAndRole()) return;
    
    const hash = window.location.hash;
    // Caricamento iniziale in base alla pagina in cui ci troviamo
    if (hash === '#admin-utenti') caricaUtenti();
    if (hash === '#admin-dispositivi' || hash === '#dipendente') caricaAssets();
    if (hash === '#admin-notifiche') caricaNotifiche();

    // 8.1 Gestione Form di Login
    const loginForm = document.getElementById('login-form');
    if (loginForm) {
        loginForm.addEventListener('submit', async (e) => {
            e.preventDefault(); // Blocca il ricaricamento della pagina
            const err = document.getElementById('login-error');
            if (err) err.style.display = 'none';
            // Legge i campi e chiama la funzione di login
            await aviatFetchLogin(document.getElementById('login-user').value.trim(), document.getElementById('login-pass').value, err);
        });
    }

    // 8.2 Gestione Form di Ricerca (Dipendente)
    const searchForm = document.getElementById('dipendente-search-form');
    if (searchForm) {
        searchForm.addEventListener('submit', (e) => { 
            e.preventDefault(); 
            disegnaTabellaAssets(assetsCache); // Ridisegna usando i filtri inseriti
        });
    }

    // 8.3 Gestione Form "Richiesta Cambio Credenziali"
    const credForm = document.getElementById('form-richiesta-credenziali');
    if (credForm) {
        credForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            try {
                const res = await apiFetch('/requests/credentials', { method: 'POST', body: JSON.stringify({ reason: document.getElementById('req-cred-reason').value }) });
                if (res.ok) {
                    const data = await res.json().catch(() => ({}));
                    document.getElementById('res-cred-id').textContent = data.request_id || 'RC-0000';
                    // Attiva il blocco di conferma CSS (nasconde il form e mostra il messaggio di successo)
                    document.getElementById('richiesta-credenziali-sent').checked = true;
                } else alert('Errore invio.');
            } catch (err) { alert(err.message); }
        });
    }

    // 8.4 Gestione Form Salvataggio Dispositivo (Nuovo o Modifica)
    const dispForm = document.getElementById('dispositivo-save-form');
    if (dispForm) {
        dispForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const id = document.getElementById('dispositivo-form-id').value; // Se c'è l'ID, è una modifica
            
            // Prepara i dati da inviare
            const payload = {
                name: document.getElementById('dispositivo-form-name').value,
                asset_type: document.getElementById('dispositivo-form-cat').value,
                model: document.getElementById('dispositivo-form-model').value,
                serial_number: document.getElementById('dispositivo-form-serial').value,
                status: document.getElementById('dispositivo-form-stato').value
            };
            
            try {
                // Se c'è l'ID fa PUT (modifica), altrimenti POST (creazione)
                const res = await apiFetch(id ? `/assets/${id}` : '/assets', { 
                    method: id ? 'PUT' : 'POST', 
                    body: JSON.stringify(payload) 
                });
                if (res.ok) { 
                    dispForm.reset(); 
                    document.getElementById('dispositivo-form-id').value = ''; 
                    window.location.hash = '#dipendente'; // Torna alla lista
                } else {
                    alert('Errore salvataggio.');
                }
            } catch (err) { alert(err.message); }
        });
    }
});

// ---------------------------------------------------------------------
// 9. ROUTER (Cambio pagina tramite Hash)
// ---------------------------------------------------------------------

/**
 * Ascolta i cambiamenti dell'URL (es. quando si clicca un link "#admin-utenti").
 * Se cambia l'hash, aggiorna l'header e carica i dati della nuova pagina.
 */
window.addEventListener('hashchange', () => {
    if (!checkAuthAndRole()) return;
    const hash = window.location.hash;
    aggiornaHeaderUtente();
    
    if (hash === '#admin-utenti') caricaUtenti();
    if (hash === '#admin-dispositivi' || hash === '#dipendente') caricaAssets();
    if (hash === '#admin-notifiche') caricaNotifiche();
});