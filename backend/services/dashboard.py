"""UC12 · Consultar dashboards.

O painel é montado por seções, uma por perfil ou papel acadêmico (RN01):

* ``estudante``   — o próprio trabalho, orientação, banca, correções e prazos (RN02);
* ``orientacao``  — orientandos atuais e histórico, convites e correções (RN03);
* ``avaliacao``   — participações do docente em bancas (RN03);
* ``disciplina``  — turmas sob responsabilidade do professor da disciplina (RN04);
* ``coordenacao`` — cursos coordenados, formandos e capacidade de orientação (RN05).

Orientador e avaliador não são perfis: qualquer docente ativo vê as duas seções, que ficam
vazias quando não há orientação ou banca vinculada. Cada seção é calculada isoladamente; uma
falha vira ``indisponivel`` (FE01, UC_12_M01) em vez de aparecer como zero ou lista vazia.
"""

import re
from collections import Counter
from datetime import date, timedelta

from flask import current_app, g, request
from sqlalchemy import func, select

from backend import validation as v
from backend.academic_models import AtaOrientacao
from backend.db import db, utcnow
from backend.defense_models import Banca, Etapa, Matricula, Membro, Orientacao, TrabalhoTcc
from backend.document_models import Declaracao
from backend.errors import APIError
from backend.models import (
    Curso,
    Estudante,
    PeriodoLetivo,
    Professor,
    ProfessorCurso,
    Turma,
    Usuario,
)
from backend.security import roles
from backend.serialization import iso
from backend.services import classes, corrections, monitoring, works

M01 = "Não foi possível carregar todas as informações do dashboard. Tente novamente."
M02 = "Você não possui permissão para consultar os dados do filtro selecionado."
M03 = "Seu perfil não possui um dashboard de acompanhamento acadêmico."
SECTIONS = ("estudante", "orientacao", "avaliacao", "disciplina", "coordenacao")
RESULTS = {
    "aprovado": "Aprovado",
    "aprovado_com_correcoes": "Aprovado com correções",
    "reprovado": "Reprovado",
}
INACTIVE_DAYS = 30
SOON = timedelta(days=7)


def today():
    return utcnow().astimezone(current_app.config["ACADEMIC_TIMEZONE"]).date()


def period_label(period):
    return f"{period.ano_periodo_letivo}/{period.semestre_periodo_letivo}"


def shortcut(page, label, **params):
    """FA02: o atalho leva o contexto (turma, etapa, banca ou solicitação) para a tela."""
    return {"pagina": page, "rotulo": label, "parametros": {k: str(v) for k, v in params.items()}}


def alert(section, tone, title, detail=None, link=None):
    return {"secao": section, "tipo": tone, "titulo": title, "detalhe": detail, "atalho": link}


# ------------------------------------------------------------------ papéis


def active_teacher():
    teacher = g.user.professor
    return teacher if teacher and teacher.ativo_professor else None


def staff_profiles():
    """Perfis da equipe da disciplina; vazio quando o docente não é interno (classes.manager)."""
    teacher = active_teacher()
    if not teacher or teacher.tipo_professor != "interno":
        return set()
    return set(roles(g.user.id_usuario)) & {"professor_disciplina", "coordenador"}


def user_roles():
    staff = staff_profiles()
    teacher = active_teacher() is not None
    return {
        "estudante": g.user.estudante is not None,
        "orientacao": teacher,
        "avaliacao": teacher,
        "disciplina": "professor_disciplina" in staff,
        "coordenacao": "coordenador" in staff,
    }


# ------------------------------------------------------------------ escopo e filtros


def discipline_classes():
    return select(Turma).where(
        Turma.id_professor_responsavel == g.user.id_usuario,
        Turma.id_curso.in_(classes.course_scope(g.user.id_usuario, discipline=True)),
    )


def coordinated_courses():
    return classes.course_scope(g.user.id_usuario, coordinator=True)


def coordinated_classes():
    return select(Turma).where(Turma.id_curso.in_(coordinated_courses()))


def course_teachers(course_ids):
    return (
        select(ProfessorCurso.id_professor)
        .where(ProfessorCurso.id_curso.in_(course_ids), classes.current_link())
        .distinct()
    )


