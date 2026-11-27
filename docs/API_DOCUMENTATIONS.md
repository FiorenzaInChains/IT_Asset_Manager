# 📚 API Documentation - Nexus (IT Asset Manager)

Questo documento descrive le API REST del backend di **Nexus**, il sistema che gestisce il censimento, l'assegnazione e la tracciabilità dei dispositivi aziendali.

Il Blueprint Flask (`api_bp`) è registrato **senza prefisso** (`/login`, `/users`, `/assets`, `/notifications`, `/audit-logs`, `/auth/...`).
> Nota: `GET /login` serve la pagina web HTML (`pagina_iniziale.html`), mentre `POST /login` è l'endpoint REST API.

---

## Autenticazione, Ruoli e Sicurezza

- **Ruoli**:
  - `admin`: vede e gestisce utenti, tutti i dispositivi (inclusa eliminazione e riassegnazione), notifiche, import/export e audit log.
  - `dipendente`: vede, aggiunge e modifica **solo** i dispositivi assegnati a sé stesso. Non può eliminare, riassegnare né accedere alle rotte amministrative (`403 Forbidden`).
- **Header richiesto sulle rotte protette**:
  ```http
  Authorization: Bearer <access_token>
  ```
- **Durata e revoca dei token**:
  - `access_token`: scade dopo **15 minuti**.
  - `refresh_token`: scade dopo **7 giorni**, è salvato su database (`refresh_tokens`) e supporta **rotation** (`/auth/refresh`) e **revoca immediata** (`/auth/logout`, reset password, disattivazione utente).
- **Cambio password obbligatorio (`must_change_password`)**:
  - Se l'utente ha `must_change_password: true` (es. account iniziale `admin / admin`), `POST /login` lo segnala nella risposta e **tutte le altre rotte protette rispondono `403`** con `{"error": "...", "must_change_password": true}` finché non viene chiamato `POST /auth/change-password`.
- **Requisiti robustezza password** (su `/auth/activate` e `/auth/change-password`):
  - almeno **10 caratteri**,
  - almeno **1 lettera maiuscola**, **1 minuscola**, **1 numero** e **1 simbolo speciale**.
- **Rate Limiting**:
  - `POST /login`: max `5 per minute`
  - `POST /auth/activate`: max `10 per minute`
  - `POST /auth/change-password`: max `10 per minute`
  - `POST /auth/refresh`: max `20 per minute`

---

## 1. Autenticazione e Sessioni

### `POST /login` *(pubblico)*
Autentica l'utente e restituisce i token JWT.

- **Body JSON**:
  ```json
  {
    "username": "admin",
    "password": "admin"
  }
  ```
- **Risposta `200 OK`**:
  ```json
  {
    "message": "Login effettuato",
    "access_token": "<jwt_access>",
    "refresh_token": "<jwt_refresh>",
    "role": "admin",
    "must_change_password": true
  }
  ```
- **Errori**:
  - `400`: username o password mancanti.
  - `401`: credenziali non valide (stesso messaggio sia per utente inesistente che per password errata).
  - `403`: account disattivato / non ancora attivato.
- **Audit**: `LOGIN`.

---

### `POST /auth/activate` *(pubblico)*
Attiva un account appena creato (o resettato) usando il codice temporaneo monouso generato dall'Admin e imposta la password personale.

- **Body JSON**:
  ```json
  {
    "username": "l.bianchi",
    "code": "A1B2C3-D4E5",
    "password": "Password!Sicura1"
  }
  ```
- **Risposta `200 OK`**:
  ```json
  {
    "message": "Account attivato con successo! Ora puoi fare il login."
  }
  ```
- **Errori**:
  - `400`: dati mancanti, password non conforme ai requisiti, account già attivo, codice errato/scaduto/già usato.
  - `404`: utente non trovato.
- **Audit**: `ACTIVATE_ACCOUNT`.

---

### `POST /auth/change-password` *(utente loggato)*
Cambia la password dell'utente corrente (obbligatorio al primo accesso se `must_change_password: true`), revoca tutti i vecchi token e restituisce una nuova coppia di token già sbloccata.

- **Header**: `Authorization: Bearer <access_token>`
- **Body JSON** *(accetta `current_password` oppure `old_password`)*:
  ```json
  {
    "current_password": "admin",
    "new_password": "NuovaPassword!2026"
  }
  ```
