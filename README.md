# 🚀 Nexus - IT Asset Manager

*Nexus* è una piattaforma web completa per il censimento, l'assegnazione e il tracciamento dei dispositivi informatici aziendali (laptop, monitor, smartphone, docking station, periferiche, ecc.).
Il sistema è progettato per garantire sicurezza, tracciabilità e interoperabilità, supportando i flussi di lavoro IT quotidiani.

*(Nota: il nome del repository su GitHub rimane "IT_Asset_Manager" per scopi tecnici, ma il nome del prodotto presentato è "Nexus".)*

---

## 🛠️ Stack Tecnologico
* **Backend**: Python 3.13 + Flask (API REST) + Gunicorn (WSGI)
* **Database**: MySQL 8.4 (migrazioni gestite con Alembic / Flask-Migrate)
* **Frontend**: HTML5, CSS3, JavaScript (Vanilla)
* **Sicurezza**: Autenticazione JWT (access token a breve scadenza + refresh token revocabili con rotation), hashing Argon2id, policy robustezza password, rate limiting su auth (`Flask-Limiter`)
* **Reportistica & Import/Export**: Pandas, OpenPyXL, ODFpy e ReportLab (`.xlsx`, `.ods`, `.csv`, `.pdf`)
* **Automazioni**: n8n (monitoraggio notifiche/dispositivi fermi, report settimanali Excel, archiviazione incrementale Audit Log)
* **Infrastruttura & CI/CD**: Docker, Docker Compose, Kubernetes (MicroK8s), GitHub Actions (`ruff` + `pytest` + build immagine Docker)

---

## ✨ Funzionalità Principali
* **Gestione dei Ruoli (RBAC)**: accesso differenziato per `admin` e `dipendente` con controlli lato server su ogni endpoint.
* **Primo Accesso Admin Protetto**: l'account iniziale `admin / admin` ha il cambio password obbligatorio (`must_change_password`) prima di poter utilizzare le funzionalità applicative.
* **Flusso di Attivazione Account**: l'Admin crea l'utente senza password e genera un codice temporaneo monouso (salvato come hash SHA-256); il dipendente attiva l'account scegliendo la propria password personale.
* **Gestione Seriale Mancante**: se un dispositivo viene censito senza numero seriale, viene salvato con stato `"Da verificare"` e apre automaticamente una notifica per l'Admin (che si chiude automaticamente all'inserimento del seriale).
* **Ricerca, Filtri e Paginazione**: ricerca libera e filtri per categoria, modello, seriale, stato e assegnatario con supporto alla paginazione.
* **Import/Export Multiformato**: esportazione inventario in Excel (`.xlsx`), LibreOffice (`.ods`), CSV (`.csv`) e PDF stampabile; importazione massiva con controllo duplicati.
* **Audit Log Immutabile**: registro in sola lettura delle azioni sensibili (`LOGIN`, `LOGOUT`, `CREATE/UPDATE/REASSIGN/DELETE_ASSET`, `RESET_PASSWORD`, `CHANGE_PASSWORD`, `DEACTIVATE_USER`, `IMPORT/EXPORT`).
* **Reset Password, Logout e Disattivazione Utenti**: revoca immediata dei token JWT/refresh attivi e disattivazione logica degli utenti con riassegnazione controllata dei beni associati.

---

## 🚀 Avvio rapido in locale (Docker Compose)

### Prerequisiti
* Docker e Docker Compose installati.
* Git installato.

### Installazione passo dopo passo
1. Clona il repository:
   ```bash
   git clone https://github.com/FiorenzaInChains/IT_Asset_Manager.git
   cd IT_Asset_Manager
   ```

2. Configura le variabili d'ambiente:
   ```bash
   cp .env.example .env
   ```
   Apri `.env` e imposta password personali per MySQL e chiavi casuali sicure per `JWT_SECRET_KEY` e `N8N_ENCRYPTION_KEY` (es. `openssl rand -hex 32`).

