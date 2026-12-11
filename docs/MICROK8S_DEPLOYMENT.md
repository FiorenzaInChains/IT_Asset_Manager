# ☸️ Guida Deploy e Collaudo MicroK8s — Nexus (Linux & Windows)

Questa guida raccoglie la procedura completa per avviare e collaudare **Nexus** su **MicroK8s (Kubernetes)** mantenendo invariati tutti i manifest nella cartella `k8s/`:
1. **Linux / Ubuntu (nativo)**
2. **Windows — Modalità A (Consigliata): WSL2 con Ubuntu**
3. **Windows — Modalità B: Installer nativo MicroK8s (Multipass VM)**
4. **Verifiche dal vivo (Zero-Downtime, Persistenza DB, CronJob GDPR e Rolling Upgrade)**

> **Regola pratica:** non tenere accesi contemporaneamente **Docker Compose** e **MicroK8s** sullo stesso PC per evitare consumo doppio di RAM e conflitti sulla porta `8080` (`phpMyAdmin`). Prima di avviare MicroK8s esegui sempre `docker compose down` *(senza `-v`, per non perdere i dati locali di Docker/n8n)*.

> **Nota operativa (Ubuntu vs Windows):**  
> L'ambiente di riferimento principale per **MicroK8s** (collaudo e demo Kubernetes) è **Linux / Ubuntu nativo**, dove `containerd`, Ingress e registry locale `localhost:32000` funzionano senza strati di virtualizzazione intermedi. Su **Windows** si consiglia di usare **Docker Compose** per lo sviluppo quotidiano; le modalità WSL2 e Multipass qui sotto restano disponibili come riferimento operativo con le relative note di configurazione rete.

---

## Architettura del Deploy in `k8s/`

Nel namespace `nexus` vengono avviati:
* **`mysql-0`** (`03-mysql-statefulset.yaml`): MySQL 8.4.13 con disco persistente (`PersistentVolumeClaim` da `5Gi`).
* **`redis`** (`07-redis.yaml`): cache in memoria condivisa per `Flask-Limiter` multi-replica.
* **`nexus-web`** (`04-web-deployment.yaml`): **`replicas: 2`** con Gunicorn WSGI (utente non-root `appuser`), probe su `GET /health`, `ProxyFix` (`TRUST_PROXY=true`), cookie `HttpOnly; Secure` (`JWT_COOKIE_SECURE=true`) e `initContainer` protetto da lock MySQL (`GET_LOCK`) per eseguire `flask db upgrade && python seed.py` senza conflitti tra i due pod.
* **`phpmyadmin`** (`05-phpmyadmin-restricted.yaml`): accessibile **solo** via `port-forward` amministrativo (nessun Ingress pubblico).
* **`nexus-ingress`** (`06-ingress-https.yaml`): Ingress HTTPS con certificato TLS (`nexus-tls`) sul dominio locale `https://nexus.local`.
* **`nexus-audit-retention`** (`08-audit-retention-cronjob.yaml`): `CronJob` eseguito ogni notte alle `03:00` con `flask purge-audit-logs` (`AUDIT_RETENTION_DAYS=365`).

> **Perché `n8n` non è presente in `k8s/`?**  
> La cartella `k8s/` pacchettizza esclusivamente il prodotto core **Nexus** (database, cache, app web, amministrazione DB ristretta e job di retention). `n8n` è un orchestratore esterno che in azienda può girare come servizio condiviso per più applicazioni, comunicando con Nexus tramite le API REST HTTPS (`Bearer` JWT) senza appesantire il cluster applicativo con volumi e segreti dedicati.

---

## 1. Procedura su Linux / Ubuntu (nativo)

### 1.1 Installazione e attivazione Addon
```bash
docker compose down

# Installa MicroK8s (se non già presente)
sudo snap install microk8s --classic
sudo usermod -a -G microk8s $USER
mkdir -p ~/.kube

# Su Ubuntu 24.04+ se 'newgrp' non è preinstallato:
sudo apt update && sudo apt install -y util-linux-extra
newgrp microk8s

# Attendi l'avvio e abilita i 4 addon necessari
microk8s status --wait-ready
microk8s enable dns hostpath-storage ingress registry
```

