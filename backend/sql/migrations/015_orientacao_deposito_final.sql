-- RF05 (troca de orientador), RF15 (entrega definitiva) e solicitação de ficha catalográfica.
--
-- A troca de orientador não precisa de coluna nova: `orientacao` já guarda encerramento,
-- responsável e justificativa (`ck_orientacao_encerramento`). O índice abaixo atende a consulta
-- dos vínculos encerrados de um professor (aviso de que o estudante mudou de orientador).
CREATE INDEX IF NOT EXISTS ix_orientacao_professor_encerrada
    ON orientacao (id_professor, data_encerramento_orientacao)
    WHERE data_encerramento_orientacao IS NOT NULL;

-- Cada envio da versão definitiva é uma linha de `entrega_final`; só uma aguarda a conferência
-- do professor da disciplina. `uq_entrega_final_aceita` (009) já impede duas versões aceitas.
CREATE UNIQUE INDEX IF NOT EXISTS uq_entrega_final_pendente ON entrega_final (id_etapa_trabalho)
    WHERE situacao_entrega_final = 'pendente';

-- A solicitação fica registrada no SIGG-TCC. A emissão da ficha continua com a biblioteca e está
-- fora do escopo do sistema (Declaração de Escopo); não há envio automático para terceiros.
CREATE TABLE IF NOT EXISTS solicitacao_ficha_catalografica (
    id_solicitacao_ficha BIGSERIAL PRIMARY KEY,
    id_etapa_trabalho BIGINT NOT NULL UNIQUE REFERENCES etapa_trabalho (id_etapa_trabalho),
    numero_folhas_solicitacao_ficha INTEGER NOT NULL,
    assuntos_solicitacao_ficha JSON NOT NULL,
    id_usuario_registro BIGINT NOT NULL REFERENCES usuario (id_usuario),
    data_registro_solicitacao_ficha TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    data_atualizacao_solicitacao_ficha TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_solicitacao_ficha_folhas CHECK (numero_folhas_solicitacao_ficha BETWEEN 1 AND 2000)
);
