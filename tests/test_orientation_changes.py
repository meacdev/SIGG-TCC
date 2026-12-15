"""RF05: troca de orientador com justificativa e aviso a quem foi substituído."""

import pytest
from sqlalchemy import select

from backend.academic_models import NotificacaoAcademica
from backend.db import db, utcnow
from backend.defense_models import Banca, Orientacao
from backend.models import Auditoria, AuditoriaAlteracao
from tests.conftest import headers
from tests.test_corrections import concluded_defense
from tests.test_works import registered_work as registered_work
from tests.test_works import student as student
from tests.test_works import work_payload as work_payload


@pytest.fixture
def substitute(signup, login):
    user = signup(nome_usuario="Docente Substituto")
    user["headers"] = headers(login(user)["access_token"])
    return user


@pytest.fixture
def swap(client, teacher, created_class, registered_work):
    class_id = created_class.json["data"]["id_turma"]
    work_id = registered_work.json["data"]["id_trabalho_tcc"]
    path = f"/api/v1/turmas/{class_id}/orientacoes/{work_id}"

    def run(user=None, **data):
        user = user or teacher
        current = client.get(path, headers=teacher["headers"])
        assert current.status_code == 200, current.json
        return client.post(
            path + "/troca",
            headers={**user["headers"], "If-Match": current.headers["ETag"]},
            json={"papel": "orientador", "justificativa": "Mudança de tema", **data},
        )

    run.path, run.class_id, run.work_id = path, class_id, work_id
    return run


def answer(client, user, orientation_id, etag="qualquer"):
    return client.post(
        f"/api/v1/orientacoes/{orientation_id}/resposta",
        headers={**user["headers"], "If-Match": etag},
        json={"decisao": "aceito"},
    )


def test_replaced_advisor_cannot_accept_and_sees_the_notice(
    app, client, teacher, student, substitute, swap, registered_work
):
    old = registered_work.json["data"]["orientacoes"][0]
    stale_page = client.get(f"/api/v1/orientacoes/{swap.work_id}", headers=teacher["headers"])
    result = swap(id_professor=substitute["id_usuario"])
    assert result.status_code == 200, result.json
    data = result.json["data"]
    assert [(o["nome"], o["situacao"]) for o in data["orientacoes"]] == [
        ("Docente Substituto", "pendente")
    ]
    assert data["historico"][0]["justificativa"] == "Mudança de tema"
    assert data["historico"][0]["responsavel"] == "Professor Teste"

    # A tela que já estava aberta (ETag antigo) e uma nova tentativa recebem o mesmo motivo.
    for etag in (stale_page.headers["ETag"], "qualquer"):
        denied = answer(client, teacher, old["id_orientacao"], etag)
        assert denied.status_code == 409
        assert denied.json["error"]["code"] == "ORIENTACAO_ENCERRADA"
        assert "mudou de orientador" in denied.json["error"]["message"]
    opened = client.get(f"/api/v1/orientacoes/{swap.work_id}", headers=teacher["headers"])
    assert opened.status_code == 409
    assert client.get("/api/v1/orientacoes", headers=teacher["headers"]).json["data"] == []
    closed = client.get("/api/v1/orientacoes/encerradas", headers=teacher["headers"]).json["data"]
    assert closed[0]["id_trabalho_tcc"] == swap.work_id
    assert closed[0]["substituido"] is True
    assert "justificativa" not in closed[0]

    # O substituto responde normalmente e não vê vínculo encerrado.
    current = client.get(f"/api/v1/orientacoes/{swap.work_id}", headers=substitute["headers"])
    new_link = current.json["data"]["orientacoes"][0]["id_orientacao"]
    accepted = answer(client, substitute, new_link, current.headers["ETag"])
    assert accepted.status_code == 200, accepted.json
    assert (
        client.get("/api/v1/orientacoes/encerradas", headers=substitute["headers"]).json["data"]
        == []
    )
    with app.app_context():
        record = db.session.get(Orientacao, old["id_orientacao"])
        assert record.situacao_aceite_orientacao == "pendente"
        assert record.id_usuario_encerramento == teacher["id_usuario"]
        event = db.session.scalar(
            select(Auditoria).where(Auditoria.acao_auditoria == "troca_orientacao")
        )
        assert event.justificativa_auditoria == "Mudança de tema"
        change = db.session.scalar(
            select(AuditoriaAlteracao).where(AuditoriaAlteracao.id_auditoria == event.id_auditoria)
        )
        assert change.valor_novo_auditoria_alteracao == str(substitute["id_usuario"])
    addresses = [message[0] for message in app.outbox[-3:]]
    assert addresses == [
        substitute["email_usuario"],
        teacher["email_usuario"],
        student["email_usuario"],
    ]


