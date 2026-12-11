"""UC11/UC12 scenarios exclusively for the in-memory browser test database.

Professora de Teste orienta "Estudante de Correções", cujo TCC 2 foi aprovado com correções
(ata assinada registrada), e participa como avaliadora da banca de outro orientando.
"""

from datetime import timedelta
from io import BytesIO

from flask import g
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import select

from backend.db import db, utcnow
from backend.defense_models import (
    Avaliador,
    Banca,
    Manuscrito,
    Matricula,
    Membro,
    Orientacao,
    Rubrica,
)
from backend.document_models import Ata, Documento, ModeloDocumento, Solicitacao
from backend.models import Usuario
from backend.services import classes, pdf_storage, works
from backend.services.users import signup

PASSWORD = "Senha de teste UC03 123"


def pdf(text):
    buffer = BytesIO()
    canvas = Canvas(buffer)
    canvas.drawString(50, 100, text)
    canvas.save()
    return buffer.getvalue()


def student(name, email, number):
    return signup(
        {
            "nome_usuario": name,
            "email_usuario": email,
            "senha": PASSWORD,
            "tipo_cadastro": "estudante",
            "id_curso": 1,
            "matricula_estudante": number,
        }
    )


def seed(app):
    if not app.testing or app.config["SQLALCHEMY_DATABASE_URI"] != "sqlite://":
        raise RuntimeError("Only disposable test data is supported")
    teacher = db.session.scalar(
        select(Usuario).where(Usuario.email_usuario == "professora@example.com")
    )
    colleague = signup(
        {
            "nome_usuario": "Professor Avaliador",
            "email_usuario": "avaliador@example.com",
            "senha": PASSWORD,
            "titulacao_professor": "Mestre",
        }
    )
    with app.test_request_context():
        g.user = teacher
        turma = classes.create_class(
            {
                "periodo_letivo": "2026/2",
                "codigo_turma": "ESTTCC2",
                "nivel_turma": 2,
                "id_curso": 1,
                "id_professor_responsavel": teacher.id_usuario,
            }
        )[0]
        rubric = Rubrica(
            id_turma=turma.id_turma,
            nome_rubrica="Rubrica oficial",
            situacao_rubrica="ativa",
            id_usuario_criacao=teacher.id_usuario,
        )
        db.session.add(rubric)
        template = ModeloDocumento(
            tipo_modelo_documento="ata_defesa",
            versao_modelo_documento=1,
            nome_modelo_documento="Ata de Defesa",
            conteudo_template_modelo_documento="Modelo de teste",
        )
        db.session.add(template)
        for person, kind in ((teacher, "interno"), (colleague, "interno")):
            if not db.session.get(Avaliador, person.id_usuario):
                db.session.add(
                    Avaliador(
                        id_avaliador=person.id_usuario,
                        tipo_avaliador=kind,
                        instituicao_avaliador="UEA",
                        titulacao_avaliador="Doutor",
                    )
                )
        db.session.flush()

        def defended(person, advisor, title, start, result, members):
            membership = Matricula(
                id_turma=turma.id_turma,
                id_estudante=person.id_usuario,
                id_usuario_inclusao=teacher.id_usuario,
                data_matricula_matricula_turma=utcnow() - timedelta(days=60),
            )
            db.session.add(membership)
            db.session.commit()
            g.user = person
            work, _ = works.save(
                {
                    "titulo": title,
                    "tema": "Engenharia de software",
                    "modalidade": "monografia",
                    "id_curso": 1,
                    "id_matricula": membership.id_matricula_turma,
                    "id_orientador": advisor.id_usuario,
                }
            )
            g.user = teacher
            for record in db.session.scalars(
                select(Orientacao).where(Orientacao.id_trabalho_tcc == work.id_trabalho_tcc)
            ):
                record.situacao_aceite_orientacao = "aceito"
                record.data_resposta_orientacao = utcnow()
            stage = works.serialize(work)["id_etapa"]
            manuscript = pdf_storage.save(pdf(f"Manuscrito {title}"), "manuscrito.pdf", 1)
            db.session.add(
                Manuscrito(
                    id_etapa_trabalho=stage,
                    id_arquivo_pdf=manuscript.id_arquivo_pdf,
                    versao_manuscrito_trabalho=1,
                )
            )
            banca = Banca(
                id_etapa_trabalho=stage,
                id_rubrica=rubric.id_rubrica,
                data_inicio_banca=start,
                data_fim_banca=start + timedelta(hours=1),
                local_defesa_banca="Sala 8 · EST",
                situacao_banca="concluida" if result else "agendada",
                resultado_banca=result,
                id_usuario_agendamento=teacher.id_usuario,
                modalidade_banca_defesa="presencial",
                id_arquivo_pdf_manuscrito=manuscript.id_arquivo_pdf,
                data_conclusao_banca=utcnow() if result else None,
            )
            db.session.add(banca)
            db.session.flush()
            for user, role in members:
                db.session.add(
                    Membro(
                        id_banca=banca.id_banca,
                        id_docente=user.id_usuario,
                        papel_membro_banca=role,
                        situacao_convite_membro_banca="aceito",
                        data_inicio_acesso_membro_banca=start - timedelta(days=10),
                        data_fim_acesso_membro_banca=start + timedelta(days=30),
                    )
                )
            return banca

        corrected = student("Estudante de Correções", "correcoes@example.com", "0002026011")
        banca = defended(
            corrected,
            teacher,
            "Painel de indicadores para a gestão de TCC",
            utcnow() - timedelta(days=3),
            "aprovado_com_correcoes",
            [(teacher, "presidente"), (colleague, "examinador")],
        )
        minutes = pdf_storage.save(pdf("Ata"), "ata.pdf", teacher.id_usuario)
        signed = pdf_storage.save(pdf("Ata assinada"), "ata-assinada.pdf", teacher.id_usuario)
        document = Documento(
            id_modelo_documento=template.id_modelo_documento,
            id_arquivo_pdf=minutes.id_arquivo_pdf,
            codigo_verificacao_documento_oficial="seed-uc11-ata",
            id_arquivo_assinado=signed.id_arquivo_pdf,
            data_assinatura_documento_oficial=utcnow(),
        )
        db.session.add(document)
        db.session.flush()
        db.session.add(
            Ata(
                id_ata_defesa=document.id_documento_oficial,
                id_banca=banca.id_banca,
                snapshot_ata_defesa={"media_final": "7.80"},
            )
        )
        db.session.add(
            Solicitacao(
                id_banca=banca.id_banca,
                descricao_solicitacao_correcao=(
                    "1. Revisar a seção de resultados com os dados de 2026.\n"
                    "2. Ajustar as referências ao padrão ABNT."
                ),
                data_limite_reenvio_solicitacao_correcao=(utcnow() + timedelta(days=12))
                .astimezone(app.config["ACADEMIC_TIMEZONE"])
                .date(),
                id_usuario_registro=teacher.id_usuario,
            )
        )
        # Another advisee of the colleague: Professora de Teste examines it next week.
        examined = student("Estudante Avaliado", "avaliado@example.com", "0002026012")
        defended(
            examined,
            colleague,
            "Classificação de imagens com redes leves",
            utcnow() + timedelta(days=6),
            None,
            [(colleague, "presidente"), (teacher, "examinador")],
        )
        db.session.commit()
