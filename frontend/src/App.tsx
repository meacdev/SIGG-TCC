import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { api, ApiError } from './api';
import {
  Field,
  Icon,
  Notice,
  Password,
  PasswordRules,
  inputA11y,
  type IconName,
} from './components';
import type { Course, FieldErrors, FormValues, User } from './types';
import { contactInput, emptyForm, fromUser, payload, validEmail, validate } from './validation';
import { RecoveryForm } from './RecoveryForm';
import { Classes } from './classes';
import { Enrollments } from './enrollments';
import { Works } from './works';
import { Meetings } from './meetings';
import { Monitoring } from './monitoring';
import { DefenseManagement, ManuscriptAccess } from './defense-management';
import { Defenses } from './defenses';
import { StudentDocuments, VerifyDocument } from './documents';
import { CorrectionReview } from './corrections';
import { Dashboard } from './dashboard';
import { FinalDeliveries } from './final-deposit';
import { Reports } from './reports';
import { canAccess, landingPage, type AcademicPage } from './navigation';
import { Users } from './users';
import { AcceptInvite, ConfirmEmail } from './invites';
import './academic.css';

type Page =
  | 'cadastro'
  | 'entrar'
  | 'recuperar-senha'
  | 'painel'
  | 'perfil'
  | 'turmas'
  | 'matriculas'
  | 'trabalhos'
  | 'reunioes'
  | 'monitoramento'
  | 'organizar-defesas'
  | 'manuscrito-banca'
  | 'bancas'
  | 'correcoes'
  | 'entregas-finais'
  | 'relatorios'
  | 'documentos'
  | 'verificar-documento'
  | 'usuarios'
  | 'aceitar-convite'
  | 'confirmar-email';
const currentPage = (): Page => {
  const page = window.location.hash.replace('#/', '').split('?')[0];
  return [
    'entrar',
    'recuperar-senha',
    'painel',
    'perfil',
    'turmas',
    'matriculas',
    'trabalhos',
    'reunioes',
    'monitoramento',
    'organizar-defesas',
    'manuscrito-banca',
    'bancas',
    'correcoes',
    'entregas-finais',
    'relatorios',
    'documentos',
    'verificar-documento',
    'usuarios',
    'aceitar-convite',
    'confirmar-email',
  ].includes(page)
    ? (page as Page)
    : 'cadastro';
};
const navigate = (page: Page) => {
  window.location.hash = `/${page}`;
};

const TITLES: Record<Page, string> = {
  cadastro: 'Crie sua conta',
  entrar: 'Entrar',
  'recuperar-senha': 'Recuperar senha',
  painel: 'Dashboard',
  perfil: 'Meu cadastro',
  turmas: 'Turmas',
  matriculas: 'Matrículas',
  trabalhos: 'Trabalhos',
  reunioes: 'Reuniões',
  monitoramento: 'Monitorar Prazos',
  'organizar-defesas': 'Organizar defesas',
  'manuscrito-banca': 'Manuscrito da defesa',
  bancas: 'Minhas bancas',
  correcoes: 'Validar correções',
  'entregas-finais': 'Entregas finais',
  relatorios: 'Relatórios',
  documentos: 'Atas e correções',
  'verificar-documento': 'Verificar documento',
  usuarios: 'Usuários',
  'aceitar-convite': 'Ativar conta',
  'confirmar-email': 'Confirmar e-mail',
};

const roleLabel = (user: User) =>
  user.perfis.includes('coordenador')
    ? 'Coordenador(a) de curso'
    : user.perfis.includes('administrador')
      ? 'Administração · secretaria'
      : user.professor
        ? 'Professor(a)'
        : user.estudante
          ? 'Estudante'
          : 'Usuário';

type NavLink<P extends Page = Page> = { page: P; label: string; icon: IconName };
const ACADEMIC_LINKS: NavLink<AcademicPage>[] = [
  { page: 'painel', label: 'Dashboard', icon: 'grid' },
  { page: 'perfil', label: 'Meu cadastro', icon: 'user' },
  { page: 'turmas', label: 'Turmas', icon: 'users' },
  { page: 'matriculas', label: 'Matrículas', icon: 'cap' },
  { page: 'trabalhos', label: 'Trabalhos', icon: 'book' },
  { page: 'reunioes', label: 'Reuniões', icon: 'chat' },
  { page: 'monitoramento', label: 'Monitorar Prazos', icon: 'clock' },
  { page: 'organizar-defesas', label: 'Organizar defesas', icon: 'cal' },
  { page: 'bancas', label: 'Minhas bancas', icon: 'users' },
  { page: 'correcoes', label: 'Validar correções', icon: 'check' },
  { page: 'entregas-finais', label: 'Entregas finais', icon: 'shield' },
  { page: 'relatorios', label: 'Relatórios', icon: 'file' },
  { page: 'documentos', label: 'Atas e correções', icon: 'file' },
  { page: 'usuarios', label: 'Usuários', icon: 'shield' },
];
const ACCESS_LINKS: NavLink[] = [
  { page: 'entrar', label: 'Entrar', icon: 'key' },
  { page: 'cadastro', label: 'Criar conta', icon: 'plus' },
  { page: 'recuperar-senha', label: 'Recuperar senha', icon: 'shield' },
  { page: 'verificar-documento', label: 'Verificar documento', icon: 'file' },
];

