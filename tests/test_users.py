import pytest
from sqlalchemy import func, select

from backend.db import db
from backend.models import Auditoria, Usuario
from backend.security import hasher
from tests.conftest import headers


def test_signup_hash_timestamp_and_optional_fields(app, signup, password):
    user = signup(
        email_usuario="PROFESSOR@uea.edu.br",
        areas_interesse=["IA", "IA", "Engenharia"],
        url_lattes_professor="https://lattes.cnpq.br/123",
    )
    assert user["email_usuario"] == "professor@uea.edu.br"
    # CR-2026-0006: the teacher record brings the base profile with it.
    assert user["perfis"] == ["professor"]
    assert user["data_criacao_usuario"].endswith("Z")
    assert sorted(user["professor"]["areas_interesse"]) == ["Engenharia", "IA"]
    with app.app_context():
        row = db.session.get(Usuario, user["id_usuario"])
        assert row.hash_senha_usuario != password
        assert row.hash_senha_usuario.startswith("$argon2id$")
        assert hasher.verify(row.hash_senha_usuario, password)
        assert db.session.scalar(select(func.count()).select_from(Auditoria)) == 1


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("email_usuario", "inválido", "UC_01_M03"),
        ("nome_usuario", " ", "VALIDACAO"),
        ("nome_usuario", " Al ", "VALIDACAO"),
        ("nome_usuario", "x" * 101, "VALIDACAO"),
        ("senha", "curta", "SENHA_INVALIDA"),
        ("senha", "Ab1!xyz", "SENHA_INVALIDA"),
        ("senha", "semmaiuscula1!", "SENHA_INVALIDA"),
        ("senha", "SemNumero!!", "SENHA_INVALIDA"),
        ("senha", "SemEspecial12", "SENHA_INVALIDA"),
        ("senha", "A1!" + "x" * 126, "SENHA_INVALIDA"),
        ("cpf_usuario", "123.456.789-00", "CPF_INVALIDO"),
        ("cpf_usuario", "111.111.111-11", "CPF_INVALIDO"),
        ("cpf_usuario", 52998224725, "CPF_INVALIDO"),
        ("telefone_usuario", "123", "TELEFONE_INVALIDO"),
        ("telefone_usuario", "92 9999-abcd", "TELEFONE_INVALIDO"),
        ("titulacao_professor", "graduado", "VALIDACAO"),
        ("titulacao_professor", None, "UC_01_M02"),
        ("url_lattes_professor", "javascript:alert(1)", "URL_INVALIDA"),
        ("url_lattes_professor", "https://", "URL_INVALIDA"),
        ("url_lattes_professor", "https://example.com/lattes.cnpq.br/1", "URL_INVALIDA"),
        ("tipo_professor", "externo", "UC_01_M02"),
        ("areas_interesse", "IA", "VALIDACAO"),
        ("tipo_cadastro", "admin", "VALIDACAO"),
    ],
)
def test_registration_validation(client, password, field, value, code):
    payload = {
        "nome_usuario": "Nome",
        "email_usuario": "pessoa@uea.edu.br",
        "senha": password,
        "titulacao_professor": "mestre",
        field: value,
    }
    response = client.post("/api/v1/usuarios", json=payload)
    assert response.status_code == 422
    assert response.json["error"]["code"] == code


def test_title_is_stored_with_dictionary_spelling(app, signup):
    user = signup(titulacao_professor="DOUTOR")
    assert user["professor"]["titulacao_professor"] == "Doutor"
    external = signup(tipo_professor="externo", instituicao_origem_professor="UFAM")
    assert external["professor"]["tipo_professor"] == "externo"


def test_duplicate_email_is_case_insensitive(client, signup, password):
    signup(email_usuario="pessoa@uea.edu.br")
    response = client.post(
        "/api/v1/usuarios",
        json={
            "nome_usuario": "Outra",
            "email_usuario": "PESSOA@uea.edu.br",
            "senha": password,
            "titulacao_professor": "doutor",
        },
    )
    assert response.status_code == 409
    assert response.json["error"]["code"] == "UC_01_M04"


@pytest.mark.parametrize("data", [{}, {"perfis": ["coordenador"]}, []])
def test_missing_fields_and_mass_assignment(client, data):
    assert client.post("/api/v1/usuarios", json=data).status_code == 422


def test_student_registration(client, password):
    payload = {
        "nome_usuario": "Estudante",
        "email_usuario": "aluno@uea.edu.br",
        "senha": password,
        "tipo_cadastro": "estudante",
        "matricula_estudante": "00012",
        "id_curso": 1,
    }
    response = client.post("/api/v1/usuarios", json=payload)
    assert response.status_code == 201, response.json
    assert response.json["data"]["perfis"] == ["estudante"]
    assert response.json["data"]["estudante"]["matricula_estudante"] == "00012"
    payload["email_usuario"] = "outro@uea.edu.br"
    assert client.post("/api/v1/usuarios", json=payload).status_code == 409
    payload["id_curso"] = 999
    assert client.post("/api/v1/usuarios", json=payload).status_code == 422
    payload["titulacao_professor"] = "mestre"
    assert client.post("/api/v1/usuarios", json=payload).status_code == 422


