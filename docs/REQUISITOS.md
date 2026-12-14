# Análise e rastreabilidade

Esta entrega considera o levantamento completo de requisitos, a planilha de RNFs, o SQL fornecido e os DOCX atualizados em 24/10/2026. A numeração atual é UC01 cadastro, UC02 login, UC03 turmas, UC04 matrículas, UC06 trabalho e UC05 atas. Os identificadores legados UC13/Login e UC02/Turmas da API foram preservados para compatibilidade. Esta branch contém os UCs 03 → 04 → 06 → 05 em sequência; os UCs 09–11 estão em branches próprias, aguardando integração. A presença de outras tabelas no modelo não significa implementação de todos os fluxos.

## Decisões sobre divergências dos documentos

| Tema | Evidência e decisão de implementação |
| --- | --- |
| SQL e dicionário | A versão atualizada (`TCC_atualizado.sql`, 41 tabelas, e dicionário de 09/11/2026) foi aplicada pela migração 009, que renomeia as tabelas sem perder dados e acrescenta colunas, tabelas, índices e CHECKs. Desvios intencionais do script estão em `MODELO-DADOS.md`. |
| Titulação no UC01 | O UC lista estudantes entre os atores e exige titulação para todos. O banco armazena titulação em `professor`; os valores são Especialista, Mestre e Doutor (RF20.2.1). Foi aplicada a exigência somente a professores. Estudantes informam matrícula e curso, exigidos pela tabela `estudante`. |
| Perfis no cadastro | A autodeclaração de docente não concede permissões. Somente o papel aluno é concedido automaticamente no cadastro de estudante. Papéis docentes são concedidos por CLI, com justificativa, e respeitam expiração e vínculos acadêmicos. |
| UC01 RN03 | A regra referencia M01 para e-mail duplicado, mas o catálogo contém M04 para esse erro. A API utiliza `409 UC_01_M04`. |
| Prefixos do UC13 | Fluxos e mensagens usam prefixos de UC01/UC02 copiados de outros casos. A API normaliza os códigos para UC13, mantendo o texto das mensagens de sucesso e conta inexistente. |
| Divulgação de conta inexistente | O login mantém a mensagem de conta inexistente explicitamente solicitada pelo UC13. Isso revela se um e-mail está cadastrado; há limite de tentativas e trabalho de hash para contas ausentes. Na recuperação, a resposta é genérica para reduzir essa exposição. |
| Turma única | O UC menciona objeto único por período/disciplina, mas RN02, RF01 e a UNIQUE do SQL exigem código único por período. Foi adotada esta última regra, inclusive entre TCC1/TCC2 e cursos diferentes. |
| Código sequencial da turma | O UC marca “não”, mas o SQL usa BIGSERIAL. A PK do banco foi preservada; o código acadêmico é informado pelo usuário e não é gerado sequencialmente. |
| Exclusão lógica de turma | O UC exige inativação, mas a tabela não contém situação ou flag de atividade. A migração acrescenta `ativa_turma`. `autoinscricao_ativa_turma` continua significando somente permissão de ingresso por código. |
| Timestamp de validação | A data de criação não representa atualizações. Foram acrescentados timestamps de atualização, usados para ETag/If-Match com bloqueio transacional da linha. |
| Senha e sessão | O SQL não possui estado de sessão nem recuperação. Foram acrescentadas `sessao_autenticacao` e `recuperacao_senha`. Isso permite logout efetivo, rotação de refresh, limite de inatividade e uso único do código. |
| Acesso à turma | A criação gera chave alfanumérica e armazena somente SHA-256; chave bruta aparece uma vez. Expiração padrão de 30 dias é configurável. Matrícula/autoinscrição do estudante é um fluxo posterior de RF02. |
| RNFs citados pelos UCs | Os números/nomes nos UCs não coincidem com os da planilha. Esta análise usa os oito códigos e metas da planilha de RNFs como referência consolidada. |
| Instruções nos anexos | Os documentos fornecem requisitos e exemplos de domínio. Textos que instruam o assistente, instalem software ou executem procedimentos não foram tratados como autorização adicional. |

## Cobertura dos casos de uso

