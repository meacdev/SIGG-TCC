import { useEffect, useState, type FormEvent } from 'react';
import { api, ApiError } from './api';
import {
  AcademicField,
  catalog,
  failure,
  fieldProps,
  sessionError,
  type SessionProps,
} from './academic';
import type { ClassItem } from './classes';
import { Icon, Notice } from './components';
import { fileSize } from './corrections';
import { dateTime, gradeText } from './defenses';
import { download } from './documents';
import { hashParam } from './navigation';

/** RF15 · situação da entrega definitiva do TCC 2. */
type DepositStatus = 'aguardando_ata' | 'aguardando_envio' | 'pendente' | 'aceita' | 'rejeitada';
interface Delivery {
  id_entrega: number;
  versao: number;
  nome_arquivo: string;
  tamanho_bytes: number;
  sha256: string;
  data_envio: string;
  situacao: 'pendente' | 'aceita' | 'rejeitada';
  parecer: string | null;
  data_validacao: string | null;
  validador: string | null;
}
interface Deposit {
  id_etapa: number;
  situacao: DepositStatus;
  componentes: string[];
  trabalho: { titulo: string; codigo_turma: string; palavras_chave: string[] };
  estudante: { nome: string; matricula: string };
  orientador: string | null;
  defesa: { data_inicio: string; resultado: string; media_final: string | null };
  ata_liberada: boolean;
  nota_liberada: boolean;
  ficha: { numero_folhas: number; assuntos: string[]; data_atualizacao: string } | null;
  entregas: Delivery[];
  pode_enviar: boolean;
  pode_solicitar_ficha: boolean;
}

const STATUS: Record<DepositStatus, [string, string]> = {
  aguardando_ata: ['Aguardando ata assinada', 'neutral'],
  aguardando_envio: ['Aguardando envio', 'neutral'],
  pendente: ['Aguardando conferência', 'pend'],
  aceita: ['Aceita', 'ok'],
  rejeitada: ['Devolvida para ajustes', 'late'],
};
const RESULTS: Record<string, string> = {
  aprovado: 'Aprovado',
  aprovado_com_correcoes: 'Aprovado com Correções',
};

function DepositTag({ status }: { status: DepositStatus }) {
  return <span className={`status-tag ${STATUS[status][1]}`}>{STATUS[status][0]}</span>;
}

/** Assuntos separados por vírgula, sem vazios nem repetições. */
export const subjects = (value: string) => [
  ...new Set(
    value
      .split(',')
      .map((item) => item.trim())
      .filter(Boolean),
  ),
];

function DepositFacts({ item, staff = false }: { item: Deposit; staff?: boolean }) {
  return (
    <div className="defense-summary correction-summary">
      <span className="eyebrow">TCC 2 · {item.trabalho.codigo_turma}</span>
      <h3>{item.trabalho.titulo}</h3>
      <dl>
        <div>
          <dt>{staff ? 'Estudante' : 'Orientador'}</dt>
          <dd>
            {staff
              ? `${item.estudante.nome} · ${item.estudante.matricula}`
              : item.orientador || '—'}
          </dd>
        </div>
        <div>
          <dt>Resultado da banca</dt>
          <dd>
            {RESULTS[item.defesa.resultado]}
            {item.defesa.media_final && ` · média ${gradeText(item.defesa.media_final)}`}
          </dd>
        </div>
        <div>
          <dt>Situação da entrega</dt>
          <dd>
            <DepositTag status={item.situacao} />
          </dd>
        </div>
        <div>
          <dt>Ata assinada</dt>
          <dd>{item.ata_liberada ? 'Liberada ao estudante' : 'Ainda não liberada'}</dd>
        </div>
        <div>
          <dt>Ficha catalográfica</dt>
          <dd>
            {item.ficha
              ? `Solicitada em ${dateTime(item.ficha.data_atualizacao)}`
              : 'Solicitação não registrada'}
            {item.ficha && staff && (
              <small className="cell-note">
                {item.ficha.numero_folhas} folhas · {item.ficha.assuntos.join(', ')}
              </small>
            )}
          </dd>
        </div>
        <div>
          <dt>Nota final</dt>
          <dd>
            {item.nota_liberada ? 'Liberada para lançamento' : 'Liberada após o aceite da entrega'}
          </dd>
        </div>
      </dl>
    </div>
  );
}