function errorDetails(error: unknown): { message: string; fields: FieldErrors } {
  if (!(error instanceof ApiError))
    return { message: 'Não foi possível concluir a operação. Tente novamente.', fields: {} };
  const fields: FieldErrors = { ...error.fields };
  if (['UC_01_M03', 'UC_01_M04', 'UC_01_M05'].includes(error.code))
    fields.email_usuario = error.message;
  if (error.code === 'SENHA_INVALIDA') fields.senha = error.message;
  if (['CPF_INVALIDO', 'CPF_DUPLICADO'].includes(error.code)) fields.cpf_usuario = error.message;
  if (error.code === 'TELEFONE_INVALIDO') fields.telefone_usuario = error.message;
  if (error.code === 'URL_INVALIDA') fields.url_lattes_professor = error.message;
  if (error.code === 'MATRICULA_DUPLICADA') fields.matricula_estudante = error.message;
  if (error.code === 'CURSO_INVALIDO') fields.id_curso = error.message;
  return { message: error.message, fields };
}

export function App() {
  const [page, setPage] = useState<Page>(currentPage);
  const returnAfterLogin = useRef('');
  const [notice, setNotice] = useState('');
  const [email, setEmail] = useState('');
  const academicPage = (
    page === 'manuscrito-banca' || ACADEMIC_LINKS.some((link) => link.page === page) ? page : null
  ) as AcademicPage | null;
  const protectedPage = academicPage !== null;
  const [menuOpen, setMenuOpen] = useState(false);
  const [me, setMe] = useState<User | null>(() => api.sessionUser());
  useEffect(() => {
    const change = () => {
      setPage(currentPage());
      setNotice('');
      setMenuOpen(false);
    };
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, []);
  useEffect(() => {
    document.title = `${TITLES[page]} · SIGG-TCC`;
    window.scrollTo(0, 0);
    if (protectedPage && !api.hasSession()) {
      // Em modo estrito o efeito roda duas vezes; a segunda já vê #/entrar e não deve apagar o destino.
      if (!window.location.hash.startsWith('#/entrar'))
        returnAfterLogin.current = window.location.hash;
      navigate('entrar');
    }
  }, [page]);
  // Página fora do perfil aberta pelo endereço: volta para "Meu cadastro" (o backend também bloqueia).
  const forbidden = !!(academicPage && me && api.hasSession() && !canAccess(academicPage, me));
  useEffect(() => {
    if (!forbidden) return;
    window.history.replaceState(null, '', '#/perfil');
    setPage('perfil');
  }, [forbidden]);
  // Identificação do usuário na barra superior; falhas ficam a cargo de cada tela.
  const needsIdentity = protectedPage && api.hasSession() && !me;
  useEffect(() => {
    if (!needsIdentity) return;
    let active = true;
    api
      .profile()
      .then((result) => {
        if (active) setMe(result.body.data);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [needsIdentity]);

  function sessionEnded(message: string) {
    setMe(null);
    api.clearSession();
    setPage('entrar');
    // Replace the hash without triggering the listener that clears the feedback.
    window.history.replaceState(null, '', '#/entrar');
    setNotice(message);
  }

  async function logout() {
    try {
      await api.logout();
      sessionEnded('Você saiu da sua conta.');
    } catch {
      sessionEnded(
        'Você saiu deste navegador. Não foi possível encerrar a sessão no servidor; ela expirará por inatividade.',
      );
    }
  }

  const signedIn = protectedPage && api.hasSession();
  const view = forbidden ? null : page;
  // Sem os perfis ainda carregados, mostra só o que todo usuário logado pode usar.
  const links: NavLink[] = signedIn
    ? ACADEMIC_LINKS.filter((link) => (me ? canAccess(link.page, me) : link.page === 'perfil'))
    : ACCESS_LINKS;
  const initials = (me?.nome_usuario || '')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .map((part, index, parts) => (index === 0 || index === parts.length - 1 ? part[0] : ''))
    .join('')
    .slice(0, 2)
    .toUpperCase();

  return (
    <div className="app-shell">
      <a
        className="skip-link"
        href="#main-content"
        onClick={(event) => {
          event.preventDefault();
          document.getElementById('main-content')?.focus();
        }}
      >
        Ir para o conteúdo
      </a>
      <aside className={`side ${menuOpen ? 'open' : ''}`} aria-label="Navegação principal">
        <a className="brand" href={signedIn ? `#/${landingPage(me)}` : '#/entrar'}>
          <span className="brand-symbol">
            <Icon name="cap" size={24} />
          </span>
          <span>
            SIGG<span className="brand-dash">-</span>TCC<small>GESTÃO E GOVERNANÇA</small>
          </span>
        </a>
        <button
          type="button"
          className="icon-btn menu-btn"
          aria-label={menuOpen ? 'Fechar menu' : 'Abrir menu'}
          aria-expanded={menuOpen}
          aria-controls="side-nav"
          onClick={() => setMenuOpen((open) => !open)}
        >
          <Icon name={menuOpen ? 'close' : 'menu'} size={20} />
        </button>
        <div className="side-body" id="side-nav">
          <p className="side-label">{signedIn ? 'ÁREA ACADÊMICA' : 'ACESSO AO PORTAL'}</p>
          <nav aria-label={signedIn ? 'Área acadêmica' : 'Acesso'}>
            {links.map((link) => (
              <a
                key={link.page}
                href={`#/${link.page}`}
                aria-current={page === link.page ? 'page' : undefined}
              >
                <Icon name={link.icon} size={18} />
                {link.label}
              </a>
            ))}
          </nav>
          {!signedIn && (
            <p className="side-note">
              Um ponto de encontro para estudantes e docentes em cada etapa do trabalho de conclusão
              de curso.
            </p>
          )}
        </div>
        <div className="side-foot">
          <b className="uea">UEA</b>
          <span>
            NUCOMP
            <br />
            Núcleo de Computação
          </span>
        </div>
        <span className="panel-grid" aria-hidden="true" />
      </aside>
      <div className="workspace">
        <header className="topbar">
          <p className="topbar-path">
            Portal acadêmico <span className="topbar-divider">/</span> {TITLES[page]}
          </p>
          {signedIn ? (
            <div className="top-right">
              {me && (
                <div className="who">
                  <span className="avatar" aria-hidden="true">
                    {initials}
                  </span>
                  <div>
                    <strong>{me.nome_usuario}</strong>
                    <small>{roleLabel(me)}</small>
                  </div>
                </div>
              )}
              <button className="text-button" onClick={logout}>
                Sair da conta <Icon name="arrow" size={16} />
              </button>
            </div>
          ) : (
            <span className="top-right">
              {page === 'cadastro' ? 'Já tem uma conta?' : 'Ainda não tem conta?'}{' '}
              <a href={page === 'cadastro' ? '#/entrar' : '#/cadastro'}>
                {page === 'cadastro' ? 'Entrar' : 'Cadastre-se'} <span aria-hidden="true">↗</span>
              </a>
            </span>
          )}
        </header>
        <main id="main-content" tabIndex={-1} className={signedIn ? 'main-wide' : 'main-narrow'}>
          {page === 'cadastro' && (
            <AccountForm
              key="signup"
              onRegistered={(address) => {
                setEmail(address);
                navigate('entrar');
              }}
            />
          )}
          {page === 'entrar' && (
            <LoginForm
              initialEmail={email}
              notice={notice}
              onLogin={() => {
                const next = returnAfterLogin.current || `#/${landingPage(api.sessionUser())}`;
                returnAfterLogin.current = '';
                setMe(api.sessionUser());
                window.history.replaceState(null, '', next);
                setPage(currentPage());
                setNotice('Login realizado com sucesso!');
              }}
              onForgot={setEmail}
            />
          )}
          {page === 'recuperar-senha' && (
            <RecoveryForm
              initialEmail={email}
              onCompleted={(address) => {
                setEmail(address);
                sessionEnded('Senha redefinida com sucesso!');
              }}
            />
          )}
          {view === 'painel' && api.hasSession() && (
            <Dashboard
              onSessionEnded={sessionEnded}
              userName={me?.nome_usuario}
              initialNotice={notice}
            />
          )}
          {view === 'perfil' && api.hasSession() && (
            <Profile onSessionEnded={sessionEnded} initialNotice={notice} onUserChanged={setMe} />
          )}
          {view === 'turmas' && api.hasSession() && (
            <Classes onSessionEnded={sessionEnded} user={me} />
          )}
          {view === 'matriculas' && api.hasSession() && (
            <Enrollments onSessionEnded={sessionEnded} />
          )}
          {view === 'trabalhos' && api.hasSession() && <Works onSessionEnded={sessionEnded} />}
          {view === 'reunioes' && api.hasSession() && <Meetings onSessionEnded={sessionEnded} />}
          {view === 'organizar-defesas' && api.hasSession() && (
            <DefenseManagement onSessionEnded={sessionEnded} />
          )}
          {view === 'manuscrito-banca' && api.hasSession() && (
            <ManuscriptAccess onSessionEnded={sessionEnded} />
          )}
          {view === 'bancas' && api.hasSession() && <Defenses onSessionEnded={sessionEnded} />}
          {view === 'correcoes' && api.hasSession() && (
            <CorrectionReview onSessionEnded={sessionEnded} />
          )}
          {view === 'entregas-finais' && api.hasSession() && (
            <FinalDeliveries onSessionEnded={sessionEnded} />
          )}
          {view === 'relatorios' && api.hasSession() && <Reports onSessionEnded={sessionEnded} />}
          {view === 'documentos' && api.hasSession() && (
            <StudentDocuments onSessionEnded={sessionEnded} />
          )}
          {page === 'verificar-documento' && <VerifyDocument />}
          {view === 'usuarios' && api.hasSession() && (
            <Users onSessionEnded={sessionEnded} user={me} />
          )}
          {page === 'aceitar-convite' && (
            <AcceptInvite
              onAccepted={(address) => {
                setEmail(address);
                sessionEnded('Conta ativada com sucesso! Entre com seu e-mail e senha.');
              }}
            />
          )}
          {page === 'confirmar-email' && (
            <ConfirmEmail
              onConfirmed={(message) => {
                setEmail('');
                sessionEnded(message);
              }}
            />
          )}
          {view === 'monitoramento' && api.hasSession() && (
            <Monitoring onSessionEnded={sessionEnded} />
          )}
        </main>
        <footer className="page-footer">
          <span>SIGG-TCC · Equipe Compila-dores</span>
          <span>Conhecimento em conexão.</span>
        </footer>
      </div>
    </div>
  );
}

function AccountForm({
  original,
  etag,
  onRegistered,
  onSaved,
  onReload,
  onSessionEnded,
}: {
  original?: User;
  etag?: string;
  onRegistered?: (email: string) => void;
  onSaved?: (user: User, etag: string | null) => void;
  onReload?: () => void;
  onSessionEnded?: (message: string) => void;
}) {
  const [values, setValues] = useState<FormValues>(() =>
    original ? fromUser(original) : { ...emptyForm },
  );
  const [errors, setErrors] = useState<FieldErrors>({});
  const [message, setMessage] = useState('');
  const [conflict, setConflict] = useState(false);
  const [busy, setBusy] = useState(false);
  const [receipt, setReceipt] = useState<User | null>(null);
  const [courses, setCourses] = useState<Course[]>([]);
  const [courseStatus, setCourseStatus] = useState<'loading' | 'ready' | 'error'>('loading');
  const [courseAttempt, setCourseAttempt] = useState(0);
  const student = values.tipo_cadastro === 'estudante';
  // Contas administrativas (UC14) não têm matrícula nem vínculo docente para exibir.
  const academic = !original || !!original.estudante || !!original.professor;

  useEffect(() => {
    if (!student) return;
    let active = true;
    const controller = new AbortController();
    setCourseStatus('loading');
    api
      .courses(controller.signal)
      .then((result) => {
        if (active) {
          setCourses(result);
          setCourseStatus('ready');
        }
      })
      .catch(() => {
        if (active) setCourseStatus('error');
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [student, original, courseAttempt]);

  function update(name: keyof FormValues, value: string) {
    setValues((previous) => ({ ...previous, [name]: contactInput(name, value) }));
    setErrors((previous) => ({ ...previous, [name]: undefined }));
  }
  const field = (name: keyof FormValues, hint = false) => ({
    ...inputA11y(name, errors, hint),
    value: values[name],
    onChange: (
      event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>,
    ) => update(name, event.target.value),
    disabled: busy,
  });

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const issues = validate(values, original);
    if (
      student &&
      !original &&
      (courseStatus !== 'ready' ||
        !courses.some((course) => String(course.id_curso) === values.id_curso))
    )
      issues.id_curso = 'Selecione um curso disponível no sistema.';
    setErrors(issues);
    setConflict(false);
    if (Object.keys(issues).length) {
      setMessage(
        Object.values(issues).includes('Informe um endereço de e-mail válido.')
          ? 'Informe um endereço de e-mail válido.'
          : 'Confira os campos destacados.',
      );
      document.getElementById(Object.keys(issues)[0])?.focus();
      return;
    }
    if (original && !etag) {
      setMessage(
        'Não foi possível verificar a versão do cadastro. Recarregue os dados antes de salvar.',
      );
      setConflict(true);
      return;
    }
    setBusy(true);
    setMessage('');
    try {
      const result = original
        ? await api.update(payload(values, original), etag!)
        : await api.signup(payload(values));
      if (original) {
        if (values.email_usuario.trim().toLowerCase() !== original.email_usuario) {
          onSessionEnded?.('E-mail atualizado com sucesso. Entre novamente com o novo endereço.');
        } else onSaved?.(result.body.data, result.etag);
      } else {
        setReceipt(result.body.data);
        setValues({ ...emptyForm });
      }
    } catch (error) {
      const details = errorDetails(error);
      setErrors(details.fields);
      setMessage(details.message);
      if (error instanceof ApiError && [412, 428].includes(error.status)) setConflict(true);
      if (
        original &&
        error instanceof ApiError &&
        error.status === 401 &&
        error.code !== 'CREDENCIAIS_INVALIDAS'
      )
        onSessionEnded?.('Sua sessão expirou. Entre novamente para acessar seu cadastro.');
    } finally {
      setBusy(false);
    }
  }

  if (receipt)
    return (
      <section className="receipt">
        <span className="success-icon">
          <Icon name="check" size={36} />
        </span>
        <span className="eyebrow">TUDO PRONTO PARA COMEÇAR</span>
        <h1>Boas-vindas ao SIGG-TCC!</h1>
        <Notice success message="Cadastro realizado com sucesso!" />
        <p>
          Sua conta foi criada para <strong>{receipt.email_usuario}</strong>. Agora você já pode
          entrar na plataforma.
        </p>
        <dl className="receipt-details">
          <div>
            <dt>Código do cadastro</dt>
            <dd>#{receipt.id_usuario}</dd>
          </div>
          <div>
            <dt>Tipo de cadastro</dt>
            <dd>{receipt.professor ? 'Professor(a)' : 'Estudante'}</dd>
          </div>
        </dl>
        {receipt.professor && (
          <p className="muted">
            As permissões de orientação, avaliação e gestão são atribuídas pela administração
            conforme seu vínculo acadêmico.
          </p>
        )}
        <button className="primary" onClick={() => onRegistered?.(receipt.email_usuario)}>
          Ir para o login <Icon name="arrow" size={18} />
        </button>
      </section>
    );

  return (
    <section className="account-section">
      {!original && (
        <div className="page-intro">
          <span className="eyebrow">
            <span className="tiny-dot" /> FAÇA PARTE DESSA JORNADA
          </span>
          <h1>Crie sua conta</h1>
          <p>Preencha seus dados para começar no SIGG-TCC.</p>
        </div>
      )}
      <form
        onSubmit={submit}
        noValidate
        aria-label={original ? 'Editar meu cadastro' : 'Cadastro de usuário'}
        aria-busy={busy}
      >
        {!original && (
          <fieldset className="account-type" disabled={busy}>
            <legend>Como você participa do TCC?</legend>
            <div className="type-options">
              {(['estudante', 'professor'] as const).map((kind) => (
                <label
                  key={kind}
                  className={`type-option ${values.tipo_cadastro === kind ? 'selected' : ''}`}
                >
                  <input
                    type="radio"
                    name="tipo_cadastro"
                    value={kind}
                    checked={values.tipo_cadastro === kind}
                    onChange={() => {
                      update('tipo_cadastro', kind);
                      setErrors({});
                      setMessage('');
                    }}
                  />
                  <span className="type-icon">
                    <Icon name={kind === 'estudante' ? 'cap' : 'book'} size={23} />
                  </span>
                  <span>
                    <strong>
                      {kind === 'estudante' ? 'Sou estudante' : 'Sou docente / avaliador'}
                    </strong>
                    <small>
                      {kind === 'estudante'
                        ? 'Estudante de TCC1 ou TCC2'
                        : 'Orientação, banca ou gestão'}
                    </small>
                  </span>
                  <span className="radio-mark" aria-hidden="true">
                    {values.tipo_cadastro === kind && <span />}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
        )}
        {message && (
          <Notice message={message}>
            {conflict && (
              <button className="text-button" type="button" onClick={onReload}>
                Recarregar cadastro
              </button>
            )}
          </Notice>
        )}
        <div className="section-heading">
          <span>01</span>
          <h2>Dados pessoais{!original && ' e acesso'}</h2>
          <small>Campos obrigatórios, salvo indicação</small>
        </div>
        <div className="fields-grid">
          <div className="full">
            <Field name="nome_usuario" label="Nome completo" errors={errors}>
              <input
                {...field('nome_usuario')}
                autoComplete="name"
                placeholder="Digite seu nome completo"
                maxLength={100}
                required
              />
            </Field>
          </div>
          <div className="full">
            <Field name="email_usuario" label="E-mail" errors={errors}>
              <input
                {...field('email_usuario')}
                type="email"
                autoComplete="email"
                placeholder={
                  values.tipo_professor === 'externo'
                    ? 'seu.nome@exemplo.com'
                    : 'seu.nome@uea.edu.br'
                }
                maxLength={254}
                required
              />
            </Field>
          </div>
          <Field name="cpf_usuario" label="CPF" errors={errors} optional>
            <input
              {...field('cpf_usuario')}
              inputMode="numeric"
              autoComplete="off"
              placeholder="000.000.000-00"
              maxLength={14}
            />
          </Field>
          <Field name="telefone_usuario" label="Telefone de contato" errors={errors} optional>
            <input
              {...field('telefone_usuario')}
              type="tel"
              autoComplete="tel"
              placeholder="(92) 99999-9999"
              maxLength={19}
            />
          </Field>
          {!original && (
            <>
              <Field
                name="senha"
                label="Senha"
                errors={errors}
                hint={<PasswordRules value={values.senha} />}
              >
                <Password
                  {...field('senha', true)}
                  label="Senha"
                  autoComplete="new-password"
                  minLength={8}
                  maxLength={128}
                  required
                  placeholder="Crie uma senha segura"
                />
              </Field>
              <Field name="confirmacao_senha" label="Confirmar senha" errors={errors}>
                <Password
                  {...field('confirmacao_senha')}
                  label="Confirmação de senha"
                  autoComplete="new-password"
                  maxLength={128}
                  required
                  placeholder="Digite a senha novamente"
                />
              </Field>
            </>
          )}
          {original && values.email_usuario.trim().toLowerCase() !== original.email_usuario && (
            <div className="full">
              <Field
                name="senha_atual"
                label="Senha atual"
                errors={errors}
                hint="Ao alterar o e-mail, será necessário entrar novamente."
              >
                <Password
                  {...field('senha_atual', true)}
                  label="Senha atual"
                  autoComplete="current-password"
                  required
                />
              </Field>
            </div>
          )}
        </div>
        {academic && (
          <>
            <div className="section-heading">
              <span>02</span>
              <h2>Informações acadêmicas</h2>
            </div>
            <div className="fields-grid">
              {student ? (
                <>
                  <Field name="matricula_estudante" label="Matrícula" errors={errors}>
                    <input
                      {...field('matricula_estudante')}
                      disabled={busy || !!original}
                      autoComplete="off"
                      maxLength={30}
                      placeholder="Informe sua matrícula"
                      required
                    />
                  </Field>
                  {original ? (
                    <div className="field">
                      <label htmlFor="curso-cadastrado">Curso</label>
                      <input
                        id="curso-cadastrado"
                        value={
                          courses.find((course) => String(course.id_curso) === values.id_curso)
                            ?.nome_curso ||
                          (courseStatus === 'loading'
                            ? 'Carregando curso…'
                            : 'Curso vinculado ao seu cadastro')
                        }
                        disabled
                      />
                      <small>Matrícula e curso são mantidos pela instituição.</small>
                    </div>
                  ) : (
                    <Field name="id_curso" label="Curso" errors={errors}>
                      <select
                        {...field('id_curso')}
                        disabled={busy || courseStatus !== 'ready' || !courses.length}
                        required
                      >
                        <option value="">
                          {courseStatus === 'loading'
                            ? 'Carregando cursos…'
                            : 'Selecione seu curso'}
                        </option>
                        {courses.map((course) => (
                          <option key={course.id_curso} value={course.id_curso}>
                            {course.nome_curso}
                          </option>
                        ))}
                      </select>
                    </Field>
                  )}
                  {!original && courseStatus === 'error' && (
                    <div className="inline-warning full" role="alert">
                      Não foi possível carregar os cursos.{' '}
                      <button
                        type="button"
                        className="text-button"
                        onClick={() => setCourseAttempt((value) => value + 1)}
                      >
                        Tentar novamente
                      </button>
                    </div>
                  )}
                  {!original && courseStatus === 'ready' && !courses.length && (
                    <div className="inline-warning full" role="status">
                      Nenhum curso ativo disponível. Solicite à administração o cadastro do seu
                      curso.
                    </div>
                  )}
                </>
              ) : (
                <>
                  <Field name="titulacao_professor" label="Titulação" errors={errors}>
                    <select {...field('titulacao_professor')} required>
                      <option value="">Selecione sua titulação</option>
                      <option value="Especialista">Especialista</option>
                      <option value="Mestre">Mestre</option>
                      <option value="Doutor">Doutor</option>
                    </select>
                  </Field>
                  <Field name="tipo_professor" label="Vínculo institucional" errors={errors}>
                    <select {...field('tipo_professor')} disabled={busy || !!original}>
                      <option value="interno">Professor interno · UEA</option>
                      <option value="externo">Professor / avaliador externo</option>
                    </select>
                  </Field>
                  <div className="full">
                    <Field
                      name="instituicao_origem_professor"
                      label="Instituição de origem"
                      optional={values.tipo_professor !== 'externo'}
                      errors={errors}
                    >
                      <input
                        {...field('instituicao_origem_professor')}
                        autoComplete="organization"
                        maxLength={200}
                        placeholder="Nome da instituição"
                      />
                    </Field>
                  </div>
                  <div className="full">
                    <Field
                      name="areas_interesse"
                      label="Áreas de interesse"
                      optional
                      errors={errors}
                      hint="Separe por vírgulas. Até 20 áreas."
                    >
                      <input
                        {...field('areas_interesse', true)}
                        placeholder="Ex.: Engenharia de Software, Inteligência Artificial"
                      />
                    </Field>
                  </div>
                  <div className="full">
                    <Field
                      name="url_lattes_professor"
                      label="Link do Currículo Lattes"
                      optional
                      errors={errors}
                    >
                      <input
                        {...field('url_lattes_professor')}
                        type="url"
                        maxLength={2048}
                        placeholder="https://lattes.cnpq.br/…"
                      />
                    </Field>
                  </div>
                </>
              )}
            </div>
          </>
        )}
        {!original && !student && (
          <p className="permission-note">
            <Icon name="shield" size={18} />
            <span>
              Seu cadastro não concede permissões de gestão. Os acessos são definidos pela
              administração, conforme seu vínculo.
            </span>
          </p>
        )}
        <div className="submit-row">
          <button
            className="primary"
            disabled={
              busy ||
              conflict ||
              (!original && student && (courseStatus !== 'ready' || !courses.length))
            }
            type="submit"
          >
            {busy ? 'Salvando…' : original ? 'Salvar alterações' : 'Criar minha conta'}
            {!busy && <Icon name="arrow" size={18} />}
          </button>
          {original && (
            <button
              type="button"
              className="secondary"
              disabled={busy}
              onClick={() => {
                setValues(fromUser(original));
                setErrors({});
                setMessage('');
                setConflict(false);
              }}
            >
              Descartar alterações
            </button>
          )}
        </div>
        {!original && (
          <p className="form-footnote">
            <Icon name="shield" size={15} />
            <span>
              Seus dados serão utilizados para sua participação no processo acadêmico de TCC.
            </span>
          </p>
        )}
      </form>
      {!original && (
        <div className="login-prompt">
          Já faz parte do SIGG-TCC? <a href="#/entrar">Entre na sua conta</a>
        </div>
      )}
    </section>
  );
}

function LoginForm({
  initialEmail,
  notice,
  onLogin,
  onForgot,
}: {
  initialEmail: string;
  notice: string;
  onLogin: () => void;
  onForgot: (email: string) => void;
}) {
  const [email, setEmail] = useState(initialEmail);
  const [password, setPassword] = useState('');
  const [errors, setErrors] = useState<FieldErrors>({});
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const issues: FieldErrors = {};
    if (!validEmail(email)) issues.email_usuario = 'Informe um endereço de e-mail válido.';
    if (!password) issues.senha = 'Informe sua senha.';
    setErrors(issues);
    if (Object.keys(issues).length) {
      setMessage('Revise seu e-mail e sua senha.');
      return;
    }
    setBusy(true);
    setMessage('');
    try {
      await api.login(email.trim().toLowerCase(), password);
      setPassword('');
      onLogin();
    } catch (error) {
      setMessage(errorDetails(error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="login-section">
      <div className="page-intro">
        <span className="eyebrow">BOM TER VOCÊ DE VOLTA</span>
        <h1>Entre na sua conta</h1>
        <p>Acesse e mantenha seu cadastro atualizado.</p>
      </div>
      {notice && <Notice success message={notice} />}
      {message && <Notice message={message} />}
      <form onSubmit={submit} noValidate aria-label="Entrar na conta" aria-busy={busy}>
        <Field name="email_usuario" label="E-mail" errors={errors}>
          <input
            {...inputA11y('email_usuario', errors)}
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            disabled={busy}
          />
        </Field>
        <Field name="senha" label="Senha" errors={errors}>
          <Password
            {...inputA11y('senha', errors)}
            label="Senha"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            disabled={busy}
          />
        </Field>
        <p className="recovery-link">
          <a href="#/recuperar-senha" onClick={() => onForgot(email)}>
            Esqueceu senha?
          </a>
        </p>
        <button className="primary" disabled={busy}>
          {busy ? 'Entrando…' : 'Continuar'} <Icon name="arrow" size={18} />
        </button>
      </form>
      <div className="login-prompt">
        É sua primeira vez aqui? <a href="#/cadastro">Crie sua conta</a>
      </div>
    </section>
  );
}

function Profile({
  onSessionEnded,
  initialNotice,
  onUserChanged,
}: {
  onSessionEnded: (message: string) => void;
  initialNotice: string;
  onUserChanged?: (user: User) => void;
}) {
  const [user, setUser] = useState<User | null>(null);
  const [etag, setEtag] = useState<string | null>(null);
  const [message, setMessage] = useState('');
  const [success, setSuccess] = useState(initialNotice);
  const [version, setVersion] = useState(0);
  const [removing, setRemoving] = useState(false);
  const sessionEnded = useRef(onSessionEnded);
  sessionEnded.current = onSessionEnded;
  const load = useCallback(async () => {
    setMessage('');
    try {
      const result = await api.profile();
      setUser(result.body.data);
      setEtag(result.etag);
      setVersion((value) => value + 1);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401)
        sessionEnded.current('Sua sessão expirou. Entre novamente.');
      else setMessage(errorDetails(error).message);
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);
  return (
    <section className="profile-section">
      <div className="page-intro">
        <span className="eyebrow">SUA CONTA NO SIGG-TCC</span>
        <h1>Meu cadastro</h1>
        <p>Consulte e atualize suas informações.</p>
      </div>
      {message && (
        <Notice message={message}>
          <button type="button" className="text-button" onClick={load}>
            Tentar novamente
          </button>
        </Notice>
      )}
      {success && user && !message && <Notice success message={success} />}
      {!user && !message && <p role="status">Carregando seu cadastro…</p>}
      {user && (
        <>
          <div className="profile-summary">
            <span className="avatar">{user.nome_usuario.trim().slice(0, 1).toUpperCase()}</span>
            <div>
              <strong>{user.nome_usuario}</strong>
              <small>
                Cadastro #{user.id_usuario} · {roleLabel(user)}
              </small>
            </div>
            <span className="active-badge">Conta ativa</span>
          </div>
          <AccountForm
            key={version}
            original={user}
            etag={etag || undefined}
            onSaved={(updated, nextEtag) => {
              setUser(updated);
              onUserChanged?.(updated);
              setEtag(nextEtag);
              setVersion((value) => value + 1);
              setSuccess('Cadastro atualizado com sucesso!');
            }}
            onReload={load}
            onSessionEnded={onSessionEnded}
          />
          <p className="updated-at">
            Última atualização:{' '}
            {new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short' }).format(
              new Date(user.data_atualizacao_usuario),
            )}
          </p>
          <div className="danger-zone">
            <div>
              <h2>Inativar minha conta</h2>
              <p>Seu acesso será encerrado. O histórico acadêmico será preservado.</p>
            </div>
            <button
              type="button"
              className="danger-outline"
              onClick={() => setRemoving(true)}
              disabled={!etag}
            >
              Inativar conta
            </button>
          </div>
          {removing && etag && (
            <DeactivateDialog
              etag={etag}
              onCancel={() => setRemoving(false)}
              onComplete={() => onSessionEnded('Sua conta foi inativada com sucesso.')}
              onExpired={onSessionEnded}
              onConflict={() => {
                setRemoving(false);
                setMessage(
                  'O cadastro foi alterado. Recarregue os dados antes de inativar a conta.',
                );
              }}
            />
          )}
        </>
      )}
    </section>
  );
}

function DeactivateDialog({
  etag,
  onCancel,
  onComplete,
  onExpired,
  onConflict,
}: {
  etag: string;
  onCancel: () => void;
  onComplete: () => void;
  onExpired: (message: string) => void;
  onConflict: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [secret, setSecret] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const modal = dialog.current!;
    modal.showModal();
    return () => modal.close();
  }, []);
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!secret) {
      setMessage('Informe sua senha atual para confirmar.');
      return;
    }
    setBusy(true);
    setMessage('');
    try {
      await api.deactivate(secret, etag);
      setSecret('');
      onComplete();
    } catch (error) {
      if (error instanceof ApiError && [412, 428].includes(error.status)) onConflict();
      else if (
        error instanceof ApiError &&
        error.status === 401 &&
        error.code !== 'CREDENCIAIS_INVALIDAS'
      )
        onExpired('Sua sessão expirou. Entre novamente.');
      else setMessage(errorDetails(error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <dialog
      ref={dialog}
      className="confirm-dialog"
      aria-labelledby="deactivate-title"
      aria-describedby="deactivate-description"
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onCancel();
      }}
    >
      <h2 id="deactivate-title">Inativar sua conta?</h2>
      <p id="deactivate-description">
        Você perderá o acesso à plataforma e suas sessões serão encerradas. Seus registros
        acadêmicos serão mantidos.
      </p>
      {message && <Notice message={message} />}
      <form onSubmit={submit} noValidate>
        <label htmlFor="deactivate-password">Confirme sua senha atual</label>
        <Password
          id="deactivate-password"
          label="Senha de confirmação"
          value={secret}
          onChange={(event) => setSecret(event.target.value)}
          autoComplete="current-password"
          disabled={busy}
          required
        />
        <div className="dialog-actions">
          <button type="button" className="secondary" onClick={onCancel} disabled={busy}>
            Manter minha conta
          </button>
          <button className="danger" disabled={busy}>
            {busy ? 'Inativando…' : 'Confirmar inativação'}
          </button>
        </div>
      </form>
    </dialog>
  );
}
