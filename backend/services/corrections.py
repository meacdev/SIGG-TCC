"""UC11 Validar Correções: envio da versão corrigida e parecer do orientador (RF14.2–RF14.3).

Fluxo pós-defesa:
1. UC10 emite a ata com resultado "Aprovado com Correções" e grava `solicitacao_correcao`
   (descrição das alterações e prazo de reenvio definido pela banca).
2. O estudante envia a versão corrigida em PDF: cada envio é uma `entrega_correcao` nova
   (RN03), e só uma versão pode aguardar parecer por vez.
3. O orientador responsável (orientação aceita e vigente, papel "orientador") registra o parecer
   da versão analisada: "Aprovado" ou "Correções pendentes" (gravado como `rejeitado`).
4. Aprovadas as correções, a ata assinada é liberada ao estudante se o arquivo assinado já
   estiver registrado (`documents.release_if_ready`); caso contrário, a liberação acontece quando
   o arquivo assinado for registrado. A aprovação não substitui a validação da entrega
   definitiva pelo Professor da Disciplina (RN06, RF15).
"""

from flask import current_app, g
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from backend import validation as v
from backend.audit import audit
from backend.db import db, utcnow
from backend.defense_models import Banca, Etapa, Orientacao, TrabalhoTcc
from backend.document_models import EntregaCorrecao, Solicitacao
from backend.errors import APIError
from backend.serialization import iso
from backend.services import academic_mail, documents, pdf_storage

M01 = "Correções aprovadas com sucesso!"
M02 = "Parecer registrado com sucesso!"
M03 = "O trabalho assinado permanecerá indisponível até a aprovação das correções."
M04 = "Selecione o parecer para concluir a validação"
M05 = "Para o parecer Correções pendentes, descreva os ajustes ainda necessários."
M06 = "O estudante ainda não enviou a versão corrigida para análise."
M07 = "Somente o orientador responsável pelo trabalho pode registrar o parecer das correções."
M08 = "Não foi possível gravar o parecer. Tente novamente."
M09 = "O arquivo da versão corrigida está indisponível ou inacessível."

# Database value (ck_entrega_correcao_situacao) -> API/UI value.
SITUATIONS = {
    "pendente": "pendente",
    "aprovado": "aprovado",
    "rejeitado": "correcoes_pendentes",
}
DECISIONS = {"aprovado": "aprovado", "correcoes_pendentes": "rejeitado"}
LABELS = {
    "aguardando_envio": "Aguardando envio",
    "pendente": "Pendente",
    "aprovado": "Aprovado",
    "correcoes_pendentes": "Correções pendentes",
}


def today():
    return utcnow().astimezone(current_app.config["ACADEMIC_TIMEZONE"]).date()


def local_date(value):
    return value.astimezone(current_app.config["ACADEMIC_TIMEZONE"]).date()


def eligible_requests():
    """Requests tied to a concluded defense whose result still demands corrections."""
    return (
        select(Solicitacao)
        .join(Banca, Banca.id_banca == Solicitacao.id_banca)
        .join(Etapa, Etapa.id_etapa_trabalho == Banca.id_etapa_trabalho)
        .join(TrabalhoTcc, TrabalhoTcc.id_trabalho_tcc == Etapa.id_trabalho_tcc)
        .where(
            Banca.situacao_banca == "concluida",
            Banca.resultado_banca == "aprovado_com_correcoes",
        )
    )


def advisors(work, roles=("orientador",)):
    return list(
        db.session.scalars(
            select(Orientacao).where(
                Orientacao.id_trabalho_tcc == work.id_trabalho_tcc,
                Orientacao.papel_orientacao.in_(roles),
                Orientacao.situacao_aceite_orientacao == "aceito",
                Orientacao.data_encerramento_orientacao.is_(None),
            )
        )
    )


def is_responsible(work, user_id=None):
    """RN01: só o orientador responsável (vínculo aceito e vigente) registra o parecer."""
    user_id = user_id or g.user.id_usuario
    return any(o.id_professor == user_id for o in advisors(work))


def deliveries(request):
    return list(
        db.session.scalars(
            select(EntregaCorrecao)
            .where(EntregaCorrecao.id_solicitacao_correcao == request.id_solicitacao_correcao)
            .order_by(EntregaCorrecao.id_entrega_correcao)
        )
    )


def situation(items):
    """RN05: Pendente enquanto a versão não tem parecer; depois, Aprovado ou Correções pendentes."""
    if any(item.situacao_entrega_correcao == "aprovado" for item in items):
        return "aprovado"
    if not items:
        return "aguardando_envio"
    return SITUATIONS[items[-1].situacao_entrega_correcao]


