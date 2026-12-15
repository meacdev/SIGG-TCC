"""UC11 Validar Correções: rotas do estudante (envio) e do orientador (parecer)."""

from io import BytesIO

from flask import Blueprint, jsonify, request, send_file

from backend import validation as v
from backend.errors import APIError
from backend.security import authenticated
from backend.services import corrections, pdf_storage

bp = Blueprint("corrections", __name__, url_prefix="/api/v1")


@bp.get("/minhas-correcoes")
@authenticated()
def mine():
    return jsonify(data=corrections.own_requests())


@bp.post("/correcoes/<int:request_id>/entregas")
@authenticated()
def submit(request_id):
    request.max_content_length = pdf_storage.MAX_PDF_BYTES + 65536
    if set(request.files) != {"arquivo"} or len(request.files.getlist("arquivo")) != 1:
        raise APIError(422, "PDF_OBRIGATORIO", "Selecione o PDF da versão corrigida.")
    attachment = request.files["arquivo"]
    data = corrections.submit(
        request_id,
        attachment.read(pdf_storage.MAX_PDF_BYTES + 1),
        attachment.filename,
    )
    return jsonify(
        data=data,
        code="CORRECAO_ENVIADA",
        message="Versão corrigida enviada. O orientador foi notificado para emitir o parecer.",
    ), 201


@bp.get("/correcoes/<int:request_id>/entregas/<int:delivery_id>/arquivo")
@authenticated()
def delivery_file(request_id, delivery_id):
    file, content = corrections.delivery_file(request_id, delivery_id)
    return send_file(
        BytesIO(content),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=file.nome_original_arquivo_pdf,
    )


@bp.get("/orientacoes/correcoes")
@authenticated()
def advised():
    return jsonify(data=corrections.advised_requests(request.args.get("situacao") == "pendente"))


@bp.get("/orientacoes/correcoes/<int:request_id>")
@authenticated()
def advised_detail(request_id):
    item = corrections.advised_request(request_id)
    return jsonify(data=corrections.request_json(item, "orientador"))


@bp.post("/orientacoes/correcoes/<int:request_id>/parecer")
@authenticated()
def decide(request_id):
    data = v.body({"id_entrega", "parecer", "justificativa"}, code="UC_11_M04")
    if data.get("id_entrega") is not None:
        v.integer(data["id_entrega"], "id_entrega")
    result, decision = corrections.decide(request_id, data)
    if decision == "aprovado":
        return jsonify(data=result, code="UC_11_M01", message=corrections.M01)
    return jsonify(
        data=result,
        code="UC_11_M02",
        message=f"{corrections.M02} {corrections.M03}",
    )
