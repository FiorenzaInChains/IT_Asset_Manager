# 📚 API Documentation - Nexus (IT Asset Manager)

Questo documento descrive in modo esaustivo le API REST del backend di **Nexus**, la piattaforma aziendale per il censimento, l'assegnazione, la manutenzione e la tracciabilità del ciclo di vita dei dispositivi IT.

Il Blueprint Flask (`api_bp`) è registrato **senza prefisso** (`/login`, `/users`, `/assets`, `/notifications`, `/audit-logs`, `/auth/...`, `/health`, `/privacy`).
> **Nota sulle pagine web**: `GET /login` serve la dashboard HTML (`pagina_iniziale.html`), `GET /privacy` serve l'informativa GDPR, mentre `POST /login` è l'endpoint REST API di autenticazione.

---

## 🔐 Autenticazione, Trasporto Token e Sicurezza

Nexus supporta una **modalità di autenticazione ibrida** (`JWT_TOKEN_LOCATION = ['cookies', 'headers']`):

1. **Browser Web (`main.js`) — Cookie `HttpOnly` + CSRF**:
   - Al login con `"use_cookies": true`, il server imposta due cookie **`HttpOnly`** con policy **`SameSite=Lax`** (`access_token_cookie` e `refresh_token_cookie`), abilitando anche il flag **`Secure`** su HTTPS (`JWT_COOKIE_SECURE=true` in Kubernetes).
   - I token JWT **non** vengono mai esposti nel JSON né salvati in `localStorage` (protezione completa da furti di token tramite XSS).
   - Sulle chiamate mutative (`POST`, `PUT`, `PATCH`, `DELETE`) il client invia il token anti-CSRF nell'header **`X-CSRF-TOKEN`**, letto dal cookie non-HttpOnly associato (`csrf_access_token` o `csrf_refresh_token`).
2. **Automazioni, Script e CI (`n8n`, `requests.http`, `pytest`) — Header Bearer**:
   - Negli accessi via API/token standard, il client invia l'header HTTP:
     ```http
     Authorization: Bearer <access_token>
     ```

### Durata, Revoca e Policy Password
- **`access_token`**: durata di **15 minuti**.
- **`refresh_token`**: durata di **7 giorni**, tracciato su database (`refresh_tokens` con hash SHA-256 e `jti` univoco), soggetto a **Refresh Token Rotation** ad ogni rinnovo.
- **Revoca istantanea via `token_version`**: il contatore `User.token_version` (presente nel claim `tv` del JWT) viene incrementato ad ogni cambio password, reset, disattivazione, logout o anonimizzazione GDPR, invalidando all'istante tutte le sessioni precedenti.
- **Primo accesso obbligatorio (`must_change_password`)**: se `true` (es. `admin/admin` iniziale), tutte le rotte protette rispondono `403 Forbidden` finché non viene invocato `POST /auth/change-password`.
- **Robustezza password** (su `/auth/activate` e `/auth/change-password`): minimo **10 caratteri**, almeno **1 maiuscola**, **1 minuscola**, **1 numero** e **1 simbolo speciale**.
- **Rate Limiting mirato (`Flask-Limiter` con storage Redis)**:
  - `POST /login`: max `5 per minute`
  - `POST /auth/forgot-password`: max `5 per minute`
  - `POST /auth/activate`: max `10 per minute`
  - `POST /auth/change-password`: max `10 per minute`
  - `POST /auth/refresh`: max `20 per minute`

---

## 1. Autenticazione e Sessioni

### `POST /login` *(pubblico)*
Autentica l'utente tramite credenziali verificate con **Argon2id**.

- **Body JSON (standard Bearer / API)**:
  ```json
  {
    "username": "admin",
    "password": "admin"
  }
  ```
- **Body JSON (modalità Browser con cookie HttpOnly)**:
  ```json
  {
    "username": "admin",
    "password": "admin",
    "use_cookies": true
  }
  ```
- **Risposta `200 OK` (con `use_cookies: true`)**:
  Imposta i cookie `Set-Cookie: access_token_cookie=...; HttpOnly; SameSite=Lax`, `refresh_token_cookie=...`, `csrf_access_token=...`, `csrf_refresh_token=...` e restituisce:
  ```json
  {
    "message": "Login effettuato",
    "auth_mode": "cookies",
    "username": "admin",
    "full_name": "Amministratore",
    "role": "admin",
    "must_change_password": true
  }
  ```