def delivery_json(item, version, deadline):
    sent = item.arquivo.data_envio_arquivo_pdf
    return {
        "id_entrega": item.id_entrega_correcao,
        "versao": version,
        "nome_arquivo": item.arquivo.nome_original_arquivo_pdf,
        "tamanho_bytes": item.arquivo.tamanho_bytes_arquivo_pdf,
        "data_envio": iso(sent),
        "fora_prazo": local_date(sent) > deadline,
        "situacao": SITUATIONS[item.situacao_entrega_correcao],
        "parecer": item.parecer_entrega_correcao,
        "data_validacao": iso(item.data_validacao_entrega_correcao),
        "validador": item.validador.usuario.nome_usuario if item.validador else None,
    }


def request_json(request, viewer="estudante"):
    banca = request.banca
    work = banca.etapa.trabalho
    turma = banca.etapa.matricula.turma
    items = deliveries(request)
    deadline = request.data_limite_reenvio_solicitacao_correcao
    state = situation(items)
    minutes = documents.current_minutes(banca.id_banca)
    snapshot = minutes.snapshot_ata_defesa if minutes else {}
    pending = next((i for i in items if i.situacao_entrega_correcao == "pendente"), None)
    responsible = advisors(work)
    result = {
        "id_solicitacao": request.id_solicitacao_correcao,
        "id_banca": banca.id_banca,
        "descricao": request.descricao_solicitacao_correcao,
        "prazo": deadline.isoformat(),
        "prazo_vencido": today() > deadline,
        "data_registro": iso(request.data_registro_solicitacao_correcao),
        "situacao": state,
        "situacao_label": LABELS[state],
        "trabalho": {
            "id_trabalho_tcc": work.id_trabalho_tcc,
            "titulo": work.titulo_trabalho_tcc,
            "modalidade": work.modalidade_trabalho_tcc,
            "nivel": turma.nivel_turma,
            "codigo_turma": turma.codigo_turma,
        },
        "estudante": {
            "nome": work.estudante.usuario.nome_usuario,
            "matricula": work.estudante.matricula_estudante,
        },
        "orientador": responsible[0].professor.usuario.nome_usuario if responsible else None,
        "defesa": {
            "data_inicio": iso(banca.data_inicio_banca),
            "local": banca.local_defesa_banca,
            "resultado": banca.resultado_banca,
            "media_final": snapshot.get("media_final"),
        },
        "ata": {
            "assinada": bool(minutes and minutes.documento.id_arquivo_assinado),
            "liberada": bool(
                minutes
                and minutes.documento.data_liberacao_estudante_documento_oficial
                and state == "aprovado"
            ),
        },
        "em_analise": pending.id_entrega_correcao if pending else None,
        "entregas": [delivery_json(item, index + 1, deadline) for index, item in enumerate(items)][
            ::-1
        ],
    }
    if viewer == "estudante":
        result["pode_enviar"] = state in {"aguardando_envio", "correcoes_pendentes"}
    else:
        result["pode_validar"] = pending is not None and is_responsible(work)
    return result


# ---------------------------------------------------------------- estudante


def own_requests():
    if not g.user.estudante:
        raise APIError(403, "ACESSO_NEGADO", "Esta consulta exige uma conta de estudante.")
    query = (
        eligible_requests()
        .where(TrabalhoTcc.id_estudante == g.user.id_usuario)
        .order_by(Solicitacao.id_solicitacao_correcao.desc())
    )
    return [request_json(item) for item in db.session.scalars(query)]


def locked_request(request_id):
    request = db.session.scalar(
        eligible_requests()
        .where(Solicitacao.id_solicitacao_correcao == v.integer(request_id, "id_solicitacao"))
        .with_for_update(of=Solicitacao)
        .execution_options(populate_existing=True)
    )
    if not request:
        raise APIError(404, "SOLICITACAO_AUSENTE", "Solicitação de correção não encontrada.")
    return request


