"""RF15 · Entrega definitiva do TCC 2 e solicitação de ficha catalográfica.

Fluxo, depois da defesa aprovada e da ata assinada liberada ao estudante (UC10 e UC11):

1. O estudante registra a solicitação da ficha catalográfica (folhas e assuntos). O sistema guarda
   o pedido; a emissão continua com a biblioteca, sem integração automática.
2. Envia um único PDF com capa, folha de rosto, ata assinada, ficha e texto corrigido. Cada envio
   é uma linha nova de ``entrega_final`` e só uma versão aguarda conferência por vez.
3. O professor da disciplina confere e aceita ou devolve com justificativa. O aceite conclui a
   etapa e o trabalho e libera a nota final para lançamento.

TCC 1 termina na defesa: só existe entrega definitiva para turmas de nível 2.
"""

from flask import current_app, g
from sqlalchemy import select

from backend import validation as v
from backend.audit import audit
from backend.db import db, utcnow
from backend.defense_models import Banca, Etapa, Matricula, TrabalhoTcc
from backend.document_models import EntregaFinal, SolicitacaoFicha
from backend.errors import APIError
from backend.models import Usuario
from backend.serialization import iso
from backend.services import academic_mail, classes, corrections, documents, pdf_storage

APPROVED = ("aprovado", "aprovado_com_correcoes")
COMPONENTS = (
    "Capa",
    "Folha de rosto",
    "Ata de defesa assinada",
    "Ficha catalográfica",
    "Texto corrigido",
)
LABELS = {
    "aguardando_ata": "Aguardando ata assinada",
    "aguardando_envio": "Aguardando envio",
    "pendente": "Aguardando conferência",
    "aceita": "Aceita",
    "rejeitada": "Devolvida para ajustes",
}


def eligible_stages():
    """Etapas de TCC 2 com defesa concluída e aprovada."""
    return (
        select(Etapa)
        .join(Matricula, Matricula.id_matricula_turma == Etapa.id_matricula_turma)
        .join(TrabalhoTcc, TrabalhoTcc.id_trabalho_tcc == Etapa.id_trabalho_tcc)
        .where(
            Matricula.turma.has(nivel_turma=2),
            select(Banca.id_banca)
            .where(
                Banca.id_etapa_trabalho == Etapa.id_etapa_trabalho,
                Banca.situacao_banca == "concluida",
                Banca.resultado_banca.in_(APPROVED),
            )
            .exists(),
        )
    )


def approved_defense(stage):
    return db.session.scalar(
        select(Banca)
        .where(
            Banca.id_etapa_trabalho == stage.id_etapa_trabalho,
            Banca.situacao_banca == "concluida",
            Banca.resultado_banca.in_(APPROVED),
        )
        .order_by(Banca.data_inicio_banca.desc(), Banca.id_banca.desc())
        .limit(1)
    )


def deliveries(stage):
    return list(
        db.session.scalars(
            select(EntregaFinal)
            .where(EntregaFinal.id_etapa_trabalho == stage.id_etapa_trabalho)
            .order_by(EntregaFinal.id_entrega_final)
        )
    )


def ficha_for(stage):
    return db.session.scalar(
        select(SolicitacaoFicha).where(
            SolicitacaoFicha.id_etapa_trabalho == stage.id_etapa_trabalho
        )
    )


def minutes_released(banca, minutes):
    return bool(
        minutes
        and minutes.documento.data_liberacao_estudante_documento_oficial
        and documents.corrections_approved(banca)
    )


def situation(items, released):
    if items:
        return items[-1].situacao_entrega_final
    return "aguardando_envio" if released else "aguardando_ata"


def delivery_json(item, version):
    return {
        "id_entrega": item.id_entrega_final,
        "versao": version,
        "nome_arquivo": item.arquivo.nome_original_arquivo_pdf,
        "tamanho_bytes": item.arquivo.tamanho_bytes_arquivo_pdf,
        "sha256": item.arquivo.sha256_arquivo_pdf,
        "data_envio": iso(item.arquivo.data_envio_arquivo_pdf),
        "situacao": item.situacao_entrega_final,
        "parecer": item.parecer_entrega_final,
        "data_validacao": iso(item.data_validacao_entrega_final),
        "validador": item.validador.usuario.nome_usuario if item.validador else None,
    }


