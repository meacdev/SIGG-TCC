"""UC12 Consultar dashboards: um painel por perfil e vínculo acadêmico."""

from flask import Blueprint, jsonify

from backend.security import authenticated, limiter
from backend.services import dashboard

bp = Blueprint("dashboard", __name__, url_prefix="/api/v1")


@bp.get("/dashboard")
@authenticated()
@limiter.limit("60 per minute")
def overview():
    data, code, message = dashboard.build()
    body = {"data": data}
    if code:
        body.update(code=code, message=message)
    return jsonify(body)