def submit(request_id, content, filename):
    """O estudante envia uma nova versão corrigida (nova linha, histórico preservado: RN03)."""
    request = locked_request(request_id)
    work = request.banca.etapa.trabalho
    if work.id_estudante != g.user.id_usuario:
        raise APIError(404, "SOLICITACAO_AUSENTE", "Solicitação de correção não encontrada.")
    items = deliveries(request)
    state = situation(items)
    if state == "aprovado":
        raise APIError(
            409, "CORRECOES_APROVADAS", "As correções deste trabalho já foram aprovadas."
        )
    if state == "pendente":
        raise APIError(
            409,
            "VERSAO_EM_ANALISE",
            "Já existe uma versão corrigida aguardando o parecer do orientador.",
        )
    file = pdf_storage.save(content, filename or "versao-corrigida.pdf", g.user.id_usuario)
    try:
        item = EntregaCorrecao(
            id_solicitacao_correcao=request.id_solicitacao_correcao,
            id_arquivo_pdf=file.id_arquivo_pdf,
            situacao_entrega_correcao="pendente",
        )
        db.session.add(item)
        db.session.flush()
        audit(
            g.user.id_usuario,
            "correcao_enviada",
            "entrega_correcao",
            item.id_entrega_correcao,
            reason=f"Versão {len(items) + 1} da solicitação {request.id_solicitacao_correcao}",
        )
        notices = [
            academic_mail.enqueue(
                advisor.professor.usuario,
                "correcao_enviada",
                "Versão corrigida aguardando seu parecer - SIGG-TCC",
                f"{g.user.nome_usuario} enviou a versão {len(items) + 1} corrigida de "
                f"{work.titulo_trabalho_tcc}. Acesse Validar correções para registrar seu "
                "parecer: "
                f"{current_app.config['FRONTEND_URL'].rstrip('/')}/#/correcoes"
                f"?solicitacao={request.id_solicitacao_correcao}",
                f"correcao_enviada:{item.id_entrega_correcao}:{advisor.id_professor}",
                id_banca=request.id_banca,
            )
            for advisor in advisors(work)
        ]
        db.session.commit()
    except Exception:
        pdf_storage.discard([file])
        db.session.rollback()
        raise
    academic_mail.deliver([n.id_notificacao for n in notices])
    return request_json(request)


# ---------------------------------------------------------------- orientador


def advised_requests(only_pending=False):
    if not g.user.professor or not g.user.professor.ativo_professor:
        raise APIError(403, "UC_11_M07", M07)
    query = eligible_requests().where(
        select(Orientacao.id_orientacao)
        .where(
            Orientacao.id_trabalho_tcc == TrabalhoTcc.id_trabalho_tcc,
            Orientacao.id_professor == g.user.id_usuario,
            Orientacao.papel_orientacao == "orientador",
            Orientacao.situacao_aceite_orientacao == "aceito",
            Orientacao.data_encerramento_orientacao.is_(None),
        )
        .exists()
    )
    if only_pending:
        query = query.where(
            select(EntregaCorrecao.id_entrega_correcao)
            .where(
                EntregaCorrecao.id_solicitacao_correcao == Solicitacao.id_solicitacao_correcao,
                EntregaCorrecao.situacao_entrega_correcao == "pendente",
            )
            .exists()
        )
    items = [
        request_json(item, "orientador")
        for item in db.session.scalars(
            query.order_by(Solicitacao.data_limite_reenvio_solicitacao_correcao)
        )
    ]
    # Versões aguardando parecer primeiro; depois aguardando envio; resolvidas por último.
    order = {"pendente": 0, "aguardando_envio": 1, "correcoes_pendentes": 2, "aprovado": 3}
    return sorted(items, key=lambda item: order[item["situacao"]])


def advised_request(request_id, lock=False):
    """P2: verifica o vínculo do orientador antes de apresentar estudante, trabalho e defesa."""
    if not g.user.professor or not g.user.professor.ativo_professor:
        raise APIError(403, "UC_11_M07", M07)
    query = eligible_requests().where(
        Solicitacao.id_solicitacao_correcao == v.integer(request_id, "id_solicitacao")
    )
    if lock:
        query = query.with_for_update(of=Solicitacao)
    request = db.session.scalar(query.execution_options(populate_existing=True))
    if not request:
        raise APIError(404, "SOLICITACAO_AUSENTE", "Solicitação de correção não encontrada.")
    if not is_responsible(request.banca.etapa.trabalho):
        raise APIError(403, "UC_11_M07", M07)
    return request


