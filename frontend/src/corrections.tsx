import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api, ApiError } from './api';
import { Icon, Notice } from './components';
import './defenses.css';
import './corrections.css';
import { dateTime, failure, gradeText } from './defenses';
import { download } from './documents';
import { hashParam } from './navigation';

/** UC11 · situação da validação (RN05). */
export type CorrectionStatus = 'aguardando_envio' | 'pendente' | 'aprovado' | 'correcoes_pendentes';
export interface CorrectionDelivery {
  id_entrega: number;
  versao: number;
  nome_arquivo: string;
  tamanho_bytes: number;
  data_envio: string;
  fora_prazo: boolean;
  situacao: Exclude<CorrectionStatus, 'aguardando_envio'>;
  parecer: string | null;
  data_validacao: string | null;
  validador: string | null;
}
export interface CorrectionRequest {
  id_solicitacao: number;
  id_banca: number;
  descricao: string;
  prazo: string;
  prazo_vencido: boolean;
  data_registro: string;
  situacao: CorrectionStatus;
  situacao_label: string;
  trabalho: {
    id_trabalho_tcc: number;
    titulo: string;
    modalidade: string;
    nivel: number;
    codigo_turma: string;
  };
  estudante: { nome: string; matricula: string };
  orientador: string | null;
  defesa: { data_inicio: string; local: string; resultado: string; media_final: string | null };
  ata: { assinada: boolean; liberada: boolean };
  em_analise: number | null;
  entregas: CorrectionDelivery[];
  pode_enviar?: boolean;
  pode_validar?: boolean;
}
type SessionProps = { onSessionEnded: (message: string) => void };

export const STATUS_LABELS: Record<CorrectionStatus, string> = {
  aguardando_envio: 'Aguardando envio',
  pendente: 'Aguardando parecer',
  aprovado: 'Aprovado',
  correcoes_pendentes: 'Correções pendentes',
};
const STATUS_TONES: Record<CorrectionStatus, string> = {
  aguardando_envio: 'neutral',
  pendente: 'pend',
  aprovado: 'ok',
  correcoes_pendentes: 'late',
};

export function StatusTag({ status }: { status: CorrectionStatus }) {
  return <span className={`status-tag ${STATUS_TONES[status]}`}>{STATUS_LABELS[status]}</span>;
}

export const dateOnly = (value: string) =>
  new Intl.DateTimeFormat('pt-BR', { timeZone: 'UTC' }).format(new Date(`${value}T00:00:00Z`));

export const fileSize = (bytes: number) =>
  bytes >= 1024 * 1024
    ? `${(bytes / 1024 / 1024).toFixed(1).replace('.', ',')} MB`
    : `${Math.max(1, Math.round(bytes / 1024))} KB`;

function deliveryUrl(request: CorrectionRequest, delivery: CorrectionDelivery) {
  return `/correcoes/${request.id_solicitacao}/entregas/${delivery.id_entrega}/arquivo`;
}

