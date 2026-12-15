"""RF05 · Troca ou desvinculação de orientador/coorientador pelo professor da disciplina.

O vínculo anterior nunca é apagado: ele é encerrado com responsável, data e justificativa, e a
substituição nasce como um novo convite pendente. Depois disso o professor anterior não pode mais
responder ao convite (``works.respond``) e vê a tela de vínculo encerrado em Trabalhos.
"""

from flask import current_app, g
from sqlalchemy import select, update

from backend import validation as v
from backend.academic_models import NotificacaoAcademica
from backend.audit import audit
from backend.db import db, utcnow
from backend.defense_models import Banca, Etapa, Matricula, Orientacao, TrabalhoTcc
from backend.errors import APIError
from backend.models import Professor, Usuario
from backend.serialization import check_version, iso
from backend.services import academic_mail, classes, works

FIELDS = {"papel", "id_professor", "justificativa"}
ROLES = ("orientador", "coorientador")


def class_works(class_id):
    """Trabalhos em andamento cuja matrícula atual pertence à turma."""
    return (
        select(TrabalhoTcc)
        .join(Matricula, Matricula.id_matricula_turma == TrabalhoTcc.id_matricula_atual)
        .where(
            Matricula.id_turma == class_id,
            Matricula.situacao_matricula_turma == "ativa",
            TrabalhoTcc.situacao_trabalho_tcc == "em_andamento",
        )
        .order_by(TrabalhoTcc.titulo_trabalho_tcc, TrabalhoTcc.id_trabalho_tcc)
    )


def get_work(class_id, work_id, lock=False):
    query = class_works(class_id).where(TrabalhoTcc.id_trabalho_tcc == work_id)
    if lock:
        query = query.with_for_update(of=TrabalhoTcc)
    item = db.session.scalar(query.execution_options(populate_existing=True))
    if not item:
        raise APIError(404, "TRABALHO_AUSENTE", "Trabalho não encontrado nesta turma.")
    return item


def history(work):
    records = list(
        db.session.scalars(
            select(Orientacao)
            .where(
                Orientacao.id_trabalho_tcc == work.id_trabalho_tcc,
                Orientacao.data_encerramento_orientacao.is_not(None),
            )
            .order_by(
                Orientacao.data_encerramento_orientacao.desc(), Orientacao.id_orientacao.desc()
            )
        )
    )
    names = (
        dict(
            db.session.execute(
                select(Usuario.id_usuario, Usuario.nome_usuario).where(
                    Usuario.id_usuario.in_({o.id_usuario_encerramento for o in records})
                )
            ).all()
        )
        if records
        else {}
    )
    return [
        {
            "id_orientacao": o.id_orientacao,
            "nome": o.professor.usuario.nome_usuario,
            "papel": o.papel_orientacao,
            "situacao": o.situacao_aceite_orientacao,
            "data_encerramento": iso(o.data_encerramento_orientacao),
            "justificativa": o.justificativa_encerramento_orientacao,
            "responsavel": names.get(o.id_usuario_encerramento),
        }
        for o in records
    ]


def serialize(work):
    data = works.serialize(work)
    keys = ("id_trabalho_tcc", "titulo", "estudante", "codigo_turma", "orientacoes")
    return {**{key: data[key] for key in keys}, "historico": history(work)}


def blocked_by_defense(work):
    """Com notas em lançamento, trocar o presidente invalidaria a banca em andamento."""
    return db.session.scalar(
        select(Banca.id_banca)
        .join(Etapa, Etapa.id_etapa_trabalho == Banca.id_etapa_trabalho)
        .where(
            Etapa.id_trabalho_tcc == work.id_trabalho_tcc,
            Banca.situacao_banca.in_(("agendada", "em_andamento")),
            (Banca.situacao_banca == "em_andamento") | Banca.snapshot_avaliacao_banca.is_not(None),
        )
        .limit(1)
    )


def has_scheduled_defense(work):
    return bool(
        db.session.scalar(
            select(Banca.id_banca)
            .join(Etapa, Etapa.id_etapa_trabalho == Banca.id_etapa_trabalho)
            .where(
                Etapa.id_trabalho_tcc == work.id_trabalho_tcc, Banca.situacao_banca == "agendada"
            )
            .limit(1)
        )
    )


def validate_replacement(work, record, teacher_id):
    teacher_id = v.integer(teacher_id, "id_professor")
    teacher = db.session.scalar(
        select(Professor).where(Professor.id_professor == teacher_id).with_for_update()
    )
    if not teacher or not teacher.ativo_professor or not teacher.usuario.ativo_usuario:
        raise APIError(
            422,
            "DOCENTE_INVALIDO",
            f"Selecione um {record.papel_orientacao} ativo.",
            {"id_professor": "Selecione um docente ativo."},
        )
    if any(o.id_professor == teacher_id for o in works.orientations(work)):
        raise APIError(
            422,
            "ORIENTADOR_REPETIDO",
            "O docente selecionado já possui vínculo com este trabalho.",
            {"id_professor": "Selecione outro docente."},
        )
    return teacher


