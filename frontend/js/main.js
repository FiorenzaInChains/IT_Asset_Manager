// ====================================================================
// ## 1. GESTIONE MODALITÀ SCURA (DARK MODE)
// ====================================================================
window.toggleDarkMode = function() {
    document.body.classList.toggle('dark-mode');
    const isDark = document.body.classList.contains('dark-mode');
    localStorage.setItem('darkMode', isDark ? 'enabled' : 'disabled');
};

// ====================================================================
// ## 2. GESTIONE AUTENTICAZIONE E UTILITY TOKEN
// ====================================================================
function getAuthHeader() {
    const token = localStorage.getItem("access_token");
    return token ? { 'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json' } : { 'Content-Type': 'application/json' };
}

function checkAuthAndRole() {
    const token = localStorage.getItem("access_token");
    const role = localStorage.getItem("userRole");
    const currentHash = window.location.hash || '#login';

    // Se l'utente non è autenticato e cerca di accedere a un'area protetta
    if (!token && currentHash !== '#login' && currentHash !== '#attivazione' && currentHash !== '#password-dimenticata') {
        window.location.hash = '#login';
        return false;
    }
    return { token, role, currentHash };
}

function logout() {
    localStorage.clear();
    window.location.hash = '#login';
}

// ====================================================================
// ## 3. FUNZIONI DI POPOLAMENTO DATI (GET IN BACKGROUND)
// ====================================================================

// --- HEADER E PROFILO ---
function aggiornaHeaderUtente() {
    const username = localStorage.getItem("currentUser") || "Utente";
    const initials = username.substring(0, 2).toUpperCase();

    // Aggiorna gli avatar e gli username nell'area dipendente
    ['dipendente-avatar', 'dipendente-form-avatar', 'cred-avatar', 'disp-avatar'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.textContent = initials;
    });

    ['dipendente-username-display', 'dipendente-form-user-display', 'cred-user-display', 'disp-user-display', 'req-cred-username'].forEach(id => {
        const el = document.getElementById(id);
        if (el) {
            if (el.tagName === 'INPUT') el.value = username;
            else el.textContent = username;
        }
    });
}

// --- AREA DIPENDENTE: I MIEI DISPOSITIVI ---
async function caricaDispositiviDipendente() {
    const tbody = document.getElementById("dipendente-dispositivi-list");
    if (!tbody) return;

    // Recupera i valori dei filtri se presenti
    const q = document.getElementById("dipendente-filter-q")?.value || "";
    const cat = document.getElementById("dipendente-filter-cat")?.value || "";
    const stato = document.getElementById("dipendente-filter-stato")?.value || "";

    try {
        const queryParams = new URLSearchParams({ q, cat, stato });
        const res = await fetch(`/api/dipendente/dispositivi?${queryParams}`, { headers: getAuthHeader() });
        if (!res.ok) throw new Error("Errore nel recupero dispositivi");
        
        const dispositivi = await res.json();
        tbody.innerHTML = "";

        if (dispositivi.length === 0) {
            tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; color: var(--text-muted);">Nessun dispositivo trovato.</td></tr>`;
            return;
        }

        dispositivi.forEach(dev => {
            const tr = document.createElement("tr");
            tr.innerHTML = `
                <td>${dev.nome}</td>
                <td>${dev.categoria}</td>
                <td>${dev.modello}</td>
                <td>${dev.seriale || '<i>Assente</i>'}</td>
                <td><span class="pill ${getPillClass(dev.stato)}">${dev.stato}</span></td>
                <td><a href="#dispositivo-form" class="btn sec small" onclick="precompilaFormDispositivo('${dev.id}')">Modifica</a></td>
            `;
            tbody.appendChild(tr);
        });
    } catch (err) {
        console.error("Errore caricamento dispositivi dipendente:", err);
    }
}