def test_profile_update_and_logical_deletion(client, signup, login, password, app):
    user = signup()
    auth = headers(login(user)["access_token"])
    response = client.get("/api/v1/usuarios/me", headers=auth)
    tag = response.headers["ETag"]
    assert "hash_senha" not in str(response.json)
    assert client.patch("/api/v1/usuarios/me", headers=auth, json={}).status_code == 428
    changed = client.patch(
        "/api/v1/usuarios/me",
        headers=auth | {"If-Match": tag},
        json={
            "nome_usuario": "Novo Nome",
            "titulacao_professor": "doutor",
            "areas_interesse": ["IA"],
            "instituicao_origem_professor": "UFAM",
            "url_lattes_professor": "https://lattes.cnpq.br/456",
        },
    )
    assert changed.status_code == 200, changed.json
    assert changed.json["data"]["nome_usuario"] == "Novo Nome"
    assert changed.headers["ETag"] != tag
    assert (
        client.patch(
            "/api/v1/usuarios/me",
            headers=auth | {"If-Match": tag},
            json={"nome_usuario": "Perdido"},
        ).status_code
        == 412
    )
    delete_headers = auth | {"If-Match": changed.headers["ETag"]}
    assert (
        client.delete(
            "/api/v1/usuarios/me", headers=delete_headers, json={"senha_atual": "errada"}
        ).status_code
        == 401
    )
    assert (
        client.delete(
            "/api/v1/usuarios/me", headers=delete_headers, json={"senha_atual": password}
        ).status_code
        == 204
    )
    assert client.get("/api/v1/usuarios/me", headers=auth).status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login", json={"email_usuario": user["email_usuario"], "senha": password}
        ).status_code
        == 403
    )
    with app.app_context():
        assert db.session.get(Usuario, user["id_usuario"]).ativo_usuario is False


def test_email_change_requires_password_and_revokes_session(client, signup, login, password):
    user = signup()
    auth = headers(login(user)["access_token"])
    tag = client.get("/api/v1/usuarios/me", headers=auth).headers["ETag"]
    data = {"email_usuario": "novo@uea.edu.br"}
    assert (
        client.patch("/api/v1/usuarios/me", headers=auth | {"If-Match": tag}, json=data).status_code
        == 401
    )
    data["senha_atual"] = password
    assert (
        client.patch("/api/v1/usuarios/me", headers=auth | {"If-Match": tag}, json=data).status_code
        == 200
    )
    assert client.get("/api/v1/usuarios/me", headers=auth).status_code == 401


def test_minimum_password_policy_is_accepted(signup):
    assert signup(senha="Abcdef1!")["email_usuario"]


def test_cpf_and_phone_are_optional_normalized_and_unique(client, signup, login, password):
    assert signup()["cpf_usuario"] is None
    user = signup(cpf_usuario="529.982.247-25", telefone_usuario="(92) 99999-9999")
    assert user["cpf_usuario"] == "52998224725"
    assert user["telefone_usuario"] == "92999999999"
    response = client.post(
        "/api/v1/usuarios",
        json={
            "nome_usuario": "Outra Pessoa",
            "email_usuario": "outra@uea.edu.br",
            "senha": password,
            "titulacao_professor": "mestre",
            "cpf_usuario": "52998224725",
        },
    )
    assert response.status_code == 409
    assert response.json["error"]["code"] == "CPF_DUPLICADO"

    other = signup(cpf_usuario="11144477735")
    auth = headers(login(other)["access_token"])
    tag = client.get("/api/v1/usuarios/me", headers=auth).headers["ETag"]
    duplicate = client.patch(
        "/api/v1/usuarios/me",
        headers=auth | {"If-Match": tag},
        json={"cpf_usuario": "529.982.247-25"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json["error"]["code"] == "CPF_DUPLICADO"
    # Keeping one's own CPF is not a duplicate; null clears the phone.
    changed = client.patch(
        "/api/v1/usuarios/me",
        headers=auth | {"If-Match": tag},
        json={"cpf_usuario": "111.444.777-35", "telefone_usuario": "+55 92 3333-4444"},
    )
    assert changed.status_code == 200, changed.json
    assert changed.json["data"]["telefone_usuario"] == "559233334444"
    cleared = client.patch(
        "/api/v1/usuarios/me",
        headers=auth | {"If-Match": changed.headers["ETag"]},
        json={"cpf_usuario": None, "telefone_usuario": ""},
    )
    assert cleared.status_code == 200, cleared.json
    assert cleared.json["data"]["cpf_usuario"] is None
    assert cleared.json["data"]["telefone_usuario"] is None


def test_student_can_update_contact_fields(client, password, login):
    payload = {
        "nome_usuario": "Estudante",
        "email_usuario": "contato@uea.edu.br",
        "senha": password,
        "tipo_cadastro": "estudante",
        "matricula_estudante": "00099",
        "id_curso": 1,
    }
    user = client.post("/api/v1/usuarios", json=payload).json["data"]
    auth = headers(login(user)["access_token"])
    tag = client.get("/api/v1/usuarios/me", headers=auth).headers["ETag"]
    response = client.patch(
        "/api/v1/usuarios/me",
        headers=auth | {"If-Match": tag},
        json={"telefone_usuario": "92988887777"},
    )
    assert response.status_code == 200, response.json
    assert response.json["data"]["telefone_usuario"] == "92988887777"


def test_public_registration_requires_institutional_email_except_for_external_teachers(
    client, password
):
    data = {
        "nome_usuario": "Pessoa Teste",
        "email_usuario": "pessoa@example.com",
        "senha": password,
        "titulacao_professor": "mestre",
    }
    rejected = client.post("/api/v1/usuarios", json=data)
    assert rejected.status_code == 422
    assert rejected.json["error"]["code"] == "UC_01_M05"
    external = client.post(
        "/api/v1/usuarios",
        json={**data, "tipo_professor": "externo", "instituicao_origem_professor": "UFAM"},
    )
    assert external.status_code == 201, external.json