def options(granted):
    scopes = []
    if granted["disciplina"]:
        scopes.append(discipline_classes())
    if granted["coordenacao"]:
        scopes.append(coordinated_classes())
    found = {}
    for query in scopes:
        for item in db.session.scalars(query):
            found[item.id_turma] = item
    items = sorted(
        found.values(),
        key=lambda t: (
            -t.periodo.ano_periodo_letivo,
            -t.periodo.semestre_periodo_letivo,
            t.codigo_turma,
        ),
    )
    periods = []
    for item in items:
        label = period_label(item.periodo)
        if label not in periods:
            periods.append(label)
    result = {
        "periodos": periods,
        "turmas": [
            {
                "id_turma": t.id_turma,
                "codigo": t.codigo_turma,
                "nivel": t.nivel_turma,
                "periodo": period_label(t.periodo),
                "id_curso": t.id_curso,
                "ativa": t.ativa_turma,
            }
            for t in items
        ],
        "cursos": [],
        "docentes": [],
    }
    if granted["coordenacao"]:
        result["cursos"] = [
            {"id_curso": c.id_curso, "nome": c.nome_curso}
            for c in db.session.scalars(
                select(Curso)
                .where(Curso.id_curso.in_(coordinated_courses()))
                .order_by(Curso.nome_curso)
            )
        ]
        result["docentes"] = [
            {"id_professor": u.id_usuario, "nome": u.nome_usuario}
            for u in db.session.scalars(
                select(Usuario)
                .where(Usuario.id_usuario.in_(course_teachers(coordinated_courses())))
                .order_by(Usuario.nome_usuario)
            )
        ]
    return result


def query_id(args, key):
    value = args[key]
    if not re.fullmatch(r"[0-9]{1,18}", value):
        raise APIError(422, "VALIDACAO", "Filtro inválido.", {key: "Informe um identificador."})
    return v.integer(int(value), key)


def read_filters(granted, available):
    """FA01 (P3): valida formato e permissão de cada filtro antes de recalcular."""
    args = request.args
    unknown = set(args) - {"periodo", "id_turma", "id_curso", "id_docente"}
    if unknown:
        raise APIError(422, "VALIDACAO", f"Filtro não reconhecido: {sorted(unknown)[0]}.")
    staff = granted["disciplina"] or granted["coordenacao"]
    filters = {"periodo": None, "id_turma": None, "id_curso": None, "id_docente": None}
    if any(args.get(key) for key in filters) and not staff:
        raise APIError(403, "UC_12_M02", M02)
    if args.get("periodo"):
        year, semester = v.period(args["periodo"])
        filters["periodo"] = f"{year}/{semester}"
    if args.get("id_turma"):
        identifier = query_id(args, "id_turma")
        if identifier not in {t["id_turma"] for t in available["turmas"]}:
            raise APIError(403, "UC_12_M02", M02)
        filters["id_turma"] = identifier
    for key, allowed in (
        ("id_curso", {c["id_curso"] for c in available["cursos"]}),
        ("id_docente", {d["id_professor"] for d in available["docentes"]}),
    ):
        if args.get(key):
            identifier = query_id(args, key)
            if not granted["coordenacao"] or identifier not in allowed:
                raise APIError(403, "UC_12_M02", M02)
            filters[key] = identifier
    return filters


def filtered_classes(query, filters):
    if filters["periodo"]:
        year, semester = map(int, filters["periodo"].split("/"))
        query = query.join(
            PeriodoLetivo, Turma.id_periodo_letivo == PeriodoLetivo.id_periodo_letivo
        ).where(
            PeriodoLetivo.ano_periodo_letivo == year,
            PeriodoLetivo.semestre_periodo_letivo == semester,
        )
    else:
        # Sem período escolhido, o painel acompanha as turmas em andamento.
        query = query.where(Turma.ativa_turma.is_(True))
    if filters["id_turma"]:
        query = query.where(Turma.id_turma == filters["id_turma"])
    if filters["id_curso"]:
        query = query.where(Turma.id_curso == filters["id_curso"])
    return list(db.session.scalars(query.order_by(Turma.codigo_turma)).unique())


# ------------------------------------------------------------------ indicadores comuns


def activity(enrollments):
    """Regra de inatividade do UC13 (reunião ou entrega há mais de 30 dias) por matrícula."""
    by_class = {}
    for class_id, enrollment_id in enrollments:
        by_class.setdefault(class_id, set()).add(enrollment_id)
    result = {}
    for class_id, wanted in by_class.items():
        source = monitoring.matrix(class_id)
        rows = db.session.execute(
            select(source).where(source.c.id_matricula.in_(wanted))
        ).mappings()
        for row in rows:
            result[row["id_matricula"]] = monitoring.row_json(row)
    return result


def class_activity(class_ids):
    result = {}
    for class_id in class_ids:
        source = monitoring.matrix(class_id)
        result[class_id] = [
            monitoring.row_json(row) for row in db.session.execute(select(source)).mappings()
        ]
    return result


def members_json(banca):
    return [
        {"nome": m.avaliador.usuario.nome_usuario, "papel": m.papel_membro_banca}
        for m in banca.membros
        if m.papel_membro_banca != "suplente"
    ]


