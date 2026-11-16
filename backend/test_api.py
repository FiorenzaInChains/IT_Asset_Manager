# backend/test_api.py

# Sezione 8 Specifiche PDF

import pytest
from app import app
# backend/test_api.py
#
# Test delle API di Nexus (vedi API_DOCUMENTATIONS.md)
# Eseguire con:  pytest test_api.py -v
#
# PREREQUISITI:
#  - il Blueprint e' registrato con url_prefix='/api'
#  - nel database di TEST esiste un utente admin attivo (credenziali sotto)
#  - la risposta di POST /users e POST /users/<id>/reset contiene il codice
#    di attivazione in uno di questi campi: ACTIVATION_KEYS

import io
import uuid

import pytest
from app import app

# ---------------------------------------------------------------------------
# CONFIGURAZIONE
# ---------------------------------------------------------------------------
PREFIX = "/api"
ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "admin123"          # <-- cambia con quella del DB di test
EMPLOYEE_PASSWORD = "Password!Test1"
ACTIVATION_KEYS = ("activation_code", "code", "activationCode", "codice")



# HELPER

def url(path):
    return f"{PREFIX}{path}"


def uid():
    return uuid.uuid4().hex[:8]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def get_token(client, username, password):
    resp = client.post(url("/login"), json={"username": username, "password": password})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    data = resp.get_json()
    return data.get("access_token") or data.get("token")


def extract_code(data):
    for key in ACTIVATION_KEYS:
        if data.get(key):
            return data[key]
    pytest.fail(f"Codice di attivazione non trovato nella risposta: {data}")


def create_user(client, admin_token, role=None):
    username = f"user_{uid()}"
    payload = {"username": username, "email": f"{username}@test.it", "full_name": "Utente Test"}
    if role:
        payload["role"] = role
    resp = client.post(url("/users"), json=payload, headers=auth(admin_token))
    assert resp.status_code in (200, 201), resp.get_data(as_text=True)
    data = resp.get_json()
    return username, data, extract_code(data)


def user_id(client, admin_token, username):
    users = client.get(url("/users"), headers=auth(admin_token)).get_json()
    users = users if isinstance(users, list) else next(v for v in users.values() if isinstance(v, list))
    return next(u["id"] for u in users if u["username"] == username)


def list_assets(client, token):
    data = client.get(url("/assets"), headers=auth(token)).get_json()
    return data if isinstance(data, list) else next(v for v in data.values() if isinstance(v, list))


def find_asset(client, token, serial):
    return next((a for a in list_assets(client, token) if a.get("serial_number") == serial), None)


def new_asset(**over):
    base = {"name": "Laptop Test", "asset_type": "Laptop", "model": "XPS 15",
            "serial_number": f"SN-{uid()}", "status": "In uso"}
    base.update(over)
    return base



# FIXTURES

@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


@pytest.fixture
def admin_token(client):
    return get_token(client, ADMIN_USERNAME, ADMIN_PASSWORD)


@pytest.fixture
def employee(client, admin_token):
    """Crea e attiva un dipendente. Restituisce (username, token)."""
    username, _, code = create_user(client, admin_token)
    resp = client.post(url("/auth/activate"),
                       json={"username": username, "code": code, "password": EMPLOYEE_PASSWORD})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    return username, get_token(client, username, EMPLOYEE_PASSWORD)



# 1. AUTENTICAZIONE E UTENTI

class TestLogin:
    def test_login_ok_restituisce_token(self, client):
        resp = client.post(url("/login"), json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD})
        assert resp.status_code == 200
        data = resp.get_json()
        assert data.get("access_token") or data.get("token")

    @pytest.mark.parametrize("payload", [{}, {"username": "admin"}, {"password": "x"}])
    def test_login_dati_mancanti(self, client, payload):
        assert client.post(url("/login"), json=payload).status_code == 400

    def test_login_password_errata(self, client):
        resp = client.post(url("/login"), json={"username": ADMIN_USERNAME, "password": "sbagliata"})
        assert resp.status_code == 401

    def test_login_utente_inesistente_stesso_messaggio(self, client):
        wrong_pw = client.post(url("/login"), json={"username": ADMIN_USERNAME, "password": "sbagliata"})
        no_user = client.post(url("/login"), json={"username": f"nope_{uid()}", "password": "sbagliata"})
        assert no_user.status_code == 401
        assert no_user.get_json() == wrong_pw.get_json()

    def test_login_account_non_attivo(self, client, admin_token):
        username, _, _ = create_user(client, admin_token)
        resp = client.post(url("/login"), json={"username": username, "password": "qualsiasi"})
        assert resp.status_code in (401, 403)


