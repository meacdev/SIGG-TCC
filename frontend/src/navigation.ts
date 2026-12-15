import type { User } from './types';

/**
 * Páginas da área acadêmica e quem pode usá-las (CR-2026-0004 — barra lateral por perfil).
 *
 * As regras espelham as verificações do backend, que continua sendo a fonte de verdade:
 * aqui só se decide o que aparece no menu e para onde levar quem digita um endereço proibido.
 */
export type AcademicPage =
  | 'painel'
  | 'perfil'
  | 'turmas'
  | 'matriculas'
  | 'trabalhos'
  | 'reunioes'
  | 'monitoramento'
  | 'organizar-defesas'
  | 'bancas'
  | 'correcoes'
  | 'entregas-finais'
  | 'relatorios'
  | 'documentos'
  | 'manuscrito-banca'
  | 'usuarios';

type Access = Pick<User, 'perfis' | 'professor' | 'estudante'>;

const isStudent = (user: Access) => user.perfis.includes('estudante') || !!user.estudante;
const isTeacher = (user: Access) => !!user.professor;
/** Professor da disciplina ou coordenador com vínculo interno (backend: classes.manager). */
const isCourseStaff = (user: Access) =>
  user.professor?.tipo_professor === 'interno' &&
  user.perfis.some((profile) => profile === 'professor_disciplina' || profile === 'coordenador');

/** UC14 (RN 01): só o Administrador (secretaria) gerencia contas e perfis. */
const isAdministrator = (user: Access) => user.perfis.includes('administrador');

const RULES: Record<AcademicPage, (user: Access) => boolean> = {
  // UC12 (pré-condição 2): estudantes e docentes; orientação e avaliação vêm dos vínculos.
  painel: (user) => isStudent(user) || isTeacher(user),
  perfil: () => true,
  turmas: isCourseStaff,
  // Estudante faz autoinscrição; a equipe da disciplina gerencia as matrículas.
  matriculas: (user) => isStudent(user) || isCourseStaff(user),
  // Estudante cadastra o trabalho; docentes respondem aos convites de orientação.
  trabalhos: (user) => isStudent(user) || isTeacher(user),
  // Estudante, orientador (docente com orientação aceita) e equipe da disciplina.
  reunioes: (user) => isStudent(user) || isTeacher(user),
  monitoramento: isCourseStaff,
  'organizar-defesas': isCourseStaff,
  bancas: isTeacher,
  // UC11: o backend confere se o docente é o orientador responsável de cada trabalho.
  correcoes: isTeacher,
  // RF15 e RF18: conferência da entrega definitiva e relatórios da disciplina.
  'entregas-finais': isCourseStaff,
  relatorios: isCourseStaff,
  documentos: isStudent,
  // Aberto pelo link do e-mail da banca; o backend confere estudante, membro ou equipe.
  'manuscrito-banca': () => true,
  usuarios: isAdministrator,
};

/** Primeira tela após o login: o dashboard, quando o perfil possui um (UC12). */
export function landingPage(user: Access | null): AcademicPage {
  return user && canAccess('painel', user) ? 'painel' : 'perfil';
}

/** FA02 (UC12): identificador positivo passado pelo atalho no endereço (#/pagina?chave=ID). */
export function hashParam(name: string): string | null {
  const value = new URLSearchParams(window.location.hash.split('?')[1]).get(name);
  return value && /^[1-9][0-9]{0,17}$/.test(value) ? value : null;
}

export function canAccess(page: AcademicPage, user: Access): boolean {
  return RULES[page](user);
}
