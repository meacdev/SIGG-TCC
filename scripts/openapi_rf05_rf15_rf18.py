"""RF05 troca de orientador, RF15 entrega definitiva e RF18 relatórios gerenciais."""


def extend(paths, schemas, operation, obj, string, identifier):
    nullable = {"type": ["string", "null"]}
    moment = {"type": ["string", "null"], "format": "date-time"}
    boolean = {"type": "boolean"}
    role = string(enum=["orientador", "coorientador"])
    acceptance = string(enum=["pendente", "aceito", "recusado"])
    text_list = {"type": "array", "items": string()}

    def param(name):
        return {"name": name, "in": "path", "required": True, "schema": identifier}

    def listing(name):
        return {"type": "array", "items": {"$ref": f"#/components/schemas/{name}"}}

    class_param = param("class_id")
    pages = [
        {"name": "page", "in": "query", "schema": identifier},
        {
            "name": "per_page",
            "in": "query",
            "schema": {"type": "integer", "minimum": 1, "maximum": 100},
        },
    ]
    version = {"name": "If-Match", "in": "header", "required": True, "schema": string()}

    # ---------------------------------------------------------------- RF05
    schemas["OrientacaoEncerrada"] = obj(
        {
            "id_orientacao": identifier,
            "id_trabalho_tcc": identifier,
            "titulo": string(),
            "estudante": string(),
            "papel": role,
            "situacao": acceptance,
            "data_encerramento": string(format="date-time"),
            "substituido": {
                **boolean,
                "description": "true: outro docente foi indicado; false: só houve desvinculação.",
            },
        },
        description="Aviso ao docente. Não expõe o substituto nem a justificativa da disciplina.",
    )
    schemas["OrientacoesTrabalho"] = obj(
        {
            "id_trabalho_tcc": identifier,
            "titulo": string(),
            "estudante": string(),
            "codigo_turma": nullable,
            "orientacoes": {
                "type": "array",
                "items": obj(
                    {
                        "id_orientacao": identifier,
                        "id_professor": identifier,
                        "nome": string(),
                        "papel": role,
                        "situacao": acceptance,
                        "data_resposta": moment,
                    }
                ),
            },
            "historico": {
                "type": "array",
                "items": obj(
                    {
                        "id_orientacao": identifier,
                        "nome": string(),
                        "papel": role,
                        "situacao": acceptance,
                        "data_encerramento": string(format="date-time"),
                        "justificativa": string(),
                        "responsavel": nullable,
                    }
                ),
            },
        }
    )
    schemas["TrocaOrientacao"] = obj(
        {
            "papel": role,
            "id_professor": {
                "type": ["integer", "null"],
                "description": "Docente substituto; null ou ausente apenas desvincula.",
            },
            "justificativa": string(minLength=1, maxLength=2000),
        },
        ("papel", "justificativa"),
        additionalProperties=False,
    )
    operation(
        "/api/v1/orientacoes/encerradas",
        "get",
        "Consultar meus vínculos de orientação encerrados",
        "Trabalhos",
        listing("OrientacaoEncerrada"),
        description=(
            "RF05: depois da troca, responder ao convite ou abrir o trabalho retorna 409 "
            "ORIENTACAO_ENCERRADA."
        ),
    )
    operation(
        "/api/v1/turmas/{class_id}/orientacoes",
        "get",
        "Listar orientações da turma",
        "Trabalhos",
        "OrientacoesTrabalho",
        params=[class_param, *pages],
        paginated=True,
    )
    detail = "/api/v1/turmas/{class_id}/orientacoes/{work_id}"
    operation(
        detail,
        "get",
        "Consultar orientações de um trabalho da turma",
        "Trabalhos",
        "OrientacoesTrabalho",
        params=[class_param, param("work_id")],
    )
    operation(
        detail + "/troca",
        "post",
        "Trocar ou desvincular orientador",
        "Trabalhos",
        "OrientacoesTrabalho",
        "TrocaOrientacao",
        params=[class_param, param("work_id"), version],
        description=(
            "RF05: exclusivo da equipe da disciplina. Encerra o vínculo com justificativa "
            "auditada, cancela o convite pendente e convida o substituto. 409 BANCA_EM_AVALIACAO "
            "quando a banca já recebeu avaliações."
        ),
    )
    for path, method in ((detail, "get"), (detail + "/troca", "post")):
        paths[path][method]["responses"]["200"]["headers"] = {"ETag": {"schema": string()}}

    # ---------------------------------------------------------------- RF15
    schemas["EntregaFinal"] = obj(
        {
            "id_entrega": identifier,
            "versao": {"type": "integer", "minimum": 1},
            "nome_arquivo": string(),
            "tamanho_bytes": {"type": "integer"},
            "sha256": string(description="Comprovante de integridade do arquivo recebido."),
            "data_envio": string(format="date-time"),
            "situacao": string(enum=["pendente", "aceita", "rejeitada"]),
            "parecer": nullable,
            "data_validacao": moment,
            "validador": nullable,
        }
    )
    schemas["DepositoFinal"] = obj(
        {
            "id_etapa": identifier,
            "id_banca": identifier,
            "situacao": string(
                enum=["aguardando_ata", "aguardando_envio", "pendente", "aceita", "rejeitada"]
            ),
            "situacao_label": string(),
            "componentes": text_list,
            "trabalho": obj(
                {
                    "id_trabalho_tcc": identifier,
                    "titulo": string(),
                    "modalidade": string(),
                    "codigo_turma": string(),
                    "palavras_chave": text_list,
                }
            ),
            "estudante": obj({"nome": string(), "matricula": string()}),
            "orientador": nullable,
            "defesa": obj(
                {
                    "data_inicio": string(format="date-time"),
                    "resultado": string(),
                    "media_final": nullable,
                }
            ),
            "ata_liberada": boolean,
            "nota_liberada": {
                **boolean,
                "description": "true após o aceite: a nota final pode ser lançada.",
            },
            "data_conclusao": moment,
            "ficha": {
                "type": ["object", "null"],
                "properties": {
                    "numero_folhas": {"type": "integer"},
                    "assuntos": text_list,
                    "data_registro": string(format="date-time"),
                    "data_atualizacao": string(format="date-time"),
                },
            },
            "entregas": listing("EntregaFinal"),
            "pode_enviar": boolean,
            "pode_solicitar_ficha": boolean,
        }
    )
    schemas["SolicitacaoFicha"] = obj(
        {
            "numero_folhas": {"type": "integer", "minimum": 1, "maximum": 2000},
            "assuntos": {
                "type": "array",
                "items": string(maxLength=100),
                "minItems": 1,
                "maxItems": 5,
            },
        },
        ("numero_folhas", "assuntos"),
        additionalProperties=False,
    )
    schemas["ParecerEntregaFinal"] = obj(
        {
            "id_entrega": identifier,
            "parecer": string(enum=["aceita", "rejeitada"]),
            "justificativa": {
                **nullable,
                "maxLength": 4000,
                "description": "Obrigatória quando a entrega é devolvida.",
            },
        },
        ("id_entrega", "parecer"),
        additionalProperties=False,
    )
    tag = "Entrega final"
    mine = "/api/v1/minha-entrega-final"
    operation(
        mine,
        "get",
        "Consultar minha entrega definitiva",
        tag,
        {"anyOf": [{"$ref": "#/components/schemas/DepositoFinal"}, {"type": "null"}]},
        description="null enquanto não houver defesa de TCC 2 concluída e aprovada.",
    )
    operation(
        mine + "/ficha",
        "put",
        "Registrar solicitação de ficha catalográfica",
        tag,
        "DepositoFinal",
        "SolicitacaoFicha",
        description="201 no primeiro registro; 200 na atualização. Não há envio a terceiros.",
    )
    responses = paths[mine + "/ficha"]["put"]["responses"]
    responses["201"] = responses["200"]
    operation(
        mine + "/arquivos",
        "post",
        "Enviar versão definitiva",
        tag,
        "DepositoFinal",
        status=201,
        description=(
            "PDF de até 50 MB com capa, folha de rosto, ata assinada, ficha catalográfica e texto "
            "corrigido. Exige a ata assinada liberada e nenhuma versão em conferência."
        ),
    )
    paths[mine + "/arquivos"]["post"]["requestBody"] = {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": obj(
                    {
                        "arquivo": string(format="binary"),
                        "confirmacao": string(
                            enum=["true"], description="Confirma que o PDF reúne os componentes."
                        ),
                    },
                    ("arquivo", "confirmacao"),
                    additionalProperties=False,
                )
            }
        },
    }
    file_path = "/api/v1/entregas-finais/{delivery_id}/arquivo"
    operation(
        file_path,
        "get",
        "Baixar versão definitiva",
        tag,
        params=[param("delivery_id")],
        description="Estudante dono do trabalho ou equipe com acesso à turma.",
    )
    paths[file_path]["get"]["responses"]["200"]["content"] = {
        "application/pdf": {"schema": string(format="binary")}
    }
    class_path = "/api/v1/turmas/{class_id}/entregas-finais"
    operation(
        class_path,
        "get",
        "Listar entregas definitivas da turma",
        tag,
        listing("DepositoFinal"),
        params=[class_param],
    )
    stage_path = class_path + "/{stage_id}"
    stage_params = [class_param, param("stage_id")]
    operation(
        stage_path,
        "get",
        "Consultar entrega definitiva da turma",
        tag,
        "DepositoFinal",
        params=stage_params,
    )
    operation(
        stage_path + "/parecer",
        "post",
        "Conferir entrega definitiva",
        tag,
        "DepositoFinal",
        "ParecerEntregaFinal",
        params=stage_params,
        description=(
            "RF15: o aceite conclui a etapa e o trabalho e libera a nota final para lançamento."
        ),
    )

    # ---------------------------------------------------------------- RF18
    kinds = [
        "matriculados-formandos",
        "modalidades",
        "orientandos-por-professor",
        "participacao-bancas",
        "transicao-tcc",
    ]
    schemas["Relatorio"] = obj(
        {
            "tipo": string(enum=kinds),
            "titulo": string(),
            "descricao": string(),
            "filtros": {"type": "object", "additionalProperties": string()},
            "colunas": {
                "type": "array",
                "items": obj(
                    {"rotulo": string(), "peso": {"type": "integer"}, "numerico": boolean}
                ),
            },
            "linhas": {
                "type": "array",
                "items": {"type": "array", "items": {"type": ["string", "integer"]}},
            },
            "gerado_em": string(format="date-time"),
        }
    )
    operation(
        "/api/v1/relatorios",
        "get",
        "Consultar relatórios disponíveis",
        "Relatórios",
        obj(
            {
                "relatorios": {
                    "type": "array",
                    "items": obj({"tipo": string(), "titulo": string(), "descricao": string()}),
                },
                "opcoes": obj(
                    {
                        "periodos": text_list,
                        "cursos": {"type": "array", "items": {"type": "object"}},
                        "docentes": {"type": "array", "items": {"type": "object"}},
                    }
                ),
            }
        ),
    )
    report_path = "/api/v1/relatorios/{kind}"
    operation(
        report_path,
        "get",
        "Gerar relatório",
        "Relatórios",
        "Relatorio",
        params=[
            {"name": "kind", "in": "path", "required": True, "schema": string(enum=kinds)},
            {"name": "periodo", "in": "query", "schema": string(pattern="^[0-9]{4}/[12]$")},
            {"name": "id_curso", "in": "query", "schema": identifier},
            {"name": "id_docente", "in": "query", "schema": identifier},
            {
                "name": "formato",
                "in": "query",
                "schema": string(enum=["json", "csv", "pdf"], default="json"),
            },
        ],
        description=(
            "RF18.1 a RF18.5. Professor da disciplina: turmas sob sua responsabilidade; "
            "coordenador: cursos que coordena. Filtro fora do alcance retorna "
            "FILTRO_NAO_PERMITIDO."
        ),
    )
    content = paths[report_path]["get"]["responses"]["200"]["content"]
    content["text/csv"] = {"schema": string()}
    content["application/pdf"] = {"schema": string(format="binary")}