// --- AREA ADMIN: STATISTICHE E TABELLA UTENTI ---
async function caricaAdminUtenti() {
    const tbody = document.getElementById("admin-utenti-list");
    if (!tbody) return;

    try {
        const res = await fetch('/api/admin/utenti', { headers: getAuthHeader() });
        if (!res.ok) throw new Error("Errore nel recupero utenti");
        
        const data = await res.json();

        // Aggiorna blocchi statistici
        if (data.stats) {
            document.getElementById("stat-total-users").textContent = data.stats.totali || 0;
            document.getElementById("stat-secure-users").textContent = data.stats.sicure || 0;
            document.getElementById("stat-fix-users").textContent = data.stats.daCorreggere || 0;
            document.getElementById("stat-pending-users").textContent = data.stats.inAttesa || 0;
        }

        tbody.innerHTML = "";
        data.utenti.forEach(u => {
            const tr = document.createElement("tr");
            tr.innerHTML = `
                <td>${u.username}</td>
                <td>${u.nome}</td>
                <td><span class="pill ${getPillClass(u.statoAccount)}">${u.statoAccount}</span></td>
                <td><span class="pill ${getPillClass(u.sicurezza)}">${u.sicurezza}</span></td>
                <td>${u.dispositiviCount}</td>
                <td><a href="#admin-utente-dispositivi" class="btn small sec" onclick="caricaDispositiviSpecificoUtente('${u.username}')">Gestisci</a></td>
            `;
            tbody.appendChild(tr);
        });
    } catch (err) {
        console.error("Errore caricamento utenti admin:", err);
    }
}

// --- AREA ADMIN: INVENTARIO GENERALE ---
async function caricaAdminInventario() {
    const tbody = document.getElementById("admin-inventario-list");
    if (!tbody) return;

    try {
        const res = await fetch('/api/admin/inventario', { headers: getAuthHeader() });
        if (!res.ok) throw new Error("Errore nel recupero inventario");

        const data = await res.json();

        // Statistiche inventario
        if (data.stats) {
            document.getElementById("inv-stat-tot").textContent = data.stats.totali || 0;
            document.getElementById("inv-stat-uso").textContent = data.stats.inUso || 0;
            document.getElementById("inv-stat-rip").textContent = data.stats.riparazione || 0;
            document.getElementById("inv-stat-err").textContent = data.stats.serialeMancante || 0;
        }

        tbody.innerHTML = "";
        data.dispositivi.forEach(dev => {
            const tr = document.createElement("tr");
            tr.innerHTML = `
                <td>${dev.nome}</td>
                <td>${dev.categoria}</td>
                <td>${dev.modello}</td>
                <td>${dev.seriale || '<i>Mancante</i>'}</td>
                <td><span class="pill ${getPillClass(dev.stato)}">${dev.stato}</span></td>
                <td>${dev.assegnatario || 'Non assegnato'}</td>
            `;
            tbody.appendChild(tr);
        });
    } catch (err) {
        console.error("Errore caricamento inventario:", err);
    }
}

// --- AREA ADMIN: CENTRO NOTIFICHE ---
async function caricaAdminNotifiche() {
    const container = document.getElementById("admin-notifiche-container");
    if (!container) return;

    try {
        const res = await fetch('/api/admin/notifiche', { headers: getAuthHeader() });
        if (!res.ok) throw new Error("Errore nel recupero notifiche");

        const notifiche = await res.json();
        
        // Aggiorna i badge delle notifiche nell'header dell'Admin
        const badgeCount = notifiche.filter(n => !n.risolta).length;
        document.querySelectorAll("[id^='admin-badge-notifiche']").forEach(badge => {
            badge.textContent = badgeCount;
            badge.style.display = badgeCount > 0 ? "inline-block" : "none";
        });

        container.innerHTML = "";
        if (notifiche.length === 0) {
            container.innerHTML = `<p style="text-align:center; color: var(--text-muted);">Nessuna notifica presente.</p>`;
            return;
        }

        notifiche.forEach(n => {
            const div = document.createElement("div");
            div.className = `notif ${n.risolta ? '' : 'unread'}`;
            div.innerHTML = `
                <div>
                    <span class="pill ${getPillClass(n.tipo)}">${n.tipo}</span> <b>${n.username}</b>: ${n.messaggio}
                    <div class="meta">${n.data} · <span class="pill ${n.risolta ? 'ok' : 'warn'}">${n.risolta ? 'risolta' : 'aperta'}</span></div>
                </div>
                <div>
                    ${!n.risolta ? `<button class="btn small" onclick="risolviNotifica('${n.id}')">Segna risolta</button>` : ''}
                </div>
            `;
            container.appendChild(div);
        });
    } catch (err) {
        console.error("Errore caricamento notifiche:", err);
    }
}

