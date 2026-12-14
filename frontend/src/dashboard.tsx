import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react';
import { api, ApiError } from './api';
import { Icon, Notice } from './components';
import './corrections.css';
import './dashboard.css';
import { dateTime, failure } from './defenses';
import { STATUS_LABELS, StatusTag, dateOnly, type CorrectionStatus } from './corrections';

/** UC12 · Consultar dashboards: seções por perfil e por vínculo acadêmico (RN01). */
export type SectionName = 'estudante' | 'orientacao' | 'avaliacao' | 'disciplina' | 'coordenacao';
type Tone = 'erro' | 'aviso' | 'info';
interface Shortcut {
  pagina: string;
  rotulo: string;
  parametros: Record<string, string>;
}
interface Alert {
  secao: SectionName;
  tipo: Tone;
  titulo: string;
  detalhe: string | null;
  atalho: Shortcut | null;
}
interface Bar {
  rotulo: string;
  valor: number;
  chave?: string;
}
interface Defense {
  id_banca: number;
  data_inicio: string;
  local: string;
  modalidade: string;
  situacao: string;
  resultado: string | null;
  resultado_label: string | null;
  titulo: string;
  estudante: string;
  codigo_turma: string;
  nivel: number;
  papel?: string;
  avaliacao_enviada?: boolean;
  declaracao_emitida?: boolean;
  membros?: { nome: string; papel: string }[];
}
interface ClassRow {
  id_turma: number;
  codigo: string;
  nivel: number;
  periodo: string;
  responsavel: string | null;
  estudantes: number;
  inativos: number;
  sem_trabalho: number;
  sem_orientador: number;
  reunioes: number;
  bancas_agendadas: number;
  bancas_concluidas: number;
}
interface Advisee {
  id_orientacao: number;
  papel: string;
  estudante: string;
  titulo: string;
  situacao_trabalho: string;
  nivel: number | null;
  codigo_turma: string | null;
  id_etapa: number | null;
  data_inicio: string | null;
  data_encerramento: string | null;
  dias_inatividade?: number | null;
  total_atas?: number | null;
  inativo?: boolean;
}
type Unavailable = { disponivel: false };
interface StudentData {
  disponivel: true;
  trabalho: null | {
    titulo: string;
    modalidade: string;
    situacao: string;
    nivel: number | null;
    codigo_turma: string | null;
    id_etapa: number | null;
    orientacoes: { nome: string; papel: string; situacao: string }[];
  };
  etapas: {
    id_etapa: number;
    nivel: number;
    codigo_turma: string;
    periodo: string;
    situacao: string;
  }[];
  atividade: null | {
    total_atas: number;
    ultima_atividade: string | null;
    dias_inatividade: number;
    inativo: boolean;
  };
  banca: Defense | null;
  correcoes: {
    id_solicitacao: number;
    situacao: CorrectionStatus;
    prazo: string;
    prazo_vencido: boolean;
    ata_liberada: boolean;
  }[];
}
interface AdvisingData {
  disponivel: true;
  indicadores: Record<
    'orientandos_atuais' | 'convites_pendentes' | 'inativos' | 'correcoes_aguardando' | 'historico',
    number
  >;
  por_nivel: Bar[];
  orientandos: Advisee[];
  convites: Advisee[];
  historico: Advisee[];
  correcoes: {
    id_solicitacao: number;
    estudante: string;
    titulo: string;
    situacao: CorrectionStatus;
    prazo: string;
    prazo_vencido: boolean;
  }[];
  proximas_bancas: Defense[];
}
interface EvaluationData {
  disponivel: true;
  indicadores: Record<
    'proximas' | 'avaliacoes_pendentes' | 'concluidas' | 'como_presidente' | 'declaracoes',
    number
  >;
  por_papel: Bar[];
  por_resultado: Bar[];
  proximas: Defense[];
  pendentes: Defense[];
  concluidas: Defense[];
}
type Totals = Record<
  | 'turmas'
  | 'estudantes'
  | 'inativos'
  | 'sem_trabalho'
  | 'sem_orientador'
  | 'reunioes'
  | 'bancas_agendadas'
  | 'bancas_concluidas',
  number
>;
interface DisciplineData {
  disponivel: true;
  indicadores: Totals;
  turmas: ClassRow[];
  proximas_bancas: Defense[];
}
interface CoordinationData {
  disponivel: true;
  indicadores: Totals & { formandos: number; docentes: number; acima_capacidade: number };
  formandos: Bar[];
  distribuicao: {
    id_professor: number;
    nome: string;
    orientandos: number;
    capacidade: number | null;
    ocupacao: number | null;
    excedida: boolean;
  }[];
  turmas: ClassRow[];
}
export interface Filters {
  periodo: string;
  id_turma: string;
  id_curso: string;
  id_docente: string;
}
export interface DashboardData {
  papeis: Record<SectionName, boolean>;
  filtros: Record<keyof Filters, string | number | null>;
  opcoes: {
    periodos: string[];
    turmas: {
      id_turma: number;
      codigo: string;
      nivel: number;
      periodo: string;
      id_curso: number;
    }[];
    cursos: { id_curso: number; nome: string }[];
    docentes: { id_professor: number; nome: string }[];
  };
  secoes: {
    estudante: StudentData | Unavailable | null;
    orientacao: AdvisingData | Unavailable | null;
    avaliacao: EvaluationData | Unavailable | null;
    disciplina: DisciplineData | Unavailable | null;
    coordenacao: CoordinationData | Unavailable | null;
  };
  alertas: Alert[];
  indisponiveis: SectionName[];
  gerado_em: string;
}

