// frontend/js/main.js

// 1. Funzione per la Modalità Scura
window.toggleDarkMode = function() {
    document.body.classList.toggle('dark-mode');
};

// 2. Logica di Login
document.addEventListener("DOMContentLoaded", () => {
    // Cerchiamo il form tramite l'ID che abbiamo appena aggiunto nell'HTML
    const loginForm = document.getElementById("login-form");
    const errorDiv = document.getElementById("login-error");

    if (loginForm) {
        loginForm.addEventListener("submit", async (e) => {
            // Blocca il comportamento di default (che ricaricherebbe la pagina)
            e.preventDefault(); 

            // Nasconde errori precedenti
            if (errorDiv) errorDiv.style.display = "none";

            const usernameInput = document.getElementById("login-user").value.trim();
            const passwordInput = document.getElementById("login-pass").value;

            // Chiamiamo la funzione di login
            await aviatFetchLogin(usernameInput, passwordInput, errorDiv);
        });
    }
});

// 3. Funzione Fetch (chiamata dal listener)
async function aviatFetchLogin(username, password, errorDiv) {
    try {
        // Usiamo l'URL relativo '/login'. 
        // Essendo la pagina servita da Flask su localhost:5000, lui capirà da solo.
        const response = await fetch('/login', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ username, password })
        });

        const data = await response.json();

        if (response.ok) {
            // LOGIN EFFETTUATO
            localStorage.setItem("access_token", data.access_token);
            localStorage.setItem("currentUser", username);
            localStorage.setItem("userRole", data.role);

            // Reindirizzamento via Hash per far vedere la sezione corretta
            if (data.role === 'admin') {
                window.location.hash = "#admin-utenti";
            } else {
                window.location.hash = "#dipendente";
            }
        } else {
            // ERRORE (es. 401 Unauthorized)
            if (errorDiv) {
                errorDiv.textContent = data.error || "Credenziali non valide o accesso negato.";
                errorDiv.style.display = "block";
            }
        }
    } catch (error) {
        console.error("Errore di connessione:", error);
        if (errorDiv) {
            errorDiv.textContent = "Impossibile connettersi al server del backend.";
            errorDiv.style.display = "block";
        }
    }
}