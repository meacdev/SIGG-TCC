"""UC11 Validar Correções: envio da versão corrigida, parecer do orientador e liberação da ata."""

from datetime import timedelta
from io import BytesIO

import pytest
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import select

from backend.academic_models import NotificacaoAcademica
from backend.db import db, utcnow
from backend.defense_models import Banca, Etapa, Manuscrito, Orientacao, Rubrica
from backend.document_models import (
    Ata,
    Documento,
    EntregaCorrecao,
    ModeloDocumento,
    Solicitacao,
)
from backend.models import Auditoria
from backend.services import pdf_storage
from tests.conftest import headers
from tests.test_works import registered_work as registered_work
from tests.test_works import student as student
from tests.test_works import work_payload as work_payload


def pdf_bytes(text="Versão corrigida"):
    buffer = BytesIO()
    canvas = Canvas(buffer)
    canvas.drawString(50, 100, text)
    canvas.save()
    return buffer.getvalue()


def concluded_defense(app, work, user_id, *, signed=False, deadline_days=10):
    """A concluded defense with result "Aprovado com Correções", its minutes and request."""
    with app.app_context():
        stage = db.session.get(Etapa, work["id_etapa"])
        for record in db.session.scalars(
            select(Orientacao).where(Orientacao.id_trabalho_tcc == work["id_trabalho_tcc"])
        ):
            record.situacao_aceite_orientacao = "aceito"
        rubric = Rubrica(
            id_turma=stage.matricula.id_turma,
            nome_rubrica="Rubrica oficial",
            situacao_rubrica="ativa",
            id_usuario_criacao=user_id,
        )
        manuscript = pdf_storage.save(pdf_bytes("Manuscrito"), "manuscrito.pdf", user_id)
        db.session.add(rubric)
        # PostgreSQL: a banca referencia o manuscrito da etapa (FK composta da migração 010).
        db.session.add(
            Manuscrito(
                id_etapa_trabalho=stage.id_etapa_trabalho,
                id_arquivo_pdf=manuscript.id_arquivo_pdf,
                versao_manuscrito_trabalho=1,
            )
        )
        db.session.flush()
        start = utcnow() - timedelta(days=1)
        banca = Banca(
            id_etapa_trabalho=stage.id_etapa_trabalho,
            id_rubrica=rubric.id_rubrica,
            data_inicio_banca=start,
            data_fim_banca=start + timedelta(hours=1),
            local_defesa_banca="Sala 8",
            situacao_banca="concluida",
            resultado_banca="aprovado_com_correcoes",
            id_usuario_agendamento=user_id,
            modalidade_banca_defesa="presencial",
            id_arquivo_pdf_manuscrito=manuscript.id_arquivo_pdf,
            data_conclusao_banca=utcnow(),
        )
        db.session.add(banca)
        db.session.flush()
        template = ModeloDocumento(
            tipo_modelo_documento="ata_defesa",
            versao_modelo_documento=1,
            nome_modelo_documento="Ata de Defesa",
            conteudo_template_modelo_documento="Modelo de teste",
        )
        minutes_file = pdf_storage.save(pdf_bytes("Ata"), "ata.pdf", user_id)
        db.session.add(template)
        db.session.flush()
        document = Documento(
            id_modelo_documento=template.id_modelo_documento,
            id_arquivo_pdf=minutes_file.id_arquivo_pdf,
            codigo_verificacao_documento_oficial=f"codigo-{banca.id_banca}",
        )
        db.session.add(document)
        db.session.flush()
        if signed:
            signed_file = pdf_storage.save(pdf_bytes("Ata assinada"), "assinada.pdf", user_id)
            document.id_arquivo_assinado = signed_file.id_arquivo_pdf
            document.data_assinatura_documento_oficial = utcnow()
        db.session.add(
            Ata(
                id_ata_defesa=document.id_documento_oficial,
                id_banca=banca.id_banca,
                snapshot_ata_defesa={"media_final": "7.50"},
            )
        )
        request = Solicitacao(
            id_banca=banca.id_banca,
            descricao_solicitacao_correcao="Revisar a conclusão e as referências.",
            data_limite_reenvio_solicitacao_correcao=(utcnow() + timedelta(days=deadline_days))
            .astimezone(app.config["ACADEMIC_TIMEZONE"])
            .date(),
            id_usuario_registro=user_id,
        )
        db.session.add(request)
        db.session.commit()
        return {"id_banca": banca.id_banca, "id_solicitacao": request.id_solicitacao_correcao}


@pytest.fixture
def defense(app, teacher, registered_work, tmp_path):
    app.config["PRIVATE_STORAGE_DIR"] = str(tmp_path)
    return concluded_defense(app, registered_work.json["data"], teacher["id_usuario"], signed=True)