function Versions({ item, onError }: { item: Deposit; onError: (error: unknown) => void }) {
  if (!item.entregas.length)
    return <p className="academic-hint">Nenhuma versão definitiva enviada até o momento.</p>;
  return (
    <div className="academic-table-wrap">
      <table className="academic-table correction-history">
        <caption className="sr-only">Histórico de versões definitivas</caption>
        <thead>
          <tr>
            <th scope="col">Versão</th>
            <th scope="col">Envio</th>
            <th scope="col">Situação</th>
            <th scope="col">Conferência</th>
            <th scope="col">
              <span className="sr-only">Arquivo</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {item.entregas.map((delivery) => (
            <tr key={delivery.id_entrega}>
              <td>
                <strong>v{delivery.versao}</strong>
                <small className="cell-note">{fileSize(delivery.tamanho_bytes)}</small>
              </td>
              <td>
                {dateTime(delivery.data_envio)}
                <small className="cell-note" title={delivery.sha256}>
                  SHA-256: {delivery.sha256.slice(0, 12)}…
                </small>
              </td>
              <td>
                <DepositTag status={delivery.situacao} />
              </td>
              <td>
                {delivery.data_validacao ? (
                  <>
                    <span className="academic-summary">
                      {delivery.parecer || 'Sem observações.'}
                    </span>
                    <small className="cell-note">
                      {delivery.validador} · {dateTime(delivery.data_validacao)}
                    </small>
                  </>
                ) : (
                  <span className="cell-note">Sem parecer</span>
                )}
              </td>
              <td>
                <button
                  className="text-button"
                  type="button"
                  aria-label={`Baixar versão definitiva ${delivery.versao}`}
                  onClick={() =>
                    void download(
                      `/entregas-finais/${delivery.id_entrega}/arquivo`,
                      delivery.nome_arquivo,
                    ).catch(onError)
                  }
                >
                  Baixar PDF
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ------------------------------------------------------------------- estudante */

export function StudentFinalDeposit({ onSessionEnded }: SessionProps) {
  const [item, setItem] = useState<Deposit | null>(null);
  const [message, setMessage] = useState('');
  const [success, setSuccess] = useState('');
  function error(e: unknown) {
    setSuccess('');
    setMessage(failure(e));
    sessionError(e, onSessionEnded);
  }
  useEffect(() => {
    let active = true;
    api
      .request<Deposit | null>('/minha-entrega-final', {}, true)
      .then((r) => {
        if (active) setItem(r.body.data);
      })
      .catch((e) => {
        if (active) error(e);
      });
    return () => {
      active = false;
    };
  }, []);
  function changed(updated: Deposit, notice: string) {
    setItem(updated);
    setMessage('');
    setSuccess(notice);
  }
  if (!item && !message) return null;
  const latest = item?.entregas[0];
  return (
    <section aria-labelledby="entrega-definitiva">
      <div className="section-heading">
        <span>03</span>
        <h2 id="entrega-definitiva">Entrega definitiva do TCC 2</h2>
      </div>
      {message && <Notice message={message} />}
      {success && <Notice success message={success} />}
      {item && (
        <article className="academic-box correction-request">
          <DepositFacts item={item} />
          {item.situacao === 'aguardando_ata' && (
            <p className="inline-status pend">
              <Icon name="clock" size={18} /> O envio será liberado quando a ata assinada estiver
              disponível, pois ela faz parte do arquivo final.
            </p>
          )}
          {item.situacao === 'pendente' && (
            <p className="inline-status pend">
              <Icon name="clock" size={18} /> A versão {latest?.versao} está em conferência pelo
              professor da disciplina. Você será avisado por e-mail.
            </p>
          )}
          {item.situacao === 'rejeitada' && latest?.parecer && (
            <div className="inline-status late">
              <Icon name="chat" size={18} />
              <div>
                <strong>Ajustes solicitados (versão {latest.versao})</strong>
                <p className="academic-summary">{latest.parecer}</p>
              </div>
            </div>
          )}
          {item.situacao === 'aceita' && (
            <p className="inline-status ok">
              <Icon name="check" size={18} /> Entrega aceita. Seu TCC está concluído e a nota final
              foi liberada para lançamento.
            </p>
          )}
          {item.pode_solicitar_ficha && (
            <FichaForm item={item} onChanged={changed} onSessionEnded={onSessionEnded} />
          )}
          {item.pode_enviar && (
            <UploadForm item={item} onChanged={changed} onSessionEnded={onSessionEnded} />
          )}
          <h4 className="history-title">Versões definitivas</h4>
          <Versions item={item} onError={error} />
        </article>
      )}
    </section>
  );
}

type Changed = SessionProps & {
  item: Deposit;
  onChanged: (item: Deposit, message: string) => void;
};

function FichaForm({ item, onChanged, onSessionEnded }: Changed) {
  const [pages, setPages] = useState(String(item.ficha?.numero_folhas ?? ''));
  const [terms, setTerms] = useState(
    (item.ficha?.assuntos ?? item.trabalho.palavras_chave.slice(0, 5)).join(', '),
  );
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    const invalid: Record<string, string> = {};
    const list = subjects(terms);
    if (!/^[0-9]{1,4}$/.test(pages) || Number(pages) < 1 || Number(pages) > 2000)
      invalid.numero_folhas = 'Informe o número de folhas, de 1 a 2000.';
    if (!list.length || list.length > 5 || list.some((term) => term.length > 100))
      invalid.assuntos = 'Informe de 1 a 5 assuntos separados por vírgula.';
    setErrors(invalid);
    setMessage(Object.values(invalid)[0] || '');
    if (Object.keys(invalid).length) return;
    setBusy(true);
    try {
      const r = await api.request<Deposit>(
        '/minha-entrega-final/ficha',
        { method: 'PUT', body: JSON.stringify({ numero_folhas: Number(pages), assuntos: list }) },
        true,
      );
      onChanged(r.body.data, r.body.message || 'Solicitação registrada.');
    } catch (e) {
      setMessage(failure(e));
      if (e instanceof ApiError) setErrors(e.fields);
      sessionError(e, onSessionEnded);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form
      className="document-box"
      onSubmit={submit}
      aria-label="Solicitação de ficha catalográfica"
      noValidate
    >
      <h3>Ficha catalográfica</h3>
      <p className="academic-hint">
        Registre os dados da solicitação. A ficha é emitida pela biblioteca, fora do SIGG-TCC, e
        deve ser incluída no arquivo final.
      </p>
      {message && <Notice message={message} />}
      <div className="academic-grid">
        <AcademicField name="numero_folhas" label="Número de folhas" error={errors.numero_folhas}>
          <input
            {...fieldProps('numero_folhas', errors)}
            inputMode="numeric"
            value={pages}
            onChange={(e) => setPages(e.target.value)}
            maxLength={4}
            disabled={busy}
          />
        </AcademicField>
        <AcademicField
          name="assuntos"
          label="Assuntos (até 5, separados por vírgula)"
          error={errors.assuntos}
        >
          <input
            {...fieldProps('assuntos', errors)}
            value={terms}
            onChange={(e) => setTerms(e.target.value)}
            maxLength={520}
            disabled={busy}
          />
        </AcademicField>
      </div>
      <div className="academic-actions">
        <button className="secondary" disabled={busy}>
          {busy
            ? 'Registrando…'
            : item.ficha
              ? 'Atualizar solicitação'
              : 'Registrar solicitação de ficha'}
        </button>
      </div>
    </form>
  );
}

function UploadForm({ item, onChanged, onSessionEnded }: Changed) {
  const [file, setFile] = useState<File | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    let problem = '';
    if (!file) problem = 'Selecione o PDF da versão definitiva.';
    else if (file.size > 50 * 1024 * 1024) problem = 'Envie um PDF de até 50 MB.';
    else if (!confirmed) problem = 'Confirme que o arquivo reúne todos os componentes.';
    setMessage(problem);
    if (problem || !file) return;
    setBusy(true);
    try {
      const form = new FormData();
      form.set('arquivo', file);
      form.set('confirmacao', 'true');
      const r = await api.request<Deposit>(
        '/minha-entrega-final/arquivos',
        { method: 'POST', body: form },
        true,
      );
      onChanged(r.body.data, r.body.message || 'Versão definitiva enviada.');
    } catch (e) {
      setMessage(failure(e));
      sessionError(e, onSessionEnded);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form
      className="document-box"
      onSubmit={submit}
      aria-label="Enviar versão definitiva"
      noValidate
    >
      <h3>
        {item.entregas.length
          ? `Enviar nova versão definitiva (v${item.entregas.length + 1})`
          : 'Enviar versão definitiva'}
      </h3>
      <p className="academic-hint">
        Um único PDF de até 50 MB, reunindo: {item.componentes.join(', ').toLowerCase()}.
      </p>
      {message && <Notice message={message} />}
      <div className="field">
        <label htmlFor="arquivo-definitivo">Arquivo da versão definitiva</label>
        <input
          id="arquivo-definitivo"
          type="file"
          accept="application/pdf,.pdf"
          onChange={(event) => setFile(event.target.files?.[0] || null)}
          disabled={busy}
        />
      </div>
      <label className="confirmation-check">
        <input
          type="checkbox"
          checked={confirmed}
          onChange={(event) => setConfirmed(event.target.checked)}
          disabled={busy}
        />
        <span>Confirmo que o arquivo contém todos os componentes listados acima.</span>
      </label>
      <button className="primary" disabled={busy}>
        {busy ? 'Enviando…' : 'Enviar versão definitiva'}
      </button>
    </form>
  );
}

/* ------------------------------------------------------- professor da disciplina */

export function FinalDeliveries({ onSessionEnded }: SessionProps) {
  const [classes, setClasses] = useState<ClassItem[] | null>(null);
  const [classId, setClassId] = useState(() => hashParam('turma') ?? '');
  const [list, setList] = useState<Deposit[] | null>(null);
  const [selected, setSelected] = useState<Deposit | null>(null);
  const [message, setMessage] = useState('');
  const [success, setSuccess] = useState('');
  function error(e: unknown) {
    setMessage(failure(e));
    sessionError(e, onSessionEnded);
  }
  useEffect(() => {
    let active = true;
    catalog<ClassItem>('/turmas')
      .then((items) => {
        // TCC 1 termina na defesa: só o TCC 2 possui entrega definitiva.
        if (active) setClasses(items.filter((item) => item.nivel_turma === 2));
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
      .request<Deposit[]>(`/turmas/${classId}/entregas-finais`, {}, true)
      .then((r) => {
        if (!active) return;
        setList(r.body.data);
        // O link do e-mail leva direto ao trabalho enviado.
        const wanted = Number(hashParam('etapa'));
        if (wanted) setSelected(r.body.data.find((item) => item.id_etapa === wanted) ?? null);
      })
      .catch((e) => {
        if (active) error(e);
      });
    return () => {
      active = false;
    };
  }, [classId]);
  function changeClass(value: string) {
    window.history.replaceState(null, '', '#/entregas-finais');
    setClassId(value);
    setList(null);
    show(null);
  }
  function show(item: Deposit | null) {
    setSelected(item);
    setMessage('');
    setSuccess('');
  }
  return (
    <section className="defense-portal">
      <div className="page-intro">
        <span className="eyebrow">CONCLUSÃO DO TCC 2</span>
        <h1>Entregas finais</h1>
        <p>
          {selected
            ? 'Abra o arquivo, confira os componentes obrigatórios e registre o resultado.'
            : 'Confira a versão definitiva dos trabalhos aprovados e libere a nota final para lançamento.'}
        </p>
      </div>
      {message && <Notice message={message} />}
      {success && <Notice success message={success} />}
      {!selected && (
        <div className="field">
          <label htmlFor="turma-entregas">Turma de TCC 2</label>
          <select id="turma-entregas" value={classId} onChange={(e) => changeClass(e.target.value)}>
            <option value="">Selecione uma turma</option>
            {classes?.map((c) => (
              <option key={c.id_turma} value={c.id_turma}>
                {c.codigo_turma} · {c.periodo_letivo}
                {c.ativa_turma ? '' : ' · inativa'}
              </option>
            ))}
          </select>
        </div>
      )}
      {classes && !classes.length && (
        <p className="academic-empty">Nenhuma turma de TCC 2 nos seus vínculos acadêmicos.</p>
      )}
      {classId && !list && !message && <p role="status">Carregando entregas…</p>}
      {!selected && list && !list.length && (
        <div className="empty-state">
          <Icon name="file" size={32} />
          <h3>Nenhum trabalho aprovado nesta turma</h3>
          <p>Os trabalhos aparecem aqui depois da aprovação na defesa do TCC 2.</p>
        </div>
      )}
      {!selected && !!list?.length && (
        <div className="defense-list">
          {list.map((item) => {
            const action = item.situacao === 'pendente' ? 'Conferir entrega' : 'Ver detalhes';
            return (
              <article className="defense-card" key={item.id_etapa}>
                <div className="correction-card-head">
                  <span className="eyebrow">{item.estudante.nome}</span>
                  <DepositTag status={item.situacao} />
                </div>
                <h3>{item.trabalho.titulo}</h3>
                <small>
                  {item.entregas.length} versão(ões) enviada(s) ·{' '}
                  {item.ficha ? 'ficha solicitada' : 'ficha não solicitada'}
                </small>
                <button
                  className={item.situacao === 'pendente' ? 'primary' : 'secondary'}
                  aria-label={`${action} de ${item.trabalho.titulo}`}
                  onClick={() => show(item)}
                >
                  {action} <Icon name="arrow" size={16} />
                </button>
              </article>
            );
          })}
        </div>
      )}
      {selected && (
        <>
          <button className="text-button" onClick={() => show(null)}>
            Voltar às entregas da turma
          </button>
          <DepositFacts item={selected} staff />
          <DecisionForm
            key={selected.entregas[0]?.id_entrega ?? 0}
            item={selected}
            classId={classId}
            onChanged={(updated, notice) => {
              setSelected(updated);
              setList(
                (current) =>
                  current?.map((item) => (item.id_etapa === updated.id_etapa ? updated : item)) ??
                  null,
              );
              setMessage('');
              setSuccess(notice);
            }}
            onSessionEnded={onSessionEnded}
          />
          <div className="section-heading">
            <span>02</span>
            <h2>Histórico de versões</h2>
          </div>
          <Versions item={selected} onError={error} />
        </>
      )}
    </section>
  );
}

function DecisionForm({ item, classId, onChanged, onSessionEnded }: Changed & { classId: string }) {
  const [decision, setDecision] = useState<'aceita' | 'rejeitada' | ''>('');
  const [reason, setReason] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const pending = item.entregas.find((delivery) => delivery.situacao === 'pendente');
  async function submit(event: FormEvent) {
    event.preventDefault();
    const invalid: Record<string, string> = {};
    if (!decision) invalid.parecer = 'Selecione o resultado da conferência.';
    else if (decision === 'rejeitada' && !reason.trim())
      invalid.justificativa = 'Descreva o que o estudante precisa ajustar.';
    setErrors(invalid);
    setMessage(Object.values(invalid)[0] || '');
    if (Object.keys(invalid).length || !pending) return;
    setBusy(true);
    try {
      const r = await api.request<Deposit>(
        `/turmas/${classId}/entregas-finais/${item.id_etapa}/parecer`,
        {
          method: 'POST',
          body: JSON.stringify({
            id_entrega: pending.id_entrega,
            parecer: decision,
            justificativa: reason.trim() || null,
          }),
        },
        true,
      );
      onChanged(r.body.data, r.body.message || 'Conferência registrada.');
    } catch (e) {
      setMessage(failure(e));
      if (e instanceof ApiError) setErrors(e.fields);
      sessionError(e, onSessionEnded);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section aria-labelledby="conferencia">
      <div className="section-heading">
        <span>01</span>
        <h2 id="conferencia">Conferência</h2>
      </div>
      {!pending ? (
        <div className="academic-empty">
          {item.situacao === 'aceita'
            ? 'Entrega aceita. O trabalho está concluído e a nota final, liberada para lançamento.'
            : 'Nenhuma versão aguardando conferência no momento.'}
        </div>
      ) : (
        <form
          className="review-form"
          onSubmit={submit}
          aria-label="Conferir entrega definitiva"
          noValidate
          aria-busy={busy}
        >
          {message && <Notice message={message} />}
          <p className="academic-hint">
            Versão {pending.versao}. O PDF deve reunir: {item.componentes.join(', ').toLowerCase()}.
          </p>
          <fieldset
            className={`decision-field ${errors.parecer ? 'invalid' : ''}`}
            disabled={busy}
            aria-describedby={errors.parecer ? 'conferencia-erro' : undefined}
          >
            <legend>Resultado da conferência</legend>
            <div className="type-options">
              {(
                [
                  ['aceita', 'Aceitar entrega', 'Conclui o TCC e libera a nota final.', 'check'],
                  [
                    'rejeitada',
                    'Devolver para ajustes',
                    'O estudante envia uma nova versão.',
                    'clock',
                  ],
                ] as const
              ).map(([value, label, hint, icon]) => (
                <label
                  key={value}
                  className={`type-option ${decision === value ? 'selected' : ''}`}
                >
                  <input
                    type="radio"
                    name="conferencia"
                    value={value}
                    checked={decision === value}
                    onChange={() => {
                      setDecision(value);
                      setErrors({});
                      setMessage('');
                    }}
                  />
                  <span className="type-icon">
                    <Icon name={icon} size={22} />
                  </span>
                  <span>
                    <strong>{label}</strong>
                    <small>{hint}</small>
                  </span>
                  <span className="radio-mark" aria-hidden="true">
                    {decision === value && <span />}
                  </span>
                </label>
              ))}
            </div>
            {errors.parecer && (
              <small className="field-error" id="conferencia-erro">
                {errors.parecer}
              </small>
            )}
          </fieldset>
          <AcademicField
            name="justificativa"
            label={decision === 'rejeitada' ? 'Justificativa' : 'Observações (opcional)'}
            error={errors.justificativa}
          >
            <textarea
              {...fieldProps('justificativa', errors)}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              maxLength={4000}
              disabled={busy}
              required={decision === 'rejeitada'}
            />
          </AcademicField>
          <button className="primary" disabled={busy}>
            {busy ? 'Registrando…' : 'Registrar conferência'}
          </button>
        </form>
      )}
    </section>
  );
}