def banca_json(banca):
    stage = banca.etapa
    return {
        "id_banca": banca.id_banca,
        "data_inicio": iso(banca.data_inicio_banca),
        "local": banca.local_defesa_banca,
        "modalidade": banca.modalidade_banca_defesa,
        "situacao": banca.situacao_banca,
        "resultado": banca.resultado_banca,
        "resultado_label": RESULTS.get(banca.resultado_banca),
        "titulo": stage.trabalho.titulo_trabalho_tcc,
        "estudante": stage.trabalho.estudante.usuario.nome_usuario,
        "codigo_turma": stage.matricula.turma.codigo_turma,
        "nivel": stage.matricula.turma.nivel_turma,
    }


def class_bancas(class_ids):
    if not class_ids:
        return []
    return list(
        db.session.scalars(
            select(Banca)
            .join(Etapa, Banca.id_etapa_trabalho == Etapa.id_etapa_trabalho)
            .join(Matricula, Etapa.id_matricula_turma == Matricula.id_matricula_turma)
            .where(Matricula.id_turma.in_(class_ids), Banca.situacao_banca != "cancelada")
            .order_by(Banca.data_inicio_banca)
        )
    )


def active_enrollments(class_ids):
    if not class_ids:
        return []
    return list(
        db.session.scalars(
            select(Matricula).where(
                Matricula.id_turma.in_(class_ids), Matricula.situacao_matricula_turma == "ativa"
            )
        )
    )


def advised_works(work_ids):
    """Trabalhos que já têm orientador com aceite vigente."""
    if not work_ids:
        return set()
    return set(
        db.session.scalars(
            select(Orientacao.id_trabalho_tcc).where(
                Orientacao.id_trabalho_tcc.in_(work_ids),
                Orientacao.papel_orientacao == "orientador",
                Orientacao.situacao_aceite_orientacao == "aceito",
                Orientacao.data_encerramento_orientacao.is_(None),
            )
        )
    )


def stages_by_enrollment(enrollment_ids):
    if not enrollment_ids:
        return {}
    return {
        stage.id_matricula_turma: stage
        for stage in db.session.scalars(
            select(Etapa).where(Etapa.id_matricula_turma.in_(enrollment_ids))
        )
    }


# ------------------------------------------------------------------ estudante (RN02)


