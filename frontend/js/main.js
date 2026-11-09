document.addEventListener("DOMContentLoaded", () => {
     const loginForm = document.querySelector("#login form"); //
//Seleziona il form di login nella pagina

     if (loginForm) {
         loginForm.addEventListener("submit", async (e) => {
             e.preventDefault();

             const usernameInput =
document.getElementById("login-user").value.trim();
             const passwordInput =
document.getElementById("login-pass").value;

             try {
                 const response = aviatFetchLogin(usernameInput,
passwordInput);
             } catch (error) {
                 console.error("Errore di rete:", error);
             }
         });
     }
});

async function aviatFetchLogin(username, password) {
     try {
         const response = await fetch('http://localhost:5000/login', {
             method: 'POST',
           headers: {
                 'Content-Type': 'application/json'
             },
             body: JSON.stringify({ username, password })
         });

         const data = await response.json();

         if (response.ok) {
             // Salvataggio sicuro del token JWT e delle info utente
             localStorage.setItem("access_token", data.access_token);
             localStorage.setItem("currentUser", username);
             localStorage.setItem("userRole", data.role);

             // Gestione del routing basato sul hash o cambio pagina
             if (data.role === 'admin') {
                 window.location.hash = "admin-utenti";
             } else {
                 window.location.hash = "dipendente";
             }
         } else {
             alert(data.error || "Credenziali non valide o accesso
negato.");
         }
     } catch (error) {
         console.error("Errore di connessione:", error);
         alert("Impossibile connettersi al server del backend.");
     }
}