def send_version(client, student, request_id, content=None):
    return client.post(
        f"/api/v1/correcoes/{request_id}/entregas",
        headers=student["headers"],
        data={"arquivo": (BytesIO(content or pdf_bytes()), "versao-corrigida.pdf")},
    )


def test_student_sees_request_and_sends_versions(app, client, teacher, student, defense):
    listed = client.get("/api/v1/minhas-correcoes", headers=student["headers"])
    assert listed.status_code == 200, listed.json
    [item] = listed.json["data"]
    assert item["situacao"] == "aguardando_envio" and item["pode_enviar"]
    assert item["descricao"].startswith("Revisar a conclusão")
    assert item["defesa"]["media_final"] == "7.50"
    assert client.get("/api/v1/minhas-correcoes", headers=teacher["headers"]).status_code == 403

    invalid = send_version(client, student, defense["id_solicitacao"], b"not a pdf")
    assert invalid.status_code == 422
    sent = send_version(client, student, defense["id_solicitacao"])
    assert sent.status_code == 201, sent.json
    assert sent.json["data"]["situacao"] == "pendente"
    assert sent.json["data"]["entregas"][0]["versao"] == 1
    assert not sent.json["data"]["entregas"][0]["fora_prazo"]
    # Only one version waits for the advisor's decision at a time.
    again = send_version(client, student, defense["id_solicitacao"])
    assert again.status_code == 409 and again.json["error"]["code"] == "VERSAO_EM_ANALISE"
    with app.app_context():
        notice = db.session.scalar(
            select(NotificacaoAcademica).where(
                NotificacaoAcademica.tipo_notificacao == "correcao_enviada"
            )
        )
        assert notice.id_usuario_destinatario == teacher["id_usuario"]
        assert notice.situacao_notificacao == "enviada"
        assert f"#/correcoes?solicitacao={defense['id_solicitacao']}" in notice.corpo_notificacao


def test_other_student_cannot_send_or_download(app, client, student, defense, login, password):
    created = client.post(
        "/api/v1/usuarios",
        json={
            "nome_usuario": "Outro Estudante",
            "email_usuario": "outro@example.com",
            "senha": password,
            "tipo_cadastro": "estudante",
            "id_curso": 1,
            "matricula_estudante": "0009999999",
        },
    )
    assert created.status_code == 201, created.json
    other = created.json["data"]
    other["headers"] = headers(login(other)["access_token"])
    assert send_version(client, other, defense["id_solicitacao"]).status_code == 404
    sent = send_version(client, student, defense["id_solicitacao"])
    delivery = sent.json["data"]["entregas"][0]["id_entrega"]
    url = f"/api/v1/correcoes/{defense['id_solicitacao']}/entregas/{delivery}/arquivo"
    assert client.get(url, headers=student["headers"]).data.startswith(b"%PDF-")
    denied = client.get(url, headers=other["headers"])
    assert denied.status_code == 403 and denied.json["error"]["code"] == "UC_11_M07"