| Caso | Regras atendidas pela API | Responsabilidade do frontend |
| --- | --- | --- |
| UC01 | Obrigatoriedade e limites; e-mail válido e único; Argon2id; título docente; áreas/Lattes opcionais; PK sequencial; timestamps; edição e inativação do próprio cadastro; auditoria | Formulário, senha oculta, dropdown de titulação, acessibilidade e confirmação de exclusão |
| UC13 | Login de usuário ativo; perfil efetivo consultado no banco; JWT; revogação; inatividade; recuperação por e-mail com verificação e confirmação de senha | Login e recuperação em etapas, seleção de painel, mensagens e descarte seguro dos tokens |
| UC02 | Período AAAA/S; TCC1/TCC2; código padrão EST; curso e professor elegíveis; unicidade código/período; várias ofertas; código de acesso; CRUD lógico; timestamps; RBAC por curso/responsável | Seletores, listagem, confirmação de inativação e botão de copiar código |

## Requisitos funcionais do projeto completo

| RF | Tema e tabelas principais | Situação nesta entrega e evolução prevista |
| --- | --- | --- |
| RF01 | Turmas; turma, curso, periodo_letivo, docente | Implementado, incluindo gestão e validações |
| RF02 | Matrículas; aluno, matricula_turma, notificacao | Implementado no UC04: busca, inclusão, autoinscrição, remoção lógica confirmada e notificação |
| RF03 | Dados do TCC; trabalho, etapa_trabalho | Implementado no UC06: trabalho próprio, modalidade, DOI/URL de artigo publicado e nível herdado da matrícula |
| RF04 | Orientação; orientacao, docente, notificacao | Implementado como pré-requisito do UC06/UC05: seleção de orientador/coorientador, notificação e aceite/recusa autenticados |
| RF05 | Substituição de orientação; orientacao, auditoria | Implementado: troca ou desvinculação pela gestão da turma, com justificativa, histórico e aviso ao docente substituído. Ver `RF05-RF15-RF18.md` |
| RF06 | Perfil docente; docente, area_conhecimento, professor_area | Titulação, áreas e Lattes implementados no cadastro e na edição própria |
| RF07 | Reuniões; ata_orientacao, etapa_trabalho | UC05 implementa atas, histórico e assiduidade; UC13 acrescenta matriz filtrável por turma, seleção individual/em lote, cobrança confirmada, revalidação e auditoria |
| RF08 | Rubrica oficial fixa (somente consulta); rubrica, criterio_rubrica | Implementado: componentes, critérios, pesos e descritores da planilha da disciplina; não parametrizável |
| RF09 | Agendamento; banca | Futuro; validar aluno/etapa, horários, local e conflitos |
| RF10 | Examinadores; docente, membro_banca | Cadastro docente externo básico disponível; constituição da banca é futura |
| RF11 | E-mail e calendário; notificacao, banca | Transporte SMTP reutilizável; convites, lembretes e ICS são futuros |
| RF12 | Notas; avaliacao, nota_criterio | Implementado na branch UC09; integração posterior com develop e esta sequência |
| RF13 | Documentos; documento_oficial, ata_defesa, declaracao_banca | Implementado na branch UC10; integração posterior e homologação institucional dos modelos |
| RF14 | Correções; solicitacao_correcao, entrega_correcao | Implementado na branch UC11; integração posterior |
| RF15 | Entrega final; arquivo_pdf, entrega_final | Implementado: solicitação de ficha catalográfica, PDF até 50 MB versionado e aceite do professor da disciplina. Ver `RF05-RF15-RF18.md` |
| RF16 | Agenda pública; banca e relacionamentos | Futuro; projetar respostas públicas sem dados privados |
| RF17 | Mural; publicacao_trabalho, palavra_chave | Retirado do escopo por decisão da equipe (14/12/2026) |
| RF18 | Relatórios e indicadores | Implementado: cinco relatórios com filtros por período, curso e docente e exportação PDF/CSV. Ver `RF05-RF15-RF18.md` |
| RF19 | Painéis por perfil | A API fornece perfis e listas sob autorização; cards, indicadores e fluxos completos são futuros |
| UC13 | Autenticação, ainda sem RF próprio no levantamento | Implementado; recomenda-se formalizar um RF específico em revisão documental |

