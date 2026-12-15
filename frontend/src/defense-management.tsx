import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api, ApiError } from './api';
import { hashParam } from './navigation';
import { Notice } from './components';
import { dateTime, failure } from './defenses';

type ClassOption = { id_turma: number; codigo_turma: string; periodo_letivo: string };
type Work = {
  id: number;
  titulo: string;
  orientador: number | null;
  nome_orientador: string | null;
  estudante: string;
  nivel: number;
  tempo_apresentacao: number | null;
  manuscrito: boolean;
  banca: number | null;
  pendencias: string[];
};
type Person = {
  id: number;
  nome: string;
  email?: string;
  tipo: string;
  titulacao: string;
  instituicao: string | null;
};
type Booking = {
  id: number;
  titulo: string;
  etapa: number;
  inicio: string;
  fim: string;
  modalidade: string;
  local: string;
  url: string | null;
  situacao: string;
  membros: { id: number; papel: string; nome: string }[];
};
type Scheduling = { trabalhos: Work[]; bancas: Booking[] };
const blankBooking = () => ({
  etapa: '',
  inicio: '',
  fim: '',
  modalidade: 'presencial',
  local: '',
  url: '',
  titulares: [] as number[],
  suplentes: [] as number[],
});
const examinerLabel = (p: Person) =>
  [p.nome, p.titulacao, p.email, p.instituicao].filter(Boolean).join(' · ');
const dateInput = (value: string) =>
  new Date(new Date(value).getTime() - 4 * 3600000).toISOString().slice(0, 16);

