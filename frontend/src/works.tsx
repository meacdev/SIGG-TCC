import { useEffect, useState, type FormEvent } from 'react';
import { api, ApiError } from './api';
import type { Course } from './types';
import type { Enrollment } from './enrollments';
import { Notice } from './components';
import { canAccess, hashParam } from './navigation';
import { ClassOrientations, ClosedLinks, ClosedOrientation, type ClosedLink } from './orientations';
import {
  AcademicField,
  catalog,
  failure,
  fieldProps,
  Pager,
  sessionError,
  type SessionProps,
} from './academic';

interface Orientation {
  id_orientacao: number;
  id_professor: number;
  nome: string;
  papel: string;
  situacao: string;
  data_resposta: string | null;
}
export interface Work {
  id_trabalho_tcc: number;
  titulo: string;
  subtitulo: string | null;
  tema: string;
  modalidade: string;
  tipo_artigo: string | null;
  url: string | null;
  doi: string | null;
  id_curso: number;
  id_matricula: number | null;
  id_etapa: number | null;
  nivel_turma: number | null;
  codigo_turma: string | null;
  versao_manuscrito: number | null;
  palavras_chave: string[];
  estudante: string;
  situacao: string;
  orientacoes: Orientation[];
}
interface Teacher {
  id_professor: number;
  nome: string;
}
const empty = {
  titulo: '',
  subtitulo: '',
  tema: '',
  modalidade: 'monografia',
  tipo_artigo: '',
  url: '',
  doi: '',
  id_curso: '',
  id_matricula: '',
  id_orientador: '',
  id_coorientador: '',
  palavras_chave: '',
};
const MAX_PDF_BYTES = 50 * 1024 * 1024;
function validArticleUrl(value: string) {
  try {
    const url = new URL(value.trim());
    return /^https?:\/\//i.test(value.trim()) && !!url.hostname && !url.username && !url.password;
  } catch {
    return false;
  }
}