def ficha_json(item):
    return {
        "numero_folhas": item.numero_folhas_solicitacao_ficha,
        "assuntos": item.assuntos_solicitacao_ficha,
        "data_registro": iso(item.data_registro_solicitacao_ficha),
        "data_atualizacao": iso(item.data_atualizacao_solicitacao_ficha),
    }


def stage_json(stage):
    banca = approved_defense(stage)
    work, turma = stage.trabalho, stage.matricula.turma
    minutes = documents.current_minutes(banca.id_banca)
    released = minutes_released(banca, minutes)
    items = deliveries(stage)
    state = situation(items, released)
    ficha = ficha_for(stage)
    advisors = corrections.advisors(work)
    average = minutes.snapshot_ata_defesa.get("media_final") if minutes else None
    return {
        "id_etapa": stage.id_etapa_trabalho,
        "id_banca": banca.id_banca,
        "situacao": state,
        "situacao_label": LABELS[state],
        "componentes": list(COMPONENTS),
        "trabalho": {
            "id_trabalho_tcc": work.id_trabalho_tcc,
            "titulo": work.titulo_trabalho_tcc,
            "modalidade": work.modalidade_trabalho_tcc,
            "codigo_turma": turma.codigo_turma,
            "palavras_chave": work.palavras_chave_trabalho_tcc,
        },
        "estudante": {
            "nome": work.estudante.usuario.nome_usuario,
            "matricula": work.estudante.matricula_estudante,
        },
        "orientador": advisors[0].professor.usuario.nome_usuario if advisors else None,
        "defesa": {
            "data_inicio": iso(banca.data_inicio_banca),
            "resultado": banca.resultado_banca,
            "media_final": average,
        },
        "ata_liberada": released,
        # RF15: a nota só é liberada para lançamento depois do aceite da versão definitiva.
        "nota_liberada": state == "aceita",
        "data_conclusao": iso(stage.data_conclusao_etapa_trabalho),
        "ficha": ficha_json(ficha) if ficha else None,
        "entregas": [delivery_json(item, i + 1) for i, item in enumerate(items)][::-1],
        "pode_enviar": released and state in {"aguardando_envio", "rejeitada"},
        "pode_solicitar_ficha": state != "aceita",
    }


# ---------------------------------------------------------------- estudante


def own_stage(lock=False):
    if not g.user.estudante:
        raise APIError(403, "ACESSO_NEGADO", "Esta consulta exige uma conta de estudante.")
    query = (
        eligible_stages()
        .where(TrabalhoTcc.id_estudante == g.user.id_usuario)
        .order_by(Etapa.id_etapa_trabalho.desc())
        .limit(1)
    )
    if lock:
        query = query.with_for_update(of=Etapa)
    return db.session.scalar(query.execution_options(populate_existing=True))


def required_stage():
    stage = own_stage(lock=True)
    if not stage:
        raise APIError(
            409,
            "DEPOSITO_INDISPONIVEL",
            "A entrega definitiva é liberada após a aprovação na defesa do TCC 2.",
        )
    return stage


def request_ficha(data):
    stage = required_stage()
    if any(item.situacao_entrega_final == "aceita" for item in deliveries(stage)):
        raise APIError(409, "ENTREGA_ACEITA", "A versão definitiva deste trabalho já foi aceita.")
    pages = v.integer(data.get("numero_folhas"), "numero_folhas", 1, 2000)
    subjects = data.get("assuntos")
    if not isinstance(subjects, list) or not 1 <= len(subjects) <= 5:
        raise APIError(
            422,
            "VALIDACAO",
            "Informe de 1 a 5 assuntos para a ficha catalográfica.",
            {"assuntos": "Lista de 1 a 5 termos."},
        )
    subjects = list(dict.fromkeys(v.text(item, "assuntos", 100) for item in subjects))
    item = ficha_for(stage)
    created = item is None
    if created:
        item = SolicitacaoFicha(
            id_etapa_trabalho=stage.id_etapa_trabalho, id_usuario_registro=g.user.id_usuario
        )
        db.session.add(item)
    before = (item.numero_folhas_solicitacao_ficha, item.assuntos_solicitacao_ficha)
    item.numero_folhas_solicitacao_ficha = pages
    item.assuntos_solicitacao_ficha = subjects
    item.data_atualizacao_solicitacao_ficha = utcnow()
    db.session.flush()
    audit(
        g.user.id_usuario,
        "solicitacao_ficha" if created else "atualizacao_solicitacao_ficha",
        "solicitacao_ficha_catalografica",
        item.id_solicitacao_ficha,
        {"numero_folhas": (before[0], pages), "assuntos": (before[1], subjects)},
    )
    db.session.commit()
    return stage_json(stage), created


