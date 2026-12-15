"""RF18: relatórios gerenciais, filtros, alcance e exportação em CSV e PDF."""

import csv
from datetime import timedelta
from io import BytesIO, StringIO

import pytest
from pypdf import PdfReader

from backend.db import db, utcnow
from backend.defense_models import TrabalhoTcc
from backend.models import ProfessorCurso
from backend.services import reports
from tests.conftest import headers
from tests.test_corrections import concluded_defense
from tests.test_dashboard import make_coordinator, make_examiner
from tests.test_works import registered_work as registered_work
from tests.test_works import student as student
from tests.test_works import work_payload as work_payload


def get(client, user, kind="", query=""):
    path = f"/api/v1/relatorios/{kind}" if kind else "/api/v1/relatorios"
    return client.get(path + query, headers=user["headers"])


@pytest.fixture
def defended(app, teacher, registered_work, tmp_path):
    app.config["PRIVATE_STORAGE_DIR"] = str(tmp_path)
    defense = concluded_defense(app, registered_work.json["data"], teacher["id_usuario"])
    make_examiner(app, teacher["id_usuario"], defense["id_banca"])
    return defense


def test_catalog_and_every_report(app, client, teacher, defended):
    with app.app_context():
        link = db.session.scalar(db.select(ProfessorCurso))
        link.capacidade_orientandos_professor_curso = 1
        db.session.commit()
    catalog = get(client, teacher).json["data"]
    assert [item["tipo"] for item in catalog["relatorios"]] == list(reports.REPORTS)
    assert catalog["opcoes"]["periodos"] == ["2026/2"]
    assert catalog["opcoes"]["docentes"] == [
        {"id_professor": teacher["id_usuario"], "nome": "Professor Teste"}
    ]
    expected = {
        "matriculados-formandos": [["2026/2", "Computação", 1, 1, 0, 0]],
        "modalidades": [["2026/2", "Computação", 1, 0, 0, 1]],
        "orientandos-por-professor": [
            ["Professor Teste", "Computação", 1, 0, 1, 1, "Dentro da capacidade"]
        ],
    }
    for kind, lines in expected.items():
        assert get(client, teacher, kind).json["data"]["linhas"] == lines
    committee = get(client, teacher, "participacao-bancas").json["data"]["linhas"][0]
    assert committee[0] == "Professor Teste"
    assert committee[2] == "Presidente (orientador)"
    assert committee[6] == "Aprovado com correções"
    passage = get(client, teacher, "transicao-tcc").json["data"]["linhas"][0]
    assert passage[0] == "Estudante Teste"
    assert passage[-1] == "Apto, aguardando matrícula no TCC 2"
    for kind, definition in reports.REPORTS.items():
        data = get(client, teacher, kind).json["data"]
        assert all(len(line) == len(definition["colunas"]) for line in data["linhas"])


def test_filters_respect_scope(client, teacher, student, defended, signup, login):
    query = f"?periodo=2026/2&id_curso=1&id_docente={teacher['id_usuario']}"
    for kind in reports.REPORTS:
        result = get(client, teacher, kind, query)
        assert result.status_code == 200, result.json
        assert len(result.json["data"]["linhas"]) == 1
    assert result.json["data"]["filtros"] == {
        "Período": "2026/2",
        "Curso": "Computação",
        "Professor": "Professor Teste",
    }
    assert get(client, teacher, "modalidades", "?periodo=2025/1").json["data"]["linhas"] == []
    for outside in ("?id_curso=2", "?id_docente=999999"):
        denied = get(client, teacher, "modalidades", outside)
        assert denied.json["error"]["code"] == "FILTRO_NAO_PERMITIDO"
    for invalid in ("?id_curso=abc", "?ordem=nome", "?periodo=2026-2", "?formato=xls"):
        assert get(client, teacher, "modalidades", invalid).status_code == 422
    assert get(client, teacher, "inexistente").status_code == 404
    outsider = signup()
    outsider["headers"] = headers(login(outsider)["access_token"])
    for user in (outsider, student):
        assert get(client, user).status_code == 403
        assert get(client, user, "modalidades").status_code == 403


def test_coordinator_reads_the_whole_course(app, client, defended, signup, login):
    user = signup(nome_usuario="Coordenação Teste")
    with app.app_context():
        db.session.add(
            ProfessorCurso(
                id_professor=user["id_usuario"],
                id_curso=1,
                # Ontem: entre 20h e meia-noite de Manaus, a data UTC já é a do dia seguinte.
                data_inicio_professor_curso=utcnow().date() - timedelta(days=1),
            )
        )
        db.session.commit()
    make_coordinator(app, user["id_usuario"], capacity=4)
    user["headers"] = headers(login(user)["access_token"])
    assert get(client, user, "matriculados-formandos").json["data"]["linhas"][0][2] == 1


def test_csv_and_pdf_exports(app, client, teacher, defended):
    with app.app_context():
        # Um título digitado pelo estudante não pode virar fórmula na planilha.
        db.session.scalar(db.select(TrabalhoTcc)).titulo_trabalho_tcc = '=HYPERLINK("x";"y")'
        db.session.commit()
    sheet = get(client, teacher, "transicao-tcc", "?formato=csv")
    assert sheet.mimetype == "text/csv"
    assert "transicao-tcc-" in sheet.headers["Content-Disposition"]
    assert sheet.data.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(StringIO(sheet.data.decode("utf-8-sig")), delimiter=";"))
    assert rows[0][0] == "Estudante"
    assert rows[1][4] == '\'=HYPERLINK("x";"y")'
    for kind in reports.REPORTS:
        exported = get(client, teacher, kind, "?formato=pdf")
        assert exported.mimetype == "application/pdf"
        text = PdfReader(BytesIO(exported.data)).pages[0].extract_text()
        assert reports.REPORTS[kind]["titulo"] in text
    empty = get(client, teacher, "modalidades", "?formato=pdf&periodo=2020/1")
    assert "Nenhum registro" in PdfReader(BytesIO(empty.data)).pages[0].extract_text()
