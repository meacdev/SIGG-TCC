"""UC12 Consultar dashboards: seções por perfil e vínculo, filtros e falha isolada."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from backend.db import db, utcnow
from backend.defense_models import Avaliador, Banca, Membro, Orientacao
from backend.models import Perfil, ProfessorCurso, UsuarioPerfil
from backend.services import dashboard
from tests.test_corrections import concluded_defense
from tests.test_works import registered_work as registered_work
from tests.test_works import student as student
from tests.test_works import work_payload as work_payload


def get(client, user, query=""):
    return client.get(f"/api/v1/dashboard{query}", headers=user["headers"])


def accept(app, work_id):
    with app.app_context():
        for record in db.session.scalars(
            select(Orientacao).where(Orientacao.id_trabalho_tcc == work_id)
        ):
            record.situacao_aceite_orientacao = "aceito"
            record.data_resposta_orientacao = utcnow()
        db.session.commit()


def make_examiner(app, user_id, banca_id, role="presidente"):
    with app.app_context():
        if not db.session.get(Avaliador, user_id):
            db.session.add(
                Avaliador(
                    id_avaliador=user_id,
                    tipo_avaliador="interno",
                    instituicao_avaliador="UEA",
                    titulacao_avaliador="doutorado",
                )
            )
        banca = db.session.get(Banca, banca_id)
        db.session.add(
            Membro(
                id_banca=banca_id,
                id_docente=user_id,
                papel_membro_banca=role,
                situacao_convite_membro_banca="aceito",
                data_inicio_acesso_membro_banca=banca.data_inicio_banca - timedelta(days=7),
                data_fim_acesso_membro_banca=banca.data_fim_banca + timedelta(days=1),
            )
        )
        db.session.commit()


def make_coordinator(app, user_id, capacity):
    with app.app_context():
        profile = db.session.scalar(select(Perfil).where(Perfil.codigo_perfil == "coordenador"))
        db.session.add(UsuarioPerfil(id_usuario=user_id, id_perfil=profile.id_perfil))
        link = db.session.scalar(
            select(ProfessorCurso).where(ProfessorCurso.id_professor == user_id)
        )
        link.coordenador_professor_curso = True
        link.capacidade_orientandos_professor_curso = capacity
        link.departamento_unidade_professor_curso = "NUCOMP"
        db.session.commit()


def test_student_sees_only_own_work_and_pending_items(client, student, teacher, registered_work):
    result = get(client, student)
    assert result.status_code == 200, result.json
    data = result.json["data"]
    assert data["papeis"] == {
        "estudante": True,
        "orientacao": False,
        "avaliacao": False,
        "disciplina": False,
        "coordenacao": False,
    }
    assert [name for name, section in data["secoes"].items() if section] == ["estudante"]
    own = data["secoes"]["estudante"]
    assert own["disponivel"] is True
    assert own["trabalho"]["titulo"] == "Pesquisa de Teste"
    assert own["trabalho"]["orientacoes"][0]["situacao"] == "pendente"
    assert own["atividade"]["total_atas"] == 0
    titles = [item["titulo"] for item in data["alertas"]]
    assert "Convite de orientação aguardando resposta" in titles
    assert data["opcoes"]["turmas"] == []
    assert "code" not in result.json
    # RN02: o estudante não aplica filtros de turma, curso ou docente.
    assert get(client, student, "?id_turma=1").json["error"]["code"] == "UC_12_M02"


def test_teacher_sections_follow_relationships(app, client, teacher, student, registered_work):
    work = registered_work.json["data"]
    data = get(client, teacher).json["data"]
    # Orientação e avaliação existem para todo docente; disciplina vem do perfil.
    assert data["papeis"]["orientacao"] and data["papeis"]["avaliacao"]
    assert data["papeis"]["disciplina"] and not data["papeis"]["coordenacao"]
    advising = data["secoes"]["orientacao"]
    assert advising["indicadores"]["convites_pendentes"] == 1
    assert advising["orientandos"] == []
    assert data["secoes"]["avaliacao"]["indicadores"]["proximas"] == 0
    assert data["secoes"]["coordenacao"] is None
    discipline = data["secoes"]["disciplina"]
    assert discipline["indicadores"]["estudantes"] == 1
    assert discipline["turmas"][0]["sem_orientador"] == 1
    convite = next(a for a in data["alertas"] if a["secao"] == "orientacao")
    assert convite["atalho"]["pagina"] == "trabalhos"

    accept(app, work["id_trabalho_tcc"])
    defense = concluded_defense(app, work, teacher["id_usuario"], signed=True)
    make_examiner(app, teacher["id_usuario"], defense["id_banca"])
    data = get(client, teacher).json["data"]
    advising = data["secoes"]["orientacao"]
    assert advising["indicadores"]["orientandos_atuais"] == 1
    assert advising["orientandos"][0]["estudante"] == "Estudante Teste"
    assert advising["correcoes"][0]["situacao"] == "aguardando_envio"
    evaluation = data["secoes"]["avaliacao"]
    assert evaluation["indicadores"]["concluidas"] == 1
    assert evaluation["indicadores"]["como_presidente"] == 1
    assert evaluation["por_resultado"] == [
        {"rotulo": "Aprovado com correções", "valor": 1, "chave": "aprovado_com_correcoes"}
    ]
    assert data["secoes"]["disciplina"]["turmas"][0]["bancas_concluidas"] == 1

    own = get(client, student).json["data"]
    assert own["secoes"]["estudante"]["banca"]["resultado"] == "aprovado_com_correcoes"
    correction = next(
        a for a in own["alertas"] if a["atalho"] and a["atalho"]["pagina"] == "documentos"
    )
    assert correction["atalho"]["parametros"] == {"solicitacao": str(defense["id_solicitacao"])}


def test_filters_are_validated_against_scope(client, teacher, created_class, signup, login):
    class_id = created_class.json["data"]["id_turma"]
    filtered = get(client, teacher, f"?periodo=2026/2&id_turma={class_id}")
    assert filtered.status_code == 200, filtered.json
    assert filtered.json["data"]["filtros"]["id_turma"] == class_id
    assert filtered.json["data"]["opcoes"]["periodos"] == ["2026/2"]
    assert (
        get(client, teacher, "?periodo=2025/1").json["data"]["secoes"]["disciplina"]["turmas"] == []
    )
    assert get(client, teacher, "?periodo=2026-2").status_code == 422
    assert get(client, teacher, "?ordem=nome").status_code == 422
    # Curso e docente são filtros exclusivos da coordenação.
    assert get(client, teacher, "?id_curso=1").json["error"]["code"] == "UC_12_M02"
    other = signup(email_usuario="outro@example.com", nome_usuario="Outro Docente")
    other["headers"] = {"Authorization": f"Bearer {login(other)['access_token']}"}
    denied = get(client, other, f"?id_turma={class_id}")
    assert denied.status_code == 403
    assert denied.json["error"]["code"] == "UC_12_M02"


def test_coordinator_sees_capacity_distribution(app, client, teacher, registered_work):
    accept(app, registered_work.json["data"]["id_trabalho_tcc"])
    make_coordinator(app, teacher["id_usuario"], capacity=4)
    data = get(client, teacher).json["data"]
    assert data["papeis"]["coordenacao"] is True
    assert data["opcoes"]["cursos"][0]["id_curso"] == 1
    coordination = data["secoes"]["coordenacao"]
    row = coordination["distribuicao"][0]
    assert (row["orientandos"], row["capacidade"], row["ocupacao"], row["excedida"]) == (
        1,
        4,
        25,
        False,
    )
    assert coordination["indicadores"]["formandos"] == 0
    narrowed = get(client, teacher, f"?id_docente={teacher['id_usuario']}&id_curso=1")
    assert narrowed.status_code == 200, narrowed.json
    assert get(client, teacher, "?id_docente=999999").json["error"]["code"] == "UC_12_M02"


def test_failed_section_is_reported_not_shown_as_empty(
    client, teacher, registered_work, monkeypatch
):
    def broken(filters):
        raise RuntimeError("consulta indisponível")

    monkeypatch.setitem(dashboard.BUILDERS, "avaliacao", broken)
    result = get(client, teacher)
    assert result.status_code == 200
    assert result.json["code"] == "UC_12_M01"
    assert result.json["message"] == dashboard.M01
    data = result.json["data"]
    assert data["indisponiveis"] == ["avaliacao"]
    assert data["secoes"]["avaliacao"] == {"disponivel": False}
    assert data["secoes"]["orientacao"]["disponivel"] is True


@pytest.mark.parametrize("profiles", [["administrador"]])
def test_profile_without_dashboard_is_denied(app, client, signup, login, profiles):
    user = signup(email_usuario="secretaria@example.com")
    with app.app_context():
        from backend.models import Professor

        db.session.delete(db.session.get(Professor, user["id_usuario"]))
        db.session.commit()
    user["headers"] = {"Authorization": f"Bearer {login(user)['access_token']}"}
    result = get(client, user)
    assert result.status_code == 403
    assert result.json["error"]["code"] == "UC_12_M03"
