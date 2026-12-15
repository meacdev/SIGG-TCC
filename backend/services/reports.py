"""RF18 · Relatórios gerenciais da disciplina, com filtros e exportação em PDF e CSV.

O alcance é o mesmo das demais telas da equipe (``classes.visible_classes``): o professor da
disciplina consulta as turmas sob sua responsabilidade; o coordenador, as dos cursos que coordena.
Todos os relatórios aceitam os filtros de período, curso e professor. Sem período, consideram todo
o histórico disponível.
"""

import csv
import re
from collections import Counter
from io import StringIO

from flask import current_app, request
from sqlalchemy import func, select

from backend import validation as v
from backend.db import db, utcnow
from backend.defense_models import Banca, Etapa, Matricula, Membro, Orientacao, TrabalhoTcc
from backend.errors import APIError
from backend.models import (
    Curso,
    Estudante,
    PeriodoLetivo,
    ProfessorCurso,
    Turma,
    Usuario,
)
from backend.serialization import iso
from backend.services import classes

APPROVED = ("aprovado", "aprovado_com_correcoes")
RESULTS = {
    "aprovado": "Aprovado",
    "aprovado_com_correcoes": "Aprovado com correções",
    "reprovado": "Reprovado",
}
PAPERS = {"presidente": "Presidente (orientador)", "examinador": "Examinador"}
FORMATS = ("json", "csv", "pdf")


def period_label(year, semester):
    return f"{year}/{semester}"


# ------------------------------------------------------------------ filtros


def class_ids(filters=None):
    """Turmas do alcance do usuário, já restritas por período e curso."""
    query = classes.visible_classes().with_only_columns(Turma.id_turma)
    if filters and filters["periodo"]:
        year, semester = map(int, filters["periodo"].split("/"))
        query = query.where(
            Turma.id_periodo_letivo.in_(
                select(PeriodoLetivo.id_periodo_letivo).where(
                    PeriodoLetivo.ano_periodo_letivo == year,
                    PeriodoLetivo.semestre_periodo_letivo == semester,
                )
            )
        )
    if filters and filters["id_curso"]:
        query = query.where(Turma.id_curso == filters["id_curso"])
    return query


def options():
    scope = class_ids()
    periods = db.session.execute(
        select(PeriodoLetivo.ano_periodo_letivo, PeriodoLetivo.semestre_periodo_letivo)
        .join(Turma, Turma.id_periodo_letivo == PeriodoLetivo.id_periodo_letivo)
        .where(Turma.id_turma.in_(scope))
        .distinct()
        .order_by(
            PeriodoLetivo.ano_periodo_letivo.desc(), PeriodoLetivo.semestre_periodo_letivo.desc()
        )
    )
    courses = db.session.execute(
        select(Curso.id_curso, Curso.nome_curso)
        .where(Curso.id_curso.in_(select(Turma.id_curso).where(Turma.id_turma.in_(scope))))
        .order_by(Curso.nome_curso)
    )
    stages = (
        select(Etapa.id_etapa_trabalho, Etapa.id_trabalho_tcc)
        .join(Matricula, Matricula.id_matricula_turma == Etapa.id_matricula_turma)
        .where(Matricula.id_turma.in_(scope))
        .subquery()
    )
    teachers = db.session.execute(
        select(Usuario.id_usuario, Usuario.nome_usuario)
        .where(
            Usuario.id_usuario.in_(
                select(Orientacao.id_professor).where(
                    Orientacao.situacao_aceite_orientacao == "aceito",
                    Orientacao.id_trabalho_tcc.in_(select(stages.c.id_trabalho_tcc)),
                )
            )
            | Usuario.id_usuario.in_(
                select(Membro.id_docente)
                .join(Banca, Banca.id_banca == Membro.id_banca)
                .where(Banca.id_etapa_trabalho.in_(select(stages.c.id_etapa_trabalho)))
            )
        )
        .order_by(Usuario.nome_usuario, Usuario.id_usuario)
    )
    return {
        "periodos": [period_label(*row) for row in periods],
        "cursos": [{"id_curso": i, "nome": name} for i, name in courses],
        "docentes": [{"id_professor": i, "nome": name} for i, name in teachers],
    }