export const SECTION_LABELS: Record<SectionName, string> = {
  estudante: 'Meu TCC',
  orientacao: 'Orientação',
  avaliacao: 'Avaliação',
  disciplina: 'Disciplina',
  coordenacao: 'Coordenação',
};
const ORDER: SectionName[] = ['estudante', 'orientacao', 'avaliacao', 'disciplina', 'coordenacao'];
export const EMPTY_FILTERS: Filters = { periodo: '', id_turma: '', id_curso: '', id_docente: '' };
const ROLE_LABELS: Record<string, string> = {
  presidente: 'Presidente',
  examinador: 'Examinador',
  suplente: 'Suplente',
  orientador: 'Orientador',
  coorientador: 'Coorientador',
};
const ADVISING_STATUS: Record<string, string> = {
  pendente: 'Aguardando aceite',
  aceito: 'Aceita',
  recusado: 'Recusada',
};

/** Seções que o usuário pode ver, na ordem do menu de abas. */
export function visibleSections(roles: Record<SectionName, boolean>) {
  return ORDER.filter((name) => roles[name]);
}

/** FA02: o atalho abre a tela já no contexto (turma, etapa, banca ou solicitação). */
export function shortcutHref(shortcut: Shortcut) {
  const query = new URLSearchParams(shortcut.parametros).toString();
  return `#/${shortcut.pagina}${query ? `?${query}` : ''}`;
}

/** Filtros aplicáveis a cada aba: o estudante e os papéis de docente não usam filtros. */
export function filterQuery(filters: Filters) {
  const query = new URLSearchParams();
  (Object.keys(filters) as (keyof Filters)[]).forEach((key) => {
    if (filters[key]) query.set(key, filters[key]);
  });
  const text = query.toString();
  return text ? `?${text}` : '';
}

/** Sem aba no endereço, abre a primeira seção com pendências; senão, a primeira disponível. */
export function defaultSection(
  sections: SectionName[],
  counts: Partial<Record<SectionName, number>>,
): SectionName | undefined {
  return sections.find((name) => counts[name]) ?? sections[0];
}

function initialTab(): SectionName | null {
  const value = new URLSearchParams(window.location.hash.split('?')[1]).get('aba');
  return ORDER.includes(value as SectionName) ? (value as SectionName) : null;
}

const dayOnly = (value: string) =>
  new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeZone: 'America/Manaus' }).format(
    new Date(value),
  );
const plural = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;

/* ------------------------------------------------------------------ peças visuais */

function Kpi({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: number | string;
  hint?: string;
  tone?: 'warn' | 'late';
}) {
  return (
    <div className={`kpi ${tone || ''} ${typeof value === 'string' ? 'textual' : ''}`}>
      <span className="kpi-label">{label}</span>
      <strong className="kpi-value">{value}</strong>
      {hint && <small>{hint}</small>}
    </div>
  );
}

function Card({
  title,
  children,
  action,
  wide,
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
  wide?: boolean;
}) {
  return (
    <section className={`dash-card ${wide ? 'wide' : ''}`}>
      <header>
        <h3>{title}</h3>
        {action}
      </header>
      {children}
    </section>
  );
}

/** Barras horizontais de uma única série; o valor fica sempre escrito ao lado (sem cor sozinha). */
function Bars({ items, label, empty }: { items: Bar[]; label: string; empty: string }) {
  const max = Math.max(1, ...items.map((item) => item.valor));
  if (!items.length) return <p className="dash-empty">{empty}</p>;
  return (
    <ul className="hbars" aria-label={label}>
      {items.map((item) => (
        <li key={item.chave || item.rotulo} title={`${item.rotulo}: ${item.valor}`}>
          <span className="hbar-label">{item.rotulo}</span>
          <span className="hbar-track" aria-hidden="true">
            <span className="hbar-fill" style={{ width: `${(item.valor / max) * 100}%` }} />
          </span>
          <span className="hbar-value">{item.valor}</span>
        </li>
      ))}
    </ul>
  );
}

function Empty({
  icon,
  title,
  text,
}: {
  icon: 'users' | 'book' | 'cal';
  title: string;
  text: string;
}) {
  return (
    <div className="empty-state dash-empty-state">
      <Icon name={icon} size={30} />
      <h3>{title}</h3>
      <p>{text}</p>
    </div>
  );
}