3. Avvia i container Docker:
   ```bash
   docker compose up -d --build
   ```

4. Applica le migrazioni del database e popola gli utenti iniziali:
   *(attendi qualche secondo che MySQL risulti `healthy`)*
   ```bash
   docker compose exec web flask db upgrade
   docker compose exec web python seed.py
   ```

5. Accedi all'applicazione:
   * Web App: `http://localhost:5000/login`
     * Admin iniziale: `admin` / `admin` *(con cambio password obbligatorio al primo accesso)*
     * Dipendente demo: `mario` / `mario`
   * phpMyAdmin (esposto solo in locale): `http://127.0.0.1:8080`
   * Automazioni n8n: `http://localhost:5678` *(vedi [`n8n/README.md`](n8n/README.md))*

---

## 🧪 Linting, Test e CI/CD

Esecuzione locale dentro il container di sviluppo (`web`):

```bash
# Controllo statico del codice Python con Ruff (escluse migrazioni Alembic)
docker compose exec web ruff check . --exclude migrations

# Suite completa di test API e sicurezza contro MySQL reale
docker compose exec -e RATELIMIT_ENABLED=false web pytest test_api.py -v
```

Per testare manualmente tutti gli endpoint in sequenza da VSCode (estensione *REST Client*), è disponibile la collezione pronta in [`docs/requests.http`](docs/requests.http) (include anche il controllo su `GET /health`).

Su GitHub Actions (`.github/workflows/ci.yml`), ogni push o pull request verso `main` esegue:
1. Linting con `ruff`
2. Migrazioni `flask db upgrade` + `seed.py` su servizio MySQL 8.0
3. Suite `pytest test_api.py -v`
4. Build dell'immagine Docker di produzione (`backend/Dockerfile`)

---

## 🤖 Automazioni n8n

Nella cartella `n8n/` sono presenti 3 workflow pronti per l'importazione su `nexus_n8n` (con autenticazione JWT verso `http://web:5000`):
* **`workflow-notifiche-seriali.json`**: monitoraggio notifiche aperte e dispositivi fermi da oltre 7 giorni.
* **`workflow-report-settimanale.json`**: statistiche settimanali inventario con allegato Excel (`.xlsx`).
* **`workflow-archivio-audit-log.json`**: archiviazione incrementale su file `.jsonl` degli Audit Log.

Per importazione, regole di sicurezza e test passo passo consulta [`n8n/README.md`](n8n/README.md).

---

## 💾 Backup e Ripristino MySQL

Sono disponibili script dedicati in `scripts/` e la guida completa (anche per Windows PowerShell) in [`docs/BACKUP_RESTORE.md`](docs/BACKUP_RESTORE.md).

```bash
chmod +x scripts/*.sh

# Esegue un backup consistente in backups/ (cartella esclusa da Git)
./scripts/backup_db.sh

# Verifica automatica end-to-end su database temporaneo senza toccare i dati reali
./scripts/verify_backup_restore.sh

# Ripristino su database principale
./scripts/restore_db.sh backups/nexus_backup_YYYYMMDD_HHMMSS.sql
```

---

## ☸️ Deploy su MicroK8s (Kubernetes)

I manifest Kubernetes sono nella cartella `k8s/`. L'immagine Docker (`backend/Dockerfile`) include già sia il backend sia il frontend e si avvia con Gunicorn e utente non-root (`appuser`).

### 1. Abilita gli addon necessari su MicroK8s
```bash
microk8s enable dns hostpath-storage ingress registry
```