def read_filters(available):
    args = request.args
    unknown = set(args) - {"periodo", "id_curso", "id_docente", "formato"}
    if unknown:
        raise APIError(422, "VALIDACAO", f"Filtro não reconhecido: {sorted(unknown)[0]}.")
    filters = {"periodo": None, "id_curso": None, "id_docente": None}
    if args.get("periodo"):
        filters["periodo"] = period_label(*v.period(args["periodo"]))
    for key, allowed in (
        ("id_curso", {c["id_curso"] for c in available["cursos"]}),
        ("id_docente", {d["id_professor"] for d in available["docentes"]}),
    ):
        value = args.get(key)
        if not value:
            continue
        if not re.fullmatch(r"[0-9]{1,18}", value):
            raise APIError(422, "VALIDACAO", "Filtro inválido.", {key: "Informe um identificador."})
        if int(value) not in allowed:
            raise APIError(
                403, "FILTRO_NAO_PERMITIDO", "O filtro selecionado está fora do seu alcance."
            )
        filters[key] = int(value)
    return filters


def filter_labels(filters, available):
    course = next(
        (c["nome"] for c in available["cursos"] if c["id_curso"] == filters["id_curso"]), None
    )
    teacher = next(
        (d["nome"] for d in available["docentes"] if d["id_professor"] == filters["id_docente"]),
        None,
    )
    return {
        "Período": filters["periodo"] or "Todos",
        "Curso": course or "Todos do seu alcance",
        "Professor": teacher or "Todos",
    }


# ------------------------------------------------------------------ consultas comuns


def enrollments(filters, level=None):
    """Matrículas ativas com turma, período, curso, etapa e trabalho (quando existirem)."""
    query = (
        select(
            Matricula.id_matricula_turma,
            Matricula.id_estudante,
            Turma.codigo_turma,
            Turma.nivel_turma,
            PeriodoLetivo.ano_periodo_letivo.label("ano"),
            PeriodoLetivo.semestre_periodo_letivo.label("semestre"),
            Curso.nome_curso.label("curso"),
            Usuario.nome_usuario.label("estudante"),
            Estudante.matricula_estudante.label("matricula"),
            Etapa.id_etapa_trabalho,
            Etapa.situacao_etapa_trabalho,
            TrabalhoTcc.id_trabalho_tcc,
            TrabalhoTcc.titulo_trabalho_tcc.label("titulo"),
            TrabalhoTcc.modalidade_trabalho_tcc.label("modalidade"),
            TrabalhoTcc.tipo_artigo_trabalho_tcc.label("tipo_artigo"),
        )
        .select_from(Matricula)
        .join(Turma, Turma.id_turma == Matricula.id_turma)
        .join(PeriodoLetivo, PeriodoLetivo.id_periodo_letivo == Turma.id_periodo_letivo)
        .join(Curso, Curso.id_curso == Turma.id_curso)
        .join(Estudante, Estudante.id_estudante == Matricula.id_estudante)
        .join(Usuario, Usuario.id_usuario == Estudante.id_estudante)
        .outerjoin(Etapa, Etapa.id_matricula_turma == Matricula.id_matricula_turma)
        .outerjoin(TrabalhoTcc, TrabalhoTcc.id_trabalho_tcc == Etapa.id_trabalho_tcc)
        .where(
            Matricula.id_turma.in_(class_ids(filters)),
            Matricula.situacao_matricula_turma == "ativa",
        )
    )
    if level:
        query = query.where(Turma.nivel_turma == level)
    if filters["id_docente"]:
        query = query.where(
            TrabalhoTcc.id_trabalho_tcc.in_(
                select(Orientacao.id_trabalho_tcc).where(
                    Orientacao.id_professor == filters["id_docente"],
                    Orientacao.papel_orientacao == "orientador",
                    Orientacao.situacao_aceite_orientacao == "aceito",
                    Orientacao.data_encerramento_orientacao.is_(None),
                )
            )
        )
    return list(
        db.session.execute(
            query.order_by(
                PeriodoLetivo.ano_periodo_letivo.desc(),
                PeriodoLetivo.semestre_periodo_letivo.desc(),
                Curso.nome_curso,
                Usuario.nome_usuario,
                Matricula.id_matricula_turma,
            )
        ).all()
    )