// ====================================================================
// ## 4. ROUTER DINAMICO & CARICAMENTO AL CAMBIO DI HASH
// ====================================================================
function caricaSezioneCorrente() {
    const auth = checkAuthAndRole();
    if (!auth) return;

    aggiornaHeaderUtente();

    switch (auth.currentHash) {
        case '#dipendente':
            caricaDispositiviDipendente();
            break;
        case '#admin-utenti':
            caricaAdminUtenti();
            break;
        case '#admin-dispositivi':
            caricaAdminInventario();
            break;
        case '#admin-notifiche':
            caricaAdminNotifiche();
            break;
    }
}

// Ascolta il cambio dell'hash nell'URL (#dipendente, #admin-utenti, etc.)
window.addEventListener("hashchange", caricaSezioneCorrente);

// ====================================================================
// ## 5. INVIO FORM IN BACKGROUND (POST/PUT)
// ====================================================================
document.addEventListener("DOMContentLoaded", () => {
    // ripristino Dark Mode se salvata
    if (localStorage.getItem('darkMode') === 'enabled') {
        document.body.classList.add('dark-mode');
    }

    // Caricamento iniziale
    caricaSezioneCorrente();

    // 1. FORM LOGIN
    const loginForm = document.getElementById("login-form");
    if (loginForm) {
        loginForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            const errorDiv = document.getElementById("login-error");
            if (errorDiv) errorDiv.style.display = "none";

            const username = document.getElementById("login-user").value.trim();
            const password = document.getElementById("login-pass").value;

            try {
                const res = await fetch('/login', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ username, password })
                });
                const data = await res.json();

                if (res.ok) {
                    localStorage.setItem("access_token", data.access_token);
                    localStorage.setItem("currentUser", username);
                    localStorage.setItem("userRole", data.role);
                    window.location.hash = data.role === 'admin' ? "#admin-utenti" : "#dipendente";
                } else {
                    if (errorDiv) {
                        errorDiv.textContent = data.error || "Credenziali non valide.";
                        errorDiv.style.display = "block";
                    }
                }
            } catch (err) {
                if (errorDiv) {
                    errorDiv.textContent = "Errore di connessione al server.";
                    errorDiv.style.display = "block";
                }
            }
        });
    }

    // 2. FORM AGGIUNGI/MODIFICA DISPOSITIVO
    const dispForm = document.getElementById("dispositivo-save-form");
    if (dispForm) {
        dispForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            const payload = {
                id: document.getElementById("dispositivo-form-id").value,
                nome: document.getElementById("dispositivo-form-name").value,
                categoria: document.getElementById("dispositivo-form-cat").value,
                modello: document.getElementById("dispositivo-form-model").value,
                seriale: document.getElementById("dispositivo-form-serial").value,
                serialeMancante: document.getElementById("dispositivo-form-missing").checked,
                stato: document.getElementById("dispositivo-form-stato").value
            };

            const method = payload.id ? 'PUT' : 'POST';
            const endpoint = payload.id ? `/api/dispositivi/${payload.id}` : '/api/dispositivi';

            try {
                const res = await fetch(endpoint, { method, headers: getAuthHeader(), body: JSON.stringify(payload) });
                if (res.ok) {
                    dispForm.reset();
                    window.location.hash = "#dipendente";
                }
            } catch (err) {
                console.error("Errore durante il salvataggio del dispositivo:", err);
            }
        });
    }

    // 3. FILTRO RICERCA DIPENDENTE
    const searchForm = document.getElementById("dipendente-search-form");
    if (searchForm) {
        searchForm.addEventListener("submit", (e) => {
            e.preventDefault();
            caricaDispositiviDipendente();
        });
    }
});

// ====================================================================
// ## 6. FUNZIONI DI SUPPORTO (UTILITIES)
// ====================================================================
function getPillClass(stato) {
    if (!stato) return 'none';
    const s = stato.toLowerCase();
    if (s.includes('uso') || s.includes('ok') || s.includes('attivo') || s.includes('sicur')) return 'ok';
    if (s.includes('rip') || s.includes('attesa') || s.includes('warn')) return 'warn';
    if (s.includes('mancante') || s.includes('dismesso') || s.includes('bad') || s.includes('smarrit')) return 'bad';
    return 'none';
}