class TestUsers:
    def test_get_users_senza_token(self, client):
        assert client.get(url("/users")).status_code == 401

    def test_get_users_dipendente_vietato(self, client, employee):
        assert client.get(url("/users"), headers=auth(employee[1])).status_code == 403

    def test_get_users_admin_senza_password(self, client, admin_token):
        resp = client.get(url("/users"), headers=auth(admin_token))
        assert resp.status_code == 200
        text = resp.get_data(as_text=True).lower()
        assert "password" not in text or "password_hash" not in text

    def test_create_user_ok_e_codice_mostrato(self, client, admin_token):
        username, data, code = create_user(client, admin_token)
        assert code
        # il codice non deve comparire nella lista utenti
        listing = client.get(url("/users"), headers=auth(admin_token)).get_data(as_text=True)
        assert code not in listing

    def test_create_user_ruolo_predefinito_dipendente(self, client, admin_token):
        username, _, _ = create_user(client, admin_token)
        users = client.get(url("/users"), headers=auth(admin_token)).get_json()
        users = users if isinstance(users, list) else next(v for v in users.values() if isinstance(v, list))
        assert next(u for u in users if u["username"] == username)["role"] == "dipendente"

    def test_create_user_dati_mancanti(self, client, admin_token):
        resp = client.post(url("/users"), json={"username": "solo_username"}, headers=auth(admin_token))
        assert resp.status_code == 400

    def test_create_user_duplicato(self, client, admin_token):
        username, _, _ = create_user(client, admin_token)
        resp = client.post(url("/users"),
                           json={"username": username, "email": f"{uid()}@test.it", "full_name": "Dup"},
                           headers=auth(admin_token))
        assert resp.status_code == 409

    def test_create_user_dipendente_vietato(self, client, employee):
        resp = client.post(url("/users"), json={"username": "x", "email": "x@x.it", "full_name": "X"},
                           headers=auth(employee[1]))
        assert resp.status_code == 403

    def test_reset_utente_inesistente(self, client, admin_token):
        assert client.post(url("/users/999999/reset"), headers=auth(admin_token)).status_code == 404

    def test_reset_dipendente_vietato(self, client, employee):
        assert client.post(url("/users/1/reset"), headers=auth(employee[1])).status_code == 403

    def test_reset_disattiva_account_e_revoca_token(self, client, admin_token, employee):
        username, old_token = employee
        uid_ = user_id(client, admin_token, username)

        resp = client.post(url(f"/users/{uid_}/reset"), headers=auth(admin_token))
        assert resp.status_code == 200
        new_code = extract_code(resp.get_json())
        assert new_code

        # vecchio token revocato
        assert client.get(url("/assets"), headers=auth(old_token)).status_code == 401
        # vecchia password non piu' valida
        assert client.post(url("/login"), json={"username": username, "password": EMPLOYEE_PASSWORD}
                           ).status_code in (401, 403)

        # riattivazione col nuovo codice
        act = client.post(url("/auth/activate"),
                          json={"username": username, "code": new_code, "password": "NuovaPass!2"})
        assert act.status_code == 200
        assert get_token(client, username, "NuovaPass!2")


class TestActivate:
    def test_activate_dati_mancanti(self, client):
        assert client.post(url("/auth/activate"), json={"username": "x"}).status_code == 400

    def test_activate_utente_inesistente(self, client):
        resp = client.post(url("/auth/activate"),
                           json={"username": f"nope_{uid()}", "code": "AAAAAA-BBBBB", "password": "Pass!12345"})
        assert resp.status_code == 404

    def test_activate_codice_errato(self, client, admin_token):
        username, _, _ = create_user(client, admin_token)
        resp = client.post(url("/auth/activate"),
                           json={"username": username, "code": "ZZZZZZ-ZZZZZ", "password": "Pass!12345"})
        assert resp.status_code == 400

    def test_activate_ok_poi_login(self, client, admin_token):
        username, _, code = create_user(client, admin_token)
        resp = client.post(url("/auth/activate"),
                           json={"username": username, "code": code, "password": "Pass!12345"})
        assert resp.status_code == 200
        assert get_token(client, username, "Pass!12345")

    def test_activate_account_gia_attivo(self, client, admin_token):
        username, _, code = create_user(client, admin_token)
        payload = {"username": username, "code": code, "password": "Pass!12345"}
        assert client.post(url("/auth/activate"), json=payload).status_code == 200
        assert client.post(url("/auth/activate"), json=payload).status_code == 400



