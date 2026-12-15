from datetime import timedelta

import pytest
from sqlalchemy import select

from backend.academic_models import NotificacaoAcademica
from backend.db import db, utcnow
from backend.defense_models import Matricula
from backend.models import Turma
from backend.services import academic_mail


@pytest.fixture
def student(client, password, login):
    response = client.post(
        "/api/v1/usuarios",
        json={
            "nome_usuario": "Estudante Teste",
            "email_usuario": "estudante@uea.edu.br",
            "senha": password,
            "tipo_cadastro": "estudante",
            "id_curso": 1,
            "matricula_estudante": "000123",
        },
    )
    assert response.status_code == 201
    user = response.json["data"]
    user["headers"] = {"Authorization": f"Bearer {login(user)['access_token']}"}
    return user


def test_enroll_search_duplicate_remove_history_and_reenroll(
    app, client, created_class, teacher, student
):
    class_id = created_class.json["data"]["id_turma"]
    base = f"/api/v1/turmas/{class_id}"
    headers = teacher["headers"]
    assert (
        client.get(base + "/estudantes?q=000", headers=headers).json["data"][0]["id_estudante"]
        == student["id_usuario"]
    )
    assert client.get(base + "/estudantes?q=%25%25", headers=headers).json["data"] == []
    response = client.post(
        base + "/matriculas", headers=headers, json={"id_estudante": student["id_usuario"]}
    )
    assert response.status_code == 201, response.json
    assert response.json["data"]["notificacao"] == "enviada"
    assert app.outbox[0][0] == student["email_usuario"]
    assert "Confirmação de matrícula" in app.outbox[0][1]
    identifier = response.json["data"]["id_matricula"]
    assert (
        client.post(
            base + "/matriculas", headers=headers, json={"id_estudante": student["id_usuario"]}
        ).status_code
        == 409
    )
    assert (
        len(client.get("/api/v1/minhas-matriculas", headers=student["headers"]).json["data"]) == 1
    )
    removal = base + f"/matriculas/{identifier}"
    payload = {
        "confirmacao": f"{student['nome_usuario']}/{created_class.json['data']['codigo_turma']}",
    }
    assert client.delete(removal, headers=headers, json=payload).status_code == 428
    version = {**headers, "If-Match": response.headers["ETag"]}
    assert (
        client.delete(
            removal, headers=version, json={**payload, "confirmacao": "errada"}
        ).status_code
        == 422
    )
    removed = client.delete(removal, headers=version, json=payload)
    assert removed.status_code == 200, removed.json
    assert removed.json["data"]["notificacao"] == "enviada"
    assert len(app.outbox) == 2
    assert client.get("/api/v1/minhas-matriculas", headers=student["headers"]).json["data"] == []
    enrolled = client.post(
        base + "/matriculas", headers=headers, json={"id_estudante": student["id_usuario"]}
    )
    assert enrolled.json["data"]["id_matricula"] == identifier
    assert client.delete(removal, headers=version, json=payload).status_code == 412
    with app.app_context():
        assert db.session.query(Matricula).count() == 1
        academic_mail.deliver()
    assert len(app.outbox) == 3