- **Risposta `200 OK` (standard API senza cookie)**:
  ```json
  {
    "message": "Login effettuato",
    "access_token": "<jwt_access>",
    "refresh_token": "<jwt_refresh>",
    "username": "admin",
    "full_name": "Amministratore",
    "role": "admin",
    "must_change_password": true
  }
  ```
- **Errori**:
  - `400`: username o password mancanti.
  - `401`: credenziali non valide (stesso messaggio sia per utente inesistente sia per password errata, anti-enumerazione).
  - `403`: account non attivo o disattivato.
- **Audit**: `LOGIN`.

---

### `GET /auth/me` *(utente autenticato)*
Restituisce i dati anagrafici e il ruolo dell'utente collegato (utile al ricaricamento della pagina quando i token risiedono in cookie `HttpOnly`).

- **Header / Cookie**: cookie di sessione oppure `Authorization: Bearer <access_token>`
- **Risposta `200 OK`**:
  ```json
  {
    "id": 2,
    "username": "mario",
    "full_name": "Mario Rossi",
    "role": "dipendente",
    "must_change_password": false
  }
  ```
- **Errori**: `401` (non autenticato o utente disattivato).

---

### `POST /auth/forgot-password` *(pubblico)*
Permette a chi ha smarrito la password di inviare una segnalazione di recupero all'Admin.