- **Risposta `200 OK`**:
  ```json
  {
    "message": "Password aggiornata con successo.",
    "access_token": "<nuovo_jwt_access>",
    "refresh_token": "<nuovo_jwt_refresh>",
    "must_change_password": false
  }
  ```
- **Errori**:
  - `400`: dati mancanti, nuova password uguale alla precedente o non abbastanza robusta.
  - `401`: password attuale errata o token non valido.
- **Audit**: `CHANGE_PASSWORD`.

---

### `POST /auth/refresh` *(richiede `refresh_token`)*
Rinnova i token applicando **refresh token rotation** (il vecchio `refresh_token` viene immediatamente revocato e non è più riutilizzabile).

- **Header**: `Authorization: Bearer <refresh_token>`
- **Risposta `200 OK`**:
  ```json
  {
    "access_token": "<nuovo_jwt_access>",
    "refresh_token": "<nuovo_jwt_refresh>"
  }
  ```
- **Errori**: `401` (token mancante, non di tipo refresh, già usato/revocato o utente disattivato).
- **Audit**: `REFRESH_TOKEN`.

---

### `POST /auth/logout` *(utente loggato)*
Esegue il logout lato server revocando subito tutti i `refresh_token` attivi dell'utente e invalidando gli `access_token` correnti.

- **Header**: `Authorization: Bearer <access_token>` *(accetta anche `<refresh_token>`)*
- **Risposta `200 OK`**:
  ```json
  {
    "message": "Logout effettuato con successo."
  }
  ```
- **Audit**: `LOGOUT`.

---

## 2. Gestione Utenti *(solo `admin`)*

### `GET /users`
Restituisce l'elenco degli utenti (senza mai esporre `password_hash`) con il conteggio reale dei dispositivi assegnati.

- **Query params opzionali**:
  - `q`: ricerca testuale su `username`, `full_name`, `email`
  - `role`: `admin` | `dipendente`
  - `is_active`: `true` | `false`
  - `page`, `per_page` *(max 100)*: attiva la paginazione
