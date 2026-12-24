from tests.factories import PASSWORD

API = "/api/v1"


def login(client, email: str, password: str = PASSWORD) -> dict:
    response = client.post(f"{API}/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    me = response.json()
    client.headers["X-CSRF-Token"] = me["csrf_token"]
    return me


def code(response) -> str:
    return response.json()["error"]["code"]
