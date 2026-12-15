"""UC11 Validar Correções API additions."""


def extend(paths, schemas, operation, obj, string, identifier):
    nullable = {"type": ["string", "null"]}
    boolean = {"type": "boolean"}
    situation = string(enum=["aguardando_envio", "pendente", "aprovado", "correcoes_pendentes"])
    schemas["EntregaCorrecao"] = obj(
        {
            "id_entrega": identifier,
            "versao": {"type": "integer", "minimum": 1},
            "nome_arquivo": string(),
            "tamanho_bytes": {"type": "integer"},
            "data_envio": string(format="date-time"),
            "fora_prazo": boolean,
            "situacao": string(enum=["pendente", "aprovado", "correcoes_pendentes"]),
            "parecer": nullable,
            "data_validacao": {"type": ["string", "null"], "format": "date-time"},
            "validador": nullable,
        }
    )
    schemas["SolicitacaoCorrecao"] = obj(
        {
            "id_solicitacao": identifier,
            "id_banca": identifier,
            "descricao": string(),
            "prazo": string(format="date"),
            "prazo_vencido": boolean,
            "data_registro": string(format="date-time"),
            "situacao": situation,
            "situacao_label": string(),
            "trabalho": obj(
                {
                    "id_trabalho_tcc": identifier,
                    "titulo": string(),
                    "modalidade": string(),
                    "nivel": {"type": "integer"},
                    "codigo_turma": string(),
                }
            ),
            "estudante": obj({"nome": string(), "matricula": string()}),
            "orientador": nullable,
            "defesa": obj(
                {
                    "data_inicio": string(format="date-time"),
                    "local": string(),
                    "resultado": string(),
                    "media_final": nullable,
                }
            ),
            "ata": obj({"assinada": boolean, "liberada": boolean}),
            "em_analise": {"type": ["integer", "null"]},
            "entregas": {
                "type": "array",
                "items": {"$ref": "#/components/schemas/EntregaCorrecao"},
            },
            "pode_enviar": {**boolean, "description": "Somente na visão do estudante."},
            "pode_validar": {**boolean, "description": "Somente na visão do orientador."},
        },
        description=(
            "RN05: Pendente enquanto a versão não tem parecer; depois, Aprovado ou Correções "
            "pendentes. Cada versão possui no máximo um parecer (RN03)."
        ),
    )
    schemas["ParecerCorrecao"] = obj(
        {
            "id_entrega": {
                **identifier,
                "description": "Versão analisada; se divergir da versão pendente, retorna 409.",
            },
            "parecer": string(enum=["aprovado", "correcoes_pendentes"]),
            "justificativa": string(
                maxLength=4000,
                description="Opcional em Aprovado; obrigatória em Correções pendentes.",
            ),
        },
        ("parecer",),
        additionalProperties=False,
    )
    request_param = {"name": "request_id", "in": "path", "required": True, "schema": identifier}
    delivery_param = {"name": "delivery_id", "in": "path", "required": True, "schema": identifier}
    listing = {"type": "array", "items": {"$ref": "#/components/schemas/SolicitacaoCorrecao"}}
    operation(
        "/api/v1/minhas-correcoes",
        "get",
        "Consultar minhas solicitações de correção",
        "Correções",
        listing,
    )
    operation(
        "/api/v1/correcoes/{request_id}/entregas",
        "post",
        "Enviar versão corrigida",
        "Correções",
        "SolicitacaoCorrecao",
        status=201,
        params=[request_param],
        description=(
            "PDF privado de até 50 MB. Uma nova versão só é aceita quando não há versão "
            "aguardando parecer e as correções ainda não foram aprovadas. Notifica o orientador."
        ),
    )
    paths["/api/v1/correcoes/{request_id}/entregas"]["post"]["requestBody"] = {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": obj(
                    {"arquivo": string(format="binary")},
                    ("arquivo",),
                    additionalProperties=False,
                )
            }
        },
    }
    operation(
        "/api/v1/correcoes/{request_id}/entregas/{delivery_id}/arquivo",
        "get",
        "Baixar versão corrigida",
        "Correções",
        params=[request_param, delivery_param],
        description=(
            "Estudante dono do trabalho ou orientadores vigentes. UC_11_M09 se inacessível."
        ),
    )
    paths["/api/v1/correcoes/{request_id}/entregas/{delivery_id}/arquivo"]["get"]["responses"][
        "200"
    ]["content"] = {"application/pdf": {"schema": string(format="binary")}}
    operation(
        "/api/v1/orientacoes/correcoes",
        "get",
        "Consultar correções dos orientandos",
        "Correções",
        listing,
        params=[{"name": "situacao", "in": "query", "schema": string(enum=["pendente"])}],
    )
    operation(
        "/api/v1/orientacoes/correcoes/{request_id}",
        "get",
        "Consultar solicitação de correção do orientando",
        "Correções",
        "SolicitacaoCorrecao",
        params=[request_param],
    )
    operation(
        "/api/v1/orientacoes/correcoes/{request_id}/parecer",
        "post",
        "Registrar parecer das correções",
        "Correções",
        "SolicitacaoCorrecao",
        "ParecerCorrecao",
        params=[request_param],
        description=(
            "UC_11_M01 (aprovado) ou UC_11_M02 + UC_11_M03 (correções pendentes). Erros: "
            "UC_11_M04 parecer não selecionado, UC_11_M05 justificativa obrigatória, UC_11_M06 "
            "sem versão enviada, UC_11_M07 não é o orientador responsável, UC_11_M08 falha de "
            "gravação."
        ),
    )
