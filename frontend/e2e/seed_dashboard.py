"""UC12 scenario exclusively for the in-memory browser test database.

"Coordenação de Teste" coordena o curso 1; Professora de Teste e Professor Avaliador
recebem capacidade de orientandos para o gráfico de distribuição por docente.
"""

from datetime import timedelta

from sqlalchemy import select

from backend.db import db, utcnow
from backend.models import Perfil, ProfessorCurso, Usuario, UsuarioPerfil
from backend.services.users import signup

PASSWORD = "Senha de teste UC03 123"


def seed(app):
    if not app.testing or app.config["SQLALCHEMY_DATABASE_URI"] != "sqlite://":
        raise RuntimeError("Only disposable test data is supported")
    coordinator = signup(
        {
            "nome_usuario": "Coordenação de Teste",
            "email_usuario": "coordenacao@example.com",
            "senha": PASSWORD,
            "titulacao_professor": "Doutor",
        }
    )
    role = db.session.scalar(select(Perfil).where(Perfil.codigo_perfil == "coordenador"))
    db.session.add(UsuarioPerfil(id_usuario=coordinator.id_usuario, id_perfil=role.id_perfil))
    db.session.add(
        ProfessorCurso(
            id_professor=coordinator.id_usuario,
            id_curso=1,
            coordenador_professor_curso=True,
            departamento_unidade_professor_curso="NUCOMP",
            capacidade_orientandos_professor_curso=4,
            data_inicio_professor_curso=utcnow().date() - timedelta(days=1),
        )
    )
    for email, limit in (("professora@example.com", 2), ("avaliador@example.com", 3)):
        user = db.session.scalar(select(Usuario).where(Usuario.email_usuario == email))
        link = db.session.scalar(
            select(ProfessorCurso).where(ProfessorCurso.id_professor == user.id_usuario)
        )
        if link is None:
            link = ProfessorCurso(
                id_professor=user.id_usuario,
                id_curso=1,
                data_inicio_professor_curso=utcnow().date() - timedelta(days=1),
            )
            db.session.add(link)
        link.capacidade_orientandos_professor_curso = limit
    db.session.commit()