# 2. DISPOSITIVI

class TestAssets:
    def test_get_assets_senza_token(self, client):
        assert client.get(url("/assets")).status_code == 401

    def test_admin_crea_e_assegna(self, client, admin_token, employee):
        asset = new_asset(assigned_to=employee[0])
        resp = client.post(url("/assets"), json=asset, headers=auth(admin_token))
        assert resp.status_code in (200, 201)
        assert find_asset(client, admin_token, asset["serial_number"])["assigned_to"] == employee[0]

    def test_dipendente_crea_sempre_per_se_stesso(self, client, employee):
        username, token = employee
        asset = new_asset(assigned_to="admin")  # tentativo di assegnare ad altri
        resp = client.post(url("/assets"), json=asset, headers=auth(token))
        assert resp.status_code in (200, 201)
        assert find_asset(client, token, asset["serial_number"])["assigned_to"] == username

    @pytest.mark.parametrize("campo", ["name", "asset_type", "model"])
    def test_create_campo_obbligatorio_mancante(self, client, admin_token, campo):
        payload = new_asset()
        payload.pop(campo)
        assert client.post(url("/assets"), json=payload, headers=auth(admin_token)).status_code == 400

    def test_create_seriale_duplicato(self, client, admin_token):
        asset = new_asset()
        assert client.post(url("/assets"), json=asset, headers=auth(admin_token)).status_code in (200, 201)
        assert client.post(url("/assets"), json=asset, headers=auth(admin_token)).status_code == 409

    def test_create_seriale_mancante_da_verificare_e_notifica(self, client, admin_token):
        before = client.get(url("/notifications"), headers=auth(admin_token)).get_json()
        before = before if isinstance(before, list) else next(v for v in before.values() if isinstance(v, list))

        asset = new_asset(serial_number=None, serial_missing=True, name=f"SenzaSeriale-{uid()}")
        resp = client.post(url("/assets"), json=asset, headers=auth(admin_token))
        assert resp.status_code in (200, 201)

        created = next(a for a in list_assets(client, admin_token) if a["name"] == asset["name"])
        assert created["status"] == "Da verificare"

        after = client.get(url("/notifications"), headers=auth(admin_token)).get_json()
        after = after if isinstance(after, list) else next(v for v in after.values() if isinstance(v, list))
        assert len(after) == len(before) + 1

    def test_dipendente_vede_solo_i_suoi(self, client, admin_token, employee):
        username, token = employee
        mio = new_asset(assigned_to=username)
        altrui = new_asset(assigned_to="admin")
        client.post(url("/assets"), json=mio, headers=auth(admin_token))
        client.post(url("/assets"), json=altrui, headers=auth(admin_token))

        assets = list_assets(client, token)
        assert all(a["assigned_to"] == username for a in assets)
        assert any(a["serial_number"] == mio["serial_number"] for a in assets)
        assert not any(a["serial_number"] == altrui["serial_number"] for a in assets)

    def test_admin_vede_tutti(self, client, admin_token, employee):
        asset = new_asset(assigned_to=employee[0])
        client.post(url("/assets"), json=asset, headers=auth(admin_token))
        assert find_asset(client, admin_token, asset["serial_number"]) is not None

    # PUT 
    def test_update_admin(self, client, admin_token):
        asset = new_asset()
        client.post(url("/assets"), json=asset, headers=auth(admin_token))
        asset_id = find_asset(client, admin_token, asset["serial_number"])["id"]

        resp = client.put(url(f"/assets/{asset_id}"),
                          json={**asset, "name": "Rinominato", "status": "Dismesso"},
                          headers=auth(admin_token))
        assert resp.status_code == 200
        updated = find_asset(client, admin_token, asset["serial_number"])
        assert updated["name"] == "Rinominato"
        assert updated["status"] == "Dismesso"

    def test_update_non_trovato(self, client, admin_token):
        assert client.put(url("/assets/999999"), json=new_asset(), headers=auth(admin_token)).status_code == 404

    def test_update_dipendente_su_asset_altrui(self, client, admin_token, employee):
        asset = new_asset(assigned_to="admin")
        client.post(url("/assets"), json=asset, headers=auth(admin_token))
        asset_id = find_asset(client, admin_token, asset["serial_number"])["id"]
        resp = client.put(url(f"/assets/{asset_id}"), json={**asset, "name": "Hack"}, headers=auth(employee[1]))
        assert resp.status_code == 403

    def test_update_dipendente_su_proprio_asset(self, client, admin_token, employee):
        username, token = employee
        asset = new_asset(assigned_to=username)
        client.post(url("/assets"), json=asset, headers=auth(admin_token))
        asset_id = find_asset(client, token, asset["serial_number"])["id"]
        resp = client.put(url(f"/assets/{asset_id}"), json={**asset, "name": "Mio"}, headers=auth(token))
        assert resp.status_code == 200

    def test_update_senza_seriale_torna_da_verificare(self, client, admin_token):
        asset = new_asset()
        client.post(url("/assets"), json=asset, headers=auth(admin_token))
        asset_id = find_asset(client, admin_token, asset["serial_number"])["id"]
        client.put(url(f"/assets/{asset_id}"), json={**asset, "serial_number": None},
                   headers=auth(admin_token))
        updated = next(a for a in list_assets(client, admin_token) if a["id"] == asset_id)
        assert updated["status"] == "Da verificare"

    def test_admin_inserisce_seriale_risolve_notifica(self, client, admin_token):
        def notifs():
            d = client.get(url("/notifications"), headers=auth(admin_token)).get_json()
            return d if isinstance(d, list) else next(v for v in d.values() if isinstance(v, list))

        asset = new_asset(serial_number=None, serial_missing=True, name=f"Mancante-{uid()}")
        client.post(url("/assets"), json=asset, headers=auth(admin_token))
        asset_id = next(a for a in list_assets(client, admin_token) if a["name"] == asset["name"])["id"]
        before = notifs()[0]  # la piu' recente

        resp = client.put(url(f"/assets/{asset_id}"),
                          json={**asset, "serial_number": f"SN-{uid()}", "serial_missing": False,
                                "status": "In uso"},
                          headers=auth(admin_token))
        assert resp.status_code == 200
        after = next(n for n in notifs() if n["id"] == before["id"])
        assert after != before  # la notifica e' stata chiusa/aggiornata