def student_section():
    work = works.own_work()
    if not work:
        return {
            "trabalho": None,
            "etapas": [],
            "atividade": None,
            "banca": None,
            "correcoes": [],
        }, [
            alert(
                "estudante",
                "aviso",
                "Cadastre seu trabalho de conclusão",
                "Informe título, modalidade e orientador para iniciar o acompanhamento.",
                shortcut("trabalhos", "Cadastrar trabalho"),
            )
        ]
    data = works.serialize(work)
    alerts = []
    stages = list(
        db.session.scalars(
            select(Etapa)
            .where(Etapa.id_trabalho_tcc == work.id_trabalho_tcc)
            .order_by(Etapa.data_inicio_etapa_trabalho)
        )
    )
    stage_ids = [s.id_etapa_trabalho for s in stages]
    bancas = (
        list(
            db.session.scalars(
                select(Banca)
                .where(Banca.id_etapa_trabalho.in_(stage_ids), Banca.situacao_banca != "cancelada")
                .order_by(Banca.data_inicio_banca.desc())
            )
        )
        if stage_ids
        else []
    )
    latest = bancas[0] if bancas else None
    current = next((s for s in stages if s.id_etapa_trabalho == data["id_etapa"]), None)
    current_activity = None
    if current and current.matricula.situacao_matricula_turma == "ativa":
        current_activity = activity([(current.matricula.id_turma, current.id_matricula_turma)]).get(
            current.id_matricula_turma
        )
    requests = corrections.own_requests()
    advisor = next(
        (o for o in data["orientacoes"] if o["papel"] == "orientador"),
        None,
    )
    result = {
        "trabalho": {
            "id_trabalho_tcc": work.id_trabalho_tcc,
            "titulo": data["titulo"],
            "modalidade": data["modalidade"],
            "situacao": data["situacao"],
            "nivel": data["nivel_turma"],
            "codigo_turma": data["codigo_turma"],
            "id_etapa": data["id_etapa"],
            "orientacoes": [
                {"nome": o["nome"], "papel": o["papel"], "situacao": o["situacao"]}
                for o in data["orientacoes"]
            ],
        },
        "etapas": [
            {
                "id_etapa": s.id_etapa_trabalho,
                "nivel": s.matricula.turma.nivel_turma,
                "codigo_turma": s.matricula.turma.codigo_turma,
                "periodo": period_label(s.matricula.turma.periodo),
                "situacao": s.situacao_etapa_trabalho,
                "data_limite": iso(s.data_limite_etapa_trabalho),
            }
            for s in stages
        ],
        "atividade": current_activity,
        "banca": {**banca_json(latest), "membros": members_json(latest)} if latest else None,
        "correcoes": [
            {
                "id_solicitacao": r["id_solicitacao"],
                "situacao": r["situacao"],
                "situacao_label": r["situacao_label"],
                "prazo": r["prazo"],
                "prazo_vencido": r["prazo_vencido"],
                "ata_liberada": r["ata"]["liberada"],
            }
            for r in requests
        ],
    }
    if work.situacao_trabalho_tcc == "em_andamento":
        if not advisor:
            alerts.append(
                alert(
                    "estudante",
                    "aviso",
                    "Trabalho sem orientador",
                    "Indique um orientador no cadastro do trabalho.",
                    shortcut("trabalhos", "Abrir trabalho"),
                )
            )
        elif advisor["situacao"] == "pendente":
            alerts.append(
                alert(
                    "estudante",
                    "info",
                    "Convite de orientação aguardando resposta",
                    f"{advisor['nome']} ainda não respondeu ao convite.",
                    shortcut("trabalhos", "Ver trabalho"),
                )
            )
        elif advisor["situacao"] == "recusado":
            alerts.append(
                alert(
                    "estudante",
                    "aviso",
                    "Convite de orientação recusado",
                    "Peça ao professor da disciplina para indicar outro orientador.",
                    shortcut("trabalhos", "Ver trabalho"),
                )
            )
    if current_activity and current_activity["inativo"]:
        alerts.append(
            alert(
                "estudante",
                "aviso",
                f"{current_activity['dias_inatividade']} dias sem reunião ou entrega",
                "Registre a próxima reunião de orientação para manter o acompanhamento em dia.",
                shortcut("reunioes", "Abrir reuniões", etapa=current.id_etapa_trabalho),
            )
        )
    if latest and latest.situacao_banca == "agendada" and latest.data_inicio_banca >= utcnow():
        alerts.append(
            alert(
                "estudante",
                "info",
                "Defesa agendada",
                f"{latest.local_defesa_banca}",
                None,
            )
        )
    for item in result["correcoes"]:
        if item["situacao"] in {"aguardando_envio", "correcoes_pendentes"}:
            alerts.append(
                alert(
                    "estudante",
                    "erro" if item["prazo_vencido"] else "aviso",
                    "Envie a versão corrigida do trabalho"
                    if item["situacao"] == "aguardando_envio"
                    else "O orientador pediu novos ajustes nas correções",
                    "Prazo vencido."
                    if item["prazo_vencido"]
                    else f"Prazo: {date.fromisoformat(item['prazo']):%d/%m/%Y}.",
                    shortcut("documentos", "Abrir correções", solicitacao=item["id_solicitacao"]),
                )
            )
        elif item["situacao"] == "pendente":
            alerts.append(
                alert(
                    "estudante",
                    "info",
                    "Versão corrigida em análise pelo orientador",
                    None,
                    shortcut("documentos", "Acompanhar", solicitacao=item["id_solicitacao"]),
                )
            )
    return result, alerts


# ------------------------------------------------------------------ orientação (RN03)


