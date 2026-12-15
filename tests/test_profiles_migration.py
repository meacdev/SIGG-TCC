from pathlib import Path

import pytest
from sqlalchemy import delete, select

from backend.db import db
from backend.models import Perfil, UsuarioPerfil

MIGRATION = Path("backend/sql/migrations/013_perfis_e_papeis.sql")


def test_migration_013_backfills_teachers_and_drops_work_roles(app, signup):
    """CR-2026-0005/0006 on data that existed before the migration."""
    with app.app_context():
        if db.engine.dialect.name != "postgresql":
            pytest.skip("A migração 013 é escrita para PostgreSQL.")
    legacy = signup()
    with app.app_context():
        professor = db.session.scalar(select(Perfil).where(Perfil.codigo_perfil == "professor"))
        # Legacy state: teacher without the base profile, holding the old `orientador` grant.
        db.session.execute(
            delete(UsuarioPerfil).where(
                UsuarioPerfil.id_usuario == legacy["id_usuario"],
                UsuarioPerfil.id_perfil == professor.id_perfil,
            )
        )
        advisor = Perfil(codigo_perfil="orientador", descricao_perfil="Orientador ou coorientador")
        db.session.add(advisor)
        db.session.flush()
        db.session.add(UsuarioPerfil(id_usuario=legacy["id_usuario"], id_perfil=advisor.id_perfil))
        db.session.commit()

        db.session.connection().exec_driver_sql(MIGRATION.read_text(encoding="utf-8"))
        db.session.commit()

        codes = set(
            db.session.scalars(
                select(Perfil.codigo_perfil)
                .join(UsuarioPerfil)
                .where(UsuarioPerfil.id_usuario == legacy["id_usuario"])
            )
        )
        assert codes == {"professor"}
        catalog = set(db.session.scalars(select(Perfil.codigo_perfil)))
        assert not catalog & {"orientador", "avaliador"}