def decide(request_id, data):
    request = advised_request(request_id, lock=True)
    work = request.banca.etapa.trabalho
    opinion = data.get("parecer")
    if opinion in (None, ""):
        raise APIError(
            422, "UC_11_M04", M04, {"parecer": "Selecione Aprovado ou Correções pendentes."}
        )
    if not isinstance(opinion, str) or opinion not in DECISIONS:
        raise APIError(
            422, "UC_11_M04", M04, {"parecer": "Selecione Aprovado ou Correções pendentes."}
        )
    reason = data.get("justificativa")
    if isinstance(reason, str) and not reason.strip():
        reason = None
    if opinion == "correcoes_pendentes" and reason is None:
        raise APIError(
            422, "UC_11_M05", M05, {"justificativa": "Descreva os ajustes ainda necessários."}
        )
    if reason is not None:
        reason = v.text(reason, "justificativa", 4000)
    pending = db.session.scalar(
        select(EntregaCorrecao)
        .where(
            EntregaCorrecao.id_solicitacao_correcao == request.id_solicitacao_correcao,
            EntregaCorrecao.situacao_entrega_correcao == "pendente",
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not pending:
        if situation(deliveries(request)) == "aguardando_envio":
            raise APIError(409, "UC_11_M06", M06)
        raise APIError(
            409,
            "PARECER_REGISTRADO",
            "A versão analisada já possui parecer. Atualize a página para ver o histórico.",
        )
    version = data.get("id_entrega")
    if version is not None and version != pending.id_entrega_correcao:
        # RN03/RN04: o parecer vale para a versão que o orientador abriu.
        raise APIError(
            409,
            "PARECER_REGISTRADO",
            "A versão analisada já possui parecer. Atualize a página para ver o histórico.",
        )
    decision = DECISIONS[opinion]
    try:
        pending.situacao_entrega_correcao = decision
        pending.parecer_entrega_correcao = reason
        pending.id_docente_validacao = g.user.id_usuario
        pending.data_validacao_entrega_correcao = utcnow()
        audit(
            g.user.id_usuario,
            "parecer_correcao",
            "entrega_correcao",
            pending.id_entrega_correcao,
            {"situacao_entrega_correcao": ("pendente", decision)},
            reason=reason,
        )
        released = False
        if decision == "aprovado":
            db.session.flush()
            minutes = documents.current_minutes(request.id_banca)
            if minutes:
                documents.release_if_ready(request.banca, minutes)
                released = bool(minutes.documento.data_liberacao_estudante_documento_oficial)
        student = work.estudante.usuario
        link = f"{current_app.config['FRONTEND_URL'].rstrip('/')}/#/documentos"
        if decision == "aprovado":
            body = (
                f"Seu orientador aprovou as correções de {work.titulo_trabalho_tcc}. "
                + (
                    "A ata assinada já está disponível em Atas e correções: "
                    if released
                    else "A ata assinada ficará disponível em Atas e correções assim que o "
                    "arquivo assinado for registrado: "
                )
                + link
            )
        else:
            body = (
                f"Seu orientador registrou correções pendentes em {work.titulo_trabalho_tcc}: "
                f"{reason}\n\n{M03} Envie uma nova versão em Atas e correções: {link}"
            )
        notice = academic_mail.enqueue(
            student,
            "parecer_correcao",
            "Parecer sobre a versão corrigida - SIGG-TCC",
            body,
            f"parecer_correcao:{pending.id_entrega_correcao}",
            id_banca=request.id_banca,
        )
        db.session.commit()
    except SQLAlchemyError as error:
        db.session.rollback()
        current_app.logger.error("Falha ao gravar parecer de correção: %s", type(error).__name__)
        raise APIError(503, "UC_11_M08", M08) from None
    academic_mail.deliver([notice.id_notificacao])
    return request_json(request, "orientador"), decision


def delivery_file(request_id, delivery_id):
    """O PDF da versão corrigida: estudante dono, orientadores vigentes do trabalho."""
    request = db.session.scalar(
        eligible_requests().where(
            Solicitacao.id_solicitacao_correcao == v.integer(request_id, "id_solicitacao")
        )
    )
    item = db.session.get(EntregaCorrecao, v.integer(delivery_id, "id_entrega"))
    if not request or not item or item.id_solicitacao_correcao != request.id_solicitacao_correcao:
        raise APIError(404, "ENTREGA_AUSENTE", "Versão corrigida não encontrada.")
    work = request.banca.etapa.trabalho
    own = work.id_estudante == g.user.id_usuario
    advisor = any(
        o.id_professor == g.user.id_usuario for o in advisors(work, ("orientador", "coorientador"))
    )
    if not own and not advisor:
        raise APIError(403, "UC_11_M07", M07)
    try:
        return item.arquivo, pdf_storage.read(item.arquivo)
    except APIError:
        raise APIError(503, "UC_11_M09", M09) from None