def submit(content, filename, confirmed):
    stage = required_stage()
    banca = approved_defense(stage)
    if not minutes_released(banca, documents.current_minutes(banca.id_banca)):
        raise APIError(
            409,
            "ATA_NAO_LIBERADA",
            "Aguarde a liberação da ata assinada: ela faz parte da versão definitiva.",
        )
    items = deliveries(stage)
    state = items[-1].situacao_entrega_final if items else None
    if state == "aceita":
        raise APIError(409, "ENTREGA_ACEITA", "A versão definitiva deste trabalho já foi aceita.")
    if state == "pendente":
        raise APIError(
            409,
            "ENTREGA_EM_ANALISE",
            "Já existe uma versão definitiva aguardando a conferência do professor da disciplina.",
        )
    if not confirmed:
        raise APIError(
            422,
            "COMPONENTES_NAO_CONFIRMADOS",
            "Confirme que o PDF reúne capa, folha de rosto, ata assinada, ficha catalográfica e "
            "texto corrigido.",
            {"confirmacao": "Confirme o conteúdo do arquivo."},
        )
    work, turma = stage.trabalho, stage.matricula.turma
    file = pdf_storage.save(content, filename or "versao-definitiva.pdf", g.user.id_usuario)
    try:
        item = EntregaFinal(
            id_etapa_trabalho=stage.id_etapa_trabalho,
            id_arquivo_pdf=file.id_arquivo_pdf,
            situacao_entrega_final="pendente",
        )
        db.session.add(item)
        db.session.flush()
        audit(
            g.user.id_usuario,
            "entrega_final_enviada",
            "entrega_final",
            item.id_entrega_final,
            reason=f"Versão {len(items) + 1}; SHA-256 {file.sha256_arquivo_pdf}",
        )
        portal = current_app.config["FRONTEND_URL"].rstrip("/")
        notice = academic_mail.enqueue(
            db.session.get(Usuario, turma.id_professor_responsavel),
            "entrega_final_enviada",
            "Versão definitiva aguardando conferência - SIGG-TCC",
            f"{g.user.nome_usuario} enviou a versão definitiva de {work.titulo_trabalho_tcc}. "
            f"Confira em Entregas finais: {portal}/#/entregas-finais?turma={turma.id_turma}"
            f"&etapa={stage.id_etapa_trabalho}",
            f"entrega_final_enviada:{item.id_entrega_final}",
        )
        db.session.commit()
    except Exception:
        pdf_storage.discard([file])
        db.session.rollback()
        raise
    academic_mail.deliver([notice.id_notificacao])
    return stage_json(stage)


# ---------------------------------------------------------------- professor da disciplina


def class_stages(class_id):
    classes.get_class(class_id)
    stages = db.session.scalars(
        eligible_stages()
        .where(Matricula.id_turma == class_id)
        .order_by(TrabalhoTcc.titulo_trabalho_tcc, Etapa.id_etapa_trabalho)
    )
    # Aguardando conferência primeiro; aceitas por último.
    order = {"pendente": 0, "rejeitada": 1, "aguardando_envio": 2, "aguardando_ata": 3, "aceita": 4}
    return sorted((stage_json(s) for s in stages), key=lambda item: order[item["situacao"]])


