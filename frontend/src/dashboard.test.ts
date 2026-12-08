import { describe, expect, it } from 'vitest';
import {
  EMPTY_FILTERS,
  defaultSection,
  filterQuery,
  shortcutHref,
  visibleSections,
} from './dashboard';
import { landingPage } from './navigation';

describe('UC12 · dashboard por perfil e vínculo', () => {
  it('docente comum vê Orientação e Avaliação mesmo sem vínculos (seções vazias)', () => {
    expect(
      visibleSections({
        estudante: false,
        orientacao: true,
        avaliacao: true,
        disciplina: false,
        coordenacao: false,
      }),
    ).toEqual(['orientacao', 'avaliacao']);
  });

  it('abas de disciplina e coordenação só aparecem com o perfil correspondente', () => {
    expect(
      visibleSections({
        estudante: false,
        orientacao: true,
        avaliacao: true,
        disciplina: true,
        coordenacao: true,
      }),
    ).toEqual(['orientacao', 'avaliacao', 'disciplina', 'coordenacao']);
  });

  it('abre primeiro a seção com pendências', () => {
    expect(defaultSection(['orientacao', 'avaliacao', 'coordenacao'], { coordenacao: 2 })).toBe(
      'coordenacao',
    );
    expect(defaultSection(['orientacao', 'avaliacao'], {})).toBe('orientacao');
  });

  it('atalho mantém o contexto da tela de destino (FA02)', () => {
    expect(
      shortcutHref({ pagina: 'correcoes', rotulo: 'Validar', parametros: { solicitacao: '7' } }),
    ).toBe('#/correcoes?solicitacao=7');
    expect(shortcutHref({ pagina: 'trabalhos', rotulo: 'Abrir', parametros: {} })).toBe(
      '#/trabalhos',
    );
  });

  it('somente filtros preenchidos são enviados (FA01)', () => {
    expect(filterQuery(EMPTY_FILTERS)).toBe('');
    expect(filterQuery({ ...EMPTY_FILTERS, periodo: '2026/2', id_turma: '3' })).toBe(
      '?periodo=2026%2F2&id_turma=3',
    );
  });

  it('o dashboard é a tela inicial de estudantes e docentes', () => {
    expect(
      landingPage({ perfis: ['estudante'], estudante: { matricula_estudante: '1', id_curso: 1 } }),
    ).toBe('painel');
    expect(landingPage({ perfis: ['administrador'] })).toBe('perfil');
    expect(landingPage(null)).toBe('perfil');
  });
});
