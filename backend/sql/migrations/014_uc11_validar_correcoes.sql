-- UC11 Validar Correções (RF14.2–RF14.3).
--
-- Cada versão corrigida enviada pelo estudante é uma linha de `entrega_correcao` (RN03). A
-- versão aguardando parecer fica com `situacao_entrega_correcao = 'pendente'`; o parecer do
-- orientador a leva a 'aprovado' ou a 'rejeitado' (exibido como "Correções pendentes"). Nenhuma
-- coluna nova é necessária: a data do envio é a do `arquivo_pdf`, e o parecer, o orientador e a
-- data da decisão já existem na tabela (RN04).
--
-- Os índices abaixo garantem as regras sob concorrência:
--   * no máximo uma versão aguardando parecer por solicitação (o estudante não empilha envios);
--   * consulta da solicitação ordenada pelas versões.
-- `uq_correcao_aprovada` (migração 009) já impede duas versões aprovadas.

CREATE UNIQUE INDEX IF NOT EXISTS uq_correcao_pendente ON entrega_correcao (id_solicitacao_correcao)
    WHERE situacao_entrega_correcao = 'pendente';

CREATE INDEX IF NOT EXISTS ix_entrega_correcao_solicitacao
    ON entrega_correcao (id_solicitacao_correcao, id_entrega_correcao);
