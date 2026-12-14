"""RF15: entrega definitiva (estudante) e conferência pelo professor da disciplina."""

from io import BytesIO

from flask import Blueprint, jsonify, request, send_file

from backend import validation as v
from backend.errors import APIError
from backend.security import authenticated
from backend.services import final_deposits, pdf_storage

bp = Blueprint("final_deposits", __name__, url_prefix="/api/v1")


@bp.get("/minha-entrega-final")
@authenticated()
def mine():
    stage = final_deposits.own_stage()
    return jsonify(data=final_deposits.stage_json(stage) if stage else None)


@bp.put("/minha-entrega-final/ficha")
@authenticated()
def ficha():
    data = v.body({"numero_folhas", "assuntos"}, {"numero_folhas", "assuntos"})
    result, created = final_deposits.request_ficha(data)
    return jsonify(
        data=result,
        code="FICHA_SOLICITADA",
        message="Solicitação de ficha catalográfica registrada.",
    ), 201 if created else 200


@bp.post("/minha-entrega-final/arquivos")
@authenticated()
def submit():
    request.max_content_length = pdf_storage.MAX_PDF_BYTES + 65536
    if set(request.files) != {"arquivo"} or len(request.files.getlist("arquivo")) != 1:
        raise APIError(422, "PDF_OBRIGATORIO", "Selecione o PDF da versão definitiva.")
    attachment = request.files["arquivo"]
    data = final_deposits.submit(
        attachment.read(pdf_storage.MAX_PDF_BYTES + 1),
        attachment.filename,
        request.form.get("confirmacao") == "true",
    )
    return jsonify(
        data=data,
        code="ENTREGA_FINAL_ENVIADA",
        message="Versão definitiva enviada. O professor da disciplina foi avisado para conferir.",
    ), 201


@bp.get("/entregas-finais/<int:delivery_id>/arquivo")
@authenticated()
def delivery_file(delivery_id):
    file, content = final_deposits.delivery_file(delivery_id)
    return send_file(
        BytesIO(content),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=file.nome_original_arquivo_pdf,
    )


@bp.get("/turmas/<int:class_id>/entregas-finais")
@authenticated()
def class_deliveries(class_id):
    return jsonify(data=final_deposits.class_stages(class_id))


@bp.get("/turmas/<int:class_id>/entregas-finais/<int:stage_id>")
@authenticated()
def class_delivery(class_id, stage_id):
    return jsonify(data=final_deposits.stage_json(final_deposits.class_stage(class_id, stage_id)))


@bp.post("/turmas/<int:class_id>/entregas-finais/<int:stage_id>/parecer")
@authenticated()
def decide(class_id, stage_id):
    data = v.body({"id_entrega", "parecer", "justificativa"}, {"id_entrega", "parecer"})
    result, decision = final_deposits.decide(class_id, stage_id, data)
    message = (
        "Entrega aceita. O trabalho foi concluído e a nota final está liberada para lançamento."
        if decision == "aceita"
        else "Entrega devolvida. O estudante foi avisado para enviar uma nova versão."
    )
    return jsonify(data=result, code="PARECER_ENTREGA_REGISTRADO", message=message)
