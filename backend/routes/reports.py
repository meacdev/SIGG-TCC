"""RF18: consulta e exportação dos relatórios gerenciais."""

from io import BytesIO

from flask import Blueprint, current_app, jsonify, request, send_file

from backend import validation as v
from backend.db import utcnow
from backend.security import authenticated
from backend.services import report_pdf, reports

bp = Blueprint("reports", __name__, url_prefix="/api/v1")


@bp.get("/relatorios")
@authenticated()
def catalog():
    return jsonify(data=reports.catalog())


@bp.get("/relatorios/<kind>")
@authenticated()
def report(kind):
    output = v.choice(request.args.get("formato") or "json", "formato", reports.FORMATS)
    data = reports.build(kind)
    if output == "json":
        return jsonify(data=data)
    now = utcnow().astimezone(current_app.config["ACADEMIC_TIMEZONE"])
    if output == "csv":
        content, mimetype = reports.to_csv(data), "text/csv"
    else:
        content = report_pdf.render(data, now.strftime("%d/%m/%Y às %H:%M (Manaus)"))
        mimetype = "application/pdf"
    return send_file(
        BytesIO(content),
        mimetype=mimetype,
        as_attachment=True,
        download_name=f"{kind}-{now:%Y%m%d}.{output}",
    )