def grouped(rows):
    """Agrupa por período e curso, preservando a ordem da consulta."""
    groups = {}
    for row in rows:
        groups.setdefault((period_label(row.ano, row.semestre), row.curso), []).append(row)
    return groups


def defense_results(stage_ids):
    """Resultado da última defesa concluída de cada etapa."""
    if not stage_ids:
        return {}
    return dict(
        db.session.execute(
            select(Banca.id_etapa_trabalho, Banca.resultado_banca)
            .where(Banca.id_etapa_trabalho.in_(stage_ids), Banca.situacao_banca == "concluida")
            .order_by(Banca.data_inicio_banca, Banca.id_banca)
        ).all()
    )


# ------------------------------------------------------------------ RF18.1 a RF18.5


def students(filters):
    lines = []
    for (period, course), rows in grouped(enrollments(filters)).items():
        graduating = [r for r in rows if r.nivel_turma == 2]
        lines.append(
            [
                period,
                course,
                len(rows),
                len(rows) - len(graduating),
                len(graduating),
                sum(1 for r in graduating if r.situacao_etapa_trabalho == "concluida"),
            ]
        )
    return lines


def modalities(filters):
    lines = []
    for (period, course), rows in grouped(enrollments(filters)).items():
        works = [r for r in rows if r.id_trabalho_tcc]
        if not works:
            continue
        kinds = Counter(r.tipo_artigo or r.modalidade for r in works)
        lines.append(
            [
                period,
                course,
                kinds["monografia"],
                kinds["publicado"],
                kinds["a_submeter"],
                len(works),
            ]
        )
    return lines


def advisees(filters):
    scope = class_ids(filters)
    current = (
        Orientacao.situacao_aceite_orientacao == "aceito",
        Orientacao.data_encerramento_orientacao.is_(None),
        TrabalhoTcc.situacao_trabalho_tcc == "em_andamento",
    )
    query = (
        select(
            Orientacao.id_professor,
            Estudante.id_curso,
            Orientacao.papel_orientacao,
            func.count(Orientacao.id_orientacao),
        )
        .join(TrabalhoTcc, TrabalhoTcc.id_trabalho_tcc == Orientacao.id_trabalho_tcc)
        .join(Estudante, Estudante.id_estudante == TrabalhoTcc.id_estudante)
        .join(Matricula, Matricula.id_matricula_turma == TrabalhoTcc.id_matricula_atual)
        .where(*current, Matricula.id_turma.in_(scope))
        .group_by(Orientacao.id_professor, Estudante.id_curso, Orientacao.papel_orientacao)
    )
    if filters["id_docente"]:
        query = query.where(Orientacao.id_professor == filters["id_docente"])
    found = {}
    for teacher, course, role, amount in db.session.execute(query):
        found.setdefault((teacher, course), Counter())[role] = amount
    if not found:
        return []
    teacher_ids = {key[0] for key in found}
    # A sobrecarga compara a capacidade com o total do professor no curso, e não só com o filtro.
    totals = {
        (teacher, course): amount
        for teacher, course, amount in db.session.execute(
            select(
                Orientacao.id_professor,
                Estudante.id_curso,
                func.count(Orientacao.id_orientacao),
            )
            .join(TrabalhoTcc, TrabalhoTcc.id_trabalho_tcc == Orientacao.id_trabalho_tcc)
            .join(Estudante, Estudante.id_estudante == TrabalhoTcc.id_estudante)
            .where(
                *current,
                Orientacao.papel_orientacao == "orientador",
                Orientacao.id_professor.in_(teacher_ids),
            )
            .group_by(Orientacao.id_professor, Estudante.id_curso)
        )
    }
    limits = {
        (teacher, course): limit
        for teacher, course, limit in db.session.execute(
            select(
                ProfessorCurso.id_professor,
                ProfessorCurso.id_curso,
                ProfessorCurso.capacidade_orientandos_professor_curso,
            ).where(ProfessorCurso.id_professor.in_(teacher_ids), classes.current_link())
        )
    }
    names = dict(
        db.session.execute(
            select(Usuario.id_usuario, Usuario.nome_usuario).where(
                Usuario.id_usuario.in_(teacher_ids)
            )
        ).all()
    )
    courses = dict(db.session.execute(select(Curso.id_curso, Curso.nome_curso)).all())
    lines = []
    for key, amounts in found.items():
        total, limit = totals.get(key, 0), limits.get(key)
        if limit is None:
            state = "Capacidade não informada"
        else:
            state = "Acima da capacidade" if total > limit else "Dentro da capacidade"
        lines.append(
            [
                names[key[0]],
                courses[key[1]],
                amounts["orientador"],
                amounts["coorientador"],
                total,
                "—" if limit is None else limit,
                state,
            ]
        )
    return sorted(lines, key=lambda line: (line[0], line[1]))


