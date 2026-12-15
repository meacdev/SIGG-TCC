import { useEffect, useState } from 'react';
import { api } from './api';
import { failure, sessionError, type SessionProps } from './academic';
import { Notice } from './components';
import { download } from './documents';

interface Catalog {
  relatorios: { tipo: string; titulo: string; descricao: string }[];
  opcoes: {
    periodos: string[];
    cursos: { id_curso: number; nome: string }[];
    docentes: { id_professor: number; nome: string }[];
  };
}
interface Report {
  titulo: string;
  descricao: string;
  colunas: { rotulo: string; numerico: boolean }[];
  linhas: (string | number)[][];
}
const empty = { periodo: '', id_curso: '', id_docente: '' };

/** Monta o endereço do relatório só com os filtros preenchidos (RF18). */
export function reportPath(kind: string, filters: typeof empty, format?: 'csv' | 'pdf') {
  const query = new URLSearchParams(
    Object.entries({ ...filters, formato: format ?? '' }).filter(([, value]) => value),
  ).toString();
  return `/relatorios/${kind}${query ? `?${query}` : ''}`;
}

export function Reports({ onSessionEnded }: SessionProps) {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [kind, setKind] = useState('');
  const [filters, setFilters] = useState(empty);
  const [report, setReport] = useState<Report | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  function error(e: unknown) {
    setMessage(failure(e));
    sessionError(e, onSessionEnded);
  }
  useEffect(() => {
    let active = true;
    api
      .request<Catalog>('/relatorios', {}, true)
      .then((r) => {
        if (!active) return;
        setCatalog(r.body.data);
        setKind(r.body.data.relatorios[0].tipo);
      })
      .catch((e) => {
        if (active) error(e);
      });
    return () => {
      active = false;
    };
  }, []);
  useEffect(() => {
    let active = true;
    if (!kind) return;
    setReport(null);
    setMessage('');
    api
      .request<Report>(reportPath(kind, filters), {}, true)
      .then((r) => {
        if (active) setReport(r.body.data);
      })
      .catch((e) => {
        if (active) error(e);
      });
    return () => {
      active = false;
    };
  }, [kind, filters]);
  async function save(format: 'csv' | 'pdf') {
    setBusy(true);
    setMessage('');
    try {
      await download(reportPath(kind, filters, format), `${kind}.${format}`);
    } catch (e) {
      error(e);
    } finally {
      setBusy(false);
    }
  }
  function filter(
    key: keyof typeof empty,
    label: string,
    all: string,
    options: { value: string; label: string }[],
  ) {
    return (
      <div className="field">
        <label htmlFor={`filtro-${key}`}>{label}</label>
        <select
          id={`filtro-${key}`}
          value={filters[key]}
          onChange={(e) => setFilters({ ...filters, [key]: e.target.value })}
        >
          <option value="">{all}</option>
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      </div>
    );
  }
  return (
    <section>
      <div className="page-intro">
        <span className="eyebrow">GESTÃO DA DISCIPLINA</span>
        <h1>Relatórios</h1>
        <p>Consulte os dados das suas turmas e exporte em PDF ou CSV (Excel).</p>
      </div>
      {message && <Notice message={message} />}
      {!catalog && !message && <p role="status">Carregando relatórios…</p>}
      {catalog && (
        <>
          <div className="academic-grid">
            <div className="field">
              <label htmlFor="tipo-relatorio">Relatório</label>
              <select id="tipo-relatorio" value={kind} onChange={(e) => setKind(e.target.value)}>
                {catalog.relatorios.map((item) => (
                  <option key={item.tipo} value={item.tipo}>
                    {item.titulo}
                  </option>
                ))}
              </select>
            </div>
            {filter(
              'periodo',
              'Período letivo',
              'Todos os períodos',
              catalog.opcoes.periodos.map((value) => ({ value, label: value })),
            )}
            {filter(
              'id_curso',
              'Curso',
              'Todos os cursos',
              catalog.opcoes.cursos.map((c) => ({ value: String(c.id_curso), label: c.nome })),
            )}
            {filter(
              'id_docente',
              'Professor',
              'Todos os professores',
              catalog.opcoes.docentes.map((d) => ({
                value: String(d.id_professor),
                label: d.nome,
              })),
            )}
          </div>
          {!report && !message && <p role="status">Gerando relatório…</p>}
          {report && (
            <section className="academic-box" aria-labelledby="titulo-relatorio">
              <h2 id="titulo-relatorio">{report.titulo}</h2>
              <p className="academic-hint">{report.descricao}</p>
              {report.linhas.length ? (
                <div
                  className="academic-table-wrap"
                  tabIndex={0}
                  role="region"
                  aria-label="Dados do relatório"
                >
                  <table className="academic-table report-table">
                    <caption className="sr-only">{report.titulo}</caption>
                    <thead>
                      <tr>
                        {report.colunas.map((c) => (
                          <th key={c.rotulo} scope="col" className={c.numerico ? 'number' : ''}>
                            {c.rotulo}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {report.linhas.map((line, index) => (
                        <tr key={index}>
                          {line.map((value, column) => (
                            <td
                              key={column}
                              className={report.colunas[column].numerico ? 'number' : ''}
                            >
                              {value}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="academic-empty">Nenhum registro para os filtros selecionados.</p>
              )}
              <div className="academic-actions">
                <button className="primary" disabled={busy} onClick={() => void save('pdf')}>
                  Exportar PDF
                </button>
                <button className="secondary" disabled={busy} onClick={() => void save('csv')}>
                  Exportar CSV
                </button>
                <span className="academic-hint">{report.linhas.length} registro(s)</span>
              </div>
            </section>
          )}
        </>
      )}
    </section>
  );
}
