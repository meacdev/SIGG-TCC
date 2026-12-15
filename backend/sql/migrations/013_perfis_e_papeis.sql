-- CR-2026-0005 e CR-2026-0006: perfil de acesso × papel no trabalho.
--
-- Orientador, coorientador e membro de banca são papéis de um docente em um trabalho ou banca,
-- registrados em `orientacao` e `membro_banca`. Os perfis `orientador` e `avaliador` nunca foram
-- concedidos pelos fluxos nem consultados por regra de acesso; só o comando `conceder-perfil`
-- os aceitava. Removê-los não retira acesso de ninguém. A tabela `avaliador` da defesa não muda.
--
-- O perfil base `professor` passa a acompanhar o registro em `professor`, como `estudante`
-- acompanha o registro em `estudante`.

INSERT INTO perfil (codigo_perfil, descricao_perfil)
VALUES ('professor', 'Professor (docente interno ou externo)')
ON CONFLICT (codigo_perfil) DO NOTHING;

INSERT INTO usuario_perfil (id_usuario, id_perfil, data_concessao_usuario_perfil)
SELECT pr.id_professor, p.id_perfil, u.data_criacao_usuario
FROM professor pr
JOIN usuario u ON u.id_usuario = pr.id_professor
CROSS JOIN perfil p
WHERE p.codigo_perfil = 'professor'
  AND NOT EXISTS (SELECT 1 FROM usuario_perfil up
                  WHERE up.id_usuario = pr.id_professor AND up.id_perfil = p.id_perfil);

DELETE FROM usuario_perfil
WHERE id_perfil IN (SELECT id_perfil FROM perfil WHERE codigo_perfil IN ('orientador', 'avaliador'));

DELETE FROM perfil WHERE codigo_perfil IN ('orientador', 'avaliador');