def change(class_id, work_id, data):
    """Encerra o vínculo vigente e, se houver substituto, abre um novo convite pendente."""
    classes.get_class(class_id, lock=True)
    role = v.choice(data.get("papel"), "papel", ROLES)
    reason = v.text(data.get("justificativa"), "justificativa", 2000)
    get_work(class_id, work_id)
    replacement = data.get("id_professor")
    if replacement is not None:
        # Mesma ordem de bloqueio do cadastro do trabalho: turma, docente, trabalho.
        db.session.scalar(
            select(Professor.id_professor)
            .where(Professor.id_professor == v.integer(replacement, "id_professor"))
            .with_for_update()
        )
    work = get_work(class_id, work_id, lock=True)
    check_version(work)
    record = db.session.scalar(
        select(Orientacao)
        .where(
            Orientacao.id_trabalho_tcc == work.id_trabalho_tcc,
            Orientacao.papel_orientacao == role,
            Orientacao.data_encerramento_orientacao.is_(None),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not record:
        raise APIError(404, "ORIENTACAO_AUSENTE", f"O trabalho não possui {role} vinculado.")
    if role == "orientador" and blocked_by_defense(work):
        raise APIError(
            409,
            "BANCA_EM_AVALIACAO",
            "A banca deste trabalho já está em avaliação. Conclua a defesa antes de trocar o "
            "orientador.",
        )
    teacher = validate_replacement(work, record, replacement) if replacement is not None else None
    previous = record.professor
    record.data_encerramento_orientacao = utcnow()
    record.id_usuario_encerramento = g.user.id_usuario
    record.justificativa_encerramento_orientacao = reason
    # O convite que ainda não saiu da fila não deve chegar a quem foi substituído.
    db.session.execute(
        update(NotificacaoAcademica)
        .where(
            NotificacaoAcademica.id_orientacao == record.id_orientacao,
            NotificacaoAcademica.tipo_notificacao == "convite_orientacao",
            NotificacaoAcademica.situacao_notificacao.in_(("pendente", "falha")),
        )
        .values(situacao_notificacao="cancelada")
    )
    work.versao_trabalho_tcc += 1
    db.session.flush()
    notices = []
    title = work.titulo_trabalho_tcc
    student = work.estudante.usuario
    portal = f"{current_app.config['FRONTEND_URL'].rstrip('/')}/#/trabalhos"
    if teacher:
        created = Orientacao(
            id_trabalho_tcc=work.id_trabalho_tcc,
            id_professor=teacher.id_professor,
            papel_orientacao=role,
            id_usuario_registro=g.user.id_usuario,
        )
        db.session.add(created)
        db.session.flush()
        notices.append(works.invite(work, created, student.nome_usuario))
        outcome = f"{teacher.usuario.nome_usuario} foi indicado e responderá ao convite"
    else:
        outcome = "o trabalho ficou sem esse vínculo; consulte Trabalhos para indicar outro docente"
    notices.append(
        academic_mail.enqueue(
            previous.usuario,
            "orientacao_encerrada",
            "Vínculo de orientação encerrado - SIGG-TCC",
            f"Seu vínculo como {role} de {title}, de {student.nome_usuario}, foi encerrado pelo "
            "professor da disciplina. O convite não pode mais ser respondido. "
            f"Consulte Trabalhos: {portal}?trabalho={work.id_trabalho_tcc}",
            f"orientacao_encerrada:{record.id_orientacao}:professor",
            id_orientacao=record.id_orientacao,
        )
    )
    notices.append(
        academic_mail.enqueue(
            student,
            "orientacao_encerrada",
            "Mudança na orientação do seu trabalho - SIGG-TCC",
            f"O vínculo de {previous.usuario.nome_usuario} como {role} de {title} foi encerrado: "
            f"{outcome}. Acompanhe em: {portal}",
            f"orientacao_encerrada:{record.id_orientacao}:estudante",
            id_orientacao=record.id_orientacao,
        )
    )
    audit(
        g.user.id_usuario,
        "troca_orientacao" if teacher else "desvinculo_orientacao",
        "orientacao",
        record.id_orientacao,
        {
            f"id_professor_{role}": (
                record.id_professor,
                teacher.id_professor if teacher else None,
            )
        },
        reason=reason,
    )
    db.session.commit()
    academic_mail.deliver([n.id_notificacao for n in notices])
    return work, record, teacher


# ---------------------------------------------------------------- professor substituído


def closed_json(record):
    """Visão do professor substituído: sem o novo docente nem a justificativa da disciplina."""
    work = db.session.get(TrabalhoTcc, record.id_trabalho_tcc)
    return {
        "id_orientacao": record.id_orientacao,
        "id_trabalho_tcc": record.id_trabalho_tcc,
        "titulo": work.titulo_trabalho_tcc,
        "estudante": work.estudante.usuario.nome_usuario,
        "papel": record.papel_orientacao,
        "situacao": record.situacao_aceite_orientacao,
        "data_encerramento": iso(record.data_encerramento_orientacao),
        "substituido": works.replaced(record),
    }


def closed_links():
    """Último vínculo encerrado por trabalho, quando o docente não tem outro vigente."""
    active = select(Orientacao.id_trabalho_tcc).where(
        Orientacao.id_professor == g.user.id_usuario,
        Orientacao.data_encerramento_orientacao.is_(None),
    )
    records = db.session.scalars(
        select(Orientacao)
        .where(
            Orientacao.id_professor == g.user.id_usuario,
            Orientacao.data_encerramento_orientacao.is_not(None),
            Orientacao.id_trabalho_tcc.not_in(active),
        )
        .order_by(Orientacao.data_encerramento_orientacao.desc(), Orientacao.id_orientacao.desc())
        .limit(100)
    )
    latest = {}
    for record in records:
        latest.setdefault(record.id_trabalho_tcc, record)
    return [closed_json(record) for record in latest.values()]
