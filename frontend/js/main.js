// ====================================================================
// NEXUS DEVICE HUB - MAIN JAVASCRIPT LOGIC
// ====================================================================

// Helper per le chiamate API con gestione token/sessione
async function apiFetch(url, options = {}) {
    const defaultHeaders = {
        'Content-Type': 'application/json',
    };
    options.headers = { ...defaultHeaders, ...options.headers };
    const response = await fetch(url, options);
    return response;
}

// Gestione Dark Mode Persistent
function toggleDarkMode() {
    document.body.classList.toggle('dark-mode');
    const isDark = document.body.classList.contains('dark-mode');
    localStorage.setItem('nexus_dark_mode', isDark ? 'enabled' : 'disabled');
}
window.toggleDarkMode = toggleDarkMode;

// Funzione per aggiornare nome e avatar utente in tutti gli header dell'app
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

        // Aggiorna tutti gli elementi con data-user-name
        document.querySelectorAll('[data-user-name]').forEach(el => {
            el.textContent = displayName;
        });
        
        // Aggiorna tutti gli avatar con le iniziali del nome
        document.querySelectorAll('[data-user-avatar]').forEach(el => {
            el.textContent = initials.length > 1 ? initials.substring(0, 2) : initials;
        });
    }
}
window.updateUserInfo = updateUserInfo;

// Gestione del Logout (pulisce i dati salvati)
function logout() {
    localStorage.removeItem('nexus_user');
    window.location.hash = '#login';
}
window.logout = logout;

// Gestione apertura/chiusura menu a tendina sul pulsante Esporta
function toggleExportDropdown() {
    const menu = document.getElementById('export-menu');
    if (menu) {
        menu.style.display = menu.style.display === 'block' ? 'none' : 'block';
    }
}
window.toggleExportDropdown = toggleExportDropdown;

// Chiudi il menu di export se si clicca fuori dall'area
window.addEventListener('click', (e) => {
    if (!e.target.closest('.export-dropdown')) {
        const menu = document.getElementById('export-menu');
        if (menu) menu.style.display = 'none';
    }
});

// Inizializzazione al caricamento della pagina
document.addEventListener('DOMContentLoaded', () => {
    // Ripristino stato Dark Mode da localStorage
    if (localStorage.getItem('nexus_dark_mode') === 'enabled') {
        document.body.classList.add('dark-mode');
    }

    // Carica subito le informazioni utente se già memorizzate nella sessione
    updateUserInfo();

    // Listener per il form di login
    const loginForm = document.getElementById('login-form');
    if (loginForm) {
        loginForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const username = document.getElementById('login-user').value;
            const password = document.getElementById('login-pass').value;
            const errorDiv = document.getElementById('login-error');

            try {
                const res = await apiFetch('/login', {
                    method: 'POST',
                    body: JSON.stringify({ username, password })
                });
                
                if (!res.ok) {
                    const errData = await res.json().catch(() => ({}));
                    throw new Error(errData.message || 'Credenziali non valide');
                }

                const data = await res.json();
                
                // Salva i dati dell'utente loggato nel localStorage
                localStorage.setItem('nexus_user', JSON.stringify(data));
                updateUserInfo(data);

                if (data.requiresPasswordChange) {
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

    // Listener per la creazione nuovo utente (Admin - Sezione 10)
    const newUserForm = document.getElementById('admin-nuovo-utente-form');
    if (newUserForm) {
        newUserForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const username = document.getElementById('new-user-username').value;
            const fullname = document.getElementById('new-user-fullname').value;
            const email = document.getElementById('new-user-email').value;
            const successBox = document.getElementById('new-user-success');
            const activationCodeSpan = document.getElementById('new-user-activation-code');

            try {
                const res = await apiFetch('/users', {
                    method: 'POST',
                    body: JSON.stringify({ username, fullname, email })
                });

                if (!res.ok) throw new Error('Errore durante la creazione dell\'utente');

                const data = await res.json();
                if (successBox && activationCodeSpan) {
                    activationCodeSpan.textContent = data.activationCode || 'TEMP-CODE';
                    successBox.style.display = 'block';
                }
                newUserForm.reset();
            } catch (err) {
                alert(err.message || 'Impossibile creare l\'utente.');
            }
        });
    }
});

// Funzione di esportazione file multi-formato (riceve direttamente il formato dal click nel dropdown)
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
        if (!res.ok) throw new Error('Errore durante l\'esportazione');
        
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
            msgDiv.textContent = 'Errore di esportazione.'; 
            msgDiv.style.color = 'var(--danger-fg)'; 
        } 
    } finally { 
        if (msgDiv) setTimeout(() => msgDiv.textContent = '', 3000); 
    }
}
window.esportaFile = esportaFile;

// Funzione di importazione file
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

    fetch('/assets/import', {
        method: 'POST',
        body: formData
    })
    .then(res => {
        if (!res.ok) throw new Error('Errore nel formato del file o di importazione');
        return res.json();
    })
    .then(() => {
        if (msgDiv) {
            msgDiv.textContent = 'File importato con successo!';
            msgDiv.style.color = 'var(--success-fg)';
        }
        fileInput.value = '';
    })
    .catch(err => {
        if (msgDiv) {
            msgDiv.textContent = err.message || 'Errore durante l\'importazione.';
            msgDiv.style.color = 'var(--danger-fg)';
        }
    })
    .finally(() => {
        setTimeout(() => { if (msgDiv) msgDiv.textContent = ''; }, 3000);
    });
}
window.importaExcel = importaExcel;