def test_unlink_lets_the_student_choose_again_and_cancels_queued_invite(
    app, client, teacher, student, substitute, swap, work_payload, registered_work
):
    old = registered_work.json["data"]["orientacoes"][0]
    with app.app_context():
        queued = db.session.scalar(
            select(NotificacaoAcademica).where(
                NotificacaoAcademica.id_orientacao == old["id_orientacao"]
            )
        )
        queued.situacao_notificacao = "falha"
        db.session.commit()
        identifier = queued.id_notificacao
    result = swap(id_professor=None)
    assert result.status_code == 200, result.json
    assert result.json["data"]["orientacoes"] == []
    denied = answer(client, teacher, old["id_orientacao"])
    assert denied.json["error"]["code"] == "ORIENTACAO_ENCERRADA"
    assert "encerrou este vínculo" in denied.json["error"]["message"]
    with app.app_context():
        stored = db.session.get(NotificacaoAcademica, identifier)
        assert stored.situacao_notificacao == "cancelada"
    mine = client.get("/api/v1/meu-trabalho", headers=student["headers"])
    chosen = client.put(
        "/api/v1/meu-trabalho",
        headers={**student["headers"], "If-Match": mine.headers["ETag"]},
        json={**work_payload, "id_orientador": substitute["id_usuario"]},
    )
    assert chosen.status_code == 200, chosen.json
    assert chosen.json["data"]["orientacoes"][0]["nome"] == "Docente Substituto"
    assert swap(papel="coorientador").status_code == 404


def test_swap_rules_and_permissions(app, client, teacher, student, substitute, swap):
    assert swap(justificativa="   ").status_code == 422
    assert swap(papel="suplente").status_code == 422
    assert swap(id_professor=999999).json["error"]["code"] == "DOCENTE_INVALIDO"
    same = swap(id_professor=teacher["id_usuario"])
    assert same.json["error"]["code"] == "ORIENTADOR_REPETIDO"
    assert swap(substitute).status_code == 403
    assert swap(student).status_code == 403
    body = {"papel": "orientador", "justificativa": "Motivo"}
    missing = client.post(swap.path + "/troca", headers=teacher["headers"], json=body)
    assert missing.status_code == 428
    stale = client.post(
        swap.path + "/troca", headers={**teacher["headers"], "If-Match": '"x"'}, json=body
    )
    assert stale.status_code == 412
    absent = f"/api/v1/turmas/{swap.class_id}/orientacoes/999999"
    assert client.get(absent, headers=teacher["headers"]).status_code == 404
    listing = client.get(
        f"/api/v1/turmas/{swap.class_id}/orientacoes", headers=teacher["headers"]
    ).json
    assert listing["meta"]["total"] == 1
    assert listing["data"][0]["historico"] == []
    # A escolha do substituto usa o mesmo catálogo do estudante; docentes comuns não o consultam.
    catalog = "/api/v1/professores-orientacao"
    assert client.get(catalog, headers=teacher["headers"]).status_code == 200
    assert client.get(catalog, headers=substitute["headers"]).status_code == 403
    assert (
        client.get("/api/v1/orientacoes/encerradas", headers=student["headers"]).status_code == 403
    )


def test_swap_with_scheduled_or_evaluated_defense(
    app, teacher, substitute, swap, registered_work, tmp_path
):
    app.config["PRIVATE_STORAGE_DIR"] = str(tmp_path)
    defense = concluded_defense(app, registered_work.json["data"], teacher["id_usuario"])
    with app.app_context():
        banca = db.session.get(Banca, defense["id_banca"])
        banca.situacao_banca, banca.resultado_banca = "agendada", None
        banca.snapshot_avaliacao_banca = {"criterios": []}
        banca.data_conclusao_banca = utcnow()
        db.session.commit()
    blocked = swap(id_professor=substitute["id_usuario"])
    assert blocked.status_code == 409
    assert blocked.json["error"]["code"] == "BANCA_EM_AVALIACAO"
    with app.app_context():
        db.session.get(Banca, defense["id_banca"]).snapshot_avaliacao_banca = db.null()
        db.session.commit()
    allowed = swap(id_professor=substitute["id_usuario"])
    assert allowed.status_code == 200, allowed.json
    assert "Reagende a banca" in allowed.json["message"]