export function Works({ onSessionEnded }: SessionProps) {
  const [own, setOwn] = useState<boolean | null>(null),
    [userId, setUserId] = useState(0),
    [work, setWork] = useState<Work | null>(null),
    [list, setList] = useState<Work[]>([]),
    [etag, setEtag] = useState('');
  const [courses, setCourses] = useState<Course[]>([]),
    [enrollments, setEnrollments] = useState<Enrollment[]>([]),
    [teachers, setTeachers] = useState<Teacher[]>([]),
    [values, setValues] = useState(empty);
  const [dirty, setDirty] = useState(false);
  const [manuscript, setManuscript] = useState<File>(),
    [fileKey, setFileKey] = useState(0);
  const [staff, setStaff] = useState(false),
    [closedLinks, setClosedLinks] = useState<ClosedLink[]>([]),
    [closed, setClosed] = useState<ClosedLink | null>(null),
    [requested, setRequested] = useState(() => hashParam('trabalho'));
  const [message, setMessage] = useState(''),
    [success, setSuccess] = useState(''),
    [errors, setErrors] = useState<Record<string, string>>({}),
    [busy, setBusy] = useState(false),
    [attempt, setAttempt] = useState(0),
    [page, setPage] = useState(1),
    [pages, setPages] = useState(1);
  function error(e: unknown) {
    setMessage(failure(e));
    sessionError(e, onSessionEnded);
    if (e instanceof ApiError) setErrors(e.fields);
  }
  function apply(item: Work | null, version: string, keepFile = false) {
    setDirty(false);
    if (!keepFile) {
      setManuscript(undefined);
      setFileKey((key) => key + 1);
    }
    setWork(item);
    setEtag(version);
    if (item)
      setValues({
        titulo: item.titulo,
        subtitulo: item.subtitulo || '',
        tema: item.tema || '',
        modalidade: item.modalidade,
        tipo_artigo: item.tipo_artigo || '',
        url: item.url || '',
        doi: item.doi || '',
        id_curso: String(item.id_curso),
        id_matricula: item.id_matricula ? String(item.id_matricula) : '',
        id_orientador: String(
          item.orientacoes.find((o) => o.papel === 'orientador')?.id_professor || '',
        ),
        id_coorientador: String(
          item.orientacoes.find((o) => o.papel === 'coorientador')?.id_professor || '',
        ),
        palavras_chave: item.palavras_chave.join(', '),
      });
  }
  useEffect(() => {
    let active = true;
    setBusy(true);
    (async () => {
      const profile = (await api.profile()).body.data;
      if (!active) return;
      setOwn(!!profile.estudante);
      setUserId(profile.id_usuario);
      if (profile.estudante) {
        const [courses, members, teachers, current] = await Promise.all([
          api.courses(),
          catalog<Enrollment>('/minhas-matriculas'),
          catalog<Teacher>('/professores-orientacao'),
          api.request<Work | null>('/meu-trabalho', {}, true),
        ]);
        if (!active) return;
        setCourses(courses);
        // RN: the student attends a single active class, linked to the work automatically.
        const enrolled = members.find((m) => m.turma_ativa);
        setEnrollments(enrolled ? [enrolled] : []);
        setTeachers(teachers);
        setValues({ ...empty, id_curso: String(profile.estudante.id_curso) });
        apply(current.body.data, current.etag || '');
        if (enrolled)
          setValues((previous) => ({ ...previous, id_matricula: String(enrolled.id_matricula) }));
      } else {
        setStaff(canAccess('turmas', profile));
        const [r, ended] = await Promise.all([
          api.request<Work[]>(`/orientacoes?page=${page}&per_page=20`, {}, true),
          api.request<ClosedLink[]>('/orientacoes/encerradas', {}, true),
        ]);
        if (active) {
          setList(r.body.data);
          setPages(r.body.meta?.pages || 1);
          setClosedLinks(ended.body.data);
          // O link do convite abre o trabalho ou, depois da troca, o aviso de encerramento.
          if (requested) {
            setRequested(null);
            await open(Number(requested));
          }
        }
      }
    })()
      .catch((e) => {
        if (active) error(e);
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [attempt, page]);
  async function save(event: FormEvent) {
    event.preventDefault();
    setMessage('');
    setSuccess('');
    const invalid: Record<string, string> = {};
    for (const key of ['titulo', 'tema', 'id_orientador'] as const)
      if (!values[key].trim()) invalid[key] = 'Obrigatório.';
    if (!values.id_matricula) invalid.id_matricula = 'Você precisa estar matriculado em uma turma.';
    if (values.id_coorientador && values.id_coorientador === values.id_orientador)
      invalid.id_coorientador = 'Orientador e coorientador devem ser pessoas distintas.';
    if (
      manuscript &&
      (manuscript.size > MAX_PDF_BYTES || !manuscript.name.toLowerCase().endsWith('.pdf'))
    )
      invalid.manuscrito = 'Selecione um PDF de até 50 MB.';
    if (values.modalidade === 'artigo') {
      if (!values.tipo_artigo)
        invalid.tipo_artigo = 'Informe se o artigo é Publicado ou A Submeter.';
      if (values.tipo_artigo === 'publicado') {
        if (!values.url.trim()) invalid.url = 'Obrigatório para artigo publicado.';
        else if (!validArticleUrl(values.url))
          invalid.url = 'Informe uma URL HTTP ou HTTPS válida.';
        if (!values.doi.trim()) invalid.doi = 'Obrigatório para artigo publicado.';
        else if (!/^10\.[0-9]{4,9}\/\S+$/.test(values.doi.trim()))
          invalid.doi = 'Informe um DOI válido, no formato 10.xxxx/identificador.';
      }
    }
    const keywords = values.palavras_chave
      .split(',')
      .map((word) => word.trim())
      .filter(Boolean);
    if (keywords.length > 10 || keywords.some((word) => word.length > 100))
      invalid.palavras_chave = 'Informe até 10 palavras-chave de até 100 caracteres cada.';
    setErrors(invalid);
    if (Object.keys(invalid).length) {
      setMessage(Object.values(invalid)[0]);
      document.getElementById(Object.keys(invalid)[0])?.focus();
      return;
    }
    // Nothing changed since the last save: skip the request (and the advisors' notices).
    if (work && !dirty && !manuscript && String(work.id_matricula) === values.id_matricula) {
      setSuccess('Nenhuma alteração para salvar.');
      return;
    }
    setBusy(true);
    try {
      const r = await api.request<Work>(
        '/meu-trabalho',
        {
          method: 'PUT',
          headers: work ? { 'If-Match': etag } : {},
          body: JSON.stringify({
            ...values,
            id_curso: Number(values.id_curso),
            id_matricula: Number(values.id_matricula),
            id_orientador: Number(values.id_orientador),
            id_coorientador: values.id_coorientador ? Number(values.id_coorientador) : null,
            palavras_chave: keywords,
          }),
        },
        true,
      );
      const stage = r.body.data.id_etapa;
      if (manuscript && stage) {
        try {
          const data = new FormData();
          data.set('arquivo', manuscript);
          await api.request(`/etapas/${stage}/manuscritos`, { method: 'POST', body: data }, true);
          const updated = await api.request<Work>('/meu-trabalho', {}, true);
          apply(updated.body.data, updated.etag || '');
        } catch (e) {
          // The work itself was saved; keep the chosen file so only the upload is retried.
          apply(r.body.data, r.etag || '', true);
          setDirty(true);
          error(e);
          setMessage(`Trabalho salvo, mas o manuscrito não foi enviado. ${failure(e)}`);
          return;
        }
      } else apply(r.body.data, r.etag || '');
      setSuccess('Trabalho registrado com sucesso!');
    } catch (e) {
      error(e);
    } finally {
      setBusy(false);
    }
  }
  /** RF05: quem foi substituído vê a tela de aviso, inclusive se o convite já estava aberto. */
  async function teacherError(e: unknown, workId: number) {
    if (!(e instanceof ApiError) || e.code !== 'ORIENTACAO_ENCERRADA') {
      error(e);
      return;
    }
    try {
      const ended = await api.request<ClosedLink[]>('/orientacoes/encerradas', {}, true);
      const link = ended.body.data.find((item) => item.id_trabalho_tcc === workId);
      setClosedLinks(ended.body.data);
      if (link) {
        setWork(null);
        setClosed(link);
      } else error(e);
    } catch (failed) {
      error(failed);
    }
  }
  async function open(id: number) {
    setMessage('');
    setSuccess('');
    setBusy(true);
    try {
      const r = await api.request<Work>(`/orientacoes/${id}`, {}, true);
      apply(r.body.data, r.etag || '');
    } catch (e) {
      await teacherError(e, id);
    } finally {
      setBusy(false);
    }
  }
  async function respond(id: number, decision: string) {
    setMessage('');
    setBusy(true);
    try {
      const r = await api.request<Work>(
        `/orientacoes/${id}/resposta`,
        {
          method: 'POST',
          headers: { 'If-Match': etag },
          body: JSON.stringify({ decisao: decision }),
        },
        true,
      );
      apply(r.body.data, r.etag || '');
      setSuccess('Resposta de orientação registrada.');
    } catch (e) {
      await teacherError(e, work?.id_trabalho_tcc ?? 0);
    } finally {
      setBusy(false);
    }
  }
  function reload() {
    if (dirty && !window.confirm('Descartar as alterações do trabalho e recarregar?')) return;
    setMessage('');
    setAttempt((previous) => previous + 1);
  }
  const membership = enrollments.find((m) => String(m.id_matricula) === values.id_matricula);
  function input(key: keyof typeof empty, label: string, maxLength = 500, type = 'text') {
    return (
      <AcademicField key={key} name={key} label={label} error={errors[key]}>
        <input
          {...fieldProps(key, errors)}
          type={type}
          value={values[key]}
          onChange={(e) => setValues({ ...values, [key]: e.target.value })}
          maxLength={maxLength}
          disabled={busy}
        />
      </AcademicField>
    );
  }
  function teacherSelect(key: 'id_orientador' | 'id_coorientador', label: string, role: string) {
    const assigned = work?.orientacoes.find((orientation) => orientation.papel === role);
    // The same teacher cannot be both advisor and co-advisor.
    const other = key === 'id_orientador' ? 'id_coorientador' : 'id_orientador';
    if (assigned) {
      return (
        <AcademicField name={key} label={label} error={errors[key]}>
          <input {...fieldProps(key, errors)} value={assigned.nome} readOnly />
        </AcademicField>
      );
    }
    return (
      <AcademicField name={key} label={label} error={errors[key]}>
        <select
          id={key}
          aria-invalid={!!errors[key]}
          value={values[key]}
          onChange={(e) => setValues({ ...values, [key]: e.target.value })}
          disabled={busy}
        >
          <option value="" disabled={role === 'orientador'}>
            {role === 'orientador' ? 'Selecione docente ativo' : 'Nenhum'}
          </option>
          {teachers
            .filter((t) => String(t.id_professor) !== values[other])
            .map((t) => (
              <option key={t.id_professor} value={t.id_professor}>
                {t.nome}
              </option>
            ))}
        </select>
      </AcademicField>
    );
  }
  return (
    <section>
      <div className="page-intro">
        <h1>{own ? 'Meu trabalho' : 'Trabalhos'}</h1>
        <p>
          {own
            ? 'Registre seu TCC e acompanhe os vínculos de orientação.'
            : 'Consulte os trabalhos para os quais você foi indicado e responda ao vínculo.'}
        </p>
      </div>
      {message && (
        <Notice message={message}>
          <button className="text-button" onClick={reload}>
            Recarregar dados
          </button>
        </Notice>
      )}
      {success && <Notice success message={success} />}
      {own === null && <p aria-live="polite">Carregando trabalhos…</p>}
      {own && (
        <form
          className="academic-box"
          aria-label="Dados do trabalho"
          onSubmit={save}
          onChange={() => setDirty(true)}
          noValidate
        >
          <h2>Dados do TCC</h2>
          <div className="academic-grid">
            {input('titulo', 'Título do trabalho')}
            {input('subtitulo', 'Subtítulo (opcional)')}
            <AcademicField name="id_curso" label="Curso do estudante">
              <select id="id_curso" value={values.id_curso} disabled>
                {courses.map((c) => (
                  <option key={c.id_curso} value={c.id_curso}>
                    {c.nome_curso}
                  </option>
                ))}
              </select>
            </AcademicField>
            <AcademicField name="id_matricula" label="Turma vinculada" error={errors.id_matricula}>
              <input
                {...fieldProps('id_matricula', errors)}
                value={
                  membership
                    ? `${membership.codigo_turma} · ${membership.periodo_letivo}`
                    : 'Nenhuma matrícula ativa'
                }
                readOnly
              />
            </AcademicField>
            <AcademicField name="nivel-trabalho" label="Nível da disciplina">
              <input
                id="nivel-trabalho"
                value={membership ? `TCC ${membership.nivel_turma}` : 'Aguardando matrícula válida'}
                readOnly
              />
            </AcademicField>
            {input('tema', 'Área de interesse / Tema', 5000)}
            <AcademicField name="modalidade" label="Modalidade do trabalho">
              <select
                id="modalidade"
                value={values.modalidade}
                onChange={(e) =>
                  setValues({
                    ...values,
                    modalidade: e.target.value,
                  })
                }
                disabled={busy}
              >
                <option value="monografia">Monografia</option>
                <option value="artigo">Artigo</option>
              </select>
            </AcademicField>
            {values.modalidade === 'artigo' && (
              <AcademicField name="tipo_artigo" label="Tipo de artigo" error={errors.tipo_artigo}>
                <select
                  {...fieldProps('tipo_artigo', errors)}
                  value={values.tipo_artigo}
                  onChange={(e) => setValues({ ...values, tipo_artigo: e.target.value })}
                  disabled={busy}
                  required
                >
                  <option value="" disabled>
                    Selecione
                  </option>
                  <option value="publicado">Publicado</option>
                  <option value="a_submeter">A Submeter</option>
                </select>
              </AcademicField>
            )}
            {values.modalidade === 'artigo' && values.tipo_artigo === 'publicado' && (
              <>
                {input('url', 'Link/URL do artigo', 2048, 'url')}
                {input('doi', 'DOI do artigo', 255)}
              </>
            )}
            {teacherSelect('id_orientador', 'Orientador', 'orientador')}
            {teacherSelect('id_coorientador', 'Coorientador (opcional)', 'coorientador')}
            {input(
              'palavras_chave',
              'Palavras-chave (opcional, até 10 termos separados por vírgula)',
              1100,
            )}
            <AcademicField
              name="manuscrito"
              label="Manuscrito para a banca (PDF de até 50 MB)"
              error={errors.manuscrito}
            >
              <input
                {...fieldProps('manuscrito', errors)}
                key={fileKey}
                type="file"
                accept="application/pdf,.pdf"
                disabled={busy}
                onChange={(e) => setManuscript(e.target.files?.[0])}
              />
            </AcademicField>
          </div>
          {work?.versao_manuscrito && (
            <p className="academic-hint">
              Manuscrito enviado: versão {work.versao_manuscrito}. Selecione um novo PDF apenas para
              substituí-lo.
            </p>
          )}
          {!enrollments.length && (
            <p className="academic-hint">
              Não há matrícula em turma ativa. Regularize seu vínculo em{' '}
              <a href="#/matriculas">Matrículas</a> ou com o professor; o nível não pode ser
              digitado manualmente.
            </p>
          )}
          <p className="academic-hint">
            O curso vem do seu cadastro e o nível vem da turma. O docente receberá uma notificação e
            deverá responder ao vínculo.
          </p>
          <div className="academic-actions">
            <button className="primary" disabled={busy}>
              {busy ? 'Salvando…' : 'Salvar trabalho'}
            </button>
            {work && (
              <button type="button" className="secondary" onClick={reload} disabled={busy}>
                Recarregar trabalho e vínculos
              </button>
            )}
          </div>
        </form>
      )}
      {closed && (
        <ClosedOrientation
          link={closed}
          onBack={() => {
            setClosed(null);
            setAttempt(attempt + 1);
          }}
        />
      )}
      {own === false && !work && !closed && (
        <>
          <div className="academic-list">
            {list.map((w) => (
              <article className="academic-box" key={w.id_trabalho_tcc}>
                <h2>{w.titulo}</h2>
                <p>{w.estudante}</p>
                <button className="secondary" onClick={() => open(w.id_trabalho_tcc)}>
                  Abrir {w.titulo}
                </button>
              </article>
            ))}
          </div>
          {!list.length && !busy && <p className="academic-empty">Nenhum trabalho vinculado.</p>}
          <Pager page={page} pages={pages} onChange={setPage} />
          <ClosedLinks links={closedLinks} onOpen={setClosed} />
          {staff && <ClassOrientations onSessionEnded={onSessionEnded} />}
        </>
      )}
      {work && (
        <div className="academic-box">
          <h2>Vínculos de orientação</h2>
          {!own && (
            <>
              <h3>{work.titulo}</h3>
              <p>
                {work.estudante} · {work.codigo_turma || 'Turma não informada'}
              </p>
              <p className="academic-summary">{work.tema}</p>
            </>
          )}
          {work.orientacoes.map((o) => (
            <article key={o.id_orientacao}>
              <h3>
                {o.nome} · {o.papel}
              </h3>
              <p>
                Situação: {o.situacao}
                {o.data_resposta ? ` · ${new Date(o.data_resposta).toLocaleString('pt-BR')}` : ''}
              </p>
              {!own && o.id_professor === userId && o.situacao === 'pendente' && (
                <div className="academic-actions">
                  <button
                    className="primary"
                    disabled={busy}
                    onClick={() => respond(o.id_orientacao, 'aceito')}
                  >
                    Aceitar orientação
                  </button>
                  <button
                    className="secondary"
                    disabled={busy}
                    onClick={() => respond(o.id_orientacao, 'recusado')}
                  >
                    Recusar orientação
                  </button>
                </div>
              )}
            </article>
          ))}
          {!own && (
            <button
              className="text-button"
              onClick={() => {
                setWork(null);
                setAttempt(attempt + 1);
              }}
            >
              Voltar aos trabalhos
            </button>
          )}
        </div>
      )}
    </section>
  );
}