> **Troubleshooting su Windows/WSL2 (`dial tcp [::1]:32000: i/o timeout` durante `docker push`):**  
> Se `docker push localhost:32000/...` fallisce tentando HTTPS o IPv6 su WSL2:
> 1. In **Docker Desktop su Windows** vai su *Settings → Docker Engine* e aggiungi nel JSON:
>    `"insecure-registries": ["localhost:32000", "127.0.0.1:32000"]` (poi clicca *Apply & restart*).
> 2. Se usi il demone Docker nativo dentro Ubuntu WSL2, crea `/etc/docker/daemon.json` con lo stesso contenuto (`sudo mkdir -p /etc/docker`) e riavvia Docker (`sudo systemctl restart docker`).

### 1.2 Build e Push immagine `:v1` sul Registry locale
Dalla root del repository:
```bash
docker build -f backend/Dockerfile -t localhost:32000/nexus-backend:v1 .
docker push localhost:32000/nexus-backend:v1
```

### 1.3 Creazione Namespace, Secret reali, TLS e Apply
```bash
# 1. Namespace
microk8s kubectl apply -f k8s/00-namespace.yaml

# 2. Secret reale (escluso da Git tramite .gitignore)
cp k8s/02-secret.example.yaml k8s/02-secret.yaml
# Genera una chiave JWT sicura (>= 32 byte) con: openssl rand -hex 32
nano k8s/02-secret.yaml
microk8s kubectl apply -f k8s/02-secret.yaml

# 3. Certificato TLS self-signed di laboratorio per HTTPS
openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout tls.key -out tls.crt -subj "/CN=nexus.local/O=Nexus"
microk8s kubectl create secret tls nexus-tls --cert=tls.crt --key=tls.key -n nexus
rm -f tls.key tls.crt

# 4. Applica tutti i manifest (e riapplica 02-secret.yaml per sicurezza)
microk8s kubectl apply -f k8s/
microk8s kubectl apply -f k8s/02-secret.yaml
```