### 2. Costruisci e pubblica l'immagine sul registry locale di MicroK8s
```bash
docker build -f backend/Dockerfile -t localhost:32000/nexus-backend:v1 .
docker push localhost:32000/nexus-backend:v1
```
*(In alternativa, puoi pubblicare l'immagine su Docker Hub aggiornando il campo `image:` in `k8s/04-web-deployment.yaml`.)*

### 3. Crea Namespace, Secret reali e certificato TLS HTTPS
```bash
# Crea il namespace 'nexus'
microk8s kubectl apply -f k8s/00-namespace.yaml

# Crea e compila il Secret con le password reali (file ignorato da Git)
cp k8s/02-secret.example.yaml k8s/02-secret.yaml
nano k8s/02-secret.yaml
microk8s kubectl apply -f k8s/02-secret.yaml

# Genera un certificato TLS di test/laboratorio per HTTPS (in produzione usa cert-manager/CA aziendale)
openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout tls.key -out tls.crt -subj "/CN=nexus.local/O=Nexus"
microk8s kubectl create secret tls nexus-tls --cert=tls.crt --key=tls.key -n nexus
rm -f tls.key tls.crt
```

### 4. Applica i manifest e verifica il deploy
```bash
microk8s kubectl apply -f k8s/
microk8s kubectl get pods,pvc,svc,ingress -n nexus
```
*(Il Deployment `nexus-web` esegue automaticamente `flask db upgrade && python seed.py` tramite `initContainer` prima di avviare Gunicorn.)*

### 5. Accesso all'app e a phpMyAdmin (ristretto)
* Aggiungi `127.0.0.1 nexus.local` (o l'IP del nodo MicroK8s) nel file `/etc/hosts` del client e apri `https://nexus.local`.
* **phpMyAdmin** non è esposto su Ingress pubblico: per accedervi in sicurezza dalla rete amministrativa usa:
  ```bash
  microk8s kubectl port-forward -n nexus svc/phpmyadmin 8080:80
  ```
  e apri `http://127.0.0.1:8080`.

### 6. Aggiornamento (upgrade) dell'applicazione
```bash
docker build -f backend/Dockerfile -t localhost:32000/nexus-backend:v2 .
docker push localhost:32000/nexus-backend:v2
microk8s kubectl set image deployment/nexus-web \
  db-migrate-and-seed=localhost:32000/nexus-backend:v2 \
  nexus-web=localhost:32000/nexus-backend:v2 -n nexus
microk8s kubectl rollout status deployment/nexus-web -n nexus
```

---

## 📁 Struttura del Progetto

```text
IT_Asset_Manager/
├── .github/workflows/ci.yml   # Pipeline CI (Ruff lint, Pytest + MySQL, Docker build)
├── backend/
│   ├── app.py                 # Entry point Flask e configurazione estensioni
│   ├── database.py            # Istanza SQLAlchemy
│   ├── extensions.py          # Configurazione Flask-Limiter
│   ├── models.py              # Modelli User, RefreshToken, Asset, Notification, ActivationToken, AuditLog
│   ├── routes.py              # Endpoint REST API
│   ├── security.py            # JWT blocklist, Argon2id, policy password, RBAC
│   ├── seed.py                # Utenti iniziali (admin, mario)
│   ├── test_api.py            # Suite test funzionali e sicurezza API
│   ├── migrations/            # Migrazioni Alembic
│   ├── requirements.txt       # Dipendenze di produzione
│   ├── requirements-dev.txt   # Dipendenze di test e lint
│   └── Dockerfile             # Build multi-stage (dev / prod)
├── frontend/
│   ├── js/main.js             # Logica client
│   └── templates/pagina_iniziale.html
├── k8s/                       # Manifest Kubernetes per MicroK8s
├── n8n/                       # Workflow n8n e guida importazione/test
├── scripts/                   # Script verificati di backup e ripristino MySQL
├── docs/
│   ├── API_DOCUMENTATIONS.md  # Specifica completa delle API REST
│   ├── BACKUP_RESTORE.md      # Guida backup e ripristino MySQL
    ├── CLOUD_ARCHITETCURE.md  # Guida al deploy su Cloude (AWS)
│   └── requests.http          # Collezione chiamate API (VSCode REST Client)
├── .dockerignore
├── .env.example
├── .gitignore
└── docker-compose.yaml
```

---
*Progetto sviluppato per lo stage formativo presso NSE (New Solution Enterprise)*