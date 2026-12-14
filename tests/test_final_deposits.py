"""RF15: solicitação de ficha, entrega definitiva e aceite do professor da disciplina."""

from io import BytesIO

import pytest
from sqlalchemy import select

from backend.db import db, utcnow
from backend.defense_models import Etapa, TrabalhoTcc
from backend.document_models import Documento, EntregaCorrecao, EntregaFinal
from backend.models import Auditoria, Turma
from backend.services import pdf_storage
from tests.conftest import headers
from tests.test_corrections import concluded_defense, pdf_bytes
from tests.test_works import registered_work as registered_work
from tests.test_works import student as student
from tests.test_works import work_payload as work_payload

MINE = "/api/v1/minha-entrega-final"


def release_minutes(app, defense, user_id):
    """Correções aprovadas e ata assinada liberada, como ao fim do UC11."""
    with app.app_context():
        file = pdf_storage.save(pdf_bytes("Corrigido"), "corrigido.pdf", user_id)
        db.session.add(
            EntregaCorrecao(
                id_solicitacao_correcao=defense["id_solicitacao"],
                id_arquivo_pdf=file.id_arquivo_pdf,
                situacao_entrega_correcao="aprovado",
                id_docente_validacao=user_id,
                data_validacao_entrega_correcao=utcnow(),
            )
        )
        document = db.session.scalar(select(Documento))
        document.data_liberacao_estudante_documento_oficial = utcnow()
        db.session.commit()


@pytest.fixture
def deposit(app, teacher, registered_work, tmp_path):
    app.config["PRIVATE_STORAGE_DIR"] = str(tmp_path)
    work = registered_work.json["data"]
    with app.app_context():
        stage = db.session.get(Etapa, work["id_etapa"])
        turma = db.session.get(Turma, stage.matricula.id_turma)
        turma.nivel_turma = 2
        class_id = turma.id_turma
        db.session.commit()
    defense = concluded_defense(app, work, teacher["id_usuario"], signed=True)
    return {
        **defense,
        "id_trabalho_tcc": work["id_trabalho_tcc"],
        "staff": f"/api/v1/turmas/{class_id}/entregas-finais",
        "stage": f"/api/v1/turmas/{class_id}/entregas-finais/{work['id_etapa']}",
    }


def send(client, student, *, confirmed="true", content=None):
    return client.post(
        MINE + "/arquivos",
        headers=student["headers"],
        data={
            "arquivo": (BytesIO(content or pdf_bytes("Definitiva")), "tcc-final.pdf"),
            "confirmacao": confirmed,
        },
    )


def test_deposit_waits_for_released_minutes(app, client, student, teacher, deposit):
    waiting = client.get(MINE, headers=student["headers"]).json["data"]
    assert waiting["situacao"] == "aguardando_ata"
    assert waiting["pode_enviar"] is False
    assert send(client, student).json["error"]["code"] == "ATA_NAO_LIBERADA"
    release_minutes(app, deposit, teacher["id_usuario"])
    ready = client.get(MINE, headers=student["headers"]).json["data"]
    assert ready["situacao"] == "aguardando_envio" and ready["pode_enviar"] is True
    assert len(ready["componentes"]) == 5