- **Risposta `200 OK` (senza paginazione)**:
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
      "devices_count": 3
    }
  ]
  ```
- **Risposta `200 OK` (con `page` o `per_page`)**:
  ```json
  {
    "items": [ ... ],
    "page": 1,
    "per_page": 20,
    "total": 12,
    "pages": 1
  }
  ```

---

### `POST /users`
Crea un nuovo utente disattivato e senza password (`password_hash: null`), generando un codice di attivazione monouso valido **2 giorni** (mostrato solo in questa risposta, salvato come hash SHA-256).

- **Body JSON**:
  ```json
  {
    "username": "l.bianchi",
    "email": "l.bianchi@azienda.com",
    "full_name": "Luca Bianchi",
    "role": "dipendente"
  }
  ```
  *(Note: `role` è facoltativo, predefinito `"dipendente"`; valori ammessi: `"admin"`, `"dipendente"`.)*
- **Risposta `201 Created`**:
  ```json
  {
    "message": "Utente creato! Comunicagli il codice di attivazione. ATTENZIONE! Questo codice lo vedrai solo ora!",
    "id": 3,
    "activation_code": "A1B2C3-D4E5"
  }
  ```
- **Errori**: `400` (dati mancanti o ruolo non valido), `409` (username o email già in uso).
- **Audit**: `CREATE_USER`.

---

### `GET /users/<id>/assets`
Restituisce la lista di tutti i dispositivi assegnati all'utente `<id>` (per la vista dettagli utente dell'Admin).

- **Risposta `200 OK`**: array di oggetti dispositivo (stesso formato di `GET /assets`).
- **Errori**: `404` (utente non trovato).

---

### `POST /users/<id>/reset`
Azzera la password di un utente, lo disattiva (`is_active: false`), revoca istantaneamente tutte le sessioni/token attivi ed emette un nuovo codice di attivazione.

- **Risposta `200 OK`**:
  ```json
  {
    "message": "Password azzerata. Comunica il nuovo codice di attivazione all'utente.",
    "activation_code": "F9E8D7-C6B5"
  }
  ```
- **Errori**: `404` (utente non trovato).
- **Audit**: `RESET_PASSWORD` (con `before` e `details`).

---

### `PATCH /users/<id>/deactivate` e `DELETE /users/<id>`
Esegue la **disattivazione logica** di un utente (non viene mai cancellato fisicamente per preservare lo storico audit), revocandone tutti i token.
Se l'utente possiede dispositivi assegnati, è obbligatorio indicare come gestirli.

- **Body JSON** *(opzionale se l'utente ha 0 beni; obbligatorio se ne ha almeno 1)*:
  - Opzione A (riassegnazione a un altro utente attivo):
    ```json
    { "reassign_to": "mario" }
    ```
    *(in alternativa `"reassign_to_user_id": 2`)*
  - Opzione B (rientro dei beni in magazzino):
    ```json
    { "unassign_assets": true }
    ```
- **Risposta `200 OK`**:
  ```json
  {
    "message": "Utente l.bianchi disattivato con successo.",
    "reassigned_assets_count": 2
  }
  ```
- **Errori**:
  - `400`: admin che tenta di disattivare sé stesso, utente già disattivato, destinatario non valido/inattivo.
  - `404`: utente o destinatario non trovato.
  - `409`: l'utente ha beni assegnati e non è stata specificata né riassegnazione né `unassign_assets: true`.
- **Audit**: `DEACTIVATE_USER` + `REASSIGN_ASSET` / `UNASSIGN_ASSET` per ogni bene trasferito.

---

## 3. Gestione Dispositivi (`Assets`)

### Formato standard di un oggetto Asset
```json
{
  "id": 10,
  "asset_tag": "ASSET-1A2B3C4D",
  "name": "Notebook Ufficio",
  "asset_type": "Notebook",
  "brand": "Dell",
  "model": "Latitude 5440",
  "serial_number": null,
  "serial_missing": true,
  "status": "Da verificare",
  "assigned_user_id": 2,
  "assigned_to": "mario",
  "created_at": "2026-11-26T10:15:30",
  "updated_at": "2026-11-26T10:15:30"
}
```
> **Importante**: quando il seriale manca, `serial_number` vale **`null`**, `serial_missing` vale **`true`** e `status` vale **`"Da verificare"`**.

---

### `GET /assets` *(utente loggato)*
- L'Admin vede tutti i dispositivi; il dipendente vede solo quelli assegnati a sé stesso.
- **Query params opzionali (ricerca e filtri)**:
  - `q`: ricerca libera su nome, categoria, `brand`, modello, seriale, `asset_tag`, username/nome assegnatario
  - `asset_type` *(oppure `category`)*: filtro esatto categoria (es. `Notebook`)
  - `model`: filtro parziale modello
  - `serial_number` *(oppure `serial`)*: filtro parziale seriale
  - `status`: filtro esatto stato (es. `In uso`, `In magazzino`, `In riparazione`, `Dismesso`, `Da verificare`)
  - `serial_missing`: `true` | `false`
  - `assigned_to`, `assigned_user_id` *(solo Admin)*
  - `page`, `per_page` *(max 100)*: attiva la paginazione
- **Risposta `200 OK`**:
  - Senza `page`/`per_page`: array `[ {...}, {...} ]`
  - Con `page` o `per_page`: `{ "items": [...], "page": 1, "per_page": 20, "total": 45, "pages": 3 }`

---

### `GET /assets/<id>` *(utente loggato)*
Restituisce il dettaglio di un singolo dispositivo (solo se Admin o proprietario).

- **Errori**: `403` (non assegnato a te), `404` (non trovato).

---

### `POST /assets` *(utente loggato)*
Crea un nuovo dispositivo.

- **Body JSON**:
  ```json
  {
    "name": "Notebook Ufficio",
    "asset_type": "Notebook",
    "brand": "Dell",
    "model": "Latitude 5440",
    "serial_number": "SN-998877",
    "serial_missing": false,
    "status": "In uso",
    "assigned_to": "mario"
  }
  ```
  - Campi obbligatori: `name`, `asset_type`, `model`.
  - `brand` è facoltativo.
  - Per il **dipendente**, l'eventuale `assigned_to` nel body viene ignorato e il bene viene sempre assegnato a sé stesso.
  - Per l'**Admin**, può passare `assigned_to` (username) oppure `assigned_user_id` (oppure ometterli per lasciarlo in magazzino).
  - Se `serial_missing: true` oppure `serial_number` è vuoto/`null`: il dispositivo viene salvato con `status: "Da verificare"`, `serial_number: null` e apre automaticamente una notifica `"Seriale Mancante"` per l'Admin.
- **Risposta `201 Created`**: `{"message": "Dispositivo aggiunto!", "id": 10}`
- **Errori**: `400` (campi obbligatori mancanti), `404` (assegnatario non trovato), `409` (seriale duplicato).
- **Audit**: `CREATE_ASSET`.

---

### `PUT /assets/<id>` *(utente loggato)*
Aggiorna un dispositivo esistente (Admin su tutti, dipendente solo sui propri).

- **Comportamento**:
  - Campi aggiornabili: `name`, `asset_type`, `brand`, `model`, `serial_number`, `serial_missing`, `status`.
  - **Riassegnazione** (`assigned_to` / `assigned_user_id`): consentita **solo all'Admin** (se un dipendente prova a cambiare assegnatario riceve `403`). Passando valore vuoto/`null`, l'Admin sposta il bene in magazzino.
  - **Controllo duplicati**: se il seriale è già assegnato a un altro dispositivo restituisce `409 Conflict`.
  - Se il seriale viene rimosso (`serial_missing: true` o `serial_number` vuoto/`null`), lo stato torna `"Da verificare"` e viene aperta una notifica `"Seriale Mancante"` (se non già aperta).
  - Se l'Admin inserisce un seriale valido, l'eventuale notifica aperta su quel dispositivo viene **risolta automaticamente**.
- **Risposta `200 OK`**: `{"message": "Dispositivo aggiornato!"}`
- **Errori**: `400` (assegnatario disattivato), `403` (permessi negati), `404` (dispositivo o utente non trovato), `409` (seriale duplicato).
- **Audit**: `UPDATE_ASSET` oppure `REASSIGN_ASSET` (con `before_json` e `after_json`).

---

### `DELETE /assets/<id>` *(solo `admin`)*
Elimina definitivamente un dispositivo (rimuovendo anche le notifiche collegate) e conserva lo snapshot completo nell'Audit Log.

- **Risposta `200 OK`**: `{"message": "Dispositivo eliminato con successo."}`
- **Errori**: `403` (dipendente), `404` (non trovato).
- **Audit**: `DELETE_ASSET` (con `before_json`).

---

## 4. Notifiche *(solo `admin`)*

### `GET /notifications`
Restituisce tutte le notifiche dalla più recente (con spareggio per `id` decrescente).

- **Query param opzionale**: `status=aperta` oppure `status=risolta`.
- **Risposta `200 OK`**:
  ```json
  [
    {
      "id": 5,
      "type": "Seriale Mancante",
      "message": "Il dispositivo Notebook Ufficio è stato inserito senza seriale.",
      "priority": "alta",
      "asset_id": 10,
      "status": "aperta",
      "asset_name": "Notebook Ufficio",
      "created_by": "mario",
      "created_at": "2026-11-26T10:15:30",
      "resolved_at": null,
      "resolved_by": null
    }
  ]
  ```

---

### `PUT /notifications/<id>/resolve`
Chiude una notifica. Può essere chiamata senza body (chiusura semplice) oppure con un payload JSON opzionale per inserire direttamente il seriale mancante sul dispositivo associato.

- **Body JSON *(opzionale)***:
  ```json
  {
    "action": "approvata",
    "serial_number": "SN-123456"
  }
  ```
  *(Se `serial_number` è presente e `action != "rifiutata"`, aggiorna il dispositivo con il nuovo seriale, imposta `serial_missing: false` e porta lo stato da `"Da verificare"` a `"In uso"`.)*
- **Risposta `200 OK`**: `{"message": "Notifica risolta"}`
- **Errori**: `404` (notifica non trovata), `409` (seriale già presente su un altro dispositivo).
- **Audit**: `RESOLVE_NOTIFICATION` (più `UPDATE_ASSET` se viene salvato il seriale).

---

## 5. Audit Log *(solo `admin`)*

### `GET /audit-logs`
Registro di sola lettura (immutabile dalle API) di tutte le operazioni sensibili.

- **Query params opzionali**:
  - `action`: es. `LOGIN`, `CREATE_ASSET`, `UPDATE_ASSET`, `REASSIGN_ASSET`, `DELETE_ASSET`, `RESET_PASSWORD`, `DEACTIVATE_USER`, `CHANGE_PASSWORD`
  - `entity_type`: `User` | `Asset` | `Notification`
  - `actor`: filtro parziale sullo username di chi ha compiuto l'azione
  - `page`, `per_page` *(max 100)*: paginazione (senza parametri restituisce gli ultimi 100 record)
- **Risposta `200 OK` (senza paginazione)**:
  ```json
  [
    {
      "id": 42,
      "actor": "admin",
      "action": "REASSIGN_ASSET",
      "entity_type": "Asset",
      "entity_id": 10,
      "timestamp": "2026-11-26 10:20:00",
      "before": "{...}",
      "details": "{...}"
    }
  ]
  ```

---

## 6. Importazione ed Esportazione *(solo `admin`)*

### `POST /assets/import`
Importazione massiva tramite `multipart/form-data` (campo `file`, max **5 MB**, formati `.xlsx`, `.csv`, `.ods`).
- Colonne lette per posizione: `Nome, Categoria, Modello, Seriale, Stato, Assegnatario`.
- Valori predefiniti: stato `"In uso"`, assegnatario `"admin"`.
- Se manca il seriale: stato `"Da verificare"` e apertura automatica notifica `"Seriale Mancante"`.
- Salta righe incomplete e seriali duplicati (sia nel file che nel DB), elencandoli in `errori`.
- **Audit**: `IMPORT_ASSETS`.

---

### `GET /assets/export?format=xlsx|csv|ods|pdf`
Scarica l'intero inventario nel formato scelto (`xlsx` predefinito; `csv` con BOM `utf-8-sig` per Excel; `pdf` in A4).
- **Audit**: `EXPORT_ASSETS`.

---

## 7. Healthcheck *(pubblico — per Docker / Kubernetes)*

### `GET /health`
Verifica che il server Flask/Gunicorn risponda e che la connessione a MySQL sia attiva (`SELECT 1`). Utilizzato dalle `readinessProbe` e `livenessProbe` di MicroK8s.

- **Risposta `200 OK`**:
  ```json
  {
    "status": "ok",
    "database": "connected"
  }
  ```
- **Risposta `503 Service Unavailable`**:
  ```json
  {
    "status": "error",
    "database": "<dettaglio errore>"
  }

