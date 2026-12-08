"""UC12 Consultar Dashboards API additions."""


def extend(paths, schemas, operation, obj, string, identifier):
    nullable_section = {"description": "null quando o usuário não possui o perfil ou papel."}
    shortcut = obj(
        {
            "pagina": string(description="Tela de destino no portal (hash route)."),
            "rotulo": string(),
            "parametros": {
                "type": "object",
                "additionalProperties": string(),
                "description": "Contexto preservado: turma, etapa, banca ou solicitação.",
            },
        }
    )
    schemas["AlertaDashboard"] = obj(
        {
            "secao": string(
                enum=["estudante", "orientacao", "avaliacao", "disciplina", "coordenacao"]
            ),
            "tipo": string(enum=["erro", "aviso", "info"]),
            "titulo": string(),
            "detalhe": {"type": ["string", "null"]},
            "atalho": {"oneOf": [shortcut, {"type": "null"}]},
        }
    )
    section = {
        "type": ["object", "null"],
        "properties": {"disponivel": {"type": "boolean"}},
        "additionalProperties": True,
        **nullable_section,
    }
    schemas["Dashboard"] = obj(
        {
            "papeis": obj(
                {
                    name: {"type": "boolean"}
                    for name in (
                        "estudante",
                        "orientacao",
                        "avaliacao",
                        "disciplina",
                        "coordenacao",
                    )
                },
                description=(
                    "Orientação e avaliação existem para todo docente ativo; o vínculo vem de "
                    "orientacao e membro_banca. Disciplina e coordenação dependem do perfil."
                ),
            ),
            "filtros": obj(
                {
                    "periodo": {"type": ["string", "null"]},
                    "id_turma": {"type": ["integer", "null"]},
                    "id_curso": {"type": ["integer", "null"]},
                    "id_docente": {"type": ["integer", "null"]},
                }
            ),
            "opcoes": obj(
                {
                    "periodos": {"type": "array", "items": string()},
                    "turmas": {"type": "array", "items": {"type": "object"}},
                    "cursos": {"type": "array", "items": {"type": "object"}},
                    "docentes": {"type": "array", "items": {"type": "object"}},
                }
            ),
            "secoes": obj(
                {
                    name: section
                    for name in (
                        "estudante",
                        "orientacao",
                        "avaliacao",
                        "disciplina",
                        "coordenacao",
                    )
                },
                description=(
                    "Seção com disponivel=false falhou ao carregar (UC_12_FE_01) e não deve ser "
                    "exibida como zero ou ausência de registros."
                ),
            ),
            "alertas": {"type": "array", "items": {"$ref": "#/components/schemas/AlertaDashboard"}},
            "indisponiveis": {"type": "array", "items": string()},
            "gerado_em": string(format="date-time"),
            "hoje": string(format="date"),
        }
    )
    query = [
        {
            "name": "periodo",
            "in": "query",
            "schema": string(pattern="^[0-9]{4}/[12]$"),
            "description": "AAAA/S; sem período, considera as turmas ativas.",
        },
        {"name": "id_turma", "in": "query", "schema": identifier},
        {
            "name": "id_curso",
            "in": "query",
            "schema": identifier,
            "description": "Somente coordenação.",
        },
        {
            "name": "id_docente",
            "in": "query",
            "schema": identifier,
            "description": "Somente coordenação.",
        },
    ]
    operation(
        "/api/v1/dashboard",
        "get",
        "Consultar dashboard",
        "Dashboard",
        "Dashboard",
        params=query,
        description=(
            "RN01-RN05: seções conforme perfil e vínculos. Filtros fora do escopo retornam "
            "UC_12_M02; perfil sem painel, UC_12_M03. Falha em uma seção mantém as demais e "
            "devolve code UC_12_M01."
        ),
    )