def committees(filters):
    """Só participações comprovadas: banca concluída e papel com avaliação (sem suplentes)."""
    student = db.aliased(Usuario)
    teacher = db.aliased(Usuario)
    query = (
        select(
            teacher.nome_usuario,
            Banca.data_inicio_banca,
            Membro.papel_membro_banca,
            student.nome_usuario,
            TrabalhoTcc.titulo_trabalho_tcc,
            Turma.codigo_turma,
            PeriodoLetivo.ano_periodo_letivo,
            PeriodoLetivo.semestre_periodo_letivo,
            Banca.resultado_banca,
        )
        .select_from(Membro)
        .join(Banca, Banca.id_banca == Membro.id_banca)
        .join(Etapa, Etapa.id_etapa_trabalho == Banca.id_etapa_trabalho)
        .join(Matricula, Matricula.id_matricula_turma == Etapa.id_matricula_turma)
        .join(Turma, Turma.id_turma == Matricula.id_turma)
        .join(PeriodoLetivo, PeriodoLetivo.id_periodo_letivo == Turma.id_periodo_letivo)
        .join(TrabalhoTcc, TrabalhoTcc.id_trabalho_tcc == Etapa.id_trabalho_tcc)
        .join(student, student.id_usuario == TrabalhoTcc.id_estudante)
        .join(teacher, teacher.id_usuario == Membro.id_docente)
        .where(
            Matricula.id_turma.in_(class_ids(filters)),
            Banca.situacao_banca == "concluida",
            Membro.papel_membro_banca != "suplente",
        )
        .order_by(teacher.nome_usuario, Banca.data_inicio_banca.desc(), Banca.id_banca)
    )
    if filters["id_docente"]:
        query = query.where(Membro.id_docente == filters["id_docente"])
    zone = current_app.config["ACADEMIC_TIMEZONE"]
    return [
        [
            name,
            start.astimezone(zone).strftime("%d/%m/%Y"),
            PAPERS.get(role, role),
            student_name,
            title,
            f"{code} · {period_label(year, semester)}",
            RESULTS.get(result, "—"),
        ]
        for name, start, role, student_name, title, code, year, semester, result in (
            db.session.execute(query)
        )
    ]


def transition(filters):
    """Quem cursou o TCC 1 no filtro e a situação da passagem para o TCC 2."""
    rows = enrollments(filters, level=1)
    results = defense_results([r.id_etapa_trabalho for r in rows if r.id_etapa_trabalho])
    following = {}
    if rows:
        for student_id, code, year, semester in db.session.execute(
            select(
                Matricula.id_estudante,
                Turma.codigo_turma,
                PeriodoLetivo.ano_periodo_letivo,
                PeriodoLetivo.semestre_periodo_letivo,
            )
            .join(Turma, Turma.id_turma == Matricula.id_turma)
            .join(PeriodoLetivo, PeriodoLetivo.id_periodo_letivo == Turma.id_periodo_letivo)
            .where(
                Turma.nivel_turma == 2,
                Matricula.situacao_matricula_turma == "ativa",
                Matricula.id_estudante.in_({r.id_estudante for r in rows}),
            )
            .order_by(PeriodoLetivo.ano_periodo_letivo, PeriodoLetivo.semestre_periodo_letivo)
        ):
            following[student_id] = f"{code} · {period_label(year, semester)}"
    lines = []
    for row in rows:
        result = results.get(row.id_etapa_trabalho)
        target = following.get(row.id_estudante)
        if target:
            state = "Matriculado no TCC 2"
        elif result in APPROVED:
            state = "Apto, aguardando matrícula no TCC 2"
        elif result == "reprovado":
            state = "Reprovado no TCC 1"
        else:
            state = "TCC 1 em andamento"
        lines.append(
            [
                row.estudante,
                row.matricula,
                row.curso,
                f"{row.codigo_turma} · {period_label(row.ano, row.semestre)}",
                row.titulo or "Sem trabalho cadastrado",
                RESULTS.get(result, "—"),
                target or "—",
                state,
            ]
        )
    return lines