def test_ficha_return_and_acceptance_conclude_the_work(app, client, student, teacher, deposit):
    release_minutes(app, deposit, teacher["id_usuario"])
    ficha = {"numero_folhas": 64, "assuntos": ["Gestão de TCC", "Software"]}
    created = client.put(MINE + "/ficha", headers=student["headers"], json=ficha)
    assert created.status_code == 201, created.json
    updated = client.put(
        MINE + "/ficha", headers=student["headers"], json={**ficha, "numero_folhas": 70}
    )
    assert updated.status_code == 200
    assert updated.json["data"]["ficha"]["numero_folhas"] == 70
    for invalid in ({**ficha, "assuntos": []}, {**ficha, "numero_folhas": 0}):
        assert (
            client.put(MINE + "/ficha", headers=student["headers"], json=invalid).status_code == 422
        )

    refused = send(client, student, confirmed="false")
    assert refused.json["error"]["code"] == "COMPONENTES_NAO_CONFIRMADOS"
    assert send(client, student, content=b"texto").json["error"]["code"] == "PDF_INVALIDO"
    missing = client.post(MINE + "/arquivos", headers=student["headers"], data={})
    assert missing.json["error"]["code"] == "PDF_OBRIGATORIO"

    sent = send(client, student)
    assert sent.status_code == 201, sent.json
    first = sent.json["data"]["entregas"][0]
    assert len(first["sha256"]) == 64
    assert app.outbox[-1][0] == teacher["email_usuario"]
    assert send(client, student).json["error"]["code"] == "ENTREGA_EM_ANALISE"

    listing = client.get(deposit["staff"], headers=teacher["headers"]).json["data"]
    assert [item["situacao"] for item in listing] == ["pendente"]
    assert listing[0]["ficha"]["assuntos"] == ["Gestão de TCC", "Software"]

    def decide(**data):
        return client.post(
            deposit["stage"] + "/parecer",
            headers=teacher["headers"],
            json={"id_entrega": first["id_entrega"], **data},
        )

    assert decide(parecer="rejeitada").json["error"]["code"] == "JUSTIFICATIVA_OBRIGATORIA"
    returned = decide(parecer="rejeitada", justificativa="Falta a ata assinada.")
    assert returned.status_code == 200, returned.json
    assert returned.json["data"]["nota_liberada"] is False
    assert app.outbox[-1][0] == student["email_usuario"]
    assert "Falta a ata assinada." in app.outbox[-1][2]

    second = send(client, student).json["data"]["entregas"][0]
    assert second["versao"] == 2
    # O parecer da versão antiga não pode cair sobre a nova.
    assert decide(parecer="aceita").json["error"]["code"] == "PARECER_REGISTRADO"
    accepted = client.post(
        deposit["stage"] + "/parecer",
        headers=teacher["headers"],
        json={"id_entrega": second["id_entrega"], "parecer": "aceita"},
    )
    assert accepted.status_code == 200, accepted.json
    data = accepted.json["data"]
    assert data["situacao"] == "aceita" and data["nota_liberada"] is True
    assert data["defesa"]["media_final"] == "7.50"
    assert send(client, student).json["error"]["code"] == "ENTREGA_ACEITA"
    assert (
        client.put(MINE + "/ficha", headers=student["headers"], json=ficha).json["error"]["code"]
        == "ENTREGA_ACEITA"
    )
    with app.app_context():
        work = db.session.get(TrabalhoTcc, deposit["id_trabalho_tcc"])
        assert work.situacao_trabalho_tcc == "concluido"
        assert work.data_conclusao_trabalho_tcc is not None
        assert db.session.scalar(select(Etapa)).situacao_etapa_trabalho == "concluida"
        assert [
            item.situacao_entrega_final
            for item in db.session.scalars(
                select(EntregaFinal).order_by(EntregaFinal.id_entrega_final)
            )
        ] == ["rejeitada", "aceita"]
        actions = set(db.session.scalars(select(Auditoria.acao_auditoria)))
        assert {"solicitacao_ficha", "entrega_final_enviada", "parecer_entrega_final"} <= actions


def test_access_to_final_deposit(app, client, student, teacher, deposit, signup, login):
    release_minutes(app, deposit, teacher["id_usuario"])
    delivery = send(client, student).json["data"]["entregas"][0]["id_entrega"]
    path = f"/api/v1/entregas-finais/{delivery}/arquivo"
    for user in (student, teacher):
        result = client.get(path, headers=user["headers"])
        assert result.status_code == 200
        assert result.data.startswith(b"%PDF-")
    outsider = signup()
    outsider["headers"] = headers(login(outsider)["access_token"])
    assert client.get(path, headers=outsider["headers"]).status_code == 404
    assert client.get(MINE, headers=outsider["headers"]).status_code == 403
    assert client.get(deposit["staff"], headers=outsider["headers"]).status_code == 403
    assert client.get(deposit["stage"], headers=student["headers"]).status_code == 403
    assert client.get(deposit["stage"], headers=teacher["headers"]).status_code == 200
    assert client.get(deposit["staff"] + "/999999", headers=teacher["headers"]).status_code == 404


def test_tcc1_has_no_final_deposit(app, client, student, teacher, registered_work, tmp_path):
    app.config["PRIVATE_STORAGE_DIR"] = str(tmp_path)
    concluded_defense(app, registered_work.json["data"], teacher["id_usuario"], signed=True)
    assert client.get(MINE, headers=student["headers"]).json["data"] is None
    assert send(client, student).json["error"]["code"] == "DEPOSITO_INDISPONIVEL"