### 1.4 Configurazione DNS locale e Accesso
```bash
grep -q "nexus.local" /etc/hosts || echo "127.0.0.1 nexus.local" | sudo tee -a /etc/hosts
curl -k -i https://nexus.local/health
```
Apri nel browser **`https://nexus.local/login`** (accettando l'avviso del certificato self-signed).

---

## 2. Procedura su Windows — Modalità A (Consigliata): WSL2 con Ubuntu

### 2.1 Prerequisiti
1. Da **PowerShell (Amministratore)**:
   ```powershell
   wsl --install -d Ubuntu
   ```
2. In **Docker Desktop per Windows**, attiva l'integrazione WSL:
   * *Settings → Resources → WSL Integration → Enable integration with Ubuntu*.

### 2.2 Abilita `systemd` in Ubuntu WSL2 (obbligatorio per `snap` e MicroK8s)
Dentro il terminale **Ubuntu (WSL2)**:
```bash
sudo sh -c 'printf "[boot]\nsystemd=true\n" > /etc/wsl.conf'
```
Poi riavvia WSL2 da **PowerShell (Windows)**:
```powershell
wsl --shutdown
```
Riapri Ubuntu WSL2 e segui esattamente i passaggi **1.1, 1.2 e 1.3** della sezione Linux qui sopra!

### 2.3 Accesso dal Browser Windows (`https://nexus.local`)
1. Apri **Blocco Note su Windows come Amministratore** sul file:
   `C:\Windows\System32\drivers\etc\hosts`
2. Aggiungi in fondo:
   ```text
   127.0.0.1 nexus.local
   ```
   *(Se `https://nexus.local` non rispondesse su `127.0.0.1`, sostituisci `127.0.0.1` con l'IP stampato da `hostname -I` dentro Ubuntu WSL2.)*
3. Apri **`https://nexus.local/login`** nel browser di Windows.

---

## 3. Procedura su Windows — Modalità B: Installer Nativo (Multipass VM)

Questa modalità usa l'installer grafico ufficiale per Windows (crea una VM Linux chiamata `microk8s-vm` tramite **Multipass**).

### 3.1 Installazione e Addon
1. Scarica ed esegui l'installer Windows da `https://microk8s.io`.
2. Da **PowerShell**:
   ```powershell
   microk8s install
   microk8s status --wait-ready
   microk8s enable dns hostpath-storage ingress registry
   ```

### 3.2 Build e Push su `localhost:32000` da Windows
Su Multipass, il registry gira dentro la VM. Per fare `docker push localhost:32000/...` da Windows senza modificare gli YAML:
1. Apri una **seconda finestra PowerShell** e lascia aperto il tunnel verso il registry interno:
   ```powershell
   microk8s kubectl port-forward -n container-registry svc/registry 32000:5000
   ```
2. Nella **prima finestra PowerShell**, costruisci e carica l'immagine:
   ```powershell
   docker compose down
   docker build -f backend/Dockerfile -t localhost:32000/nexus-backend:v1 .
   docker push localhost:32000/nexus-backend:v1
   ```
3. Chiudi il tunnel del registry nella seconda finestra con `Ctrl + C`.

### 3.3 Secret, TLS, Apply e `hosts` su Windows
1. In PowerShell (e usando **Git Bash** per `openssl` se non presente nel PATH di PowerShell):
   ```powershell
   microk8s kubectl apply -f k8s/00-namespace.yaml
   Copy-Item k8s\02-secret.example.yaml k8s\02-secret.yaml
   notepad k8s\02-secret.yaml
   ```
   *(Crea il certificato TLS con `openssl` come al punto 1.3, poi esegui `microk8s kubectl apply -f k8s/` e `microk8s kubectl apply -f k8s/02-secret.yaml`.)*
2. Scopri l'IP della VM Multipass:
   ```powershell
   multipass list
   ```
3. Apri **Blocco Note come Amministratore** su `C:\Windows\System32\drivers\etc\hosts` e aggiungi `<IP_VM_MULTIPASS> nexus.local`.
4. Apri **`https://nexus.local/login`** nel browser Windows.

---

## 4. Verifiche dal Vivo, Rolling Upgrade e Manutenzione (comuni a tutti gli OS)

1. **Controllo risorse attive (`2` pod web + `redis` + `mysql-0` + `phpmyadmin` + `cronjob`):**
   ```bash
   microk8s kubectl get pods,pvc,svc,ingress,cronjob -n nexus
   ```
2. **Accesso privato a phpMyAdmin:**
   ```bash
   microk8s kubectl port-forward -n nexus svc/phpmyadmin 8080:80
   ```
   Apri `http://127.0.0.1:8080` nel browser (premi `Ctrl + C` nel terminale quando hai finito).
3. **Test Zero-Downtime (caduta di un pod web):**
   Elimina uno dei due pod `nexus-web-...` e verifica subito `/health`:
   ```bash
   microk8s kubectl delete pod NOME_POD_NEXUS_WEB -n nexus --wait=false
   curl -k -i https://nexus.local/health
   ```
   *(Risponde subito `200 OK` grazie alla seconda replica attiva mentre Kubernetes ricrea la prima.)*
4. **Test Persistenza Database (caduta di `mysql-0`):**
   ```bash
   microk8s kubectl delete pod mysql-0 -n nexus
   ```
   Attendi ~20-30 secondi che `mysql-0` torni `1/1 Running`: i dati restano intatti grazie al PVC da `5Gi`.
5. **Test manuale del CronJob di Retention GDPR (`flask purge-audit-logs`):**
   ```bash
   microk8s kubectl create job --from=cronjob/nexus-audit-retention test-retention -n nexus
   microk8s kubectl logs -n nexus job/test-retention
   microk8s kubectl delete job test-retention -n nexus
   ```
6. **Aggiornamento dell'applicazione (Rolling Upgrade `:v1` → `:v2`):**
   ```bash
   docker build -f backend/Dockerfile -t localhost:32000/nexus-backend:v2 .
   docker push localhost:32000/nexus-backend:v2
   microk8s kubectl set image deployment/nexus-web db-migrate-and-seed=localhost:32000/nexus-backend:v2 nexus-web=localhost:32000/nexus-backend:v2 -n nexus
   microk8s kubectl rollout status deployment/nexus-web -n nexus
   ```
7. **Spegnimento a fine giornata (mantiene intatti dati e configurazioni):**
   ```bash
   microk8s stop
   ```