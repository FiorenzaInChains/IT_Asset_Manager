# backend/test_api.py

# Sezione 8 Specifiche PDF

# Test delle API di Nexus (vedi API_DOCUMENTATIONS.md)
# Eseguire con:  pytest test_api.py -v
#
# PREREQUISITI:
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
PREFIX = ""
ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "admin"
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

@pytest.fixture(scope="session", autouse=True)
def prepare_test_admin():
    
    # Sblocca must_change_password sull'account admin di servizio per i test generali, lasciando invece il test dedicato al flusso di primo accesso su un admin creato ad hoc.
    
    from database import db
    from models import User

    with app.app_context():
        admin = User.query.filter_by(username=ADMIN_USERNAME).first()
        if admin and admin.must_change_password:
            admin.must_change_password = False
            db.session.commit()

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

    def test_get_users_admin_senza_password(self, client, admin_token):
        resp = client.get(url("/users"), headers=auth(admin_token))
        assert resp.status_code == 200
        text = resp.get_data(as_text=True).lower()
        assert "password" not in text or "password_hash" not in text

    def test_create_user_ok_e_codice_mostrato(self, client, admin_token):
        # Verifica che il codice di attivazione venga mostrato solo alla creazione e mai in lista utenti
        _, _, code = create_user(client, admin_token)
        assert code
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


class TestSecurityAndSessions:
    def test_activate_password_debole_rifiutata(self, client, admin_token):
        username, _, code = create_user(client, admin_token)
        resp = client.post(url("/auth/activate"),
                           json={"username": username, "code": code, "password": "debole"})
        assert resp.status_code == 400

    def test_reset_revoca_immediata_jwt(self, client, admin_token, employee):
        username, emp_token = employee
        uid_emp = user_id(client, admin_token, username)

        # Prima del reset il token funziona
        assert client.get(url("/assets"), headers=auth(emp_token)).status_code == 200

        # Reset eseguito dall'admin: il token deve essere revocato all'istante
        reset_resp = client.post(url(f"/users/{uid_emp}/reset"), headers=auth(admin_token))
        assert reset_resp.status_code == 200
        assert extract_code(reset_resp.get_json())

        assert client.get(url("/assets"), headers=auth(emp_token)).status_code == 401

    def test_refresh_token_rotation_e_logout(self, client, admin_token):
        username, _, code = create_user(client, admin_token)
        assert client.post(url("/auth/activate"),
                           json={"username": username, "code": code, "password": EMPLOYEE_PASSWORD}).status_code == 200

        login_resp = client.post(url("/login"), json={"username": username, "password": EMPLOYEE_PASSWORD})
        assert login_resp.status_code == 200
        tokens = login_resp.get_json()
        access_1 = tokens["access_token"]
        refresh_1 = tokens["refresh_token"]

        # Rinnovo con refresh_1 -> restituisce nuova coppia e revoca refresh_1
        ref_resp = client.post(url("/auth/refresh"), headers=auth(refresh_1))
        assert ref_resp.status_code == 200
        new_tokens = ref_resp.get_json()
        access_2 = new_tokens["access_token"]
        refresh_2 = new_tokens["refresh_token"]

        # Il vecchio refresh_1 non è più riutilizzabile
        assert client.post(url("/auth/refresh"), headers=auth(refresh_1)).status_code == 401
        # Il nuovo access_2 funziona
        assert client.get(url("/assets"), headers=auth(access_2)).status_code == 200

        # Logout: revoca sia access_2 sia refresh_2 (e access_1)
        assert client.post(url("/auth/logout"), headers=auth(access_2)).status_code == 200
        assert client.get(url("/assets"), headers=auth(access_2)).status_code == 401
        assert client.get(url("/assets"), headers=auth(access_1)).status_code == 401
        assert client.post(url("/auth/refresh"), headers=auth(refresh_2)).status_code == 401

    def test_admin_must_change_password_primo_accesso(self, client, admin_token):
        # Crea e attiva un secondo account admin, poi imposta must_change_password=True
        from database import db
        from models import User

        username, _, code = create_user(client, admin_token, role="admin")
        assert client.post(
            url("/auth/activate"),
            json={"username": username, "code": code, "password": EMPLOYEE_PASSWORD}
        ).status_code == 200

        with app.app_context():
            u = User.query.filter_by(username=username).first()
            u.must_change_password = True
            db.session.commit()

        # Il login riesce ma segnala must_change_password=True
        login_resp = client.post(url("/login"), json={"username": username, "password": EMPLOYEE_PASSWORD})
        assert login_resp.status_code == 200
        login_data = login_resp.get_json()
        assert login_data["must_change_password"] is True
        temp_token = login_data["access_token"]

        # Le altre rotte protette devono essere bloccate (403) prima del cambio password
        assert client.get(url("/users"), headers=auth(temp_token)).status_code == 403
        assert client.get(url("/assets"), headers=auth(temp_token)).status_code == 403

        # Password attuale errata -> 401; nuova password debole -> 400
        assert client.post(
            url("/auth/change-password"),
            json={"current_password": "sbagliata", "new_password": "NuovaPassword!1"},
            headers=auth(temp_token)
        ).status_code == 401
        assert client.post(
            url("/auth/change-password"),
            json={"current_password": EMPLOYEE_PASSWORD, "new_password": "debole"},
            headers=auth(temp_token)
        ).status_code == 400

        # Cambio password valido -> 200, vecchio token revocato e nuovo token sbloccato
        ok_resp = client.post(
            url("/auth/change-password"),
            json={"current_password": EMPLOYEE_PASSWORD, "new_password": "NuovaPassword!1"},
            headers=auth(temp_token)
        )
        assert ok_resp.status_code == 200
        new_token = ok_resp.get_json()["access_token"]
        assert ok_resp.get_json()["must_change_password"] is False

        assert client.get(url("/assets"), headers=auth(temp_token)).status_code == 401
        assert client.get(url("/users"), headers=auth(new_token)).status_code == 200

    def test_create_user_ruolo_non_valido(self, client, admin_token):
        resp = client.post(
            url("/users"),
            json={"username": f"bad_{uid()}", "email": f"{uid()}@test.it", "full_name": "Bad", "role": "superadmin"},
            headers=auth(admin_token)
        )
        assert resp.status_code == 400

    def test_get_users_devices_count_e_disattivazione_con_riassegnazione(self, client, admin_token, employee):
        emp_a, emp_a_token = employee
        emp_b, _, code_b = create_user(client, admin_token)
        assert client.post(
            url("/auth/activate"),
            json={"username": emp_b, "code": code_b, "password": EMPLOYEE_PASSWORD}
        ).status_code == 200

        # Assegna un dispositivo a emp_a
        asset = new_asset(assigned_to=emp_a)
        assert client.post(url("/assets"), json=asset, headers=auth(admin_token)).status_code in (200, 201)

        # Verifica che devices_count sia 1 in GET /users e presente in GET /users/<id>/assets
        users = client.get(url("/users"), headers=auth(admin_token)).get_json()
        user_a_obj = next(u for u in users if u["username"] == emp_a)
        assert user_a_obj["devices_count"] >= 1
        uid_a = user_a_obj["id"]

        user_a_assets = client.get(url(f"/users/{uid_a}/assets"), headers=auth(admin_token)).get_json()
        assert any(a["serial_number"] == asset["serial_number"] for a in user_a_assets)

        # Disattivazione senza riassegnazione né unassign -> 409 Conflict
        assert client.delete(url(f"/users/{uid_a}"), headers=auth(admin_token)).status_code == 409

        # Disattivazione con riassegnazione controllata verso emp_b -> 200 OK
        deact_resp = client.delete(
            url(f"/users/{uid_a}"),
            json={"reassign_to": emp_b},
            headers=auth(admin_token)
        )
        assert deact_resp.status_code == 200

        # Il token di emp_a viene revocato e il bene passa a emp_b
        assert client.get(url("/assets"), headers=auth(emp_a_token)).status_code == 401
        emp_b_token = get_token(client, emp_b, EMPLOYEE_PASSWORD)
        assert find_asset(client, emp_b_token, asset["serial_number"]) is not None