def class_stage(class_id, stage_id, lock=False):
    classes.get_class(class_id)
    query = eligible_stages().where(
        Matricula.id_turma == class_id, Etapa.id_etapa_trabalho == stage_id
    )
    if lock:
        query = query.with_for_update(of=Etapa)
    stage = db.session.scalar(query.execution_options(populate_existing=True))
    if not stage:
        raise APIError(404, "ENTREGA_AUSENTE", "Trabalho não encontrado nesta turma.")
    return stage


def decide(class_id, stage_id, data):
    decision = v.choice(data.get("parecer"), "parecer", ("aceita", "rejeitada"))
    reason = data.get("justificativa")
    if isinstance(reason, str) and not reason.strip():
        reason = None
    if decision == "rejeitada" and reason is None:
        raise APIError(
            422,
            "JUSTIFICATIVA_OBRIGATORIA",
            "Descreva o que o estudante precisa ajustar na versão definitiva.",
            {"justificativa": "Obrigatória para devolver a entrega."},
        )
    if reason is not None:
        reason = v.text(reason, "justificativa", 4000)
    identifier = v.integer(data.get("id_entrega"), "id_entrega")
    stage = class_stage(class_id, stage_id, lock=True)
    pending = db.session.scalar(
        select(EntregaFinal)
        .where(
            EntregaFinal.id_etapa_trabalho == stage.id_etapa_trabalho,
            EntregaFinal.situacao_entrega_final == "pendente",
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    # O parecer vale para a versão que o professor abriu, nunca para outra enviada depois.
    if not pending or pending.id_entrega_final != identifier:
        raise APIError(
            409,
            "PARECER_REGISTRADO",
            "A versão analisada não aguarda mais conferência. Atualize a página.",
        )
    work = db.session.scalar(
        select(TrabalhoTcc)
        .where(TrabalhoTcc.id_trabalho_tcc == stage.id_trabalho_tcc)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    now = utcnow()
    pending.situacao_entrega_final = decision
    pending.parecer_entrega_final = reason
    pending.id_professor_validacao = g.user.id_usuario
    pending.data_validacao_entrega_final = now
    changes = {"situacao_entrega_final": ("pendente", decision)}
    if decision == "aceita":
        changes["situacao_trabalho_tcc"] = (work.situacao_trabalho_tcc, "concluido")
        stage.situacao_etapa_trabalho = "concluida"
        stage.data_conclusao_etapa_trabalho = now
        work.situacao_trabalho_tcc = "concluido"
        work.data_conclusao_trabalho_tcc = now
        work.versao_trabalho_tcc += 1
    audit(
        g.user.id_usuario,
        "parecer_entrega_final",
        "entrega_final",
        pending.id_entrega_final,
        changes,
        reason=reason,
    )
    link = f"{current_app.config['FRONTEND_URL'].rstrip('/')}/#/documentos"
    if decision == "aceita":
        body = (
            f"A versão definitiva de {work.titulo_trabalho_tcc} foi aceita pelo professor da "
            f"disciplina e a nota final foi liberada para lançamento. Acompanhe em: {link}"
        )
    else:
        body = (
            f"A versão definitiva de {work.titulo_trabalho_tcc} foi devolvida para ajustes: "
            f"{reason}\n\nEnvie uma nova versão em Atas e correções: {link}"
        )
    notice = academic_mail.enqueue(
        work.estudante.usuario,
        "parecer_entrega_final",
        "Conferência da versão definitiva - SIGG-TCC",
        body,
        f"parecer_entrega_final:{pending.id_entrega_final}",
    )
    db.session.commit()
    academic_mail.deliver([notice.id_notificacao])
    return stage_json(stage), decision


def delivery_file(delivery_id):
    """Estudante dono do trabalho ou equipe com acesso à turma."""
    item = db.session.get(EntregaFinal, delivery_id)
    missing = APIError(404, "ENTREGA_AUSENTE", "Arquivo da entrega definitiva não encontrado.")
    if not item:
        raise missing
    if item.etapa.trabalho.id_estudante != g.user.id_usuario:
        try:
            classes.get_class(item.etapa.matricula.id_turma)
        except APIError:
            raise missing from None
    return item.arquivo, pdf_storage.read(item.arquivo)