---

## 📌 Note operative per l'integrazione Frontend (`main.js` / `pagina_iniziale.html`)

Riepilogo rapido dei punti chiave da allineare lato client:

1. **Usare le API reali al posto di `localStorage`**:
   - Rimuovere i dati mockati (`nexus_shared_devices`, `nexus_dynamic_notifications`) e caricare i dispositivi con `GET /assets` e le notifiche con `GET /notifications` (usando i veri `id` numerici del DB per `PUT /assets/<id>` e `DELETE /assets/<id>`).
2. **Flusso `must_change_password` al login**:
   - `POST /login` restituisce `must_change_password`. Se è `true`, reindirizzare a `#cambio-password` e inviare `{ current_password, new_password }` a `POST /auth/change-password`, poi salvare i nuovi `access_token` e `refresh_token` restituiti.
3. **Attivazione account (`#attivazione-form`)**:
   - Collegare il submit del form a `POST /auth/activate` inviando `{ username, code, password }` (la password deve avere almeno 10 caratteri, maiuscola, minuscola, numero e simbolo).
4. **Gestione seriale mancante**:
   - Quando un dispositivo non ha seriale, l'API ora restituisce `"serial_number": null` e `"serial_missing": true` (oltre a `"status": "Da verificare"`), quindi i controlli `!d.serial_number` o `d.serial_missing` funzionano direttamente.
5. **Notifiche solo per Admin**:
   - Non chiamare `GET /notifications` quando `role === "dipendente"` (altrimenti risponde `403`).
   - La data nelle notifiche si chiama `created_at` (non `date`).
6. **Refresh token e Logout**:
   - Al click su "Esci", chiamare `POST /auth/logout` con l'`access_token` prima di svuotare `localStorage`.
   - Se una chiamata riceve `401` per token scaduto (15 minuti), chiamare `POST /auth/refresh` usando il `refresh_token` salvato al login e aggiornare entrambi i token ricevuti.
7. **Nuove funzionalità disponibili per Admin**:
   - Dettaglio dispositivo: `GET /assets/<id>`
   - Beni di un utente: `GET /users/<id>/assets`
   - Reset password utente: `POST /users/<id>/reset`
   - Disattivazione utente + riassegnazione: `PATCH /users/<id>/deactivate` (o `DELETE /users/<id>`)
   - Ricerca/filtri e paginazione: `?q=...&asset_type=...&status=...&page=1&per_page=20`
   - Tabella Audit Log: `GET /audit-logs`