def advising_section():
    records = list(
        db.session.scalars(
            select(Orientacao)
            .where(
                Orientacao.id_professor == g.user.id_usuario,
                Orientacao.situacao_aceite_orientacao.in_(("aceito", "pendente")),
            )
            .order_by(Orientacao.data_solicitacao_orientacao.desc())
        )
    )
    work_ids = {o.id_trabalho_tcc for o in records}
    works_by_id = (
        {
            w.id_trabalho_tcc: w
            for w in db.session.scalars(
                select(TrabalhoTcc).where(TrabalhoTcc.id_trabalho_tcc.in_(work_ids))
            )
        }
        if work_ids
        else {}
    )
    enrollments = (
        {
            m.id_matricula_turma: m
            for m in db.session.scalars(
                select(Matricula).where(
                    Matricula.id_matricula_turma.in_(
                        {w.id_matricula_atual for w in works_by_id.values() if w.id_matricula_atual}
                    )
                )
            )
        }
        if works_by_id
        else {}
    )
    stages = stages_by_enrollment(list(enrollments))
    current, invites, history = [], [], []
    for record in records:
        work = works_by_id[record.id_trabalho_tcc]
        enrollment = enrollments.get(work.id_matricula_atual)
        stage = stages.get(work.id_matricula_atual)
        item = {
            "id_orientacao": record.id_orientacao,
            "id_trabalho_tcc": work.id_trabalho_tcc,
            "papel": record.papel_orientacao,
            "estudante": work.estudante.usuario.nome_usuario,
            "titulo": work.titulo_trabalho_tcc,
            "situacao_trabalho": work.situacao_trabalho_tcc,
            "nivel": enrollment.turma.nivel_turma if enrollment else None,
            "codigo_turma": enrollment.turma.codigo_turma if enrollment else None,
            "id_etapa": stage.id_etapa_trabalho if stage else None,
            "id_matricula": enrollment.id_matricula_turma if enrollment else None,
            "id_turma": enrollment.id_turma if enrollment else None,
            "data_inicio": iso(
                record.data_resposta_orientacao or record.data_solicitacao_orientacao
            ),
            "data_encerramento": iso(
                record.data_encerramento_orientacao or work.data_conclusao_trabalho_tcc
            ),
        }
        if record.situacao_aceite_orientacao == "pendente":
            if (
                record.data_encerramento_orientacao is None
                and work.situacao_trabalho_tcc == "em_andamento"
            ):
                invites.append(item)
        elif (
            record.data_encerramento_orientacao is None
            and work.situacao_trabalho_tcc == "em_andamento"
        ):
            current.append(item)
        else:
            history.append(item)
    tracked = [
        (item["id_turma"], item["id_matricula"])
        for item in current
        if item["id_matricula"]
        and enrollments[item["id_matricula"]].situacao_matricula_turma == "ativa"
    ]
    states = activity(tracked)
    for item in current:
        state = states.get(item["id_matricula"])
        item["dias_inatividade"] = state["dias_inatividade"] if state else None
        item["total_atas"] = state["total_atas"] if state else None
        item["inativo"] = bool(state and state["inativo"])
    requests = corrections.advised_requests()
    waiting = [r for r in requests if r["situacao"] == "pendente"]
    upcoming = []
    if current:
        upcoming = [
            banca_json(b)
            for b in db.session.scalars(
                select(Banca)
                .join(Etapa, Banca.id_etapa_trabalho == Etapa.id_etapa_trabalho)
                .where(
                    Etapa.id_trabalho_tcc.in_({item["id_trabalho_tcc"] for item in current}),
                    Banca.situacao_banca.in_(("agendada", "em_andamento")),
                    Banca.data_fim_banca >= utcnow(),
                )
                .order_by(Banca.data_inicio_banca)
                .limit(5)
            )
        ]
    levels = Counter(item["nivel"] for item in current)
    result = {
        "indicadores": {
            "orientandos_atuais": len(current),
            "convites_pendentes": len(invites),
            "inativos": sum(1 for item in current if item["inativo"]),
            "correcoes_aguardando": len(waiting),
            "historico": len(history),
        },
        "por_nivel": [
            {"rotulo": f"TCC {level}" if level else "Sem turma", "valor": count}
            for level, count in sorted(levels.items(), key=lambda pair: pair[0] or 9)
        ],
        "orientandos": sorted(current, key=lambda item: -(item["dias_inatividade"] or 0)),
        "convites": invites,
        "historico": history[:20],
        "correcoes": [
            {
                "id_solicitacao": r["id_solicitacao"],
                "estudante": r["estudante"]["nome"],
                "titulo": r["trabalho"]["titulo"],
                "situacao": r["situacao"],
                "situacao_label": r["situacao_label"],
                "prazo": r["prazo"],
                "prazo_vencido": r["prazo_vencido"],
            }
            for r in requests
            if r["situacao"] != "aprovado"
        ],
        "proximas_bancas": upcoming,
    }
    alerts = []
    if invites:
        alerts.append(
            alert(
                "orientacao",
                "aviso",
                f"{len(invites)} convite(s) de orientação aguardando sua resposta",
                ", ".join(item["estudante"] for item in invites[:3]),
                shortcut("trabalhos", "Responder convites"),
            )
        )
    for item in waiting[:5]:
        alerts.append(
            alert(
                "orientacao",
                "aviso",
                "Versão corrigida aguardando seu parecer",
                f"{item['estudante']['nome']} · {item['trabalho']['titulo']}",
                shortcut("correcoes", "Validar correções", solicitacao=item["id_solicitacao"]),
            )
        )
    for item in [i for i in current if i["inativo"]][:5]:
        alerts.append(
            alert(
                "orientacao",
                "aviso",
                f"{item['estudante']}: {item['dias_inatividade']} dias sem reunião ou entrega",
                item["titulo"],
                shortcut("reunioes", "Registrar reunião", etapa=item["id_etapa"]),
            )
        )
    return result, alerts


# ------------------------------------------------------------------ avaliação (RN03)


