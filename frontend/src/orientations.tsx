import { useEffect, useState, type FormEvent } from 'react';
import { api, ApiError } from './api';
import { Icon, Notice } from './components';
import './corrections.css';
import type { ClassItem } from './classes';
import { hashParam } from './navigation';
import {
  AcademicField,
  catalog,
  failure,
  fieldProps,
  Pager,
  sessionError,
  type SessionProps,
} from './academic';

/** RF05 · vínculo encerrado, na visão do professor que foi substituído. */
export interface ClosedLink {
  id_orientacao: number;
  id_trabalho_tcc: number;
  titulo: string;
  estudante: string;
  papel: string;
  situacao: string;
  data_encerramento: string;
  substituido: boolean;
}
interface CurrentLink {
  id_orientacao: number;
  id_professor: number;
  nome: string;
  papel: string;
  situacao: string;
}
interface ClassWork {
  id_trabalho_tcc: number;
  titulo: string;
  estudante: string;
  codigo_turma: string | null;
  orientacoes: CurrentLink[];
  historico: {
    id_orientacao: number;
    nome: string;
    papel: string;
    situacao: string;
    data_encerramento: string;
    justificativa: string;
    responsavel: string | null;
  }[];
}
interface Teacher {
  id_professor: number;
  nome: string;
}

const day = (value: string) =>
  new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeZone: 'America/Manaus' }).format(
    new Date(value),
  );
const ACCEPTANCE: Record<string, [string, string]> = {
  pendente: ['Convite pendente', 'pend'],
  aceito: ['Aceito', 'ok'],
  recusado: ['Recusado', 'late'],
};

export const closedTitle = (link: ClosedLink) =>
  link.substituido ? `O estudante mudou de ${link.papel}` : 'Vínculo de orientação encerrado';

/** Tela exibida no lugar do convite: não há ação possível depois da troca. */
export function ClosedOrientation({ link, onBack }: { link: ClosedLink; onBack: () => void }) {
  return (
    <section className="academic-box" aria-labelledby="vinculo-encerrado">
      <h2 id="vinculo-encerrado">{closedTitle(link)}</h2>
      <div className="inline-status late" role="status">
        <Icon name="close" size={18} />
        <div>
          <strong>
            {link.situacao === 'pendente'
              ? 'Este convite não pode mais ser aceito.'
              : 'Você não acompanha mais este trabalho.'}
          </strong>
          <p>
            {link.substituido
              ? `${link.estudante} agora tem outro docente como ${link.papel}.`
              : `O professor da disciplina encerrou seu vínculo como ${link.papel} de ${link.estudante}.`}{' '}
            A mudança foi registrada em {day(link.data_encerramento)}.
          </p>
        </div>
      </div>
      <h3 className="closed-work">{link.titulo}</h3>
      <p className="academic-hint">Em caso de dúvida, procure o professor da disciplina.</p>
      <div className="academic-actions">
        <button className="secondary" onClick={onBack}>
          Voltar aos trabalhos
        </button>
      </div>
    </section>
  );
}