export function DefenseManagement({
  onSessionEnded,
}: {
  onSessionEnded: (message: string) => void;
}) {
  const [classes, setClasses] = useState<ClassOption[]>([]);
  const [classId, setClassId] = useState(() => hashParam('turma') ?? '');
  const [schedule, setSchedule] = useState<Scheduling>({ trabalhos: [], bancas: [] });
  const [people, setPeople] = useState<Person[]>([]);
  const [known, setKnown] = useState<Record<number, string>>({});
  const [search, setSearch] = useState('');
  const [entry, setEntry] = useState('');
  const [pick, setPick] = useState('');
  const [bookingId, setBookingId] = useState<number>();
  const [bookingVersion, setBookingVersion] = useState<string | null>(null);
  const [bookingConflict, setBookingConflict] = useState(false);
  const [booking, setBooking] = useState(blankBooking);
  // Snapshot of the booking as loaded, to avoid resending unchanged data and invitations.
  const [loaded, setLoaded] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [availability, setAvailability] = useState('');
  const externalDialog = useRef<HTMLDialogElement>(null);
  const [externalError, setExternalError] = useState('');
  const prefix = `/turmas/${classId}`;
  const currentWork = schedule.trabalhos.find((work) => String(work.id) === booking.etapa);
  const otherBooking = !bookingId && currentWork?.banca ? currentWork.banca : undefined;
  const candidates = people.filter(
    (p) =>
      p.id !== currentWork?.orientador &&
      !booking.titulares.includes(p.id) &&
      !booking.suplentes.includes(p.id),
  );

  function handleError(cause: unknown) {
    if (cause instanceof ApiError && cause.status === 401) onSessionEnded(cause.message);
    else setError(failure(cause));
  }

  useEffect(() => {
    const controller = new AbortController();
    (async () => {
      const items: ClassOption[] = [];
      let page = 1;
      while (true) {
        const { body } = await api.request<ClassOption[]>(
          `/turmas?page=${page}&per_page=100`,
          { signal: controller.signal },
          true,
        );
        items.push(...body.data);
        if (!body.meta?.pages || page >= Number(body.meta.pages)) break;
        page++;
      }
      if (!controller.signal.aborted) {
        setClasses(items);
        setClassId((value) => value || String(items[0]?.id_turma ?? ''));
      }
    })().catch((cause) => {
      if (!controller.signal.aborted) handleError(cause);
    });
    return () => controller.abort();
  }, []);

  async function load(signal?: AbortSignal) {
    if (!classId) return;
    const bookingResult = await api.request<Scheduling>(`${prefix}/bancas`, { signal }, true);
    if (!signal?.aborted) setSchedule(bookingResult.body.data);
  }

  useEffect(() => {
    if (!classId) return;
    const controller = new AbortController();
    setLoading(true);
    load(controller.signal)
      .catch((cause) => {
        if (!controller.signal.aborted) handleError(cause);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [classId]);

  useEffect(() => {
    if (!classId) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      api
        .request<Person[]>(
          `${prefix}/avaliadores?q=${encodeURIComponent(search)}`,
          { signal: controller.signal },
          true,
        )
        .then(({ body }) => {
          if (controller.signal.aborted) return;
          setPeople(body.data);
          setKnown((previous) => ({
            ...previous,
            ...Object.fromEntries(body.data.map((p) => [p.id, p.nome])),
          }));
        })
        .catch((cause) => {
          if (!controller.signal.aborted) handleError(cause);
        });
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [classId, search]);

  useEffect(() => {
    setAvailability('');
    if (
      !classId ||
      !booking.etapa ||
      !booking.inicio ||
      !booking.fim ||
      booking.inicio >= booking.fim ||
      booking.titulares.length + booking.suplentes.length > 19
    )
      return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setAvailability('Verificando conflitos de horário…');
      try {
        const { body } = await api.request<{ disponivel: boolean; conflitos: number[] }>(
          `${prefix}/bancas/disponibilidade`,
          {
            method: 'POST',
            signal: controller.signal,
            body: JSON.stringify({
              etapa: Number(booking.etapa),
              banca: bookingId,
              inicio: booking.inicio + ':00-04:00',
              fim: booking.fim + ':00-04:00',
              membros: [...booking.titulares, ...booking.suplentes],
            }),
          },
          true,
        );
        if (!controller.signal.aborted) {
          const names = body.data.conflitos
            .map((id) => (currentWork?.orientador === id ? currentWork.nome_orientador : known[id]))
            .filter(Boolean);
          setAvailability(
            body.data.disponivel
              ? 'Horário disponível para a composição selecionada.'
              : `Conflito de horário para ${names.join(', ') || 'a composição selecionada'}.`,
          );
        }
      } catch {
        if (!controller.signal.aborted)
          setAvailability('A disponibilidade será confirmada ao salvar.');
      }
    }, 350);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [classId, booking, bookingId, currentWork, known]);

  async function openBooking(id: number) {
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const { body, etag } = await api.request<Booking>(`${prefix}/bancas/${id}`, {}, true);
      setBookingVersion(etag);
      setBookingConflict(false);
      editBooking(body.data);
    } catch (cause) {
      handleError(cause);
    } finally {
      setBusy(false);
    }
  }

  function editBooking(item: Booking) {
    setBookingId(item.id);
    const values = {
      etapa: String(item.etapa),
      inicio: dateInput(item.inicio),
      fim: dateInput(item.fim),
      modalidade: item.modalidade,
      local: item.local,
      url: item.url || '',
      titulares: item.membros.filter((p) => p.papel === 'examinador').map((p) => p.id),
      suplentes: item.membros.filter((p) => p.papel === 'suplente').map((p) => p.id),
    };
    setLoaded(JSON.stringify(values));
    setKnown((previous) => ({
      ...previous,
      ...Object.fromEntries(item.membros.map((p) => [p.id, p.nome])),
    }));
    setBooking(values);
    setError('');
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    setError('');
    setMessage('');
    if (booking.titulares.length < 2 || booking.suplentes.length < 1) {
      setError('Adicione pelo menos dois titulares e um suplente. O orientador será o presidente.');
      return;
    }
    const id = bookingId;
    if (id && JSON.stringify(booking) === loaded) {
      setMessage('Nenhuma alteração no agendamento para salvar.');
      return;
    }
    if (id && !bookingVersion) {
      setBookingConflict(true);
      setError('Não foi possível consultar a versão do agendamento.');
      return;
    }
    const data = {
      ...booking,
      etapa: Number(booking.etapa),
      inicio: booking.inicio + ':00-04:00',
      fim: booking.fim + ':00-04:00',
    };
    setBusy(true);
    try {
      const { body } = await api.request(
        `${prefix}/bancas${id ? `/${id}` : ''}`,
        {
          method: id ? 'PATCH' : 'POST',
          headers: id && bookingVersion ? { 'If-Match': bookingVersion } : {},
          body: JSON.stringify(data),
        },
        true,
      );
      setBookingId(undefined);
      setBooking(blankBooking());
      setMessage(body.message || 'Banca salva.');
      await load();
    } catch (cause) {
      if (cause instanceof ApiError && [412, 428].includes(cause.status)) setBookingConflict(true);
      handleError(cause);
    } finally {
      setBusy(false);
    }
  }

  function addMember(role: 'titulares' | 'suplentes') {
    const id = Number(pick);
    if (
      !id ||
      booking.titulares.includes(id) ||
      booking.suplentes.includes(id) ||
      currentWork?.orientador === id
    )
      return;
    setBooking({ ...booking, [role]: [...booking[role], id] });
    setPick('');
    setEntry('');
    setSearch('');
  }

  /** One field both filters the registered examiners and picks one of the suggestions. */
  function chooseExaminer(value: string) {
    setEntry(value);
    const chosen = candidates.find((p) => examinerLabel(p) === value);
    setPick(chosen ? String(chosen.id) : '');
    if (!chosen) setSearch(value);
  }

  async function addExternal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const { papel, ...fields } = Object.fromEntries(new FormData(form));
    const role = papel === 'suplentes' ? 'suplentes' : 'titulares';
    setExternalError('');
    setError('');
    setMessage('');
    setBusy(true);
    try {
      const { body } = await api.request<Person>(
        `${prefix}/avaliadores/externos`,
        { method: 'POST', body: JSON.stringify(fields) },
        true,
      );
      const { id, nome } = body.data;
      setKnown((previous) => ({ ...previous, [id]: nome }));
      setBooking((previous) => ({ ...previous, [role]: [...previous[role], id] }));
      setMessage(`${nome} foi incluído na composição. Salve a banca para enviar o convite.`);
      form.reset();
      externalDialog.current?.close();
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) onSessionEnded(cause.message);
      else setExternalError(failure(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="defense-portal defense-management">
      <header className="page-intro">
        <h1>Organizar defesas</h1>
      </header>
      <div className="academic-box">
        <h2>Turma</h2>
        <label className="field" htmlFor="def-class">
          Turma
          <select
            id="def-class"
            value={classId}
            disabled={busy}
            onChange={(e) => {
              setClassId(e.target.value);
              setSchedule({ trabalhos: [], bancas: [] });
              setBookingId(undefined);
              setBookingConflict(false);
              setBooking(blankBooking());
              setMessage('');
              setError('');
            }}
          >
            <option value="">Selecione uma turma</option>
            {classes.map((item) => (
              <option key={item.id_turma} value={item.id_turma}>
                {item.codigo_turma}
              </option>
            ))}
          </select>
        </label>
      </div>
      {(loading || busy) && <p role="status">{busy ? 'Salvando…' : 'Carregando a turma…'}</p>}
      {error && <Notice message={error} />}
      {message && <Notice success message={message} />}
      {classId && !loading && (
        <>
          <section className="academic-box defense-mode-content">
            <h2>Bancas agendadas da turma</h2>
            {!schedule.bancas.length && <p>Nenhuma banca agendada nesta turma.</p>}
            <ul className="defense-records">
              {schedule.bancas.map((item) => (
                <li key={item.id}>
                  <strong>{item.titulo}</strong> · {dateTime(item.inicio)} · {item.local} ·{' '}
                  {item.situacao}
                  <button
                    className="secondary"
                    type="button"
                    disabled={busy || item.situacao !== 'agendada'}
                    onClick={() => void openBooking(item.id)}
                  >
                    Editar banca
                  </button>
                </li>
              ))}
            </ul>
          </section>
          <form className="academic-box defense-mode-content" onSubmit={(e) => void save(e)}>
            <h2>{bookingId ? 'Editar agendamento' : 'Novo agendamento'}</h2>
            <p className="academic-hint">
              Para agendar, o trabalho precisa ter orientador com convite aceito e manuscrito em PDF
              enviado pelo estudante. A banca tem no mínimo quatro pessoas: o orientador, que a
              preside automaticamente, dois titulares e um suplente (até 20 pessoas). Informe um
              horário futuro; os convites e o manuscrito são enviados aos membros ao salvar.
            </p>
            <fieldset disabled={busy}>
              <label className="field" htmlFor="booking-work">
                Trabalho
                <select
                  id="booking-work"
                  required
                  value={booking.etapa}
                  disabled={!!bookingId}
                  onChange={(e) =>
                    setBooking({
                      ...booking,
                      etapa: e.target.value,
                      titulares: [],
                      suplentes: [],
                    })
                  }
                >
                  <option value="" disabled>
                    Selecione um trabalho
                  </option>
                  {schedule.trabalhos.map((work) => (
                    <option key={work.id} value={work.id}>
                      {work.titulo}
                      {work.pendencias.length > 0 && ' · pendências para agendar'}
                      {!work.pendencias.length && !!work.banca && ' · já possui banca'}
                    </option>
                  ))}
                </select>
              </label>
              {currentWork && (
                <div>
                  {currentWork.pendencias.length > 0 && (
                    <div className="inline-warning" role="status">
                      <p>Antes de agendar a banca deste trabalho, falta:</p>
                      <ul>
                        {currentWork.pendencias.map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {otherBooking && (
                    <div className="inline-warning" role="status">
                      <p>Este trabalho já possui uma banca. Edite o agendamento existente.</p>
                      {schedule.bancas.some((item) => item.id === otherBooking) && (
                        <button
                          className="secondary"
                          type="button"
                          onClick={() => void openBooking(otherBooking)}
                        >
                          Editar banca existente
                        </button>
                      )}
                    </div>
                  )}
                  <p>
                    {currentWork.estudante} · TCC {currentWork.nivel}
                  </p>
                  {currentWork.tempo_apresentacao && (
                    <p>
                      Tempo regimental de apresentação: {currentWork.tempo_apresentacao} min (TCC{' '}
                      {currentWork.nivel}). Reserve também o tempo da arguição ao definir o término.
                    </p>
                  )}
                  {currentWork.nome_orientador && (
                    <p>Presidente da banca: {currentWork.nome_orientador}</p>
                  )}
                  {currentWork.manuscrito && (
                    <ManuscriptDownload
                      key={currentWork.id}
                      path={`${prefix}/etapas/${currentWork.id}/manuscrito`}
                      onSessionEnded={onSessionEnded}
                    />
                  )}
                </div>
              )}
              <p>
                Horários de Manaus. O orientador aceito é incluído automaticamente como presidente.
              </p>
              <div className="academic-grid">
                {(['inicio', 'fim'] as const).map((field) => (
                  <label className="field" key={field} htmlFor={`booking-${field}`}>
                    {field === 'inicio' ? 'Data e hora de início' : 'Data e hora de término'}
                    <input
                      type="datetime-local"
                      id={`booking-${field}`}
                      required
                      value={booking[field]}
                      onChange={(e) => setBooking({ ...booking, [field]: e.target.value })}
                    />
                  </label>
                ))}
                <label className="field" htmlFor="booking-mode">
                  Modalidade
                  <select
                    id="booking-mode"
                    value={booking.modalidade}
                    onChange={(e) => setBooking({ ...booking, modalidade: e.target.value })}
                  >
                    <option value="presencial">Presencial</option>
                    <option value="remota">Remota</option>
                    <option value="hibrida">Híbrida</option>
                  </select>
                </label>
                {booking.modalidade !== 'remota' && (
                  <label className="field" htmlFor="booking-room">
                    Local físico
                    <input
                      id="booking-room"
                      required
                      value={booking.local}
                      onChange={(e) => setBooking({ ...booking, local: e.target.value })}
                    />
                  </label>
                )}
                {booking.modalidade !== 'presencial' && (
                  <label className="field" htmlFor="booking-url">
                    Link da defesa
                    <input
                      id="booking-url"
                      type="url"
                      required
                      value={booking.url}
                      onChange={(e) => setBooking({ ...booking, url: e.target.value })}
                    />
                  </label>
                )}
              </div>
              <h3>Composição da banca</h3>
              <p className="academic-hint">
                Presidente: {currentWork?.nome_orientador || 'orientador do trabalho'} · Titulares:{' '}
                {booking.titulares.length} de no mínimo 2 · Suplentes: {booking.suplentes.length} de
                no mínimo 1.
              </p>
              <label className="field" htmlFor="examiner-search">
                Avaliador cadastrado
                <input
                  id="examiner-search"
                  type="search"
                  list="examiner-options"
                  placeholder="Digite o nome ou o e-mail e selecione na lista"
                  autoComplete="off"
                  value={entry}
                  onChange={(e) => chooseExaminer(e.target.value)}
                />
                <datalist id="examiner-options">
                  {candidates.map((p) => (
                    <option key={p.id} value={examinerLabel(p)} />
                  ))}
                </datalist>
              </label>
              <div className="academic-actions">
                <button
                  className="secondary"
                  type="button"
                  disabled={!pick}
                  onClick={() => addMember('titulares')}
                >
                  Adicionar titular
                </button>
                <button
                  className="secondary"
                  type="button"
                  disabled={!pick}
                  onClick={() => addMember('suplentes')}
                >
                  Adicionar suplente
                </button>
                <button
                  className="secondary"
                  type="button"
                  onClick={() => {
                    setExternalError('');
                    externalDialog.current?.showModal();
                  }}
                >
                  Adicionar membro externo
                </button>
              </div>
              <div className="academic-grid">
                {(['titulares', 'suplentes'] as const).map((role) => (
                  <div key={role}>
                    <h4>{role === 'titulares' ? 'Titulares adicionais' : 'Suplentes'}</h4>
                    <ul className="defense-records">
                      {booking[role].map((id) => (
                        <li key={id}>
                          {known[id]}
                          <button
                            className="secondary"
                            type="button"
                            aria-label={`Remover ${known[id]}`}
                            onClick={() =>
                              setBooking({
                                ...booking,
                                [role]: booking[role].filter((item) => item !== id),
                              })
                            }
                          >
                            Remover
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
              <p className="academic-hint" aria-live="polite">
                {availability}
              </p>
              {bookingId && bookingConflict && (
                <Notice message="Revise o agendamento atual antes de salvar. O formulário ainda contém suas alterações.">
                  <button
                    className="text-button"
                    type="button"
                    onClick={() => openBooking(bookingId)}
                  >
                    Carregar versão atual e descartar alterações locais
                  </button>
                </Notice>
              )}
              <div className="academic-actions">
                <button
                  className="primary"
                  type="submit"
                  disabled={
                    !currentWork ||
                    currentWork.pendencias.length > 0 ||
                    !!otherBooking ||
                    bookingConflict
                  }
                >
                  {bookingId ? 'Salvar alterações e enviar convites' : 'Salvar e enviar convites'}
                </button>
                {bookingId && (
                  <button
                    className="secondary"
                    type="button"
                    onClick={() => {
                      setBookingId(undefined);
                      setBookingConflict(false);
                      setBooking(blankBooking());
                    }}
                  >
                    Cancelar edição
                  </button>
                )}
              </div>
            </fieldset>
          </form>
          <dialog
            className="confirm-dialog"
            ref={externalDialog}
            aria-labelledby="external-title"
            onCancel={(event) => {
              if (busy) event.preventDefault();
            }}
          >
            <form onSubmit={(event) => void addExternal(event)}>
              <h2 id="external-title">Adicionar membro externo</h2>
              {externalError && <Notice message={externalError} />}
              <fieldset disabled={busy}>
                <label className="field">
                  Nome completo <input name="nome" required maxLength={100} />
                </label>
                <label className="field">
                  E-mail institucional <input name="email" type="email" required maxLength={254} />
                </label>
                <label className="field">
                  Titulação
                  <select name="titulacao" required defaultValue="">
                    <option value="" disabled>
                      Selecione
                    </option>
                    <option>Especialista</option>
                    <option>Mestre</option>
                    <option>Doutor</option>
                  </select>
                </label>
                <label className="field">
                  Instituição de origem <input name="instituicao" required maxLength={200} />
                </label>
                <label className="field">
                  Participação na banca
                  <select name="papel">
                    <option value="titulares">Titular</option>
                    <option value="suplentes">Suplente</option>
                  </select>
                </label>
                <button type="submit" className="primary">
                  Incluir na banca
                </button>
                <button
                  className="secondary"
                  type="button"
                  onClick={() => externalDialog.current?.close()}
                >
                  Cancelar
                </button>
              </fieldset>
              {busy && <p role="status">Cadastrando avaliador…</p>}
            </form>
          </dialog>
        </>
      )}
    </section>
  );
}

function ManuscriptDownload({
  path,
  onSessionEnded,
}: {
  path: string;
  onSessionEnded: (message: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function download() {
    setBusy(true);
    setError('');
    try {
      const { body } = await api.download(path);
      const url = URL.createObjectURL(body.data);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'manuscrito.pdf';
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) onSessionEnded(cause.message);
      else setError(failure(cause));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button className="secondary" type="button" disabled={busy} onClick={() => void download()}>
        {busy ? 'Baixando…' : 'Baixar manuscrito (PDF)'}
      </button>
      {error && <Notice message={error} />}
    </>
  );
}

export function ManuscriptAccess({
  onSessionEnded,
}: {
  onSessionEnded: (message: string) => void;
}) {
  const id = new URLSearchParams(window.location.hash.split('?')[1]).get('banca');
  return (
    <section className="academic-box">
      <h2>Manuscrito da defesa</h2>
      {id && /^[1-9][0-9]*$/.test(id) ? (
        <ManuscriptDownload path={`/bancas/${id}/manuscrito`} onSessionEnded={onSessionEnded} />
      ) : (
        <Notice message="Abra o link do manuscrito no convite da banca." />
      )}
    </section>
  );
}

export function ManuscriptUpload({ stage }: { stage: number }) {
  const [file, setFile] = useState<File>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  async function send() {
    if (!file) return;
    setError('');
    setMessage('');
    if (file.size > 50 * 1024 * 1024 || !file.name.toLowerCase().endsWith('.pdf')) {
      setError('Selecione um PDF de até 50 MB.');
      return;
    }
    setBusy(true);
    try {
      const data = new FormData();
      data.set('arquivo', file);
      const { body } = await api.request<{ versao: number }>(
        `/etapas/${stage}/manuscritos`,
        { method: 'POST', body: data },
        true,
      );
      setMessage(`Manuscrito recebido. Versão ${body.data.versao}.`);
    } catch (cause) {
      setError(failure(cause));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="academic-box defense-criteria">
      <h3>Manuscrito para a banca</h3>
      <label className="field" htmlFor="work-manuscript">
        PDF de até 50 MB
        <input
          id="work-manuscript"
          type="file"
          accept="application/pdf,.pdf"
          disabled={busy}
          onChange={(e) => {
            setFile(e.target.files?.[0]);
            setError('');
            setMessage('');
          }}
        />
      </label>
      <button type="button" disabled={!file || busy} onClick={() => void send()}>
        {busy ? 'Enviando…' : 'Enviar manuscrito'}
      </button>
      {message && <Notice success message={message} />}
      {error && <Notice message={error} />}
    </div>
  );
}
