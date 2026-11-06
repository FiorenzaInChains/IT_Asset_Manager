// ====================================================================
// ## 1. GESTIONE DELLA DARK MODE (PERSISTENTE NEL BROWSER)
// ====================================================================
function toggleDarkMode() {
    document.body.classList.toggle('dark-mode');
    if (document.body.classList.contains('dark-mode')) {
        localStorage.setItem('theme', 'dark');
    } else {
        localStorage.setItem('theme', 'light');
    }
}

// Applica il tema salvato all'avvio
if (localStorage.getItem('theme') === 'dark') {
    document.body.classList.add('dark-mode');
}

// ====================================================================
// ## 2. LOGICA PRINCIPALE ALL'AVVIO DELLA PAGINA
// ====================================================================
document.addEventListener("DOMContentLoaded", () => {

    // Gestione del Login Interattivo (Credenziali fittizie in locale)
    const loginForm = document.querySelector("#login form");
    if (loginForm) {
        loginForm.addEventListener("submit", (e) => {
            e.preventDefault(); // Blocca il comportamento predefinito del form
            
            const usernameInput = document.getElementById("login-user").value.trim();
            const passwordInput = document.getElementById("login-pass").value;

            // Controllo credenziali Admin di prova
            if (usernameInput === "admin" && passwordInput === "admin") {
                localStorage.setItem("currentUser", "admin");
                localStorage.setItem("userRole", "admin");
                alert("Login effettuato come Amministratore!");
                window.location.hash = "admin-utenti"; // Reindirizza correttamente alla sezione admin
            } 
            // Controllo credenziali Employee (qualsiasi altro username con password vuota o qualsiasi)
            else if (usernameInput !== "") {
                localStorage.setItem("currentUser", usernameInput);
                localStorage.setItem("userRole", "employee");
                alert("Login effettuato come Dipendente (" + usernameInput + ")!");
                window.location.hash = "dipendente"; // Reindirizza all'area dipendente
            } else {
                alert("Inserisci uno username valido.");
            }
        });
    }

    // Gestione form "Password Dimenticata"
    const forgotForm = document.querySelector("#password-dimenticata form");
    if (forgotForm) {
        forgotForm.addEventListener("submit", (e) => {
            e.preventDefault();
            const toggle = document.getElementById("forgot-sent");
            if (toggle) toggle.checked = true;
        });
    }

    // Mostra l'utente loggato nell'header
    const currentUser = localStorage.getItem("currentUser");
    if (currentUser) {
        document.querySelectorAll(".who span").forEach(el => {
            if (!el.classList.contains("avatar")) {
                el.textContent = currentUser;
            }
        });
    }
});