export function ClosedLinks({
  links,
  onOpen,
}: {
  links: ClosedLink[];
  onOpen: (link: ClosedLink) => void;
}) {
  if (!links.length) return null;
  return (
    <section className="academic-box" aria-labelledby="vinculos-encerrados">
      <h2 id="vinculos-encerrados">Vínculos encerrados</h2>
      <div className="academic-table-wrap">
        <table className="academic-table correction-history">
          <caption className="sr-only">Trabalhos em que seu vínculo foi encerrado</caption>
          <thead>
            <tr>
              <th scope="col">Trabalho</th>
              <th scope="col">Motivo</th>
              <th scope="col">Data</th>
              <th scope="col">
                <span className="sr-only">Ação</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {links.map((link) => (
              <tr key={link.id_orientacao}>
                <td>
                  {link.titulo}
                  <small className="cell-note">{link.estudante}</small>
                </td>
                <td>{closedTitle(link)}</td>
                <td>{day(link.data_encerramento)}</td>
                <td>
                  <button
                    className="text-button"
                    onClick={() => onOpen(link)}
                    aria-label={`Ver aviso de ${link.titulo}`}
                  >
                    Ver aviso
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** RF05 · painel do professor da disciplina para trocar ou desvincular orientador. */
export function ClassOrientations({ onSessionEnded }: SessionProps) {
  const [classes, setClasses] = useState<ClassItem[]>([]);
  const [classId, setClassId] = useState(() => hashParam('turma') ?? '');
  const [works, setWorks] = useState<ClassWork[] | null>(null);
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(1);
  const [attempt, setAttempt] = useState(0);
  const [message, setMessage] = useState('');
  const [success, setSuccess] = useState('');
  const [editing, setEditing] = useState<{ work: ClassWork; role: string; etag: string } | null>(
    null,
  );
  function error(e: unknown) {
    setMessage(failure(e));
    sessionError(e, onSessionEnded);
  }
  useEffect(() => {
    let active = true;
    catalog<ClassItem>('/turmas?ativa_turma=true')
      .then((items) => {
        if (active) setClasses(items);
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
    if (!classId) return;
    api
      .request<ClassWork[]>(`/turmas/${classId}/orientacoes?page=${page}&per_page=20`, {}, true)
      .then((r) => {
        if (!active) return;
        setWorks(r.body.data);
        setPages(r.body.meta?.pages || 1);
      })
      .catch((e) => {
        if (active) error(e);
      });
    return () => {
      active = false;
    };
  }, [classId, page, attempt]);
  async function edit(work: ClassWork, role: string) {
    setMessage('');
    setSuccess('');
    try {
      const r = await api.request<ClassWork>(
        `/turmas/${classId}/orientacoes/${work.id_trabalho_tcc}`,
        {},
        true,
      );
      setEditing({ work: r.body.data, role, etag: r.etag || '' });
    } catch (e) {
      error(e);
    }
  }
  return (
    <section className="academic-box" aria-labelledby="orientacoes-turma">
      <h2 id="orientacoes-turma">Orientações da turma</h2>
      <p className="academic-hint">
        Troque ou desvincule o orientador de um trabalho quando necessário. A justificativa fica
        registrada no histórico.
      </p>
      {message && <Notice message={message} />}
      {success && <Notice success message={success} />}
      <div className="field">
        <label htmlFor="turma-orientacoes">Turma das orientações</label>
        <select
          id="turma-orientacoes"
          value={classId}
          onChange={(e) => {
            setClassId(e.target.value);
            setWorks(null);
            setPage(1);
            setEditing(null);
            setMessage('');
            setSuccess('');
          }}
        >
          <option value="">Selecione uma turma ativa</option>
          {classes.map((c) => (
            <option key={c.id_turma} value={c.id_turma}>
              {c.codigo_turma} · {c.periodo_letivo} · TCC {c.nivel_turma}
            </option>
          ))}
        </select>
      </div>
      {editing && (
        <ChangeForm
          key={`${editing.work.id_trabalho_tcc}-${editing.role}`}
          {...editing}
          classId={classId}
          onCancel={() => setEditing(null)}
          onChanged={(notice) => {
            setEditing(null);
            setSuccess(notice);
            setAttempt((value) => value + 1);
          }}
          onSessionEnded={onSessionEnded}
        />
      )}
      {classId && !works && !message && <p role="status">Carregando orientações…</p>}
      {works && !works.length && (
        <p className="academic-empty">Nenhum trabalho em andamento nesta turma.</p>
      )}
      {works?.map((work) => (
        <article className="class-work" key={work.id_trabalho_tcc}>
          <h3>{work.titulo}</h3>
          <p className="academic-hint">{work.estudante}</p>
          {!work.orientacoes.length && (
            <p className="academic-hint">
              Sem docente vinculado. O estudante pode indicar outro em Trabalhos.
            </p>
          )}
          {work.orientacoes.map((link) => {
            const [label, tone] = ACCEPTANCE[link.situacao] ?? [link.situacao, 'neutral'];
            return (
              <div className="class-link" key={link.id_orientacao}>
                <div>
                  <strong>{link.nome}</strong> · {link.papel}
                  <span className={`status-tag inline ${tone}`}>{label}</span>
                </div>
                <button
                  className="secondary"
                  aria-label={`Alterar ${link.papel} de ${work.titulo}`}
                  onClick={() => edit(work, link.papel)}
                >
                  Alterar {link.papel}
                </button>
              </div>
            );
          })}
          {work.historico.length > 0 && (
            <details>
              <summary>Histórico de mudanças ({work.historico.length})</summary>
              <ul className="change-history">
                {work.historico.map((item) => (
                  <li key={item.id_orientacao}>
                    <strong>
                      {item.nome} · {item.papel}
                    </strong>
                    <span className="academic-summary">{item.justificativa}</span>
                    <small className="cell-note">
                      Encerrado em {day(item.data_encerramento)}
                      {item.responsavel && ` por ${item.responsavel}`}
                    </small>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </article>
      ))}
      {classId && works && <Pager page={page} pages={pages} onChange={setPage} />}
    </section>
  );
}

function ChangeForm({
  work,
  role,
  etag,
  classId,
  onCancel,
  onChanged,
  onSessionEnded,
}: SessionProps & {
  work: ClassWork;
  role: string;
  etag: string;
  classId: string;
  onCancel: () => void;
  onChanged: (message: string) => void;
}) {
  const [teachers, setTeachers] = useState<Teacher[]>([]);
  const [teacher, setTeacher] = useState('');
  const [reason, setReason] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const current = work.orientacoes.find((link) => link.papel === role);
  function error(e: unknown) {
    setMessage(failure(e));
    if (e instanceof ApiError) setErrors(e.fields);
    sessionError(e, onSessionEnded);
  }
  useEffect(() => {
    let active = true;
    document.getElementById('troca-orientacao')?.scrollIntoView({ block: 'nearest' });
    catalog<Teacher>('/professores-orientacao')
      .then((items) => {
        if (active) setTeachers(items);
      })
      .catch((e) => {
        if (active) error(e);
      });
    return () => {
      active = false;
    };
  }, []);
  async function submit(event: FormEvent) {
    event.preventDefault();
    const invalid: Record<string, string> = {};
    if (!teacher) invalid.id_professor = 'Selecione o substituto ou a opção de desvincular.';
    if (!reason.trim()) invalid.justificativa = 'Informe o motivo da substituição.';
    setErrors(invalid);
    if (Object.keys(invalid).length) {
      setMessage(Object.values(invalid)[0]);
      return;
    }
    setMessage('');
    setBusy(true);
    try {
      const r = await api.request<ClassWork>(
        `/turmas/${classId}/orientacoes/${work.id_trabalho_tcc}/troca`,
        {
          method: 'POST',
          headers: { 'If-Match': etag },
          body: JSON.stringify({
            papel: role,
            id_professor: teacher === 'desvincular' ? null : Number(teacher),
            justificativa: reason.trim(),
          }),
        },
        true,
      );
      onChanged(r.body.message || 'Mudança registrada.');
    } catch (e) {
      error(e);
    } finally {
      setBusy(false);
    }
  }
  const linked = new Set(work.orientacoes.map((link) => link.id_professor));
  return (
    <form
      id="troca-orientacao"
      className="document-box"
      aria-label={`Alterar ${role}`}
      onSubmit={submit}
      noValidate
    >
      <h3>
        Alterar {role} de {work.estudante}
      </h3>
      <p className="academic-hint">
        Docente atual: {current?.nome}. Após a mudança, o docente será avisado e não poderá mais
        responder ao convite.
      </p>
      {message && <Notice message={message} />}
      <AcademicField name="id_professor" label="Novo docente" error={errors.id_professor}>
        <select
          {...fieldProps('id_professor', errors)}
          value={teacher}
          onChange={(e) => setTeacher(e.target.value)}
          disabled={busy}
          required
        >
          <option value="" disabled>
            Selecione
          </option>
          <option value="desvincular">Apenas desvincular, sem substituto</option>
          {teachers
            .filter((item) => !linked.has(item.id_professor))
            .map((item) => (
              <option key={item.id_professor} value={item.id_professor}>
                {item.nome}
              </option>
            ))}
        </select>
      </AcademicField>
      <AcademicField
        name="justificativa"
        label="Motivo/Justificativa da Substituição"
        error={errors.justificativa}
      >
        <textarea
          {...fieldProps('justificativa', errors)}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          maxLength={2000}
          disabled={busy}
          required
        />
      </AcademicField>
      <div className="academic-actions">
        <button className="primary" disabled={busy}>
          {busy ? 'Registrando…' : 'Registrar mudança'}
        </button>
        <button type="button" className="secondary" onClick={onCancel} disabled={busy}>
          Cancelar
        </button>
      </div>
    </form>
  );
}
