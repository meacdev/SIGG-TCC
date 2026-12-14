import { describe, expect, it } from 'vitest';
import { closedTitle, type ClosedLink } from './orientations';
import { reportPath } from './reports';

describe('RF18 · endereço do relatório', () => {
  const none = { periodo: '', id_curso: '', id_docente: '' };
  it('omite os filtros vazios e codifica o período', () => {
    expect(reportPath('modalidades', none)).toBe('/relatorios/modalidades');
    expect(reportPath('modalidades', { ...none, periodo: '2026/2' }, 'pdf')).toBe(
      '/relatorios/modalidades?periodo=2026%2F2&formato=pdf',
    );
  });
});

describe('RF05 · aviso ao professor substituído', () => {
  it('diferencia a troca da simples desvinculação', () => {
    const link = { papel: 'orientador', substituido: true } as ClosedLink;
    expect(closedTitle(link)).toBe('O estudante mudou de orientador');
    expect(closedTitle({ ...link, substituido: false })).toBe('Vínculo de orientação encerrado');
  });
});