- **Body JSON**:
  ```json
  {
    "username": "mario",
    "reason": "Ho smarrito la password di accesso"
  }
  ```
  *(Nota: il campo `username` accetta sia lo username sia l'email aziendale.)*
- **Risposta `200 OK`**:
  ```json
  {
    "message": "Richiesta inviata. Se l'utenza esiste, l'amministratore gestirà il reset."
  }
  ```
  *(La risposta è identica sia se l'utente esiste sia se non esiste, a tutela della privacy contro attacchi di enumerazione account.)*
- **Comportamento**: se l'utente esiste (e non è già stato anonimizzato GDPR), apre una notifica ad alta priorità `"Recupero Password"` per l'Admin e registra `FORGOT_PASSWORD_REQUEST` nell'Audit Log.

---

### `POST /auth/activate` *(pubblico)*
Attiva l'account impostando la propria password personale tramite il codice monouso fornito dall'amministratore.

- **Body JSON**:
  ```json
  {
    "username": "l.bianchi",
    "code": "A1B2C3-D4E5",
    "password": "NuovaPassword!2026"
  }
  ```
- **Risposta `200 OK`**: `{"message": "Account attivato con successo! Ora puoi fare il login."}`
- **Errori**: `400` (dati mancanti, password debole, codice errato/scaduto/usato), `404` (utente inesistente).
- **Audit**: `ACTIVATE_ACCOUNT`.

---

### `POST /auth/change-password` *(utente autenticato)*
Aggiorna la password dell'utente loggato, rimuove l'obbligo `must_change_password`, revoca tutti i token precedenti ed emette una nuova sessione sbloccata.

- **Header / Cookie**: cookie + `X-CSRF-TOKEN` oppure `Authorization: Bearer <access_token>`
- **Body JSON**:
  ```json
  {
    "current_password": "admin",
    "new_password": "AdminSicura!2026",
    "use_cookies": true
  }
  ```
- **Risposta `200 OK`**:
  - In modalità cookie: aggiorna i cookie `HttpOnly` e restituisce `{"message": "Password aggiornata con successo.", "auth_mode": "cookies", "must_change_password": false}`.
  - In modalità Bearer: restituisce la nuova coppia `"access_token"` e `"refresh_token"`.
- **Errori**: `400` (dati mancanti, password debole o identica alla precedente), `401` (password attuale errata).
- **Audit**: `CHANGE_PASSWORD`.

---

### `POST /auth/refresh` *(richiede sessione di refresh)*
Applica la **Refresh Token Rotation**: il vecchio refresh token viene revocato sul database e ne viene emessa una nuova coppia.

- **Header / Cookie**: cookie `refresh_token_cookie` + `X-CSRF-TOKEN` oppure `Authorization: Bearer <refresh_token>`
- **Risposta `200 OK`**: nuova sessione valida (in cookie o nel body JSON).
- **Errori**: `401` (token revocato, scaduto o non valido).
- **Audit**: `REFRESH_TOKEN`.

---

### `POST /auth/logout` *(utente autenticato)*
Esegue il logout lato server: revoca i refresh token su DB, incrementa `token_version` ed elimina i cookie nel browser (`unset_jwt_cookies`).

- **Risposta `200 OK`**: `{"message": "Logout effettuato con successo."}`
- **Audit**: `LOGOUT`.

---

## 2. Gestione Utenti e Conformità GDPR *(solo `admin`)*

### `GET /users`
Restituisce la lista degli utenti con il conteggio dei dispositivi assegnati e l'eventuale data di cancellazione GDPR (senza mai esporre le password).

- **Query params opzionali**:
  - `q`: ricerca testuale su username, nome, email
  - `role`: `admin` | `dipendente`
  - `is_active`: `true` | `false`
  - `page`, `per_page` *(max 100)*: paginazione
- **Risposta `200 OK`**:
  ```json
  [
    {
      "id": 2,
      "username": "mario",
      "full_name": "Mario Rossi",
      "email": "mario.rossi@azienda.com",
      "role": "dipendente",
      "is_active": true,
      "must_change_password": false,
      "gdpr_erased_at": null,
      "devices_count": 3
    }
  ]
  ```

---

### `POST /users`
Crea un nuovo utente (inattivo e senza password) e genera un codice di attivazione valido 2 giorni (salvato solo come hash SHA-256).

- **Body JSON**:
  ```json
  {
    "username": "l.bianchi",
    "full_name": "Luca Bianchi",
    "email": "l.bianchi@azienda.com",
    "role": "dipendente"
  }
  ```
- **Risposta `201 Created`**: `{"id": 3, "activation_code": "A1B2C3-D4E5", "message": "..."}`
- **Audit**: `CREATE_USER`.

---

### `GET /users/<id>/assets`
Restituisce l'elenco dei dispositivi assegnati allo specifico utente `<id>`.

---

### `POST /users/<id>/reset`
L'Admin forza il reset della password di un utente: revoca istantaneamente tutti i token attivi, imposta `is_active: false` e genera un nuovo codice di attivazione monouso.

- **Errori**: `400` (utente già anonimizzato GDPR), `404` (utente non trovato).
- **Audit**: `RESET_PASSWORD`.

---

### `PATCH /users/<id>/deactivate` e `DELETE /users/<id>`
Disattivazione logica dell'utente (`is_active: false`). Se l'utente ha beni assegnati, risponde `409 Conflict` finché non si passa:
- `{"reassign_to": "<username>"}` *(oppure `"reassign_to_user_id": <id>`)*, oppure
- `{"unassign_assets": true}` *(rientro in magazzino)*.
- **Audit**: `DEACTIVATE_USER` + `REASSIGN_ASSET`/`UNASSIGN_ASSET`.

---

### `GET /users/me/gdpr-export` *(dipendente)* e `GET /users/<id>/gdpr-export` *(solo admin)*
Esercizio del **Diritto di accesso e portabilità (Art. 15 e 20 GDPR)**. Esporta l'anagrafica, i dispositivi assegnati, le notifiche aperte e gli eventi di audit collegati all'utente.

- **Query param opzionale**: `format=json` (default) oppure `format=pdf` (download documento formattato).
- **Risposta `200 OK` (JSON)**:
  ```json
  {
    "exported_at": "2026-12-02T15:00:00",
    "profile": {
      "id": 2,
      "username": "mario",
      "full_name": "Mario Rossi",
      "email": "mario.rossi@azienda.com",
      "role": "dipendente",
      "is_active": true,
      "created_at": "2026-11-26T10:00:00",
      "must_change_password": false,
      "gdpr_erased_at": null
    },
    "assigned_assets": [ ... ],
    "notifications_created": [ ... ],
    "audit_logs": [ ... ]
  }
  ```
- **Audit**: `GDPR_EXPORT`.

---

### `DELETE /users/<id>/gdpr-erase` *(solo `admin`)*
Esercizio del **Diritto alla cancellazione / Diritto all'oblio (Art. 17 GDPR)** durante la fase di offboarding:
1. Verifica che i beni siano stati restituiti o riassegnati (`409 Conflict` se l'utente ha ancora dispositivi senza `reassign_to` o `unassign_assets: true`).
2. Sostituisce irreversibilmente i dati personali: `username` → `deleted_user_<id>`, `email` → `deleted_<id>@anonymized.local`, `full_name` → `"Utente Rimosso"`.
3. Revoca tutti i token, svuota la password, anonimizza il testo delle notifiche personali, imposta `gdpr_erased_at` e preserva l'integrità referenziale e l'immutabilità dello storico `AuditLog`.
- **Risposta `200 OK`**:
  ```json
  {
    "message": "Dati personali utente anonimizzati secondo il GDPR (deleted_user_3).",
    "anonymized_username": "deleted_user_3",
    "reassigned_assets_count": 0
  }
  ```
- **Errori**: `400` (admin su sé stesso o utente già anonimizzato), `404` (utente non trovato), `409` (dispositivi ancora assegnati).
- **Audit**: `GDPR_ERASE`.

---

## 3. Gestione Dispositivi (`Assets`)

### Formato standard di un Asset
```json
{
  "id": 10,
  "asset_tag": "ASSET-1A2B3C4D",
  "name": "Notebook Ufficio",
  "asset_type": "Notebook",
  "brand": "Dell",
  "model": "Latitude 5440",
  "serial_number": "SN-DELL-5440",
  "serial_missing": false,
  "warranty_until": "2027-12-31",
  "status": "In uso",
  "assigned_user_id": 2,
  "assigned_to": "mario",
  "created_at": "2026-11-26T10:15:30",
  "updated_at": "2026-11-26T10:15:30"
}
```
> **Regola seriale mancante**: se il seriale non è noto, `serial_number` vale **`null`**, `serial_missing` vale **`true`** e `status` è impostato automaticamente su **`"Da verificare"`**.

---

### `GET /assets` *(utente autenticato)*
L'Admin visualizza l'intero inventario; il dipendente visualizza esclusivamente i propri dispositivi in carico.

- **Query params opzionali (filtri e ricerca)**:
  - `q`: ricerca libera (nome, modello, marca, seriale, tag, assegnatario)
  - `asset_type` *(o `category`)*: filtro categoria
  - `model`: filtro parziale modello
  - `serial_number`: filtro parziale seriale
  - `status`: filtro stato (`In uso`, `In magazzino`, `In riparazione`, `Dismesso`, `Da verificare`)
  - `warranty`: `valid` (in garanzia), `expired` (scaduta), `none` (non indicata)
  - `serial_missing`: `true` | `false`
  - `assigned_to`, `assigned_user_id` *(solo Admin)*
  - `page`, `per_page` *(max 100)*: attiva la risposta paginata `{ items, page, per_page, total, pages }`

---

### `GET /assets/<id>` *(utente autenticato)*
Restituisce il dettaglio del dispositivo (solo se Admin o assegnatario del bene).

---

### `POST /assets` *(utente autenticato)*
Censisce un nuovo dispositivo.

- **Body JSON**:
  ```json
  {
    "name": "Monitor Ufficio",
    "asset_type": "Monitor",
    "brand": "Dell",
    "model": "U2723QE",
    "serial_number": "SN-MONITOR-001",
    "serial_missing": false,
    "warranty_until": "2028-06-30",
    "status": "In uso"
  }
  ```
  - `name`, `asset_type`, `model` sono obbligatori.
  - Per il dipendente: il bene viene associato automaticamente a sé stesso; il campo `warranty_until` può essere impostato **solo dall'Admin** (altrimenti `403 Forbidden`).
  - Se `serial_missing: true` o seriale vuoto: viene registrato con `status: "Da verificare"` e apre automaticamente una notifica `"Seriale Mancante"` per l'Admin.
- **Audit**: `CREATE_ASSET`.

---

### `PUT /assets/<id>` *(utente autenticato)*
Modifica i dati di un dispositivo (Admin su tutti; dipendente solo sui propri).

- **Funzionalità avanzate**:
  - **Riassegnazione**: consentita solo all'Admin (altrimenti `403`).
  - **Garanzia (`warranty_until`)**: modificabile solo dall'Admin (altrimenti `403`).
  - **Segnalazione fine utilizzo (`stopped_using: true`)**: se inviato dal dipendente, apre automaticamente una notifica `"Cessato Utilizzo"` per l'Admin (senza duplicati).
  - **Risoluzione automatica seriale**: se l'Admin inserisce un seriale valido su un bene `"Da verificare"`, la notifica aperta associata viene chiusa automaticamente.
- **Audit**: `UPDATE_ASSET` o `REASSIGN_ASSET`.

---

### `DELETE /assets/<id>` *(solo `admin`)*
Elimina definitivamente il bene, rimuove le notifiche collegate e salva lo snapshot completo prima della cancellazione nell'Audit Log.

- **Audit**: `DELETE_ASSET`.

---

## 4. Richieste e Notifiche

### `GET /notifications` *(solo `admin`)*
Restituisce l'elenco delle notifiche ordinate dalla più recente.

- **Query param opzionale**: `?status=aperta` oppure `risolta` / `approvata` / `rifiutata`.
- **Risposta `200 OK`**: array di oggetti notifica (`id`, `type`, `message`, `priority`, `asset_id`, `status`, `asset_name`, `created_by`, `created_at`, ecc.).

---

### `POST /notifications` *(qualsiasi utente autenticato)*
Consente ai dipendenti di inoltrare richieste formali al pannello dell'amministratore.

- **Tipologie ammesse (whitelist lato server)**:
  - `"Cambio Credenziali"` (priorità alta)
  - `"Richiesta Dispositivo"` (priorità normale)
  - `"Richiesta Riparazione"` (richiede obbligatoriamente `asset_id` di un bene assegnato al dipendente)
- **Body JSON (esempio riparazione)**:
  ```json
  {
    "type": "Richiesta Riparazione",
    "asset_id": 10,
    "message": "Il monitor non si accende più dopo uno sbalzo di tensione"
  }
  ```
- **Risposta `201 Created`**: `{"id": 8, "message": "Richiesta inviata all'amministratore.", "notification": {...}}`
- **Audit**: `CREATE_NOTIFICATION`.

---

### `PUT /notifications/<id>/resolve` *(solo `admin`)*
Gestisce e chiude una notifica aperta.

- **Body JSON opzionale**:
  ```json
  {
    "action": "approvata",
    "serial_number": "SN-NEW-123456"
  }
  ```
- **Automazioni in base all'esito**:
  - Se notifica di **Seriale Mancante** e viene passato `serial_number`: aggiorna l'asset impostando il seriale, `serial_missing: false` e stato `"In uso"`.
  - Se notifica di **Cessato Utilizzo** e `action == "approvata"`: sgancia l'asset dall'utente e lo sposta in `"In magazzino"`.
  - Se notifica di **Richiesta Riparazione** e `action == "approvata"`: imposta lo stato dell'asset su `"In riparazione"`.
- **Risposta `200 OK`**: `{"message": "Notifica risolta", "status": "approvata"}` *(o `"rifiutata"` / `"risolta"`)*
- **Errori**: `400` (notifica già gestita o `action` non valida), `404` (notifica non trovata), `409` (seriale già presente su un altro dispositivo).
- **Audit**: `RESOLVE_NOTIFICATION` (più eventuale `UPDATE_ASSET` / `UNASSIGN_ASSET`).

---

## 5. Audit Log e Tracciabilità *(solo `admin`)*

### `GET /audit-logs`
Registro immutabile (protetto a livello ORM contro modifiche o cancellazioni HTTP) di tutte le azioni sensibili eseguite nel sistema.

- **Minimizzazione GDPR**: i dettagli JSON (`before` e `details`) vengono filtrati tramite `AuditLog.redact_pii()`, oscurando credenziali e dati personali superflui.
- **Query params opzionali**:
  - `action`: es. `LOGIN`, `CREATE_ASSET`, `UPDATE_ASSET`, `REASSIGN_ASSET`, `DELETE_ASSET`, `RESET_PASSWORD`, `DEACTIVATE_USER`, `GDPR_EXPORT`, `GDPR_ERASE`, ecc.
  - `entity_type`: `User` | `Asset` | `Notification`
  - `actor`: filtro parziale sullo username
  - `page`, `per_page` *(max 100)*: paginazione (senza parametri restituisce gli ultimi 100 record)

### Comando CLI di Retention: `flask purge-audit-logs`
Ai sensi dell'Art. 5(1)(e) GDPR, i log oltre la retention (configurabile tramite `AUDIT_RETENTION_DAYS`, predefinito `365` giorni) vengono rimossi tramite comando da riga di comando/CronJob:
```bash
docker compose exec web flask purge-audit-logs
# Opzionale: specificare un intervallo personalizzato
docker compose exec web flask purge-audit-logs --days 180
```

---

## 6. Importazione ed Esportazione *(solo `admin`)*

### `POST /assets/import`
Importazione massiva di dispositivi tramite `multipart/form-data` (`.xlsx`, `.csv`, `.ods`, max **5 MB**).

- **Modalità simulazione preventiva (`?dry_run=true`)**:
  Analizza il file ed elenca gli errori (campi mancanti, stati errati, seriali duplicati, utenti inesistenti) restituendo il report senza scrivere nel DB:
  ```json
  {
    "dry_run": true,
    "totale_righe": 50,
    "righe_valide": 48,
    "errori_count": 2,
    "errori": [
      "Riga 12 saltata (stato non valido: 'Sconosciuto').",
      "Riga 34: utente assegnatario 'g.verdi' non esiste o non è attivo."
    ]
  }
  ```
- **Modalità effettiva (senza `dry_run`)**:
  Importa le righe valide, crea le notifiche per i beni privi di seriale e registra `IMPORT_ASSETS` nell'Audit Log.

---

### `GET /assets/export?format=xlsx|csv|ods|pdf`
Scarica l'intero inventario nel formato specificato (default `.xlsx`; `.csv` con codifica `utf-8-sig`; `.pdf` con layout ReportLab).
- **Audit**: `EXPORT_ASSETS`.

---

## 7. Servizi di Sistema e Informative

### `GET /health` *(pubblico)*
Endpoint per probe di Kubernetes (`readinessProbe` e `livenessProbe`) e container Docker. Esegue `SELECT 1` su MySQL.
- **Risposta `200 OK`**: `{"status": "ok", "database": "connected"}`
- **Risposta `503 Service Unavailable`**: `{"status": "error", "database": "<dettaglio>"}`

---

### `GET /privacy` *(pubblico)*
Restituisce la pagina web HTML dell'**Informativa Privacy aziendale (Art. 13-14 GDPR)**, descrivendo finalità, base giuridica contrattuale, uso esclusivo di cookie tecnici `HttpOnly` ed esercizio dei diritti.

---

## 📌 Guida Rapida di Integrazione Frontend (`main.js`)

1. **Gestione Sessione senza token in JavaScript**:
   - `localStorage` contiene esclusivamente l'oggetto `nexus_user` (per l'UI). Nessun JWT viene salvato nel browser.
   - Per le richieste `POST`/`PUT`/`PATCH`/`DELETE`, `apiFetch` estrae il valore dal cookie `csrf_access_token` (o `csrf_refresh_token` per il refresh) e lo inietta nell'header `X-CSRF-TOKEN` con `credentials: 'same-origin'`.
2. **Controllo primo accesso**:
   - Se `user.must_change_password === true`, l'utente viene instradato a `#cambio-password` fino al completamento di `POST /auth/change-password` (con `"use_cookies": true`).
3. **Gestione Notifiche e Permessi**:
   - I dipendenti possono inviare richieste con `POST /notifications` (es. `Richiesta Riparazione` selezionando un proprio dispositivo).
   - `GET /notifications` e la gestione delle approvazioni sono riservate esclusivamente agli `admin`.
4. **Diritti GDPR integrati**:
   - Dipendente: pulsante *"Esporta i miei dati"* (`GET /users/me/gdpr-export`).
   - Admin: pulsante *"Anonimizza GDPR"* (`DELETE /users/<id>/gdpr-erase`) per gli utenti disattivati dopo la riconsegna dei beni.
   - Login / Footer: link consultabile verso la rotta pubblica `/privacy`.