def evaluation_section():
    now = utcnow()
    memberships = list(
        db.session.scalars(
            select(Membro)
            .join(Banca, Membro.id_banca == Banca.id_banca)
            .where(Membro.id_docente == g.user.id_usuario, Banca.situacao_banca != "cancelada")
            .order_by(Banca.data_inicio_banca.desc())
        )
    )
    declared = (
        set(
            db.session.scalars(
                select(Declaracao.id_membro_banca).where(
                    Declaracao.id_membro_banca.in_([m.id_membro_banca for m in memberships])
                )
            )
        )
        if memberships
        else set()
    )
    upcoming, pending, done = [], [], []
    roles_count, results_count = Counter(), Counter()
    for member in memberships:
        banca = db.session.get(Banca, member.id_banca)
        submitted = bool(member.avaliacao and member.avaliacao.situacao_avaliacao == "enviada")
        open_access = (
            member.data_inicio_acesso_membro_banca <= now <= member.data_fim_acesso_membro_banca
        )
        item = {
            **banca_json(banca),
            "papel": member.papel_membro_banca,
            "avaliacao_enviada": submitted,
            "acesso_vigente": open_access,
            "declaracao_emitida": member.id_membro_banca in declared,
        }
        roles_count[member.papel_membro_banca] += 1
        if banca.situacao_banca == "concluida":
            done.append(item)
            results_count[banca.resultado_banca] += 1
            continue
        evaluates = member.papel_membro_banca != "suplente"
        if evaluates and not submitted and open_access and banca.data_inicio_banca <= now:
            pending.append(item)
        elif banca.data_fim_banca >= now:
            upcoming.append(item)
    upcoming.sort(key=lambda item: item["data_inicio"])
    result = {
        "indicadores": {
            "proximas": len(upcoming),
            "avaliacoes_pendentes": len(pending),
            "concluidas": len(done),
            "como_presidente": roles_count["presidente"],
            "declaracoes": sum(1 for item in done if item["declaracao_emitida"]),
        },
        "por_papel": [
            {"rotulo": label, "valor": roles_count[key]}
            for key, label in (
                ("presidente", "Presidente"),
                ("examinador", "Examinador"),
                ("suplente", "Suplente"),
            )
            if roles_count[key]
        ],
        "por_resultado": [
            {"rotulo": RESULTS[key], "valor": results_count[key], "chave": key}
            for key in RESULTS
            if results_count[key]
        ],
        "proximas": upcoming[:10],
        "pendentes": pending,
        "concluidas": done[:20],
    }
    alerts = [
        alert(
            "avaliacao",
            "aviso",
            "Avaliação de banca pendente",
            f"{item['estudante']} · {item['titulo']}",
            shortcut("bancas", "Avaliar defesa", banca=item["id_banca"]),
        )
        for item in pending
    ]
    for item in upcoming:
        if item["papel"] != "suplente" and iso_before(item["data_inicio"], now + SOON):
            alerts.append(
                alert(
                    "avaliacao",
                    "info",
                    "Banca nos próximos 7 dias",
                    f"{item['estudante']} · {item['local']}",
                    shortcut("bancas", "Ver bancas"),
                )
            )
    return result, alerts


def iso_before(value, limit):
    return value is not None and value <= iso(limit)


# ------------------------------------------------------------------ disciplina (RN04)


def class_summary(items):
    ids = [t.id_turma for t in items]
    enrollments = active_enrollments(ids)
    stages = stages_by_enrollment([m.id_matricula_turma for m in enrollments])
    advised = advised_works({s.id_trabalho_tcc for s in stages.values()})
    states = class_activity(ids)
    meetings = (
        dict(
            db.session.execute(
                select(Matricula.id_turma, func.count(AtaOrientacao.id_ata_orientacao))
                .join(Etapa, Etapa.id_matricula_turma == Matricula.id_matricula_turma)
                .join(AtaOrientacao, AtaOrientacao.id_etapa_trabalho == Etapa.id_etapa_trabalho)
                .where(Matricula.id_turma.in_(ids))
                .group_by(Matricula.id_turma)
            ).all()
        )
        if ids
        else {}
    )
    bancas = class_bancas(ids)
    rows = []
    for item in items:
        members = [m for m in enrollments if m.id_turma == item.id_turma]
        class_stages = [
            stages[m.id_matricula_turma] for m in members if m.id_matricula_turma in stages
        ]
        class_bancas_ = [b for b in bancas if b.etapa.matricula.id_turma == item.id_turma]
        rows.append(
            {
                "id_turma": item.id_turma,
                "codigo": item.codigo_turma,
                "nivel": item.nivel_turma,
                "periodo": period_label(item.periodo),
                "responsavel": item.responsavel.nome_usuario if item.responsavel else None,
                "estudantes": len(members),
                "inativos": sum(1 for s in states.get(item.id_turma, []) if s["inativo"]),
                "sem_trabalho": len(members) - len(class_stages),
                "sem_orientador": sum(1 for s in class_stages if s.id_trabalho_tcc not in advised),
                "reunioes": meetings.get(item.id_turma, 0),
                "bancas_agendadas": sum(1 for b in class_bancas_ if b.situacao_banca == "agendada"),
                "bancas_concluidas": sum(
                    1 for b in class_bancas_ if b.situacao_banca == "concluida"
                ),
            }
        )
    return rows, bancas