# 2. DISPOSITIVI

class TestAssets:
    def test_get_assets_senza_token(self, client):
        assert client.get(url("/assets")).status_code == 401

    def test_admin_crea_e_assegna(self, client, admin_token, employee):
        asset = new_asset(assigned_to=employee[0])
        resp = client.post(url("/assets"), json=asset, headers=auth(admin_token))
        assert resp.status_code in (200, 201)
        assert find_asset(client, admin_token, asset["serial_number"])["assigned_to"] == employee[0]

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

    def test_get_asset_dettaglio_e_permessi(self, client, admin_token, employee):
        emp_user, emp_token = employee
        asset_mio = new_asset(assigned_to=emp_user)
        asset_admin = new_asset(assigned_to="admin")
        id_mio = client.post(url("/assets"), json=asset_mio, headers=auth(admin_token)).get_json()["id"]
        id_admin = client.post(url("/assets"), json=asset_admin, headers=auth(admin_token)).get_json()["id"]

        assert client.get(url(f"/assets/{id_mio}"), headers=auth(emp_token)).status_code == 200
        assert client.get(url(f"/assets/{id_admin}"), headers=auth(emp_token)).status_code == 403
        assert client.get(url(f"/assets/{id_admin}"), headers=auth(admin_token)).status_code == 200
        assert client.get(url("/assets/999999"), headers=auth(admin_token)).status_code == 404

    def test_update_seriale_duplicato_409(self, client, admin_token):
        a1 = new_asset()
        a2 = new_asset()
        client.post(url("/assets"), json=a1, headers=auth(admin_token))
        id_a2 = client.post(url("/assets"), json=a2, headers=auth(admin_token)).get_json()["id"]

        resp = client.put(
            url(f"/assets/{id_a2}"),
            json={**a2, "serial_number": a1["serial_number"]},
            headers=auth(admin_token)
        )
        assert resp.status_code == 409

    def test_riassegnazione_admin_e_divieto_dipendente(self, client, admin_token, employee):
        emp_user, emp_token = employee
        asset = new_asset(assigned_to=emp_user)
        asset_id = client.post(url("/assets"), json=asset, headers=auth(admin_token)).get_json()["id"]

        # Il dipendente non può riassegnare un bene a un altro utente
        resp_emp = client.put(
            url(f"/assets/{asset_id}"),
            json={**asset, "assigned_to": "admin"},
            headers=auth(emp_token)
        )
        assert resp_emp.status_code == 403

        # L'admin può riassegnare il bene e genera un record REASSIGN_ASSET con before/after
        resp_adm = client.put(
            url(f"/assets/{asset_id}"),
            json={**asset, "assigned_to": "admin"},
            headers=auth(admin_token)
        )
        assert resp_adm.status_code == 200
        assert find_asset(client, admin_token, asset["serial_number"])["assigned_to"] == "admin"

        logs = client.get(url("/audit-logs?action=REASSIGN_ASSET"), headers=auth(admin_token)).get_json()
        assert any(log["entity_id"] == asset_id and log["before"] and log["details"] for log in logs)

    def test_delete_asset_admin_e_divieto_dipendente(self, client, admin_token, employee):
        emp_user, emp_token = employee
        # Crea un asset senza seriale (quindi anche con notifica associata) per verificare la pulizia FK
        asset = new_asset(serial_number=None, serial_missing=True, assigned_to=emp_user, name=f"Del-{uid()}")
        asset_id = client.post(url("/assets"), json=asset, headers=auth(admin_token)).get_json()["id"]

        # Il dipendente non può eliminare
        assert client.delete(url(f"/assets/{asset_id}"), headers=auth(emp_token)).status_code == 403
        # L'admin elimina senza errori di Foreign Key
        assert client.delete(url(f"/assets/{asset_id}"), headers=auth(admin_token)).status_code == 200
        assert client.get(url(f"/assets/{asset_id}"), headers=auth(admin_token)).status_code == 404
        assert client.delete(url(f"/assets/{asset_id}"), headers=auth(admin_token)).status_code == 404

    def test_filtri_e_paginazione_assets(self, client, admin_token):
        unique_model = f"Model-{uid()}"
        for i in range(3):
            client.post(
                url("/assets"),
                json=new_asset(name=f"Searchable-{i}", model=unique_model, status="In magazzino"),
                headers=auth(admin_token)
            )

        # Filtro testuale + paginazione
        resp = client.get(
            url(f"/assets?q={unique_model}&status=In+magazzino&page=1&per_page=2"),
            headers=auth(admin_token)
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["total"] == 3
        assert len(data["items"]) == 2
        assert data["pages"] == 2
        assert data["page"] == 1



# 3. NOTIFICHE

class TestNotifications:
    def test_get_senza_token(self, client):
        assert client.get(url("/notifications")).status_code == 401

    def test_get_admin(self, client, admin_token):
        assert client.get(url("/notifications"), headers=auth(admin_token)).status_code == 200

    def test_resolve_non_trovata(self, client, admin_token):
        assert client.put(url("/notifications/999999/resolve"), headers=auth(admin_token)).status_code == 404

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

    def test_admin_max_100_e_contiene_azioni(self, client, admin_token):
        # Verifica il limite massimo di 100 record e la presenza delle azioni principali
        create_user(client, admin_token)
        resp = client.get(url("/audit-logs"), headers=auth(admin_token))
        assert resp.status_code == 200
        data = resp.get_json()
        logs = data if isinstance(data, list) else next(v for v in data.values() if isinstance(v, list))
        assert len(logs) <= 100
        assert any(item.get("action") == "CREATE_USER" for item in logs)
        assert any(item.get("action") == "LOGIN" for item in logs)



# 5. IMPORT / EXPORT

class TestImport:
    def _csv(self, rows):
        header = "Nome,Categoria,Modello,Seriale,Stato,Assegnatario\n"
        body = "\n".join(",".join(r) for r in rows)
        return io.BytesIO((header + body).encode("utf-8"))

    def test_senza_token(self, client):
        assert client.post(url("/assets/import")).status_code == 401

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
        assert resp.status_code in (200, 400)


# =====================================================================
# 6. PERMESSI DI RUOLO (403) E CASI LIMITE AGGIUNTIVI
# =====================================================================

class TestRolePermissionsAndEdgeCases:
    def test_dipendente_bloccato_su_tutte_le_rotte_admin(self, client, admin_token, employee):
        # Verifica che un dipendente riceva sempre 403 Forbidden su ogni endpoint riservato all'Admin
        emp_user, emp_token = employee
        emp_uid = user_id(client, admin_token, emp_user)

        # Crea una notifica aperta da usare nel test su /notifications/<id>/resolve
        asset_no_sn = new_asset(serial_number=None, serial_missing=True, name=f"NoSN-{uid()}")
        client.post(url("/assets"), json=asset_no_sn, headers=auth(admin_token))
        notifs = client.get(url("/notifications"), headers=auth(admin_token)).get_json()
        notif_id = notifs[0]["id"]

        assert client.get(url("/users"), headers=auth(emp_token)).status_code == 403
        assert client.get(url(f"/users/{emp_uid}/assets"), headers=auth(emp_token)).status_code == 403
        assert client.post(url(f"/users/{emp_uid}/reset"), headers=auth(emp_token)).status_code == 403
        assert client.patch(url(f"/users/{emp_uid}/deactivate"), headers=auth(emp_token)).status_code == 403
        assert client.delete(url(f"/users/{emp_uid}"), headers=auth(emp_token)).status_code == 403
        assert client.get(url("/notifications"), headers=auth(emp_token)).status_code == 403
        assert client.put(url(f"/notifications/{notif_id}/resolve"), headers=auth(emp_token)).status_code == 403
        assert client.get(url("/audit-logs"), headers=auth(emp_token)).status_code == 403
        assert client.post(url("/assets/import"), headers=auth(emp_token)).status_code == 403
        assert client.get(url("/assets/export"), headers=auth(emp_token)).status_code == 403

    def test_dipendente_non_puo_assegnare_asset_ad_altri_in_creazione(self, client, admin_token, employee):
        # Anche se il dipendente invia assigned_to="admin", il server deve forzare l'assegnazione a sé stesso
        emp_user, emp_token = employee
        asset = new_asset(assigned_to="admin")
        resp = client.post(url("/assets"), json=asset, headers=auth(emp_token))
        assert resp.status_code == 201

        created = find_asset(client, admin_token, asset["serial_number"])
        assert created["assigned_to"] == emp_user

    def test_rimozione_seriale_in_put_apre_notifica(self, client, admin_token, employee):
        # Se un dipendente rimuove il seriale in modifica, lo stato torna "Da verificare" e si apre una notifica
        emp_user, emp_token = employee
        asset = new_asset(assigned_to=emp_user, name=f"RimozioneSN-{uid()}")
        asset_id = client.post(url("/assets"), json=asset, headers=auth(admin_token)).get_json()["id"]

        before_open = client.get(url("/notifications?status=aperta"), headers=auth(admin_token)).get_json()
        resp = client.put(
            url(f"/assets/{asset_id}"),
            json={**asset, "serial_number": None, "serial_missing": True},
            headers=auth(emp_token)
        )
        assert resp.status_code == 200

        after_open = client.get(url("/notifications?status=aperta"), headers=auth(admin_token)).get_json()
        assert len(after_open) == len(before_open) + 1
        assert after_open[0]["asset_id"] == asset_id

    def test_resolve_notification_con_seriale_aggiorna_asset(self, client, admin_token):
        # Verifica il payload opzionale { action: "approvata", serial_number: "..." } su /notifications/<id>/resolve
        asset = new_asset(serial_number=None, serial_missing=True, name=f"ResolveSN-{uid()}")
        asset_id = client.post(url("/assets"), json=asset, headers=auth(admin_token)).get_json()["id"]

        notifs = client.get(url("/notifications?status=aperta"), headers=auth(admin_token)).get_json()
        notif_id = next(n["id"] for n in notifs if n["asset_id"] == asset_id)

        new_serial = f"SN-{uid()}"
        resp = client.put(
            url(f"/notifications/{notif_id}/resolve"),
            json={"action": "approvata", "serial_number": new_serial},
            headers=auth(admin_token)
        )
        assert resp.status_code == 200

        updated = client.get(url(f"/assets/{asset_id}"), headers=auth(admin_token)).get_json()
        assert updated["serial_number"] == new_serial
        assert updated["serial_missing"] is False
        assert updated["status"] == "In uso"

    def test_disattivazione_admin_su_se_stesso_e_unassign_assets(self, client, admin_token):
        # L'admin non può disattivare il proprio account; con unassign_assets=True i beni rientrano in magazzino
        users = client.get(url("/users"), headers=auth(admin_token)).get_json()
        admin_id = next(u["id"] for u in users if u["username"] == ADMIN_USERNAME)
        assert client.delete(url(f"/users/{admin_id}"), headers=auth(admin_token)).status_code == 400

        emp_name, _, code = create_user(client, admin_token)
        client.post(url("/auth/activate"), json={"username": emp_name, "code": code, "password": EMPLOYEE_PASSWORD})
        emp_id = user_id(client, admin_token, emp_name)

        asset = new_asset(assigned_to=emp_name)
        asset_id = client.post(url("/assets"), json=asset, headers=auth(admin_token)).get_json()["id"]

        resp = client.patch(
            url(f"/users/{emp_id}/deactivate"),
            json={"unassign_assets": True},
            headers=auth(admin_token)
        )
        assert resp.status_code == 200

        updated_asset = client.get(url(f"/assets/{asset_id}"), headers=auth(admin_token)).get_json()
        assert updated_asset["assigned_to"] is None
        assert updated_asset["status"] == "In magazzino"

    def test_paginazione_users_e_audit_logs(self, client, admin_token):
        # Verifica il supporto alla paginazione su /users e /audit-logs
        users_page = client.get(url("/users?page=1&per_page=1"), headers=auth(admin_token))
        assert users_page.status_code == 200
        u_data = users_page.get_json()
        assert len(u_data["items"]) == 1
        assert u_data["total"] >= 2

        logs_page = client.get(url("/audit-logs?page=1&per_page=5"), headers=auth(admin_token))
        assert logs_page.status_code == 200
        l_data = logs_page.get_json()
        assert len(l_data["items"]) <= 5
        assert l_data["total"] >= 1

    def test_health_check_ok(self, client):
        # Verifica che /health risponda 200 e confermi la connessione al database
        resp = client.get(url("/health"))
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["status"] == "ok"
        assert data["database"] == "connected"

    def test_stato_asset_non_valido_rifiutato(self, client, admin_token):
        # Verifica che create e update rifiutino con 400 stati fuori dall'elenco ammesso
        bad_asset = new_asset(status="StatoInventato")
        assert client.post(url("/assets"), json=bad_asset, headers=auth(admin_token)).status_code == 400

        ok_asset = new_asset()
        asset_id = client.post(url("/assets"), json=ok_asset, headers=auth(admin_token)).get_json()["id"]
        assert client.put(
            url(f"/assets/{asset_id}"),
            json={**ok_asset, "status": "StatoInventato"},
            headers=auth(admin_token)
        ).status_code == 400

    def test_audit_log_immutabile_in_applicazione(self, client, admin_token):
        # Verifica che SQLAlchemy blocchi qualsiasi tentativo di modifica o cancellazione di AuditLog
        from database import db
        from models import AuditLog

        create_user(client, admin_token)
        with app.app_context():
            log = AuditLog.query.first()
            assert log is not None

            log.action = "MANOMESSO"
            with pytest.raises(ValueError, match="immutabili"):
                db.session.commit()
            db.session.rollback()

            db.session.delete(log)
            with pytest.raises(ValueError, match="immutabili"):
                db.session.commit()
            db.session.rollback()


# =====================================================================
# 7. ALLINEAMENTO FRONTEND (NOTIFICHE UTENTE, FORGOT PASSWORD, CESSATO UTILIZZO)
# =====================================================================

class TestFrontendAlignmentEndpoints:
    def test_login_include_username_e_full_name(self, client, admin_token):
        # Verifica che POST /login esponga username e full_name per il pannello frontend
        resp = client.post(url("/login"), json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD})
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["username"] == ADMIN_USERNAME
        assert data["full_name"]

    def test_forgot_password_anti_enumerazione_e_notifica_senza_asset(self, client, admin_token, employee):
        # Utente inesistente ed esistente devono ricevere lo stesso 200 generico
        emp_user, _ = employee
        no_user = client.post(url("/auth/forgot-password"), json={"username": f"nope_{uid()}", "reason": "Persa"})
        ok_user = client.post(url("/auth/forgot-password"), json={"username": emp_user, "reason": "Persa"})
        assert no_user.status_code == 200
        assert ok_user.status_code == 200
        assert no_user.get_json() == ok_user.get_json()

        # Per l'utente reale deve risultare aperta una notifica "Recupero Password" con asset_id=None
        notifs = client.get(url("/notifications?status=aperta"), headers=auth(admin_token)).get_json()
        match = next(n for n in notifs if n["type"] == "Recupero Password" and n["created_by"] == emp_user)
        assert match["asset_id"] is None
        assert match["asset_name"] is None

    def test_post_notifications_dipendente_whitelist_e_validazione(self, client, admin_token, employee):
        emp_user, emp_token = employee

        # Senza token -> 401
        assert client.post(url("/notifications"), json={"type": "Cambio Credenziali", "message": "Help"}).status_code == 401

        # Tipo fuori whitelist -> 400
        bad = client.post(
            url("/notifications"),
            json={"type": "Seriale Mancante", "message": "Finto"},
            headers=auth(emp_token)
        )
        assert bad.status_code == 400

        # Richiesta valida dal dipendente -> 201 con id
        ok = client.post(
            url("/notifications"),
            json={"type": "Richiesta Dispositivo", "message": "Richiesta Notebook: ThinkPad T14"},
            headers=auth(emp_token)
        )
        assert ok.status_code == 201
        notif_id = ok.get_json()["id"]
        assert notif_id

        notifs = client.get(url("/notifications?status=aperta"), headers=auth(admin_token)).get_json()
        assert any(n["id"] == notif_id and n["created_by"] == emp_user for n in notifs)

    def test_stopped_using_apre_notifica_e_approvazione_sgancia_asset(self, client, admin_token, employee):
        emp_user, emp_token = employee
        asset = new_asset(assigned_to=emp_user, name=f"Stop-{uid()}")
        asset_id = client.post(url("/assets"), json=asset, headers=auth(admin_token)).get_json()["id"]

        # Il dipendente segnala cessato utilizzo (due volte di fila -> una sola notifica aperta)
        for _ in range(2):
            resp_put = client.put(
                url(f"/assets/{asset_id}"),
                json={**asset, "stopped_using": True},
                headers=auth(emp_token)
            )
            assert resp_put.status_code == 200

        notifs = client.get(url("/notifications?status=aperta"), headers=auth(admin_token)).get_json()
        stop_notifs = [n for n in notifs if n["asset_id"] == asset_id and n["type"] == "Cessato Utilizzo"]
        assert len(stop_notifs) == 1
        notif_id = stop_notifs[0]["id"]

        # L'admin approva -> l'asset torna in magazzino senza assegnatario e la notifica non è più riapribile
        resolve_resp = client.put(
            url(f"/notifications/{notif_id}/resolve"),
            json={"action": "approvata"},
            headers=auth(admin_token)
        )
        assert resolve_resp.status_code == 200
        assert resolve_resp.get_json()["status"] == "approvata"

        updated_asset = client.get(url(f"/assets/{asset_id}"), headers=auth(admin_token)).get_json()
        assert updated_asset["assigned_to"] is None
        assert updated_asset["status"] == "In magazzino"

        # Risoluzione doppia bloccata (400)
        assert client.put(
            url(f"/notifications/{notif_id}/resolve"),
            json={"action": "rifiutata"},
            headers=auth(admin_token)
        ).status_code == 400


