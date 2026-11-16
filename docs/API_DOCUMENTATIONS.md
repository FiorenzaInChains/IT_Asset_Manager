# 📚 API Documentation - Nexus

Questo documento descrive le API REST del backend di **Nexus**, il sistema che gestisce l'inventario dei dispositivi aziendali.
Le rotte sono raggruppate in un **Blueprint** Flask (`api_bp`). Se viene registrato con `url_prefix='/api'`, tutti i percorsi iniziano con `/api`.

Ci sono due ruoli:
- **Admin**: vede e gestisce tutto.
- **Dipendente**: vede e modifica solo i dispositivi a lui assegnati.

# LE API (13)
Le rotte protette vogliono l'header: `Authorization: Bearer <access_token>`

## 1. Autenticazione e utenti

**`POST /login`**, accessibile a tutti
- **Riceve:** `username`, `password`.
- **Comportamento:** Controlla la password con Argon2 e verifica che l'account sia attivo. Restituisce un **token JWT** che contiene l'ID dell'utente e il suo `role`.
- **Errori:** 400 (dati mancanti), 401 (credenziali errate - stesso messaggio se l'utente non esiste, così non si capisce quali username sono validi), 403 (account non attivo).
- **Audit:** `LOGIN`.

**`GET /users`**, solo admin
- **Restituisce:** la lista degli utenti (senza password).
- **Nota:** `devices_count` per ora vale sempre 0 (è un segnaposto).

**`POST /users`**, solo admin
- **Riceve:** `username`, `email`, `full_name`, `role` (facoltativo, predefinito `dipendente`).
- **Comportamento:** Crea l'utente non attivo e senza password. Genera un codice di attivazione (es. `A1B2C3-D4E5`) che:
  - viene mostrato **una sola volta** all'admin;
  - nel database viene salvato solo come **hash SHA-256**;
  - scade dopo 2 giorni.
- **Motivo:** l'admin non conosce mai la password finale del dipendente.
- **Errori:** 400 (dati mancanti), 409 (username o email già usati).
- **Audit:** `CREATE_USER`.

**`POST /users/<id>/reset`**, solo admin
- **Comportamento:** Resetta la password di un utente. Imposta `is_active = False`, svuota l'hash, aggiorna `password_changed_at` (revocando tutti i token JWT attivi) ed elimina i vecchi codici di attivazione pendenti.
- **Restituisce:** un nuovo codice di attivazione (visibile solo ora all'Admin).
- **Errori:** 404 (utente non trovato).
- **Audit:** `RESET_PASSWORD`.

**`POST /auth/activate`**, accessibile a tutti (serve il codice)
- **Riceve:** `username`, `code`, `password`.
- **Comportamento:** Fa l'hash del codice e lo cerca nel database, poi controlla con `is_valid()` che non sia scaduto o già usato. Salva la password (hash Argon2), attiva l'account e invalida il codice (`mark_as_used()`).
- **Errori:** 400 (dati mancanti, account già attivo, codice errato/scaduto), 404 (utente non trovato).
- **Audit:** `ACTIVATE_ACCOUNT`.

## 2. Dispositivi (asset)

**`GET /assets`**, utente loggato
- L'admin vede **tutti** i dispositivi, il dipendente solo quelli con `assigned_to` uguale al suo username.

**`POST /assets`**, utente loggato
- **Riceve:** `name`, `asset_type`, `model` (obbligatori), `serial_number`, `serial_missing`, `status`, `assigned_to`.
- L'admin può assegnare il dispositivo a chiunque. Per il dipendente viene assegnato sempre a sé stesso.
- Se il seriale manca: lo stato diventa `"Da verificare"` e viene creata una notifica "Seriale Mancante" con priorità alta.
- Se il seriale c'è ma esiste già: errore 409.
- **Audit:** `CREATE_ASSET`.

**`PUT /assets/<id>`**, utente loggato (admin su tutti, dipendente solo sui suoi)
- Aggiorna nome, tipo, modello, seriale e stato.
- Se manca il seriale, lo stato torna `"Da verificare"`.
- Se **l'admin** inserisce il seriale, la notifica aperta di quel dispositivo viene **risolta automaticamente**.
- **Errori:** 404 (non trovato), 403 (non è tuo).
- **Audit:** `UPDATE_ASSET`.

## 3. Notifiche

**`GET /notifications`**, solo admin: tutte le notifiche, dalla più recente.

**`PUT /notifications/<id>/resolve`**, solo admin: chiude a mano una notifica. Errore 404 se non esiste.
- **Audit:** `RESOLVE_NOTIFICATION`.

## 4. Audit log

**`GET /audit-logs`**, solo admin
- Le ultime 100 operazioni: chi (`actor`, o "Sistema"), cosa (`action`), su quale elemento, quando e i dettagli in JSON.
- Serve a sapere sempre chi ha fatto cosa e quando.

## 5. Import / Export

**`POST /assets/import`**, solo admin
- **Riceve:** un file `.xlsx`, `.csv` o `.ods` (campo `file`).
- Le colonne vengono lette per posizione: Nome, Categoria, Modello, Seriale, Stato, Assegnatario.
- Valori predefiniti: stato `"In uso"`, assegnatario `"admin"`. Senza seriale: `"Da verificare"`.
- Salta le righe incomplete e i seriali duplicati e li restituisce nella lista `errori`.
- Se qualcosa va storto annulla tutto (`rollback`) e risponde 500.
- **Audit:** `IMPORT_ASSETS`.

**`GET /assets/export?format=xlsx|csv|ods|pdf`**, solo admin
- Scarica l'inventario nel formato scelto (predefinito: `xlsx`).
- **PDF:** titolo "Nexus - Inventario Dispositivi", intestazione viola `#9B72CF`, formato A4.
- **CSV:** in `utf-8-sig`, così Excel mostra bene le lettere accentate.
- **Audit:** `EXPORT_ASSETS`.