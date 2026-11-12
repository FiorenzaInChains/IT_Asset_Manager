# 🚀 Nexus - IT Asset Manager

*Nexus* è una piattaforma web completa per il censimento, l'assegnazione e il tracciamento dei dispositivi informatici aziendali (laptop, monitor, smartphone, ecc.). 
Il sistema è progettato per garantire sicurezza, tracciabilità e interoperabilità, supportando i flussi di lavoro IT quotidiani.

(Nota: il nome del repository su GitHub rimane it-asset-manager per scopi tecnici, ma il nome commerciale del prodotto presentato è "Nexus").

## 🛠️ Stack Tecnologico
*   *Backend:* Python 3 + Flask (API REST)
*   *Database:* MySQL 8.4
*   *Frontend:* HTML5, CSS3, JavaScript (Vanilla)
*   *Sicurezza:* JWT (JSON Web Tokens) per l'autenticazione, Argon2id per l'hashing delle password.
*   *Reportistica & Import/Export:* Pandas e ReportLab (Excel, LibreOffice, CSV, PDF).
*   *Infrastruttura:* Docker & Docker Compose.

## ✨ Funzionalità Principali
*   *Gestione dei Ruoli:* Accesso differenziato per Amministratore e Dipendente.
*   *Flusso di Attivazione Account:* L'Admin crea l'utente e genera un codice temporaneo usa-e-getta; il dipendente usa il codice per impostare la propria password in totale sicurezza.
*   *Gestione Seriale Mancante:* Se un dipendente non trova il seriale di un dispositivo, il bene viene salvato come "Da verificare" e genera una notifica automatica per l'Admin.
*   *Notifiche in Tempo Reale:* Aggiornamento automatico delle notifiche per gli amministratori (tramite polling).
*   *Import/Export Multiformato:* Esportazione dell'inventario in Excel (.xlsx), LibreOffice (.ods), CSV (.csv) e PDF stampabile. Importazione massiva da file tabellari.
*   *Audit Log Immutabile:* Registro di tutte le azioni sensibili (login, modifiche, reset password, export) per garantire la tracciabilità.
*   *Reset Password e Revoca Token:* L'Admin può azzerare la password di un utente. Tutti i token JWT attivi vengono revocati istantaneamente e l'utente deve riattivare l'account.

## 🚀 Come avviare il progetto in locale

### Prerequisiti
*   Docker e Docker Compose installati.
*   Git installato (opzionale).

### Installazione (Passo dopo Passo)
1.  *Clona il repository:*
    ```bash
    git clone <url-del-vostro-repository-github>
    cd it-asset-manager

## 📁 Struttura del progetto

   text
IT_Asset_Manager/
├── backend/
│   ├── app.py               # Entry point Flask, configurazione e registrazione route
│   ├── database.py          # Connessione e gestione del database MySQL
│   ├── models.py            # Modelli / query su utenti, asset, audit log
│   ├── routes.py            # Endpoint REST (auth, asset, utenti, export/import)
│   ├── security.py          # JWT, hashing Argon2id, controllo ruoli
│   ├── seed.py              # Dati iniziali (es. creazione primo admin)
│   ├── requirements.txt     # Dipendenze Python
│   └── Dockerfile
├── frontend/
│   ├── js/
│   │   └── main.js          # Logica client (chiamate API, polling notifiche)
│   └── templates/
│       └── pagina_iniziale.html
├── .env.example             # Modello delle variabili d'ambiente
├── docker-compose.yaml      # Orchestrazione backend + MySQL
├── .gitignore
└── README.md