# 3. NOTIFICHE

class TestNotifications:
    def test_get_senza_token(self, client):
        assert client.get(url("/notifications")).status_code == 401

    def test_get_dipendente_vietato(self, client, employee):
        assert client.get(url("/notifications"), headers=auth(employee[1])).status_code == 403

    def test_get_admin(self, client, admin_token):
        assert client.get(url("/notifications"), headers=auth(admin_token)).status_code == 200

    def test_resolve_non_trovata(self, client, admin_token):
        assert client.put(url("/notifications/999999/resolve"), headers=auth(admin_token)).status_code == 404

    def test_resolve_dipendente_vietato(self, client, employee):
        assert client.put(url("/notifications/1/resolve"), headers=auth(employee[1])).status_code == 403

    def test_resolve_ok(self, client, admin_token):
        asset = new_asset(serial_number=None, serial_missing=True, name=f"ToResolve-{uid()}")
        client.post(url("/assets"), json=asset, headers=auth(admin_token))
        d = client.get(url("/notifications"), headers=auth(admin_token)).get_json()
        d = d if isinstance(d, list) else next(v for v in d.values() if isinstance(v, list))
        resp = client.put(url(f"/notifications/{d[0]['id']}/resolve"), headers=auth(admin_token))
        assert resp.status_code == 200



# 4. AUDIT LOG

class TestAuditLogs:
    def test_senza_token(self, client):
        assert client.get(url("/audit-logs")).status_code == 401

    def test_dipendente_vietato(self, client, employee):
        assert client.get(url("/audit-logs"), headers=auth(employee[1])).status_code == 403

    def test_admin_max_100_e_contiene_azioni(self, client, admin_token):
        username, _, _ = create_user(client, admin_token)
        resp = client.get(url("/audit-logs"), headers=auth(admin_token))
        assert resp.status_code == 200
        data = resp.get_json()
        logs = data if isinstance(data, list) else next(v for v in data.values() if isinstance(v, list))
        assert len(logs) <= 100
        assert any(l.get("action") == "CREATE_USER" for l in logs)
        assert any(l.get("action") == "LOGIN" for l in logs)



