# 🚀 Nexus - IT Asset Manager

*Nexus* è una piattaforma web completa per il censimento, l'assegnazione e il tracciamento dei dispositivi informatici aziendali (laptop, monitor, smartphone, ecc.). 
Il sistema è progettato per garantire sicurezza, tracciabilità e interoperabilità, supportando i flussi di lavoro IT quotidiani.

(Nota: il nome del repository su GitHub rimane "it-asset-manager" per scopi tecnici, ma il nome commerciale del prodotto presentato è "Nexus").

## 🛠️ Stack Tecnologico
* Backend: Python 3 + Flask (API REST)
* Database: MySQL 8.4
* Frontend: HTML5, CSS3, JavaScript (Vanilla)
* Sicurezza: JWT (JSON Web Tokens) per l'autenticazione, Argon2id per l'hashing delle password.
* Reportistica & Import/Export: Pandas e ReportLab (Excel, LibreOffice, CSV, PDF).
* Infrastruttura: Docker & Docker Compose.

## ✨ Funzionalità Principali
* Gestione dei Ruoli: Accesso differenziato per Amministratore e Dipendente.
* Flusso di Attivazione Account: L'Admin crea l'utente e genera un codice temporaneo usa-e-getta; il dipendente usa il codice per impostare la propria password in totale sicurezza.
* Gestione Seriale Mancante: Se un dipendente non trova il seriale di un dispositivo, il bene viene salvato come "Da verificare" e genera una notifica automatica per l'Admin.
* Notifiche in Tempo Reale: Aggiornamento automatico delle notifiche per gli amministratori (tramite polling).
* Import/Export Multiformato: Esportazione dell'inventario in Excel (.xlsx), LibreOffice (.ods), CSV (.csv) e PDF stampabile. Importazione massiva da file tabellari.
* Audit Log Immutabile: Registro di tutte le azioni sensibili (login, modifiche, reset password, export) per garantire la tracciabilità.
* Reset Password e Revoca Token: L'Admin può azzerare la password di un utente. Tutti i token JWT attivi vengono revocati istantaneamente e l'utente deve riattivare l'account.

## 🚀 Come avviare il progetto in locale

### Prerequisiti
* Docker e Docker Compose installati.
* Git installato (opzionale).

### Installazione (Passo dopo Passo)
1. Clona il repository:
   git clone https://github.com/FiorenzaInChains/IT_Asset_Manager.git
   cd it-asset-manager

2. Configura le variabili d'ambiente:
   Copia il file di esempio e rinominalo in .env:
   cp .env.example .env
   Apri il file .env e inserisci le tue password personali (per il database) e una chiave segreta per JWT (puoi generarne una con "openssl rand -hex 32").

3. Avvia i container Docker:
   docker compose up -d --build

4. Applica le migrazioni del database e popola gli utenti iniziali:
   (Aspetta circa 15 secondi per permettere a MySQL di avviarsi)
   docker compose exec web flask db upgrade
   docker compose exec web python seed.py

5. Accedi all'applicazione:
   Apri il browser e vai su: http://localhost:5000/login
   - Username: admin
   - Password: admin
   (Nota: in un ambiente di produzione, cambiare immediatamente questa password).

## Eseguire i test in locale
docker compose exec -e RATELIMIT_ENABLED=false web pytest test_api.py -v

## 📁 Struttura del Progetto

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

## 🔒 Sicurezza e Best Practice
* Le password non vengono mai salvate in chiaro, ma solo come hash Argon2id.
* Il file .env (con le credenziali) è escluso dal repository tramite .gitignore.
* L'accesso a phpMyAdmin (se abilitato) è limitato all'ambiente locale (http://127.0.0.1:8080).
* La gestione delle sessioni avviene tramite token JWT firmati crittograficamente.

## 🗺️ Evoluzioni Future
Il progetto è stato strutturato per essere scalabile e pronto per integrazioni future:
* Deploy su Kubernetes (MicroK8s): Trasformazione del file docker-compose in manifest YAML per il deploy in cluster, garantendo alta disponibilità e scalabilità.
* Integrazione n8n: Automazione dei flussi di notifica (es. invio di avvisi su Slack/Teams quando un dispositivo è senza seriale) e generazione di report periodici automatici via email.
* Single Sign-On (SSO): Integrazione con Azure AD o Google Workspace per l'accesso aziendale unificato, eliminando la gestione manuale delle password.
* Messa in Produzione (Production-Ready): Passaggio da localStorage a Cookie HttpOnly per una maggiore protezione contro gli attacchi XSS, introduzione di Gunicorn come server WSGI, implementazione di HTTPS e rate limiting sul login.

---
*Progetto sviluppato per lo stage formativo presso NSE (New Solution Enterprise)*