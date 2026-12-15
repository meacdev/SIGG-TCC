from flask import Blueprint, g, jsonify, request
from sqlalchemy import exists, select

from backend import validation as v
from backend.db import db
from backend.defense_models import Orientacao, TrabalhoTcc
from backend.errors import APIError
from backend.models import Professor, Usuario
from backend.routes.catalogs import page_response
from backend.security import authenticated
from backend.serialization import resource_response
from backend.services import classes, orientation_changes, works

bp = Blueprint("works", __name__, url_prefix="/api/v1")


@bp.get("/meu-trabalho")
@bp.put("/meu-trabalho")
@authenticated()
def mine():
    if request.method == "GET":
        item = works.own_work()
        return resource_response(item, works.serialize(item)) if item else jsonify(data=None)
    data = v.body(works.FIELDS, works.REQUIRED, code="UC_06_M02")
    item, created = works.save(data)
    return resource_response(
        item,
        works.serialize(item),
        201 if created else 200,
        "UC_06_M01",
        "Trabalho registrado com sucesso!",
    )


@bp.get("/professores-orientacao")
@authenticated()
def teachers():
    if not g.user.estudante:
        # RF05: a equipe da disciplina também escolhe o docente substituto.
        classes.manager()
    query = (
        select(Professor)
        .join(Usuario)
        .where(Professor.ativo_professor.is_(True), Usuario.ativo_usuario.is_(True))
        .order_by(Usuario.nome_usuario, Professor.id_professor)
    )
    return page_response(
        query,
        lambda d: {
            "id_professor": d.id_professor,
            "nome": d.usuario.nome_usuario,
            "titulacao": d.titulacao_professor,
        },
    )


@bp.get("/orientacoes")
@authenticated()
def assigned():
    if not g.user.professor or not g.user.professor.ativo_professor:
        raise APIError(403, "ACESSO_NEGADO", "Esta consulta exige docente ativo.")
    query = (
        select(TrabalhoTcc)
        .where(
            exists(
                select(Orientacao.id_orientacao).where(
                    Orientacao.id_trabalho_tcc == TrabalhoTcc.id_trabalho_tcc,
                    Orientacao.id_professor == g.user.id_usuario,
                    Orientacao.data_encerramento_orientacao.is_(None),
                )
            )
        )
        .order_by(TrabalhoTcc.id_trabalho_tcc)
    )
    return page_response(query, works.serialize)


def teacher_links(work_id):
    return list(
        db.session.scalars(
            select(Orientacao).where(
                Orientacao.id_trabalho_tcc == work_id,
                Orientacao.id_professor == g.user.id_usuario,
            )
        )
    )


@bp.get("/orientacoes/<int:work_id>")
@authenticated()
def detail(work_id):
    item = db.session.get(TrabalhoTcc, work_id)
    if (
        not item
        or not g.user.professor
        or not g.user.professor.ativo_professor
        or not (links := teacher_links(work_id))
    ):
        raise APIError(404, "TRABALHO_AUSENTE", "Trabalho não encontrado para seu vínculo.")
    if all(link.data_encerramento_orientacao for link in links):
        raise works.closed_error(max(links, key=lambda link: link.id_orientacao))
    return resource_response(item, works.serialize(item))


@bp.get("/orientacoes/encerradas")
@authenticated()
def closed():
    """Vínculos encerrados do docente: aviso de que o estudante mudou de orientador (RF05)."""
    if not g.user.professor or not g.user.professor.ativo_professor:
        raise APIError(403, "ACESSO_NEGADO", "Esta consulta exige docente ativo.")
    return jsonify(data=orientation_changes.closed_links())


@bp.post("/orientacoes/<int:orientation_id>/resposta")
@authenticated()
def respond(orientation_id):
    record = db.session.get(Orientacao, orientation_id)
    if not record:
        raise APIError(404, "ORIENTACAO_AUSENTE", "Vínculo não encontrado.")
    item = db.session.scalar(
        select(TrabalhoTcc)
        .where(TrabalhoTcc.id_trabalho_tcc == record.id_trabalho_tcc)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    record = db.session.scalar(
        select(Orientacao)
        .where(Orientacao.id_orientacao == orientation_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    data = v.body({"decisao"}, {"decisao"})
    works.respond(item, record, data["decisao"])
    return resource_response(
        item,
        works.serialize(item),
        code="ORIENTACAO_RESPONDIDA",
        message="Resposta de orientação registrada.",
    )


@bp.get("/turmas/<int:class_id>/orientacoes")
@authenticated()
def class_orientations(class_id):
    """RF05: vínculos vigentes e histórico dos trabalhos da turma."""
    classes.get_class(class_id)
    return page_response(orientation_changes.class_works(class_id), orientation_changes.serialize)


@bp.get("/turmas/<int:class_id>/orientacoes/<int:work_id>")
@authenticated()
def class_orientation(class_id, work_id):
    classes.get_class(class_id)
    item = orientation_changes.get_work(class_id, work_id)
    return resource_response(item, orientation_changes.serialize(item))


@bp.post("/turmas/<int:class_id>/orientacoes/<int:work_id>/troca")
@authenticated()
def change_orientation(class_id, work_id):
    data = v.body(orientation_changes.FIELDS, {"papel", "justificativa"})
    item, record, teacher = orientation_changes.change(class_id, work_id, data)
    if teacher:
        message = f"Troca registrada. {teacher.usuario.nome_usuario} recebeu o convite."
    else:
        message = "Vínculo encerrado. O estudante foi avisado para indicar outro docente."
    if record.papel_orientacao == "orientador" and orientation_changes.has_scheduled_defense(item):
        message += " Reagende a banca após o aceite para atualizar a presidência."
    return resource_response(
        item, orientation_changes.serialize(item), code="ORIENTACAO_ALTERADA", message=message
    )