def test_self_enrollment_scope_expiry_and_rotation(
    app, client, teacher, created_class, student, signup, login
):
    base = "/api/v1/matriculas/autoinscricao"
    code = created_class.json["data"]["codigo_acesso"]
    assert (
        client.post(base, headers=teacher["headers"], json={"codigo_acesso": code}).status_code
        == 403
    )
    wrong = client.post(
        "/api/v1/usuarios",
        json={
            "nome_usuario": "Outro estudante",
            "email_usuario": "outro@uea.edu.br",
            "senha": "Senha de teste UC04 123",
            "tipo_cadastro": "estudante",
            "id_curso": 2,
            "matricula_estudante": "000999",
        },
    ).json["data"]
    headers = {"Authorization": f"Bearer {login(wrong, 'Senha de teste UC04 123')['access_token']}"}
    assert client.post(base, headers=headers, json={"codigo_acesso": code}).status_code == 422
    assert (
        client.get(
            f"/api/v1/turmas/{created_class.json['data']['id_turma']}/estudantes?q=00",
            headers=student["headers"],
        ).status_code
        == 403
    )
    with app.app_context():
        turma = db.session.get(Turma, created_class.json["data"]["id_turma"])
        turma.data_expiracao_acesso_turma = utcnow() - timedelta(minutes=1)
        db.session.commit()
    assert (
        client.post(base, headers=student["headers"], json={"codigo_acesso": code}).status_code
        == 422
    )
    class_path = f"/api/v1/turmas/{created_class.json['data']['id_turma']}"
    etag = client.get(class_path, headers=teacher["headers"]).headers["ETag"]
    new = client.post(
        class_path + "/codigo-acesso", headers={**teacher["headers"], "If-Match": etag}
    ).json["data"]["codigo_acesso"]
    assert (
        client.post(base, headers=student["headers"], json={"codigo_acesso": code}).status_code
        == 422
    )
    confirm = client.post(base, headers=student["headers"], json={"codigo_acesso": new})
    assert confirm.status_code == 201
    assert confirm.json["data"]["notificacao"] == "enviada"
    assert len(app.outbox) == 1
    assert app.outbox[0][0] == student["email_usuario"]


def test_failed_email_is_persisted_and_retried(app, client, created_class, teacher, student):
    base = f"/api/v1/turmas/{created_class.json['data']['id_turma']}/matriculas"
    response = client.post(
        base, headers=teacher["headers"], json={"id_estudante": student["id_usuario"]}
    )

    def fail(*args):
        raise OSError("Simulated transport failure")

    app.config["MAIL_SENDER"] = fail
    removed = client.delete(
        base + f"/{response.json['data']['id_matricula']}",
        headers={**teacher["headers"], "If-Match": response.headers["ETag"]},
        json={
            "confirmacao": (
                f"{student['nome_usuario']}/{created_class.json['data']['codigo_turma']}"
            ),
        },
    )
    assert removed.status_code == 200
    assert removed.json["data"]["notificacao"] == "falha"
    app.config["MAIL_SENDER"] = lambda *args: app.outbox.append(args)
    with app.app_context():
        academic_mail.deliver()
        item = db.session.scalar(
            select(NotificacaoAcademica).where(
                NotificacaoAcademica.tipo_notificacao == "remocao_matricula"
            )
        )
        assert item.situacao_notificacao == "enviada"
        assert item.tentativas_notificacao == 2
    assert len(app.outbox) == 2


def test_student_attends_a_single_active_class(
    client, created_class, class_payload, teacher, student
):
    headers = teacher["headers"]
    first = created_class.json["data"]
    other = client.post(
        "/api/v1/turmas", headers=headers, json={**class_payload, "codigo_turma": "ESTCOMP02"}
    ).json["data"]
    body = {"id_estudante": student["id_usuario"]}
    enrolled = client.post(
        f"/api/v1/turmas/{first['id_turma']}/matriculas", headers=headers, json=body
    )
    assert enrolled.status_code == 201
    second = f"/api/v1/turmas/{other['id_turma']}/matriculas"
    refused = client.post(second, headers=headers, json=body)
    assert refused.status_code == 409
    assert refused.json["error"]["code"] == "MATRICULA_EXISTENTE"
    assert first["codigo_turma"] in refused.json["error"]["message"]
    removal = client.delete(
        f"/api/v1/turmas/{first['id_turma']}/matriculas/{enrolled.json['data']['id_matricula']}",
        headers={**headers, "If-Match": enrolled.headers["ETag"]},
        json={"confirmacao": f"{student['nome_usuario']}/{first['codigo_turma']}"},
    )
    assert removal.status_code == 200, removal.json
    assert client.post(second, headers=headers, json=body).status_code == 201