function DeliveryHistory({
  request,
  onDownload,
  busy,
}: {
  request: CorrectionRequest;
  onDownload: (delivery: CorrectionDelivery) => void;
  busy: boolean;
}) {
  if (!request.entregas.length)
    return <p className="academic-hint">Nenhuma versão corrigida enviada até o momento.</p>;
  return (
    <div className="academic-table-wrap">
      <table className="academic-table correction-history">
        <caption className="sr-only">Histórico de versões corrigidas</caption>
        <thead>
          <tr>
            <th scope="col">Versão</th>
            <th scope="col">Envio</th>
            <th scope="col">Situação</th>
            <th scope="col">Parecer do orientador</th>
            <th scope="col">
              <span className="sr-only">Arquivo</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {request.entregas.map((delivery) => (
            <tr key={delivery.id_entrega}>
              <td>
                <strong>v{delivery.versao}</strong>
                <small className="cell-note">{fileSize(delivery.tamanho_bytes)}</small>
              </td>
              <td>
                {dateTime(delivery.data_envio)}
                {delivery.fora_prazo && <small className="cell-note late">Fora do prazo</small>}
              </td>
              <td>
                <StatusTag status={delivery.situacao} />
              </td>
              <td>
                {delivery.data_validacao ? (
                  <>
                    <span className="academic-summary">
                      {delivery.parecer || 'Sem justificativa.'}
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
                  disabled={busy}
                  onClick={() => onDownload(delivery)}
                  aria-label={`Baixar versão ${delivery.versao}`}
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

function RequestFacts({
  request,
  viewer,
}: {
  request: CorrectionRequest;
  viewer: 'orientador' | 'estudante';
}) {
  return (
    <div className="defense-summary correction-summary">
      <span className="eyebrow">
        TCC {request.trabalho.nivel} · {request.trabalho.codigo_turma}
      </span>
      <h3>{request.trabalho.titulo}</h3>
      <dl>
        {viewer === 'orientador' ? (
          <div>
            <dt>Estudante</dt>
            <dd>
              {request.estudante.nome} · {request.estudante.matricula}
            </dd>
          </div>
        ) : (
          <div>
            <dt>Orientador</dt>
            <dd>{request.orientador || '—'}</dd>
          </div>
        )}
        <div>
          <dt>Defesa</dt>
          <dd>
            {dateTime(request.defesa.data_inicio)} · {request.defesa.local}
          </dd>
        </div>
        <div>
          <dt>Resultado da banca</dt>
          <dd>
            Aprovado com Correções
            {request.defesa.media_final && ` · média ${gradeText(request.defesa.media_final)}`}
          </dd>
        </div>
        <div>
          <dt>Prazo para reenvio</dt>
          <dd>
            {dateOnly(request.prazo)}
            {request.prazo_vencido && request.situacao !== 'aprovado' && (
              <span className="status-tag late inline">Prazo vencido</span>
            )}
          </dd>
        </div>
        <div>
          <dt>Situação da validação</dt>
          <dd>
            <StatusTag status={request.situacao} />
          </dd>
        </div>
        <div>
          <dt>Ata assinada</dt>
          <dd>
            {request.ata.liberada
              ? 'Liberada ao estudante'
              : request.ata.assinada
                ? 'Registrada · aguardando aprovação das correções'
                : 'Ainda não registrada'}
          </dd>
        </div>
      </dl>
      <h4>Correções solicitadas pela banca</h4>
      <p className="academic-summary">{request.descricao}</p>
    </div>
  );
}

/* ------------------------------------------------------------------ orientador */

function requestedId() {
  const value = new URLSearchParams(window.location.hash.split('?')[1]).get('solicitacao');
  return value && /^\d+$/.test(value) ? Number(value) : null;
}

export function CorrectionReview({ onSessionEnded }: SessionProps) {
  const [list, setList] = useState<CorrectionRequest[] | null>(null);
  const [selected, setSelected] = useState<CorrectionRequest | null>(null);
  const [message, setMessage] = useState('');
  const [success, setSuccess] = useState('');
  const [loading, setLoading] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [onlyPending, setOnlyPending] = useState(false);

  function handle(error: unknown) {
    if (error instanceof ApiError && error.status === 401)
      onSessionEnded('Sua sessão expirou. Entre novamente.');
    else setMessage(failure(error));
  }

  useEffect(() => {
    let active = true;
    setLoading(true);
    api
      .request<CorrectionRequest[]>('/orientacoes/correcoes', {}, true)
      .then((result) => {
        if (!active) return;
        setList(result.body.data);
        const wanted = requestedId();
        if (wanted) {
          const match = result.body.data.find((item) => item.id_solicitacao === wanted);
          if (match) setSelected(match);
          else setMessage('Solicitação não encontrada entre os trabalhos que você orienta.');
        }
      })
      .catch((error) => {
        if (active) handle(error);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [attempt]);

  async function open(id: number) {
    setMessage('');
    setSuccess('');
    setLoading(true);
    try {
      const result = await api.request<CorrectionRequest>(`/orientacoes/correcoes/${id}`, {}, true);
      setSelected(result.body.data);
      window.history.replaceState(null, '', `#/correcoes?solicitacao=${id}`);
    } catch (error) {
      handle(error);
    } finally {
      setLoading(false);
    }
  }

  function back() {
    setSelected(null);
    setMessage('');
    setSuccess('');
    window.history.replaceState(null, '', '#/correcoes');
    setAttempt((value) => value + 1);
  }

  const items = (list || []).filter((item) => !onlyPending || item.situacao === 'pendente');
  const waiting = (list || []).filter((item) => item.situacao === 'pendente').length;

  return (
    <section className="defense-portal corrections-page">
      <div className="page-intro">
        <span className="eyebrow">ACOMPANHAMENTO PÓS-DEFESA</span>
        <h2>{selected ? 'Validar correções' : 'Correções dos orientandos'}</h2>
        <p>
          {selected
            ? 'Abra a versão corrigida, confira se as correções solicitadas pela banca foram atendidas e registre seu parecer.'
            : 'Trabalhos aprovados com correções em que você é o orientador responsável.'}
        </p>
      </div>
      {message && (
        <Notice message={message}>
          <button
            className="text-button"
            type="button"
            onClick={() => {
              setMessage('');
              if (selected) void open(selected.id_solicitacao);
              else setAttempt((value) => value + 1);
            }}
          >
            Tentar novamente
          </button>
        </Notice>
      )}
      {success && <Notice success message={success} />}
      {loading && !list && <p role="status">Carregando correções…</p>}
      {!selected && list && (
        <>
          <div className="correction-toolbar" role="group" aria-label="Filtrar correções">
            <button
              type="button"
              className={!onlyPending ? 'chip-button active' : 'chip-button'}
              aria-pressed={!onlyPending}
              onClick={() => setOnlyPending(false)}
            >
              Todas ({list.length})
            </button>
            <button
              type="button"
              className={onlyPending ? 'chip-button active' : 'chip-button'}
              aria-pressed={onlyPending}
              onClick={() => setOnlyPending(true)}
            >
              Aguardando seu parecer ({waiting})
            </button>
          </div>
          {!items.length && (
            <div className="empty-state">
              <Icon name="check" size={32} />
              <h3>
                {onlyPending
                  ? 'Nenhuma versão aguardando parecer'
                  : 'Nenhuma correção a acompanhar'}
              </h3>
              <p>
                Quando uma banca aprovar com correções um trabalho que você orienta, a solicitação
                aparecerá aqui. Você é avisado por e-mail quando o estudante enviar a versão
                corrigida.
              </p>
            </div>
          )}
          <div className="defense-list">
            {items.map((item) => (
              <article className="defense-card correction-card" key={item.id_solicitacao}>
                <div className="correction-card-head">
                  <span className="eyebrow">
                    {item.estudante.nome} · TCC {item.trabalho.nivel}
                  </span>
                  <StatusTag status={item.situacao} />
                </div>
                <h3>{item.trabalho.titulo}</h3>
                <small>
                  Prazo para reenvio: {dateOnly(item.prazo)}
                  {item.prazo_vencido && item.situacao !== 'aprovado' && ' · vencido'} ·{' '}
                  {item.entregas.length} versão(ões) enviada(s)
                </small>
                <button
                  className={item.situacao === 'pendente' ? 'primary' : 'secondary'}
                  onClick={() => open(item.id_solicitacao)}
                >
                  {item.situacao === 'pendente' ? 'Analisar versão corrigida' : 'Ver histórico'}{' '}
                  <Icon name="arrow" size={16} />
                </button>
              </article>
            ))}
          </div>
        </>
      )}
      {selected && (
        <>
          <button className="text-button" onClick={back}>
            Voltar às correções dos orientandos
          </button>
          <RequestFacts request={selected} viewer="orientador" />
          <ReviewForm
            key={`${selected.id_solicitacao}-${selected.em_analise}`}
            request={selected}
            onDecided={(updated, notice) => {
              setSelected(updated);
              setSuccess(notice);
              setMessage('');
            }}
            onError={handle}
          />
          <section aria-labelledby="historico-versoes">
            <div className="section-heading">
              <span>02</span>
              <h2 id="historico-versoes">Histórico de versões</h2>
            </div>
            <DeliveryHistory
              request={selected}
              busy={false}
              onDownload={(delivery) =>
                void download(deliveryUrl(selected, delivery), delivery.nome_arquivo).catch(handle)
              }
            />
          </section>
        </>
      )}
    </section>
  );
}

type Decision = 'aprovado' | 'correcoes_pendentes';

function ReviewForm({
  request,
  onDecided,
  onError,
}: {
  request: CorrectionRequest;
  onDecided: (request: CorrectionRequest, message: string) => void;
  onError: (error: unknown) => void;
}) {
  const [decision, setDecision] = useState<Decision | ''>('');
  const [reason, setReason] = useState('');
  const [errors, setErrors] = useState<{ parecer?: string; justificativa?: string }>({});
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [opened, setOpened] = useState(false);
  const decisionRef = useRef<HTMLFieldSetElement>(null);
  const current = request.entregas.find((item) => item.id_entrega === request.em_analise) || null;

  if (!current) {
    return (
      <section aria-labelledby="versao-analise">
        <div className="section-heading">
          <span>01</span>
          <h2 id="versao-analise">Versão em análise</h2>
        </div>
        <div className="academic-empty">
          {request.situacao === 'aprovado'
            ? 'As correções já foram aprovadas. A aprovação não substitui a validação da entrega definitiva pelo Professor da Disciplina.'
            : request.situacao === 'correcoes_pendentes'
              ? 'Você registrou correções pendentes. Aguarde o estudante enviar uma nova versão.'
              : 'O estudante ainda não enviou a versão corrigida para análise.'}
        </div>
      </section>
    );
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const found: typeof errors = {};
    // UC_11_FE_01: sem parecer, destaca o campo e mantém os demais dados.
    if (!decision) found.parecer = 'Selecione o parecer para concluir a validação';
    else if (decision === 'correcoes_pendentes' && !reason.trim())
      found.justificativa = 'Descreva os ajustes ainda necessários.';
    setErrors(found);
    if (Object.keys(found).length) {
      setMessage(found.parecer || found.justificativa || '');
      if (found.parecer) decisionRef.current?.querySelector('input')?.focus();
      else document.getElementById('justificativa-parecer')?.focus();
      return;
    }
    setBusy(true);
    setMessage('');
    try {
      const result = await api.request<CorrectionRequest>(
        `/orientacoes/correcoes/${request.id_solicitacao}/parecer`,
        {
          method: 'POST',
          body: JSON.stringify({
            id_entrega: current!.id_entrega,
            parecer: decision,
            justificativa: reason.trim() || null,
          }),
        },
        true,
      );
      onDecided(result.body.data, result.body.message || 'Parecer registrado com sucesso!');
    } catch (error) {
      if (error instanceof ApiError) {
        setErrors(error.fields as typeof errors);
        if (error.status === 401) onError(error);
        else setMessage(error.message);
      } else setMessage(failure(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="versao-analise">
      <div className="section-heading">
        <span>01</span>
        <h2 id="versao-analise">Versão em análise</h2>
      </div>
      <div className="document-box current-version">
        <div>
          <h3>
            Versão {current.versao} · {current.nome_arquivo}
          </h3>
          <p className="academic-hint">
            Enviada em {dateTime(current.data_envio)} (horário de Manaus) ·{' '}
            {fileSize(current.tamanho_bytes)}
            {current.fora_prazo && (
              <span className="status-tag late inline">Enviada fora do prazo</span>
            )}
          </p>
        </div>
        <button
          className="secondary"
          type="button"
          onClick={() =>
            void download(deliveryUrl(request, current), current.nome_arquivo)
              .then(() => setOpened(true))
              .catch(onError)
          }
        >
          <Icon name="file" size={16} /> Abrir versão corrigida
        </button>
      </div>
      {message && <Notice message={message} />}
      <form className="review-form" onSubmit={submit} noValidate aria-busy={busy}>
        <fieldset
          ref={decisionRef}
          className={`decision-field ${errors.parecer ? 'invalid' : ''}`}
          disabled={busy}
          aria-describedby={errors.parecer ? 'parecer-erro' : undefined}
        >
          <legend>Parecer do Orientador</legend>
          <div className="type-options">
            {(
              [
                ['aprovado', 'Aprovado', 'As correções solicitadas foram atendidas.', 'check'],
                [
                  'correcoes_pendentes',
                  'Correções pendentes',
                  'Ainda há ajustes; o estudante envia nova versão.',
                  'clock',
                ],
              ] as const
            ).map(([value, label, hint, icon]) => (
              <label key={value} className={`type-option ${decision === value ? 'selected' : ''}`}>
                <input
                  type="radio"
                  name="parecer"
                  value={value}
                  checked={decision === value}
                  aria-invalid={!!errors.parecer}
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
            <small className="field-error" id="parecer-erro">
              {errors.parecer}
            </small>
          )}
        </fieldset>
        <div className="field full">
          <label htmlFor="justificativa-parecer">
            Justificativa{' '}
            {decision !== 'correcoes_pendentes' && <span className="optional">(opcional)</span>}
          </label>
          <textarea
            id="justificativa-parecer"
            value={reason}
            onChange={(event) => {
              setReason(event.target.value);
              if (errors.justificativa) setErrors({});
            }}
            maxLength={4000}
            disabled={busy}
            required={decision === 'correcoes_pendentes'}
            aria-invalid={!!errors.justificativa}
            aria-describedby={errors.justificativa ? 'justificativa-erro' : 'justificativa-dica'}
            placeholder={
              decision === 'correcoes_pendentes'
                ? 'Descreva os ajustes que ainda precisam ser feitos.'
                : 'Observações para o estudante (opcional).'
            }
          />
          {errors.justificativa ? (
            <small className="field-error" id="justificativa-erro">
              {errors.justificativa}
            </small>
          ) : (
            <small id="justificativa-dica">
              O parecer fica vinculado à versão {current.versao}, com seu nome, data e hora.
            </small>
          )}
        </div>
        {!opened && (
          <p className="academic-hint">
            Recomendado: abra a versão corrigida antes de registrar o parecer.
          </p>
        )}
        <button className="primary" disabled={busy}>
          {busy ? 'Registrando…' : 'Registrar parecer'}
        </button>
      </form>
    </section>
  );
}

/* ------------------------------------------------------------------- estudante */

export function StudentCorrections({ onSessionEnded }: SessionProps) {
  const [items, setItems] = useState<CorrectionRequest[] | null>(null);
  const [message, setMessage] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    api
      .request<CorrectionRequest[]>('/minhas-correcoes', {}, true)
      .then((result) => {
        if (active) setItems(result.body.data);
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ApiError && error.status === 401)
          onSessionEnded('Sua sessão expirou. Entre novamente.');
        else setMessage(failure(error));
      });
    return () => {
      active = false;
    };
  }, [attempt]);
  if (message)
    return (
      <Notice message={message}>
        <button
          className="text-button"
          type="button"
          onClick={() => {
            setMessage('');
            setAttempt((value) => value + 1);
          }}
        >
          Tentar novamente
        </button>
      </Notice>
    );
  if (!items) return <p role="status">Carregando correções…</p>;
  if (!items.length) return null;
  return <CorrectionList items={items} setItems={setItems} onSessionEnded={onSessionEnded} />;
}

function CorrectionList({
  items,
  setItems,
  onSessionEnded,
}: SessionProps & {
  items: CorrectionRequest[];
  setItems: React.Dispatch<React.SetStateAction<CorrectionRequest[] | null>>;
}) {
  // FA02 (UC12): o atalho do dashboard leva direto à solicitação indicada.
  useEffect(() => {
    const wanted = hashParam('solicitacao');
    if (wanted)
      document.getElementById(`solicitacao-${wanted}`)?.scrollIntoView({ block: 'start' });
  }, []);
  return (
    <section aria-labelledby="minhas-correcoes" className="student-corrections">
      <div className="section-heading">
        <span>01</span>
        <h2 id="minhas-correcoes">Correções solicitadas pela banca</h2>
      </div>
      {items.map((item) => (
        <StudentRequest
          key={item.id_solicitacao}
          request={item}
          onChanged={(updated) =>
            setItems((current) =>
              (current || []).map((entry) =>
                entry.id_solicitacao === updated.id_solicitacao ? updated : entry,
              ),
            )
          }
          onSessionEnded={onSessionEnded}
        />
      ))}
    </section>
  );
}

function StudentRequest({
  request,
  onChanged,
  onSessionEnded,
}: {
  request: CorrectionRequest;
  onChanged: (request: CorrectionRequest) => void;
  onSessionEnded: (message: string) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [message, setMessage] = useState('');
  const [success, setSuccess] = useState('');
  const [busy, setBusy] = useState(false);
  const latest = request.entregas[0];
  function handle(error: unknown) {
    if (error instanceof ApiError && error.status === 401)
      onSessionEnded('Sua sessão expirou. Entre novamente.');
    else setMessage(failure(error));
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    setMessage('');
    setSuccess('');
    if (!file) {
      setMessage('Selecione o PDF da versão corrigida.');
      return;
    }
    if (file.size > 50 * 1024 * 1024) {
      setMessage('Envie um PDF de até 50 MB.');
      return;
    }
    setBusy(true);
    try {
      const form = new FormData();
      form.set('arquivo', file);
      const result = await api.request<CorrectionRequest>(
        `/correcoes/${request.id_solicitacao}/entregas`,
        { method: 'POST', body: form },
        true,
      );
      onChanged(result.body.data);
      setSuccess(result.body.message || 'Versão corrigida enviada.');
      setFile(null);
    } catch (error) {
      handle(error);
    } finally {
      setBusy(false);
    }
  }
  return (
    <article
      className="academic-box correction-request"
      id={`solicitacao-${request.id_solicitacao}`}
    >
      <RequestFacts request={request} viewer="estudante" />
      {message && <Notice message={message} />}
      {success && <Notice success message={success} />}
      {request.situacao === 'pendente' && (
        <p className="inline-status pend">
          <Icon name="clock" size={18} /> A versão {latest.versao} está com seu orientador para
          análise. Você será avisado por e-mail quando o parecer for registrado.
        </p>
      )}
      {request.situacao === 'correcoes_pendentes' && latest?.parecer && (
        <div className="inline-status late">
          <Icon name="chat" size={18} />
          <div>
            <strong>Ajustes ainda necessários (versão {latest.versao})</strong>
            <p className="academic-summary">{latest.parecer}</p>
          </div>
        </div>
      )}
      {request.situacao === 'aprovado' && (
        <p className="inline-status ok">
          <Icon name="check" size={18} />
          {request.ata.liberada
            ? 'Correções aprovadas. Sua ata assinada está liberada para download abaixo.'
            : 'Correções aprovadas. A ata assinada será liberada assim que o arquivo assinado for registrado.'}
        </p>
      )}
      {request.pode_enviar && (
        <form
          className="document-box"
          onSubmit={submit}
          aria-label="Enviar versão corrigida"
          noValidate
        >
          <h3>
            {request.entregas.length
              ? `Enviar nova versão (v${request.entregas.length + 1})`
              : 'Enviar versão corrigida'}
          </h3>
          <p className="academic-hint">
            PDF de até 50 MB, com as correções solicitadas pela banca.
            {request.prazo_vencido
              ? ' O prazo terminou; o envio continua possível, mas fica registrado como fora do prazo.'
              : ` Prazo: ${dateOnly(request.prazo)}.`}
          </p>
          <div className="field">
            <label htmlFor={`correcao-${request.id_solicitacao}`}>
              Arquivo da versão corrigida
            </label>
            <input
              id={`correcao-${request.id_solicitacao}`}
              type="file"
              accept="application/pdf,.pdf"
              onChange={(event) => setFile(event.target.files?.[0] || null)}
              disabled={busy}
            />
          </div>
          <button className="primary" disabled={busy}>
            {busy ? 'Enviando…' : 'Enviar para o orientador'}
          </button>
        </form>
      )}
      <h4 className="history-title">Histórico de versões</h4>
      <DeliveryHistory
        request={request}
        busy={busy}
        onDownload={(delivery) =>
          void download(deliveryUrl(request, delivery), delivery.nome_arquivo).catch(handle)
        }
      />
    </article>
  );
}