def totals(rows):
    keys = (
        "estudantes",
        "inativos",
        "sem_trabalho",
        "sem_orientador",
        "reunioes",
        "bancas_agendadas",
        "bancas_concluidas",
    )
    return {"turmas": len(rows), **{key: sum(row[key] for row in rows) for key in keys}}


def staff_alerts(section, rows):
    alerts = []
    for row in rows:
        if row["inativos"]:
            alerts.append(
                alert(
                    section,
                    "aviso",
                    f"{row['codigo']}: {row['inativos']} estudante(s) sem atividade "
                    f"há mais de {INACTIVE_DAYS} dias",
                    None,
                    shortcut("monitoramento", "Monitorar turma", turma=row["id_turma"]),
                )
            )
        if row["sem_orientador"]:
            alerts.append(
                alert(
                    section,
                    "info",
                    f"{row['codigo']}: {row['sem_orientador']} trabalho(s) sem orientador "
                    "com aceite",
                    None,
                    shortcut("trabalhos", "Ver trabalhos"),
                )
            )
    return alerts


def discipline_section(filters):
    items = filtered_classes(discipline_classes(), filters)
    rows, bancas = class_summary(items)
    now = utcnow()
    upcoming = [
        banca_json(b) for b in bancas if b.situacao_banca == "agendada" and b.data_fim_banca >= now
    ]
    result = {
        "indicadores": totals(rows),
        "turmas": rows,
        "proximas_bancas": upcoming[:8],
    }
    alerts = staff_alerts("disciplina", rows)
    level_two = [row for row in rows if row["nivel"] == 2]
    for row in level_two:
        missing = (
            row["estudantes"]
            - row["sem_trabalho"]
            - row["bancas_agendadas"]
            - row["bancas_concluidas"]
        )
        if missing > 0:
            alerts.append(
                alert(
                    "disciplina",
                    "info",
                    f"{row['codigo']}: {missing} trabalho(s) ainda sem banca agendada",
                    None,
                    shortcut("organizar-defesas", "Organizar defesas", turma=row["id_turma"]),
                )
            )
    return result, alerts


# ------------------------------------------------------------------ coordenação (RN05)


def capacity(course_ids, teacher_filter):
    links = list(
        db.session.scalars(
            select(ProfessorCurso).where(
                ProfessorCurso.id_curso.in_(course_ids), classes.current_link()
            )
        )
    )
    if teacher_filter:
        links = [link for link in links if link.id_professor == teacher_filter]
    teachers = {}
    for link in links:
        entry = teachers.setdefault(link.id_professor, {"capacidade": None})
        if link.capacidade_orientandos_professor_curso is not None:
            entry["capacidade"] = (
                entry["capacidade"] or 0
            ) + link.capacidade_orientandos_professor_curso
    if not teachers:
        return []
    counts = dict(
        db.session.execute(
            select(Orientacao.id_professor, func.count(Orientacao.id_orientacao))
            .join(TrabalhoTcc, Orientacao.id_trabalho_tcc == TrabalhoTcc.id_trabalho_tcc)
            .join(Estudante, TrabalhoTcc.id_estudante == Estudante.id_estudante)
            .where(
                Orientacao.id_professor.in_(teachers),
                Orientacao.papel_orientacao == "orientador",
                Orientacao.situacao_aceite_orientacao == "aceito",
                Orientacao.data_encerramento_orientacao.is_(None),
                TrabalhoTcc.situacao_trabalho_tcc == "em_andamento",
                Estudante.id_curso.in_(course_ids),
            )
            .group_by(Orientacao.id_professor)
        ).all()
    )
    names = dict(
        db.session.execute(
            select(Usuario.id_usuario, Usuario.nome_usuario).where(Usuario.id_usuario.in_(teachers))
        ).all()
    )
    active = set(
        db.session.scalars(
            select(Professor.id_professor).where(
                Professor.id_professor.in_(teachers), Professor.ativo_professor.is_(True)
            )
        )
    )
    rows = []
    for teacher_id, entry in teachers.items():
        if teacher_id not in active:
            continue
        current = counts.get(teacher_id, 0)
        limit = entry["capacidade"]
        rows.append(
            {
                "id_professor": teacher_id,
                "nome": names.get(teacher_id),
                "orientandos": current,
                "capacidade": limit,
                "ocupacao": round(current * 100 / limit) if limit else None,
                "excedida": bool(limit is not None and current > limit),
            }
        )
    return sorted(rows, key=lambda row: (-(row["ocupacao"] or -1), row["nome"] or ""))