function UnavailableSection({ name, onRetry }: { name: SectionName; onRetry: () => void }) {
  return (
    <div className="dash-unavailable" role="alert">
      <strong>{SECTION_LABELS[name]}: componente indisponível</strong>
      <p>
        Não foi possível carregar estas informações. Os números desta seção não foram exibidos para
        não serem confundidos com ausência de registros.
      </p>
      <button className="secondary" type="button" onClick={onRetry}>
        Tentar novamente
      </button>
    </div>
  );
}

const TONE_LABELS: Record<Tone, string> = { erro: 'Urgente', aviso: 'Atenção', info: 'Aviso' };

function AlertList({ alerts, showSection }: { alerts: Alert[]; showSection: boolean }) {
  if (!alerts.length)
    return (
      <p className="dash-clear">
        <Icon name="check" size={16} /> Nenhuma pendência no momento.
      </p>
    );
  return (
    <ul className="dash-alerts">
      {alerts.map((item, index) => (
        <li key={`${item.secao}-${index}`} className={`dash-alert ${item.tipo}`}>
          <span
            className={`status-tag ${item.tipo === 'info' ? 'neutral' : item.tipo === 'aviso' ? 'pend' : 'late'}`}
          >
            {TONE_LABELS[item.tipo]}
          </span>
          <div>
            <strong>{item.titulo}</strong>
            {(item.detalhe || showSection) && (
              <small>
                {showSection && <span className="dash-origin">{SECTION_LABELS[item.secao]}</span>}
                {item.detalhe && <span>{item.detalhe}</span>}
              </small>
            )}
          </div>
          {item.atalho && (
            <a className="text-button" href={shortcutHref(item.atalho)}>
              {item.atalho.rotulo} <Icon name="arrow" size={14} />
            </a>
          )}
        </li>
      ))}
    </ul>
  );
}

function DefenseList({
  items,
  empty,
  showRole,
}: {
  items: Defense[];
  empty: string;
  showRole?: boolean;
}) {
  if (!items.length) return <p className="dash-empty">{empty}</p>;
  return (
    <ul className="dash-list">
      {items.map((item) => (
        <li key={`${item.id_banca}-${item.papel || ''}`}>
          <div>
            <strong>{item.estudante}</strong>
            <small>
              {item.titulo} · TCC {item.nivel} · {item.codigo_turma}
            </small>
          </div>
          <div className="dash-list-meta">
            <span>{dateTime(item.data_inicio)}</span>
            <small>
              {showRole && item.papel ? `${ROLE_LABELS[item.papel] || item.papel} · ` : ''}
              {item.resultado_label || item.local}
            </small>
          </div>
        </li>
      ))}
    </ul>
  );
}

/* ------------------------------------------------------------------ seções */

function StudentSection({ data }: { data: StudentData }) {
  if (!data.trabalho)
    return (
      <Empty
        icon="book"
        title="Nenhum trabalho cadastrado"
        text="Cadastre seu trabalho para acompanhar orientação, banca e prazos por aqui."
      />
    );
  const work = data.trabalho;
  const advisor = work.orientacoes.find((item) => item.papel === 'orientador');
  const correction = data.correcoes[0];
  return (
    <>
      <div className="kpis">
        <Kpi
          label="Etapa atual"
          value={work.nivel ? `TCC ${work.nivel}` : '—'}
          hint={work.codigo_turma || 'Sem turma vinculada'}
        />
        <Kpi
          label="Orientação"
          value={advisor ? ADVISING_STATUS[advisor.situacao] || advisor.situacao : 'Sem orientador'}
          hint={advisor?.nome}
          tone={!advisor || advisor.situacao !== 'aceito' ? 'warn' : undefined}
        />
        <Kpi
          label="Reuniões na etapa"
          value={data.atividade ? data.atividade.total_atas : '—'}
          hint={
            data.atividade
              ? data.atividade.inativo
                ? `${data.atividade.dias_inatividade} dias sem atividade`
                : `Última atividade há ${data.atividade.dias_inatividade} dia(s)`
              : 'Sem matrícula ativa'
          }
          tone={data.atividade?.inativo ? 'late' : undefined}
        />
        <Kpi
          label="Correções"
          value={correction ? STATUS_LABELS[correction.situacao] : '—'}
          hint={correction ? `Prazo ${dateOnly(correction.prazo)}` : 'Nenhuma solicitação'}
          tone={
            correction?.prazo_vencido && correction.situacao !== 'aprovado' ? 'late' : undefined
          }
        />
      </div>
      <div className="dash-grid">
        <Card title="Meu trabalho">
          <p className="dash-title">{work.titulo}</p>
          <dl className="dash-facts">
            <div>
              <dt>Modalidade</dt>
              <dd>{work.modalidade === 'artigo' ? 'Artigo' : 'Monografia'}</dd>
            </div>
            {work.orientacoes.map((item) => (
              <div key={item.papel}>
                <dt>{ROLE_LABELS[item.papel]}</dt>
                <dd>
                  {item.nome} · {ADVISING_STATUS[item.situacao] || item.situacao}
                </dd>
              </div>
            ))}
          </dl>
          <a className="text-button" href="#/trabalhos">
            Abrir trabalho <Icon name="arrow" size={14} />
          </a>
        </Card>
        <Card title="Etapas do TCC">
          {data.etapas.length ? (
            <ol className="dash-steps">
              {data.etapas.map((stage) => (
                <li
                  key={stage.id_etapa}
                  className={stage.situacao === 'em_andamento' ? 'current' : 'done'}
                >
                  <strong>TCC {stage.nivel}</strong>
                  <small>
                    {stage.codigo_turma} · {stage.periodo} ·{' '}
                    {stage.situacao === 'em_andamento' ? 'Em andamento' : 'Concluída'}
                  </small>
                </li>
              ))}
            </ol>
          ) : (
            <p className="dash-empty">Nenhuma etapa registrada.</p>
          )}
        </Card>
        <Card title="Banca de defesa">
          {data.banca ? (
            <dl className="dash-facts">
              <div>
                <dt>Data</dt>
                <dd>{dateTime(data.banca.data_inicio)}</dd>
              </div>
              <div>
                <dt>Local</dt>
                <dd>{data.banca.local}</dd>
              </div>
              <div>
                <dt>Situação</dt>
                <dd>
                  {data.banca.resultado_label ||
                    (data.banca.situacao === 'agendada' ? 'Agendada' : 'Em andamento')}
                </dd>
              </div>
              {!!data.banca.membros?.length && (
                <div>
                  <dt>Membros</dt>
                  <dd>
                    {data.banca.membros
                      .map((m) => `${m.nome} (${ROLE_LABELS[m.papel] || m.papel})`)
                      .join(', ')}
                  </dd>
                </div>
              )}
            </dl>
          ) : (
            <p className="dash-empty">A banca ainda não foi agendada.</p>
          )}
        </Card>
        <Card title="Correções pós-defesa">
          {data.correcoes.length ? (
            <ul className="dash-list">
              {data.correcoes.map((item) => (
                <li key={item.id_solicitacao}>
                  <div>
                    <StatusTag status={item.situacao} />
                    <small>
                      Prazo {dateOnly(item.prazo)}
                      {item.ata_liberada ? ' · ata liberada' : ''}
                    </small>
                  </div>
                  <a
                    className="text-button"
                    href={`#/documentos?solicitacao=${item.id_solicitacao}`}
                  >
                    Abrir <Icon name="arrow" size={14} />
                  </a>
                </li>
              ))}
            </ul>
          ) : (
            <p className="dash-empty">Nenhuma correção solicitada pela banca.</p>
          )}
        </Card>
      </div>
    </>
  );
}