# 5. IMPORT / EXPORT

class TestImport:
    def _csv(self, rows):
        header = "Nome,Categoria,Modello,Seriale,Stato,Assegnatario\n"
        body = "\n".join(",".join(r) for r in rows)
        return io.BytesIO((header + body).encode("utf-8"))

    def test_senza_token(self, client):
        assert client.post(url("/assets/import")).status_code == 401

    def test_dipendente_vietato(self, client, employee):
        resp = client.post(url("/assets/import"), headers=auth(employee[1]),
                           data={"file": (self._csv([]), "a.csv")}, content_type="multipart/form-data")
        assert resp.status_code == 403

    def test_senza_file(self, client, admin_token):
        resp = client.post(url("/assets/import"), headers=auth(admin_token))
        assert resp.status_code in (400, 415)

    def test_import_csv_con_duplicati(self, client, admin_token):
        s1, s2 = f"SN-{uid()}", f"SN-{uid()}"
        rows = [
            ["PC1", "Laptop", "Dell", s1, "In uso", "admin"],
            ["PC2", "Laptop", "HP", s2, "In uso", "admin"],
            ["PC3", "Laptop", "HP", s1, "In uso", "admin"],   # duplicato dentro il file
        ]
        resp = client.post(url("/assets/import"), headers=auth(admin_token),
                           data={"file": (self._csv(rows), "import.csv")},
                           content_type="multipart/form-data")
        assert resp.status_code == 200
        assert resp.get_json().get("errori")
        assert find_asset(client, admin_token, s1) is not None
        assert find_asset(client, admin_token, s2) is not None

    def test_import_valori_predefiniti(self, client, admin_token):
        serial = f"SN-{uid()}"
        rows = [["PC", "Laptop", "Dell", serial, "", ""]]
        client.post(url("/assets/import"), headers=auth(admin_token),
                    data={"file": (self._csv(rows), "import.csv")}, content_type="multipart/form-data")
        asset = find_asset(client, admin_token, serial)
        assert asset["status"] == "In uso"
        assert asset["assigned_to"] == "admin"

    def test_import_salta_righe_incomplete(self, client, admin_token):
        rows = [["", "", "", f"SN-{uid()}", "In uso", "admin"]]
        resp = client.post(url("/assets/import"), headers=auth(admin_token),
                           data={"file": (self._csv(rows), "import.csv")},
                           content_type="multipart/form-data")
        assert resp.status_code == 200
        assert resp.get_json().get("errori")


class TestExport:
    def test_senza_token(self, client):
        assert client.get(url("/assets/export")).status_code == 401

    def test_dipendente_vietato(self, client, employee):
        assert client.get(url("/assets/export"), headers=auth(employee[1])).status_code == 403

    def test_default_xlsx(self, client, admin_token):
        resp = client.get(url("/assets/export"), headers=auth(admin_token))
        assert resp.status_code == 200
        assert resp.data[:2] == b"PK"  # xlsx e' uno zip

    def test_csv_utf8_sig(self, client, admin_token):
        resp = client.get(url("/assets/export?format=csv"), headers=auth(admin_token))
        assert resp.status_code == 200
        assert resp.data.startswith(b"\xef\xbb\xbf")  # BOM per Excel

    def test_pdf(self, client, admin_token):
        resp = client.get(url("/assets/export?format=pdf"), headers=auth(admin_token))
        assert resp.status_code == 200
        assert resp.data.startswith(b"%PDF")
        assert "pdf" in resp.content_type

    def test_ods(self, client, admin_token):
        resp = client.get(url("/assets/export?format=ods"), headers=auth(admin_token))
        assert resp.status_code == 200
        assert resp.data[:2] == b"PK"

    def test_formato_non_valido(self, client, admin_token):
        resp = client.get(url("/assets/export?format=exe"), headers=auth(admin_token))
        assert resp.status_code in (200, 400)  # la doc non specifica: verifica il comportamento reale