def coordination_section(filters):
    course_ids = list(db.session.scalars(coordinated_courses()))
    if filters["id_curso"]:
        course_ids = [filters["id_curso"]]
    query = coordinated_classes().where(Turma.id_curso.in_(course_ids))
    if filters["id_docente"]:
        query = query.where(Turma.id_professor_responsavel == filters["id_docente"])
    items = filtered_classes(query, filters)
    rows, bancas = class_summary(items)
    level_two = [t.id_turma for t in items if t.nivel_turma == 2]
    enrollments = [m for m in active_enrollments(level_two)]
    stages = stages_by_enrollment([m.id_matricula_turma for m in enrollments])
    latest = {}
    for banca in bancas:
        latest[banca.id_etapa_trabalho] = banca
    graduates = Counter()
    for member in enrollments:
        stage = stages.get(member.id_matricula_turma)
        banca = latest.get(stage.id_etapa_trabalho) if stage else None
        if not stage:
            graduates["sem_trabalho"] += 1
        elif not banca:
            graduates["sem_banca"] += 1
        elif banca.situacao_banca != "concluida":
            graduates["banca_agendada"] += 1
        else:
            graduates[banca.resultado_banca or "sem_banca"] += 1
    labels = {
        "sem_trabalho": "Sem trabalho cadastrado",
        "sem_banca": "Sem banca agendada",
        "banca_agendada": "Banca agendada",
        **RESULTS,
    }
    distribution = capacity(course_ids, filters["id_docente"])
    result = {
        "indicadores": {
            **totals(rows),
            "formandos": len(enrollments),
            "docentes": len(distribution),
            "acima_capacidade": sum(1 for row in distribution if row["excedida"]),
        },
        "formandos": [
            {"rotulo": labels[key], "valor": graduates[key], "chave": key}
            for key in labels
            if graduates[key]
        ],
        "distribuicao": distribution,
        "turmas": rows,
    }
    alerts = [
        alert(
            "coordenacao",
            "aviso",
            f"{row['nome']} está acima da capacidade de orientação",
            f"{row['orientandos']} orientandos para capacidade de {row['capacidade']}.",
            None,
        )
        for row in distribution
        if row["excedida"]
    ]
    if graduates["sem_banca"]:
        alerts.append(
            alert(
                "coordenacao",
                "info",
                f"{graduates['sem_banca']} formando(s) sem banca agendada",
                None,
                shortcut("organizar-defesas", "Organizar defesas"),
            )
        )
    alerts.extend(staff_alerts("coordenacao", rows))
    return result, alerts


# ------------------------------------------------------------------ montagem


BUILDERS = {
    "estudante": lambda filters: student_section(),
    "orientacao": lambda filters: advising_section(),
    "avaliacao": lambda filters: evaluation_section(),
    "disciplina": discipline_section,
    "coordenacao": coordination_section,
}


def guarded(name, filters):
    """FE01: isola a falha de uma seção sem apresentar dados parciais como zero."""
    try:
        with db.session.begin_nested():
            return BUILDERS[name](filters)
    except APIError:
        raise
    except Exception:  # noqa: BLE001 - qualquer falha de consulta torna só a seção indisponível
        current_app.logger.exception("Falha ao montar a seção %s do dashboard", name)
        return None


def build():
    granted = user_roles()
    if not any(granted.values()):
        raise APIError(403, "UC_12_M03", M03)
    available = options(granted)
    filters = read_filters(granted, available)
    sections, alerts, missing = {}, [], []
    for name in SECTIONS:
        if not granted[name]:
            sections[name] = None
            continue
        built = guarded(name, filters)
        if built is None:
            sections[name] = {"disponivel": False}
            missing.append(name)
            continue
        data, section_alerts = built
        sections[name] = {"disponivel": True, **data}
        alerts.extend(section_alerts)
    order = {"erro": 0, "aviso": 1, "info": 2}
    alerts.sort(key=lambda item: order[item["tipo"]])
    result = {
        "papeis": granted,
        "filtros": filters,
        "opcoes": available,
        "secoes": sections,
        "alertas": alerts,
        "indisponiveis": missing,
        "gerado_em": iso(utcnow()),
        "hoje": today().isoformat(),
    }
    if missing:
        return result, "UC_12_M01", M01
    return result, None, None