def column(label, weight, numeric=False):
    return {"rotulo": label, "peso": weight, "numerico": numeric}


REPORTS = {
    "matriculados-formandos": {
        "titulo": "Matriculados e formandos por período",
        "descricao": "Matrículas ativas por período e curso. Formandos são os matriculados no "
        "TCC 2; concluídos têm a versão definitiva aceita.",
        "colunas": [
            column("Período", 2),
            column("Curso", 5),
            column("Matriculados", 2, True),
            column("TCC 1", 2, True),
            column("Formandos (TCC 2)", 2, True),
            column("Concluídos", 2, True),
        ],
        "montar": students,
    },
    "modalidades": {
        "titulo": "Trabalhos por modalidade",
        "descricao": "Monografias e artigos registrados por período e curso.",
        "colunas": [
            column("Período", 2),
            column("Curso", 5),
            column("Monografia", 2, True),
            column("Artigo publicado", 2, True),
            column("Artigo a submeter", 2, True),
            column("Total", 2, True),
        ],
        "montar": modalities,
    },
    "orientandos-por-professor": {
        "titulo": "Orientandos por professor",
        "descricao": "Orientações aceitas e vigentes em trabalhos em andamento. A situação compara "
        "o total de orientandos do professor no curso com a capacidade cadastrada.",
        "colunas": [
            column("Professor", 4),
            column("Curso", 4),
            column("Orientandos no filtro", 2, True),
            column("Coorientandos no filtro", 2, True),
            column("Total no curso", 2, True),
            column("Capacidade", 2, True),
            column("Situação", 3),
        ],
        "montar": advisees,
    },
    "participacao-bancas": {
        "titulo": "Participação de professores em bancas",
        "descricao": "Histórico de bancas concluídas por professor, para comprovação "
        "institucional. Suplentes não são listados.",
        "colunas": [
            column("Professor", 4),
            column("Data", 2),
            column("Papel", 3),
            column("Estudante", 4),
            column("Trabalho", 6),
            column("Turma", 3),
            column("Resultado", 3),
        ],
        "montar": committees,
    },
    "transicao-tcc": {
        "titulo": "Transição do TCC 1 para o TCC 2",
        "descricao": "Estudantes do TCC 1 e a situação da passagem para o TCC 2.",
        "colunas": [
            column("Estudante", 4),
            column("Matrícula", 2),
            column("Curso", 4),
            column("Turma do TCC 1", 3),
            column("Trabalho", 5),
            column("Resultado do TCC 1", 3),
            column("Turma do TCC 2", 3),
            column("Situação", 3),
        ],
        "montar": transition,
    },
}


def catalog():
    return {
        "relatorios": [
            {"tipo": key, "titulo": item["titulo"], "descricao": item["descricao"]}
            for key, item in REPORTS.items()
        ],
        "opcoes": options(),
    }


def build(kind):
    available = options()
    definition = REPORTS.get(kind)
    if not definition:
        raise APIError(404, "RELATORIO_AUSENTE", "Relatório não encontrado.")
    filters = read_filters(available)
    return {
        "tipo": kind,
        "titulo": definition["titulo"],
        "descricao": definition["descricao"],
        "filtros": filter_labels(filters, available),
        "colunas": definition["colunas"],
        "linhas": definition["montar"](filters),
        "gerado_em": iso(utcnow()),
    }


# ------------------------------------------------------------------ exportação


def csv_cell(value):
    """Planilhas executam células iniciadas por estes sinais; o apóstrofo as mantém como texto."""
    if isinstance(value, str) and value[:1] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + value
    return value


def to_csv(report):
    """UTF-8 com BOM e ponto e vírgula: abre no Excel em português sem importação manual."""
    buffer = StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow([item["rotulo"] for item in report["colunas"]])
    writer.writerows([csv_cell(value) for value in line] for line in report["linhas"])
    return buffer.getvalue().encode("utf-8-sig")