function AdvisingSection({ data }: { data: AdvisingData }) {
  const k = data.indicadores;
  if (!k.orientandos_atuais && !k.convites_pendentes && !k.historico && !data.correcoes.length)
    return (
      <Empty
        icon="users"
        title="Você ainda não orienta trabalhos"
        text="Quando um estudante indicar você como orientador, o convite e o acompanhamento dos orientandos aparecerão aqui."
      />
    );
  return (
    <>
      <div className="kpis">
        <Kpi label="Orientandos atuais" value={k.orientandos_atuais} />
        <Kpi
          label="Convites pendentes"
          value={k.convites_pendentes}
          tone={k.convites_pendentes ? 'warn' : undefined}
        />
        <Kpi
          label="Sem atividade > 30 dias"
          value={k.inativos}
          tone={k.inativos ? 'late' : undefined}
        />
        <Kpi
          label="Correções a validar"
          value={k.correcoes_aguardando}
          tone={k.correcoes_aguardando ? 'warn' : undefined}
        />
        <Kpi label="Histórico" value={k.historico} hint="orientações encerradas" />
      </div>
      <div className="dash-grid">
        <Card title="Orientandos atuais" wide>
          {data.orientandos.length ? (
            <div className="academic-table-wrap">
              <table className="academic-table dash-table">
                <thead>
                  <tr>
                    <th scope="col">Estudante</th>
                    <th scope="col">Etapa</th>
                    <th scope="col">Reuniões</th>
                    <th scope="col">Última atividade</th>
                    <th scope="col">
                      <span className="sr-only">Ação</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {data.orientandos.map((item) => (
                    <tr key={item.id_orientacao}>
                      <td>
                        <strong>{item.estudante}</strong>
                        <small className="cell-note">
                          {ROLE_LABELS[item.papel]} · {item.titulo}
                        </small>
                      </td>
                      <td>{item.nivel ? `TCC ${item.nivel} · ${item.codigo_turma}` : '—'}</td>
                      <td>{item.total_atas ?? '—'}</td>
                      <td>
                        {item.dias_inatividade == null ? (
                          '—'
                        ) : item.inativo ? (
                          <span className="status-tag late">{item.dias_inatividade} dias</span>
                        ) : (
                          `há ${item.dias_inatividade} dia(s)`
                        )}
                      </td>
                      <td>
                        {item.id_etapa && (
                          <a className="text-button" href={`#/reunioes?etapa=${item.id_etapa}`}>
                            Reuniões <Icon name="arrow" size={14} />
                          </a>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="dash-empty">Nenhum orientando com orientação vigente.</p>
          )}
        </Card>
        <Card title="Orientandos por etapa">
          <Bars
            items={data.por_nivel}
            label="Orientandos atuais por etapa"
            empty="Sem orientandos atuais."
          />
        </Card>
        <Card
          title="Correções dos orientandos"
          action={
            <a className="text-button" href="#/correcoes">
              Ver todas
            </a>
          }
        >
          {data.correcoes.length ? (
            <ul className="dash-list">
              {data.correcoes.map((item) => (
                <li key={item.id_solicitacao}>
                  <div>
                    <strong>{item.estudante}</strong>
                    <small>Prazo {dateOnly(item.prazo)}</small>
                  </div>
                  <a
                    href={`#/correcoes?solicitacao=${item.id_solicitacao}`}
                    aria-label={`Abrir correções de ${item.estudante}`}
                  >
                    <StatusTag status={item.situacao} />
                  </a>
                </li>
              ))}
            </ul>
          ) : (
            <p className="dash-empty">Nenhuma correção em aberto.</p>
          )}
        </Card>
        <Card title="Próximas defesas dos orientandos">
          <DefenseList items={data.proximas_bancas} empty="Nenhuma defesa agendada." />
        </Card>
        <Card title="Histórico de orientações">
          {data.historico.length ? (
            <ul className="dash-list">
              {data.historico.map((item) => (
                <li key={item.id_orientacao}>
                  <div>
                    <strong>{item.estudante}</strong>
                    <small>{item.titulo}</small>
                  </div>
                  <small className="dash-list-meta">
                    {ROLE_LABELS[item.papel]}
                    {item.data_encerramento ? ` · até ${dayOnly(item.data_encerramento)}` : ''}
                  </small>
                </li>
              ))}
            </ul>
          ) : (
            <p className="dash-empty">Nenhuma orientação encerrada.</p>
          )}
        </Card>
      </div>
    </>
  );
}

function EvaluationSection({ data }: { data: EvaluationData }) {
  const k = data.indicadores;
  if (!k.proximas && !k.avaliacoes_pendentes && !k.concluidas)
    return (
      <Empty
        icon="cal"
        title="Você ainda não participa de bancas"
        text="As bancas em que você for presidente, examinador ou suplente aparecerão aqui com datas e avaliações pendentes."
      />
    );
  return (
    <>
      <div className="kpis">
        <Kpi label="Próximas bancas" value={k.proximas} />
        <Kpi
          label="Avaliações pendentes"
          value={k.avaliacoes_pendentes}
          tone={k.avaliacoes_pendentes ? 'warn' : undefined}
        />
        <Kpi label="Bancas concluídas" value={k.concluidas} />
        <Kpi label="Como presidente" value={k.como_presidente} />
        <Kpi label="Declarações" value={k.declaracoes} hint="de participação emitidas" />
      </div>
      <div className="dash-grid">
        {!!data.pendentes.length && (
          <Card title="Avaliações pendentes" wide>
            <ul className="dash-list">
              {data.pendentes.map((item) => (
                <li key={item.id_banca}>
                  <div>
                    <strong>{item.estudante}</strong>
                    <small>
                      {item.titulo} · {dateTime(item.data_inicio)}
                    </small>
                  </div>
                  <a className="text-button" href={`#/bancas?banca=${item.id_banca}`}>
                    Avaliar <Icon name="arrow" size={14} />
                  </a>
                </li>
              ))}
            </ul>
          </Card>
        )}
        <Card title="Próximas bancas">
          <DefenseList items={data.proximas} empty="Nenhuma banca agendada." showRole />
        </Card>
        <Card title="Participações por papel">
          <Bars
            items={data.por_papel}
            label="Participações em bancas por papel"
            empty="Sem participações."
          />
        </Card>
        <Card title="Resultado das bancas concluídas">
          <Bars
            items={data.por_resultado}
            label="Bancas concluídas por resultado"
            empty="Nenhuma banca concluída."
          />
        </Card>
        <Card title="Bancas concluídas">
          <DefenseList items={data.concluidas} empty="Nenhuma banca concluída." showRole />
        </Card>
      </div>
    </>
  );
}

function ClassTable({ rows, showTeacher }: { rows: ClassRow[]; showTeacher?: boolean }) {
  return (
    <div className="academic-table-wrap">
      <table className="academic-table dash-table">
        <thead>
          <tr>
            <th scope="col">Turma</th>
            {showTeacher && <th scope="col">Professor(a)</th>}
            <th scope="col">Estudantes</th>
            <th scope="col">Sem atividade</th>
            <th scope="col">Sem orientador</th>
            <th scope="col">Reuniões</th>
            <th scope="col">Bancas</th>
            <th scope="col">
              <span className="sr-only">Ação</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id_turma}>
              <td>
                <strong>{row.codigo}</strong>
                <small className="cell-note">
                  TCC {row.nivel} · {row.periodo}
                </small>
              </td>
              {showTeacher && <td>{row.responsavel || '—'}</td>}
              <td>{row.estudantes}</td>
              <td>{row.inativos ? <span className="status-tag late">{row.inativos}</span> : 0}</td>
              <td>
                {row.sem_orientador ? (
                  <span className="status-tag pend">{row.sem_orientador}</span>
                ) : (
                  0
                )}
              </td>
              <td>{row.reunioes}</td>
              <td>
                {row.bancas_agendadas} agendada(s)
                <small className="cell-note">{row.bancas_concluidas} concluída(s)</small>
              </td>
              <td>
                <a className="text-button" href={`#/monitoramento?turma=${row.id_turma}`}>
                  Monitorar <Icon name="arrow" size={14} />
                </a>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function StaffKpis({ totals }: { totals: Totals }) {
  return (
    <>
      <Kpi label="Turmas" value={totals.turmas} />
      <Kpi label="Estudantes ativos" value={totals.estudantes} />
      <Kpi
        label="Sem atividade > 30 dias"
        value={totals.inativos}
        tone={totals.inativos ? 'late' : undefined}
      />
      <Kpi label="Reuniões registradas" value={totals.reunioes} />
      <Kpi label="Bancas agendadas" value={totals.bancas_agendadas} />
    </>
  );
}

function DisciplineSection({ data }: { data: DisciplineData }) {
  if (!data.turmas.length)
    return (
      <Empty
        icon="users"
        title="Nenhuma turma no filtro"
        text="Não há turmas sob sua responsabilidade para os filtros selecionados."
      />
    );
  return (
    <>
      <div className="kpis">
        <StaffKpis totals={data.indicadores} />
      </div>
      <div className="dash-grid">
        <Card title="Turmas sob sua responsabilidade" wide>
          <ClassTable rows={data.turmas} />
        </Card>
        <Card title="Estudantes sem atividade por turma">
          <Bars
            items={data.turmas.map((row) => ({ rotulo: row.codigo, valor: row.inativos }))}
            label="Estudantes sem atividade há mais de 30 dias por turma"
            empty="Sem turmas."
          />
        </Card>
        <Card
          title="Próximas bancas"
          action={
            <a className="text-button" href="#/organizar-defesas">
              Organizar
            </a>
          }
        >
          <DefenseList items={data.proximas_bancas} empty="Nenhuma banca agendada nas turmas." />
        </Card>
      </div>
    </>
  );
}

function CoordinationSection({ data }: { data: CoordinationData }) {
  const k = data.indicadores;
  return (
    <>
      <div className="kpis">
        <StaffKpis totals={k} />
        <Kpi label="Formandos (TCC 2)" value={k.formandos} />
        <Kpi
          label="Docentes acima da capacidade"
          value={k.acima_capacidade}
          tone={k.acima_capacidade ? 'late' : undefined}
        />
      </div>
      <div className="dash-grid">
        <Card title="Distribuição de orientandos por docente" wide>
          {data.distribuicao.length ? (
            <ul
              className="capacity"
              aria-label="Orientandos por docente e capacidade de orientação"
            >
              {data.distribuicao.map((row) => {
                const scale = Math.max(row.capacidade || 0, row.orientandos, 1);
                return (
                  <li
                    key={row.id_professor}
                    title={`${row.nome}: ${row.orientandos} de ${row.capacidade ?? 'sem limite'}`}
                  >
                    <span className="hbar-label">{row.nome}</span>
                    <span className="hbar-track" aria-hidden="true">
                      <span
                        className={`hbar-fill ${row.excedida ? 'over' : ''}`}
                        style={{ width: `${(row.orientandos / scale) * 100}%` }}
                      />
                      {row.capacidade != null && (
                        <span
                          className="capacity-mark"
                          style={{ left: `${(row.capacidade / scale) * 100}%` }}
                        />
                      )}
                    </span>
                    <span className="hbar-value">
                      {row.orientandos}
                      {row.capacidade != null ? ` / ${row.capacidade}` : ''}
                      {row.excedida && <span className="status-tag late inline">Acima</span>}
                      {!row.excedida && row.ocupacao === 100 && (
                        <span className="status-tag pend inline">No limite</span>
                      )}
                      {row.capacidade == null && (
                        <small className="cell-note">sem capacidade definida</small>
                      )}
                    </span>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="dash-empty">Nenhum docente vinculado aos cursos no filtro.</p>
          )}
          <p className="dash-legend">
            <span className="capacity-mark legend" aria-hidden="true" /> Capacidade de orientandos
            definida no vínculo do docente com o curso.
          </p>
        </Card>
        <Card title="Situação dos formandos (TCC 2)" wide>
          <Bars
            items={data.formandos}
            label="Formandos por situação da banca"
            empty="Nenhum formando nas turmas do filtro."
          />
        </Card>
        <Card title="Turmas dos cursos coordenados" wide>
          {data.turmas.length ? (
            <ClassTable rows={data.turmas} showTeacher />
          ) : (
            <p className="dash-empty">Nenhuma turma para os filtros selecionados.</p>
          )}
        </Card>
      </div>
    </>
  );
}

/* ------------------------------------------------------------------ filtros (FA01) */

function FilterBar({
  data,
  draft,
  onChange,
  onApply,
  onClear,
  busy,
  coordinator,
}: {
  data: DashboardData;
  draft: Filters;
  onChange: (filters: Filters) => void;
  onApply: (event: FormEvent) => void;
  onClear: () => void;
  busy: boolean;
  coordinator: boolean;
}) {
  const classes = data.opcoes.turmas.filter(
    (item) =>
      (!draft.periodo || item.periodo === draft.periodo) &&
      (!draft.id_curso || String(item.id_curso) === draft.id_curso),
  );
  const set = (key: keyof Filters, value: string) => {
    const next = { ...draft, [key]: value };
    // Turma fora do período ou curso escolhido deixa de valer.
    if (key !== 'id_turma' && next.id_turma) {
      const turma = data.opcoes.turmas.find((item) => String(item.id_turma) === next.id_turma);
      if (
        turma &&
        ((next.periodo && turma.periodo !== next.periodo) ||
          (next.id_curso && String(turma.id_curso) !== next.id_curso))
      )
        next.id_turma = '';
    }
    onChange(next);
  };
  return (
    <form className="dash-filters" onSubmit={onApply} aria-label="Filtros do dashboard">
      <div className="field">
        <label htmlFor="dash-periodo">Período letivo</label>
        <select
          id="dash-periodo"
          value={draft.periodo}
          onChange={(e) => set('periodo', e.target.value)}
          disabled={busy}
        >
          <option value="">Turmas ativas</option>
          {data.opcoes.periodos.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
      </div>
      {coordinator && (
        <div className="field">
          <label htmlFor="dash-curso">Curso</label>
          <select
            id="dash-curso"
            value={draft.id_curso}
            onChange={(e) => set('id_curso', e.target.value)}
            disabled={busy}
          >
            <option value="">Todos os cursos</option>
            {data.opcoes.cursos.map((item) => (
              <option key={item.id_curso} value={item.id_curso}>
                {item.nome}
              </option>
            ))}
          </select>
        </div>
      )}
      <div className="field">
        <label htmlFor="dash-turma">Turma</label>
        <select
          id="dash-turma"
          value={draft.id_turma}
          onChange={(e) => set('id_turma', e.target.value)}
          disabled={busy}
        >
          <option value="">Todas as turmas</option>
          {classes.map((item) => (
            <option key={item.id_turma} value={item.id_turma}>
              {item.codigo} · TCC {item.nivel} · {item.periodo}
            </option>
          ))}
        </select>
      </div>
      {coordinator && (
        <div className="field">
          <label htmlFor="dash-docente">Docente</label>
          <select
            id="dash-docente"
            value={draft.id_docente}
            onChange={(e) => set('id_docente', e.target.value)}
            disabled={busy}
          >
            <option value="">Todos os docentes</option>
            {data.opcoes.docentes.map((item) => (
              <option key={item.id_professor} value={item.id_professor}>
                {item.nome}
              </option>
            ))}
          </select>
        </div>
      )}
      <div className="dash-filter-actions">
        <button type="submit" className="primary" disabled={busy}>
          Aplicar filtros
        </button>
        <button type="button" className="text-button" onClick={onClear} disabled={busy}>
          Limpar
        </button>
      </div>
    </form>
  );
}

/* ------------------------------------------------------------------ página */

const M01 = 'Não foi possível carregar todas as informações do dashboard. Tente novamente.';

export function Dashboard({
  onSessionEnded,
  userName,
  initialNotice,
}: {
  onSessionEnded: (message: string) => void;
  userName?: string;
  initialNotice?: string;
}) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [applied, setApplied] = useState<Filters>(EMPTY_FILTERS);
  const [draft, setDraft] = useState<Filters>(EMPTY_FILTERS);
  const [tab, setTab] = useState<SectionName | null>(initialTab);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState('');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    api
      .request<DashboardData>(`/dashboard${filterQuery(applied)}`, {}, true)
      .then((result) => {
        if (!active) return;
        setData(result.body.data);
        setFailed('');
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ApiError && error.status === 401)
          onSessionEnded('Sua sessão expirou. Entre novamente.');
        // FE01: falha geral não vira painel zerado; os filtros escolhidos continuam valendo.
        else
          setFailed(
            error instanceof ApiError && error.status >= 400 && error.status < 500
              ? failure(error)
              : M01,
          );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [applied, attempt]);

  // Links internos (#/painel?aba=...) trocam a aba sem remontar a página.
  useEffect(() => {
    const change = () => setTab(initialTab());
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, []);

  const sections = useMemo(() => (data ? visibleSections(data.papeis) : []), [data]);
  const counts = useMemo(() => {
    const result: Partial<Record<SectionName, number>> = {};
    data?.alertas.forEach((item) => {
      if (item.tipo !== 'info') result[item.secao] = (result[item.secao] || 0) + 1;
    });
    return result;
  }, [data]);
  const current = tab && sections.includes(tab) ? tab : defaultSection(sections, counts);

  function choose(name: SectionName) {
    setTab(name);
    window.history.replaceState(null, '', `#/painel?aba=${name}`);
  }
  function retry() {
    setFailed('');
    setAttempt((value) => value + 1);
  }
  function apply(event: FormEvent) {
    event.preventDefault();
    setApplied({ ...draft });
    if (JSON.stringify(draft) === JSON.stringify(applied)) retry();
  }

  const firstName = (userName || '').trim().split(/\s+/)[0];
  const missing = data?.indisponiveis || [];
  const filtersVisible = current === 'disciplina' || current === 'coordenacao';
  // FE01: sem resposta do servidor, os números anteriores não são reapresentados como atuais.
  const offline = failed === M01;
  const body = data && current && !offline ? data.secoes[current] : null;

  return (
    <section className="dashboard">
      <div className="page-intro">
        <span className="eyebrow">PAINEL DE ACOMPANHAMENTO</span>
        <h2>{firstName ? `Olá, ${firstName}` : 'Dashboard'}</h2>
        <p>Pendências, prazos e indicadores conforme seus perfis e vínculos acadêmicos.</p>
      </div>
      {initialNotice && <Notice success message={initialNotice} />}
      {(failed || missing.length > 0) && (
        <Notice message={failed || M01}>
          {missing.length > 0 && (
            <span className="dash-missing">
              Componentes indisponíveis: {missing.map((name) => SECTION_LABELS[name]).join(', ')}.
            </span>
          )}
          <button className="text-button" type="button" onClick={retry} disabled={loading}>
            Tentar novamente
          </button>
        </Notice>
      )}
      {loading && !data && (
        <p className="dash-empty" aria-live="polite">
          Carregando dashboard…
        </p>
      )}
      {data && (
        <>
          <section className="dash-card dash-pending" aria-labelledby="dash-pending-title">
            <header>
              <h3 id="dash-pending-title">Pendências e avisos</h3>
              {!offline && <small>{plural(data.alertas.length, 'item', 'itens')}</small>}
            </header>
            {offline ? (
              <p className="dash-empty">Pendências indisponíveis no momento.</p>
            ) : (
              <AlertList alerts={data.alertas} showSection={sections.length > 1} />
            )}
          </section>
          {sections.length > 1 && (
            <div className="dash-tabs" role="tablist" aria-label="Seções do dashboard">
              {sections.map((name, index) => (
                <button
                  key={name}
                  type="button"
                  role="tab"
                  id={`dash-tab-${name}`}
                  aria-selected={current === name}
                  aria-controls="dash-panel"
                  tabIndex={current === name ? 0 : -1}
                  onKeyDown={(event) => {
                    const targets: Record<string, number> = {
                      ArrowLeft: (index + sections.length - 1) % sections.length,
                      ArrowRight: (index + 1) % sections.length,
                      Home: 0,
                      End: sections.length - 1,
                    };
                    const target = targets[event.key];
                    if (target === undefined) return;
                    event.preventDefault();
                    const next = sections[target];
                    choose(next);
                    document.getElementById(`dash-tab-${next}`)?.focus();
                  }}
                  className={current === name ? 'active' : ''}
                  onClick={() => choose(name)}
                >
                  {SECTION_LABELS[name]}
                  {missing.includes(name) ? (
                    <span className="tab-badge late" aria-label="indisponível">
                      !
                    </span>
                  ) : (
                    !offline &&
                    !!counts[name] && (
                      <span
                        className="tab-badge"
                        aria-label={plural(counts[name]!, 'pendência', 'pendências')}
                      >
                        {counts[name]}
                      </span>
                    )
                  )}
                </button>
              ))}
            </div>
          )}
          <div
            id="dash-panel"
            role={sections.length > 1 ? 'tabpanel' : undefined}
            aria-labelledby={sections.length > 1 && current ? `dash-tab-${current}` : undefined}
            className="dash-panel"
            aria-busy={loading}
          >
            {filtersVisible && (
              <FilterBar
                data={data}
                draft={draft}
                onChange={setDraft}
                onApply={apply}
                onClear={() => {
                  setDraft(EMPTY_FILTERS);
                  setApplied(EMPTY_FILTERS);
                }}
                busy={loading}
                coordinator={current === 'coordenacao'}
              />
            )}
            {offline && current && <UnavailableSection name={current} onRetry={retry} />}
            {current && body && !body.disponivel && (
              <UnavailableSection name={current} onRetry={retry} />
            )}
            {current === 'estudante' && body?.disponivel && (
              <StudentSection data={body as StudentData} />
            )}
            {current === 'orientacao' && body?.disponivel && (
              <AdvisingSection data={body as AdvisingData} />
            )}
            {current === 'avaliacao' && body?.disponivel && (
              <EvaluationSection data={body as EvaluationData} />
            )}
            {current === 'disciplina' && body?.disponivel && (
              <DisciplineSection data={body as DisciplineData} />
            )}
            {current === 'coordenacao' && body?.disponivel && (
              <CoordinationSection data={body as CoordinationData} />
            )}
          </div>
          {!offline && <p className="dash-updated">Atualizado em {dateTime(data.gerado_em)}</p>}
        </>
      )}
    </section>
  );
}