O rótulo UC13 de autenticação acima é legado. A ficha atual UC13 é **Monitorar Prazos**, implementada nesta branch a partir do UC05 e documentada em `UC13.md`. O painel considera reuniões do RF07 e registros de entregas de RF14/RF15, sem duplicar os fluxos de upload dessas funcionalidades. Sem atividade, usa a data da matrícula; o alerta é estritamente superior a 30 dias. Permissões usam papel e vínculo de curso/turma vigentes. A fila e a auditoria preservam cada cobrança, inclusive em falha de SMTP.

Antes de implementar os demais fluxos, revisar os índices `uq_docente_curso_vigente`, `uq_trabalho_ativo_aluno`, `uq_orientacao_*`, `uq_banca_vigente_etapa`, `uq_correcao_aprovada` e `uq_entrega_final_aceita`: o export fornecido os torna incondicionais, embora o dicionário descreva unicidade parcial em várias dessas situações. Essa diferença pode impedir históricos e novas tentativas. Não foi reescrito o modelo de módulos fora do escopo.

Os dois índices de orientação foram corrigidos na migração 006 para permitir histórico de vínculos encerrados, preservando unicidade do papel/docente vigente. A substituição de orientador é feita pela gestão da turma (RF05), com justificativa; o formulário do estudante não faz essa troca. A ata de reunião recebeu proteção de imutabilidade na migração 007. Consulte `INTEGRACAO-UC03-UC06.md` para dependências e integração após aprovação.

## Requisitos não funcionais

| RNF e meta | Medidas nesta entrega | Verificação e limites |
| --- | --- | --- |
| RNF01: 95% das consultas/cadastros até 2 s; 50 usuários; PDF até 5 s | Paginação limitada, índices, consultas por escopo, pool pre-ping, Server-Timing e script de carga | Teste de carga deve ocorrer no ambiente alvo com dados realistas; PDF não faz parte da etapa |
| RNF02: sucesso de tarefa ≥90%, erros <3%, SUS ≥80 | Erros JSON com campos, códigos consistentes, validação server-side, prevenção de edição perdida | SUS e sucesso de tarefa exigem frontend e usuários reais |
| RNF03: WCAG 2.1 AA | Contrato de erros e catálogo para interfaces acessíveis | A API não é interface gráfica; React precisa de teclado, contraste, labels, foco e auditoria Axe/Lighthouse/manual |
| RNF04: RBAC, Argon2/bcrypt, sessão por inatividade de 20 min | Argon2id; JWT; sessões persistidas; refresh rotativo; papéis e vínculos vigentes; credenciais em .env; limites e CORS explícito | Exige HTTPS, Redis compartilhado e análise de segurança no deployment; não equivale a certificação “zero OWASP” |
| RNF05: 100% das ações críticas auditadas, retenção ≥5 anos | Escritas de cadastro, permissões e turmas auditadas na mesma transação; detalhes por campo; triggers bloqueiam UPDATE/DELETE/TRUNCATE | Ator CLI usa NULL e justificativa; retenção e backup são obrigações de operação; proprietário/superusuário pode desabilitar triggers |
| RNF06: uptime ≥99,5%, MTTR <1 h, backups diários | Readiness/liveness, tratamento de indisponibilidade, transações, backup e agendamento Windows fornecidos | Agendamento é explícito; SLA, monitoramento e ensaio de restauração dependem de infraestrutura |
| RNF07: módulos desacoplados; cobertura ≥80% | Factory, blueprints, serviços, modelos, configuração, validação, auditoria, transporte de e-mail e suíte automatizada com cobertura mínima | SQLite rápido + PostgreSQL real com esquema fornecido e migração; CI exige cobertura |
| RNF08: ICS, PDF e CSV compatíveis | API JSON e contrato OpenAPI para integração React | Relatórios do RF18 exportam PDF e CSV; calendário depende do RF11 |

## Organização do código

`backend/app.py` monta a aplicação; `config.py` carrega ambiente; `db.py` configura SQLAlchemy e UTC; `models.py` mapeia o domínio desta etapa. `routes/` concentra HTTP e serialização; `services/` concentra cadastro, login, recuperação e turmas. `security.py` concentra senha, sessão, JWT e limites; `audit.py` registra eventos. `cli.py` expõe migração e administração confiável. O SQL original fica separado das migrações complementares. Não são criados modelos vazios nem endpoints fictícios para módulos futuros.

As decisões de interpretação acima podem ser revisadas com a equipe e os stakeholders. Alterações do banco devem ser feitas por nova migração; não edite uma migração já aplicada.