# =====================================================================
# 8. COOKIE HTTPONLY, PROTEZIONE CSRF, GARANZIE, RIPARAZIONI & DRY-RUN
# =====================================================================

def _extract_set_cookies(resp):
    # Estrae mappa {nome_cookie: (valore, header_completo)} dagli header Set-Cookie della risposta
    cookies = {}
    for header in resp.headers.getlist("Set-Cookie"):
        name_val = header.split(";", 1)[0]
        if "=" in name_val:
            k, v = name_val.split("=", 1)
            cookies[k.strip()] = (v.strip(), header)
    return cookies


class TestCookieHttpOnlyAndNewFeatures:
    def test_login_cookie_httponly_e_csrf(self, client, employee):
        emp_user, _ = employee

        # 1. Login in modalità cookie: non espone i token nel JSON e imposta cookie HttpOnly
        login_resp = client.post(
            url("/login"),
            json={"username": emp_user, "password": EMPLOYEE_PASSWORD, "use_cookies": True}
        )
        assert login_resp.status_code == 200
        body = login_resp.get_json()
        assert body["auth_mode"] == "cookies"
        assert "access_token" not in body
        assert "refresh_token" not in body

        cookies = _extract_set_cookies(login_resp)
        assert "access_token_cookie" in cookies
        assert "refresh_token_cookie" in cookies
        assert "csrf_access_token" in cookies
        assert "csrf_refresh_token" in cookies
        assert "HttpOnly" in cookies["access_token_cookie"][1]
        assert "HttpOnly" in cookies["refresh_token_cookie"][1]
        assert "SameSite=Lax" in cookies["access_token_cookie"][1]

        csrf_access = cookies["csrf_access_token"][0]
        csrf_refresh = cookies["csrf_refresh_token"][0]

        # 2. Richieste GET funzionano con i soli cookie (incluso /auth/me)
        me_resp = client.get(url("/auth/me"))
        assert me_resp.status_code == 200
        assert me_resp.get_json()["username"] == emp_user

        # 3. Richiesta mutativa POST senza header X-CSRF-TOKEN viene bloccata (401)
        assert client.post(url("/assets"), json=new_asset()).status_code == 401

        # 4. Con X-CSRF-TOKEN valido la richiesta POST riesce (201)
        ok_post = client.post(
            url("/assets"),
            json=new_asset(),
            headers={"X-CSRF-TOKEN": csrf_access}
        )
        assert ok_post.status_code == 201

        # 5. Refresh tramite cookie HttpOnly + csrf_refresh_token ruota i cookie senza esporre token nel JSON
        ref_resp = client.post(url("/auth/refresh"), headers={"X-CSRF-TOKEN": csrf_refresh})
        assert ref_resp.status_code == 200
        assert ref_resp.get_json()["auth_mode"] == "cookies"
        assert "access_token" not in ref_resp.get_json()

        new_cookies = _extract_set_cookies(ref_resp)
        new_csrf_access = new_cookies["csrf_access_token"][0]

        # 6. Logout via cookie revoca la sessione sul server e cancella i cookie nel browser
        logout_resp = client.post(url("/auth/logout"), headers={"X-CSRF-TOKEN": new_csrf_access})
        assert logout_resp.status_code == 200
        assert client.get(url("/auth/me")).status_code == 401

    def test_import_dry_run_non_salva_su_db(self, client, admin_token):
        # Verifica la pre-validazione dry_run=true su CSV con 1 riga valida e 1 riga con utente inesistente
        serial_ok = f"SN-DRY-{uid()}"
        csv_bytes = io.BytesIO(
            (
                "Nome,Categoria,Modello,Seriale,Stato,Assegnatario\n"
                f"PC Ok,Notebook,Dell,{serial_ok},In uso,admin\n"
                f"PC Bad,Notebook,HP,SN-BAD-{uid()},In uso,utente_inesistente\n"
            ).encode()
        )
        resp = client.post(
            url("/assets/import?dry_run=true"),
            headers=auth(admin_token),
            data={"file": (csv_bytes, "dry_run.csv")},
            content_type="multipart/form-data"
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["dry_run"] is True
        assert data["righe_valide"] == 1
        assert data["errori_count"] == 1
        # In dry_run non deve aver salvato nulla sul DB
        assert find_asset(client, admin_token, serial_ok) is None

    def test_warranty_until_admin_only_e_filtro(self, client, admin_token, employee):
        # Solo l'admin può impostare o modificare warranty_until; i filtri ?warranty= funzionano
        _, emp_token = employee
        assert client.post(
            url("/assets"),
            json=new_asset(warranty_until="2099-12-31"),
            headers=auth(emp_token)
        ).status_code == 403

        assert client.post(
            url("/assets"),
            json=new_asset(warranty_until="data-non-valida"),
            headers=auth(admin_token)
        ).status_code == 400

        id_valid = client.post(
            url("/assets"),
            json=new_asset(warranty_until="2099-12-31"),
            headers=auth(admin_token)
        ).get_json()["id"]
        id_expired = client.post(
            url("/assets"),
            json=new_asset(warranty_until="2020-01-15"),
            headers=auth(admin_token)
        ).get_json()["id"]

        valid_items = client.get(url("/assets?warranty=valid"), headers=auth(admin_token)).get_json()
        expired_items = client.get(url("/assets?warranty=expired"), headers=auth(admin_token)).get_json()
        assert any(a["id"] == id_valid for a in valid_items)
        assert all(a["id"] != id_expired for a in valid_items)
        assert any(a["id"] == id_expired for a in expired_items)

        assert client.put(
            url(f"/assets/{id_valid}"),
            json={"warranty_until": "2030-06-01"},
            headers=auth(admin_token)
        ).status_code == 200
        updated = client.get(url(f"/assets/{id_valid}"), headers=auth(admin_token)).get_json()
        assert updated["warranty_until"] == "2030-06-01"

    def test_richiesta_riparazione_e_approvazione(self, client, admin_token, employee):
        emp_user, emp_token = employee

        # Senza asset_id deve restituire 400
        assert client.post(
            url("/notifications"),
            json={"type": "Richiesta Riparazione", "message": "Guasto generico"},
            headers=auth(emp_token)
        ).status_code == 400

        asset = new_asset(assigned_to=emp_user, name=f"Riparabile-{uid()}")
        asset_id = client.post(url("/assets"), json=asset, headers=auth(admin_token)).get_json()["id"]

        notif_resp = client.post(
            url("/notifications"),
            json={"type": "Richiesta Riparazione", "asset_id": asset_id, "message": "Non si accende più"},
            headers=auth(emp_token)
        )
        assert notif_resp.status_code == 201
        notif_id = notif_resp.get_json()["id"]

        # L'admin accetta la richiesta -> l'asset passa automaticamente a "In riparazione"
        assert client.put(
            url(f"/notifications/{notif_id}/resolve"),
            json={"action": "approvata"},
            headers=auth(admin_token)
        ).status_code == 200

        updated = client.get(url(f"/assets/{asset_id}"), headers=auth(admin_token)).get_json()
        assert updated["status"] == "In riparazione"
        
# =====================================================================
# 9. CONFORMITÀ GDPR (EXPORT, ANONIMIZZAZIONE, REDAZIONE PII, RETENTION, PRIVACY)
# =====================================================================

class TestGdprCompliance:
    def test_privacy_notice_pubblica(self, client):
        # La pagina informativa /privacy deve essere accessibile senza login
        resp = client.get(url("/privacy"))
        assert resp.status_code == 200
        assert "Informativa sul Trattamento dei Dati Personali" in resp.get_data(as_text=True)

    def test_gdpr_export_me_e_admin_json_e_pdf(self, client, admin_token, employee):
        emp_user, emp_token = employee
        uid_emp = user_id(client, admin_token, emp_user)

        assert client.get(url("/users/me/gdpr-export")).status_code == 401
        assert client.get(url(f"/users/{uid_emp}/gdpr-export"), headers=auth(emp_token)).status_code == 403

        # Il dipendente esporta i propri dati in JSON e in PDF
        me_json = client.get(url("/users/me/gdpr-export"), headers=auth(emp_token))
        assert me_json.status_code == 200
        data = me_json.get_json()
        assert data["profile"]["username"] == emp_user
        assert "assigned_assets" in data
        assert "audit_logs" in data

        me_pdf = client.get(url("/users/me/gdpr-export?format=pdf"), headers=auth(emp_token))
        assert me_pdf.status_code == 200
        assert me_pdf.data.startswith(b"%PDF")

        # L'Admin esporta i dati dello specifico utente
        adm_json = client.get(url(f"/users/{uid_emp}/gdpr-export"), headers=auth(admin_token))
        assert adm_json.status_code == 200
        assert adm_json.get_json()["profile"]["id"] == uid_emp

    def test_gdpr_erase_admin_only_rientro_beni_e_anonimizzazione(self, client, admin_token, employee):
        emp_user, emp_token = employee
        uid_emp = user_id(client, admin_token, emp_user)

        asset = new_asset(assigned_to=emp_user, name=f"GdprAsset-{uid()}")
        asset_id = client.post(url("/assets"), json=asset, headers=auth(admin_token)).get_json()["id"]

        # Un dipendente non può eseguire gdpr-erase
        assert client.delete(url(f"/users/{uid_emp}/gdpr-erase"), headers=auth(emp_token)).status_code == 403

        # Senza gestire i beni assegnati -> 409 Conflict
        assert client.delete(url(f"/users/{uid_emp}/gdpr-erase"), headers=auth(admin_token)).status_code == 409

        # Admin esegue anonimizzazione con rientro in magazzino
        erase_resp = client.delete(
            url(f"/users/{uid_emp}/gdpr-erase"),
            json={"unassign_assets": True},
            headers=auth(admin_token)
        )
        assert erase_resp.status_code == 200
        assert erase_resp.get_json()["anonymized_username"] == f"deleted_user_{uid_emp}"

        # Il token del dipendente è immediatamente revocato e il bene è in magazzino
        assert client.get(url("/assets"), headers=auth(emp_token)).status_code == 401
        updated_asset = client.get(url(f"/assets/{asset_id}"), headers=auth(admin_token)).get_json()
        assert updated_asset["assigned_to"] is None
        assert updated_asset["status"] == "In magazzino"

        # Profilo utente anonimizzato su GET /users, e seconda cancellazione bloccata (400)
        users = client.get(url("/users"), headers=auth(admin_token)).get_json()
        erased_u = next(u for u in users if u["id"] == uid_emp)
        assert erased_u["username"] == f"deleted_user_{uid_emp}"
        assert erased_u["full_name"] == "Utente Rimosso"
        assert erased_u["gdpr_erased_at"] is not None

        assert client.delete(url(f"/users/{uid_emp}/gdpr-erase"), headers=auth(admin_token)).status_code == 400
        assert client.post(url(f"/users/{uid_emp}/reset"), headers=auth(admin_token)).status_code == 400

    def test_audit_log_redazione_pii(self):
        from models import AuditLog

        redacted = AuditLog.redact_pii({
            "email": "mario@azienda.com",
            "full_name": "Mario Rossi",
            "password": "Segreta!123",
            "role": "dipendente",
        })
        assert redacted["email"] == "[REDACTED]"
        assert redacted["full_name"] == "[REDACTED]"
        assert redacted["password"] == "[REDACTED]"
        assert redacted["role"] == "dipendente"

    def test_cli_purge_audit_logs_retention(self, admin_token, client):
        from datetime import timedelta

        from database import db
        from models import AuditLog, utcnow_naive

        # Genera almeno un log recente poi inserisce un log scaduto (>400 giorni)
        client.get(url("/users"), headers=auth(admin_token))
        with app.app_context():
            old_log = AuditLog(
                actor_user_id=None,
                action="OLD_TEST_EVENT",
                entity_type="System",
                timestamp=utcnow_naive() - timedelta(days=400),
            )
            db.session.add(old_log)
            db.session.commit()
            old_id = old_log.id

        runner = app.test_cli_runner()
        result = runner.invoke(args=["purge-audit-logs", "--days", "365"])
        assert result.exit_code == 0, result.output

        with app.app_context():
            assert db.session.get(AuditLog, old_id) is None