def test_pending_corrections_then_approval_releases_signed_minutes(
    app, client, teacher, student, defense
):
    base = f"/api/v1/orientacoes/correcoes/{defense['id_solicitacao']}"
    auth = teacher["headers"]
    # Before the student sends anything, there is no version to validate.
    early = client.post(f"{base}/parecer", headers=auth, json={"parecer": "aprovado"})
    assert early.status_code == 409 and early.json["error"]["code"] == "UC_11_M06"
    first = send_version(client, student, defense["id_solicitacao"]).json["data"]
    listed = client.get("/api/v1/orientacoes/correcoes?situacao=pendente", headers=auth)
    assert [i["id_solicitacao"] for i in listed.json["data"]] == [defense["id_solicitacao"]]
    detail = client.get(base, headers=auth).json["data"]
    assert detail["pode_validar"] and detail["em_analise"] == first["em_analise"]
    assert detail["estudante"]["nome"] == student["nome_usuario"]
    pdf = f"/api/v1/correcoes/{defense['id_solicitacao']}/entregas/{detail['em_analise']}/arquivo"
    assert client.get(pdf, headers=auth).data.startswith(b"%PDF-")

    # FE01: no opinion selected.
    missing = client.post(f"{base}/parecer", headers=auth, json={"justificativa": "Ok"})
    assert missing.status_code == 422 and missing.json["error"]["code"] == "UC_11_M04"
    assert "parecer" in missing.json["error"]["fields"]
    # FA01: "Correções pendentes" requires the justification.
    blank = client.post(
        f"{base}/parecer",
        headers=auth,
        json={"parecer": "correcoes_pendentes", "justificativa": " "},
    )
    assert blank.status_code == 422 and blank.json["error"]["code"] == "UC_11_M05"
    pending = client.post(
        f"{base}/parecer",
        headers=auth,
        json={
            "id_entrega": detail["em_analise"],
            "parecer": "correcoes_pendentes",
            "justificativa": "Faltou ajustar as referências.",
        },
    )
    assert pending.status_code == 200, pending.json
    assert pending.json["code"] == "UC_11_M02"
    assert "permanecerá indisponível" in pending.json["message"]
    assert pending.json["data"]["situacao"] == "correcoes_pendentes"
    assert pending.json["data"]["entregas"][0]["validador"] == teacher["nome_usuario"]
    # The decided version is immutable (RN03).
    repeated = client.post(
        f"{base}/parecer",
        headers=auth,
        json={"id_entrega": detail["em_analise"], "parecer": "aprovado"},
    )
    assert repeated.status_code == 409
    minutes = client.get(f"/api/v1/bancas/{defense['id_banca']}/ata", headers=student["headers"])
    assert minutes.status_code == 403

    second = send_version(client, student, defense["id_solicitacao"])
    assert second.status_code == 201
    assert [e["versao"] for e in second.json["data"]["entregas"]] == [2, 1]
    stale = client.post(
        f"{base}/parecer",
        headers=auth,
        json={"id_entrega": detail["em_analise"], "parecer": "aprovado"},
    )
    assert stale.status_code == 409 and stale.json["error"]["code"] == "PARECER_REGISTRADO"
    approved = client.post(
        f"{base}/parecer",
        headers=auth,
        json={"id_entrega": second.json["data"]["em_analise"], "parecer": "aprovado"},
    )
    assert approved.status_code == 200, approved.json
    assert approved.json["code"] == "UC_11_M01"
    assert approved.json["data"]["situacao"] == "aprovado"
    assert approved.json["data"]["ata"]["liberada"]
    assert send_version(client, student, defense["id_solicitacao"]).status_code == 409
    released = client.get(f"/api/v1/bancas/{defense['id_banca']}/ata", headers=student["headers"])
    assert released.status_code == 200 and released.data.startswith(b"%PDF-")
    atas = client.get("/api/v1/minhas-atas", headers=student["headers"]).json["data"]
    assert atas[0]["liberada"]
    with app.app_context():
        items = db.session.scalars(select(EntregaCorrecao)).all()
        assert [i.situacao_entrega_correcao for i in items] == ["rejeitado", "aprovado"]
        assert all(i.id_docente_validacao == teacher["id_usuario"] for i in items)
        assert all(i.data_validacao_entrega_correcao for i in items)
        assert (
            db.session.query(Auditoria)
            .filter(Auditoria.acao_auditoria == "parecer_correcao")
            .count()
            == 2
        )
        kinds = [
            n.tipo_notificacao
            for n in db.session.scalars(
                select(NotificacaoAcademica).where(
                    NotificacaoAcademica.id_usuario_destinatario == student["id_usuario"]
                )
            )
        ]
        assert kinds.count("parecer_correcao") == 2


def test_only_the_responsible_advisor_decides(app, client, student, defense, signup, login):
    outsider = signup(nome_usuario="Docente Sem Vínculo")
    auth = headers(login(outsider)["access_token"])
    send_version(client, student, defense["id_solicitacao"])
    base = f"/api/v1/orientacoes/correcoes/{defense['id_solicitacao']}"
    denied = client.post(f"{base}/parecer", headers=auth, json={"parecer": "aprovado"})
    assert denied.status_code == 403 and denied.json["error"]["code"] == "UC_11_M07"
    assert client.get(base, headers=auth).status_code == 403
    assert client.get("/api/v1/orientacoes/correcoes", headers=auth).json["data"] == []
    assert client.get(base, headers=student["headers"]).status_code == 403


def test_approval_before_signed_minutes_waits_for_the_signed_file(
    app, client, teacher, student, registered_work, tmp_path
):
    app.config["PRIVATE_STORAGE_DIR"] = str(tmp_path)
    defense = concluded_defense(
        app, registered_work.json["data"], teacher["id_usuario"], deadline_days=-2
    )
    sent = send_version(client, student, defense["id_solicitacao"]).json["data"]
    assert sent["prazo_vencido"] and sent["entregas"][0]["fora_prazo"]
    approved = client.post(
        f"/api/v1/orientacoes/correcoes/{defense['id_solicitacao']}/parecer",
        headers=teacher["headers"],
        json={"parecer": "aprovado", "justificativa": "Tudo atendido."},
    )
    assert approved.status_code == 200, approved.json
    assert not approved.json["data"]["ata"]["liberada"]
    assert approved.json["data"]["entregas"][0]["parecer"] == "Tudo atendido."
    with app.app_context():
        notice = db.session.scalar(
            select(NotificacaoAcademica).where(
                NotificacaoAcademica.tipo_notificacao == "parecer_correcao"
            )
        )
        assert "assim que o arquivo assinado for registrado" in notice.corpo_notificacao
