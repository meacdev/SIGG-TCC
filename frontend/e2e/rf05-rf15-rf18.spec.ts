import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const api = 'http://127.0.0.1:5001/api/v1';
const senha = 'Senha de teste UC03 123';

async function login(page: Page, email: string) {
  await page.goto('/#/entrar');
  await page.getByLabel('E-mail', { exact: true }).fill(email);
  await page.getByLabel('Senha', { exact: true }).fill(senha);
  await page.getByRole('button', { name: 'Continuar', exact: true }).click();
  await expect(page.getByRole('heading', { name: /^Olá, / })).toBeVisible();
}

async function token(request: APIRequestContext, email: string) {
  const response = await request.post(`${api}/auth/login`, {
    data: { email_usuario: email, senha },
  });
  return { Authorization: `Bearer ${(await response.json()).data.access_token}` };
}

async function accessible(page: Page, name: string) {
  expect(
    (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze())
      .violations,
  ).toEqual([]);
  await page.screenshot({ path: `test-results/${name}-desktop.png`, fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await page.screenshot({ path: `test-results/${name}-mobile.png`, fullPage: true });
  await page.setViewportSize({ width: 1280, height: 720 });
}

const trabalho = 'Classificação de imagens com redes leves';

async function trocar(page: Page, docente: string, motivo: string) {
  await page.getByRole('button', { name: `Alterar orientador de ${trabalho}` }).click();
  const form = page.getByRole('form', { name: 'Alterar orientador', exact: true });
  await form.getByLabel('Novo docente', { exact: true }).selectOption({ label: docente });
  await form.getByRole('button', { name: 'Registrar mudança', exact: true }).click();
  await expect(form.getByRole('alert')).toContainText('Informe o motivo da substituição.');
  await form.getByLabel('Motivo/Justificativa da Substituição', { exact: true }).fill(motivo);
  await form.getByRole('button', { name: 'Registrar mudança', exact: true }).click();
  await expect(form).toHaveCount(0);
}

test('RF05: o docente substituído não aceita o convite e vê que o estudante mudou de orientador', async ({
  page,
  browser,
}) => {
  await login(page, 'professora@uea.edu.br');
  await page.getByRole('link', { name: 'Trabalhos', exact: true }).click();
  await page
    .getByLabel('Turma das orientações', { exact: true })
    .selectOption({ label: 'ESTTCC2 · 2026/2 · TCC 2' });
  await trocar(page, 'Coordenação de Teste', 'Afastamento do orientador.');
  await expect(page.getByText('Convite pendente', { exact: true })).toBeVisible();

  // A docente indicada abre o convite e o deixa na tela enquanto a nova troca acontece.
  const invited = await (await browser.newContext()).newPage();
  await login(invited, 'coordenacao@uea.edu.br');
  await invited.getByRole('link', { name: 'Trabalhos', exact: true }).click();
  await invited.getByRole('button', { name: `Abrir ${trabalho}`, exact: true }).click();
  const accept = invited.getByRole('button', { name: 'Aceitar orientação', exact: true });
  await expect(accept).toBeVisible();

  await trocar(page, 'Professora de Teste', 'Mudança de tema do trabalho.');
  await page.getByText('Histórico de mudanças (2)', { exact: true }).click();
  await expect(page.getByText('Mudança de tema do trabalho.', { exact: true })).toBeVisible();
  await accessible(page, 'rf05-turma');

  await accept.click();
  await expect(
    invited.getByRole('heading', { name: 'O estudante mudou de orientador', exact: true }),
  ).toBeVisible();
  await expect(invited.getByText('Este convite não pode mais ser aceito.')).toBeVisible();
  await expect(accept).toHaveCount(0);
  // O nome do substituto e a justificativa ficam restritos à gestão da disciplina.
  await expect(invited.getByText('Mudança de tema do trabalho.')).toHaveCount(0);
  await accessible(invited, 'rf05-aviso');
  await invited.getByRole('button', { name: 'Voltar aos trabalhos', exact: true }).click();
  await invited.getByRole('button', { name: `Ver aviso de ${trabalho}`, exact: true }).click();
  await expect(
    invited.getByRole('heading', { name: 'O estudante mudou de orientador', exact: true }),
  ).toBeVisible();
  await invited.context().close();
});

test('RF15: ficha, devolução, reenvio e aceite da entrega definitiva', async ({
  page,
  request,
}) => {
  await page.goto('/#/entrar');
  const file = { name: 'tcc-final.pdf', mimeType: 'application/pdf', buffer: await page.pdf() };
  const titulo = 'Painel de indicadores para a gestão de TCC';

  // Conclui as correções da banca (UC11), o que libera a ata assinada ao estudante.
  const student = await token(request, 'correcoes@uea.edu.br');
  const teacher = await token(request, 'professora@uea.edu.br');
  const correction = (
    await (await request.get(`${api}/minhas-correcoes`, { headers: student })).json()
  ).data[0].id_solicitacao;
  const sent = await request.post(`${api}/correcoes/${correction}/entregas`, {
    headers: student,
    multipart: { arquivo: file },
  });
  expect(sent.status()).toBe(201);
  const approved = await request.post(`${api}/orientacoes/correcoes/${correction}/parecer`, {
    headers: teacher,
    data: {
      id_entrega: (await sent.json()).data.entregas[0].id_entrega,
      parecer: 'aprovado',
    },
  });
  expect(approved.ok()).toBe(true);

  const enviar = async (versao: string) => {
    await page.getByRole('link', { name: 'Atas e correções', exact: true }).click();
    const upload = page.getByRole('form', { name: 'Enviar versão definitiva', exact: true });
    await upload.getByLabel('Arquivo da versão definitiva', { exact: true }).setInputFiles(file);
    await upload.getByRole('button', { name: 'Enviar versão definitiva', exact: true }).click();
    await expect(upload.getByRole('alert')).toContainText('Confirme que o arquivo reúne');
    await upload.getByRole('checkbox').check();
    await upload.getByRole('button', { name: 'Enviar versão definitiva', exact: true }).click();
    await expect(page.getByRole('status')).toContainText('Versão definitiva enviada.');
    await expect(
      page.getByRole('button', { name: `Baixar versão definitiva ${versao}`, exact: true }),
    ).toBeVisible();
  };
  const conferir = async () => {
    await page.getByRole('link', { name: 'Entregas finais', exact: true }).click();
    await page
      .getByLabel('Turma de TCC 2', { exact: true })
      .selectOption({ label: 'ESTTCC2 · 2026/2' });
    await page.getByRole('button', { name: `Conferir entrega de ${titulo}`, exact: true }).click();
  };
  const registrar = page.getByRole('button', { name: 'Registrar conferência', exact: true });

  await login(page, 'correcoes@uea.edu.br');
  await page.getByRole('link', { name: 'Atas e correções', exact: true }).click();
  const ficha = page.getByRole('form', { name: 'Solicitação de ficha catalográfica', exact: true });
  await ficha.getByLabel('Assuntos (até 5, separados por vírgula)', { exact: true }).fill('Gestão');
  await ficha.getByRole('button', { name: 'Registrar solicitação de ficha', exact: true }).click();
  await expect(ficha.getByRole('alert')).toContainText('Informe o número de folhas');
  await ficha.getByLabel('Número de folhas', { exact: true }).fill('82');
  await ficha.getByRole('button', { name: 'Registrar solicitação de ficha', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('Solicitação de ficha catalográfica');
  await accessible(page, 'rf15-estudante');
  await enviar('1');
  await page.getByRole('button', { name: 'Sair da conta' }).click();

  await login(page, 'professora@uea.edu.br');
  await conferir();
  await expect(page.getByText('82 folhas · Gestão', { exact: true })).toBeVisible();
  await page.getByRole('radio', { name: /Devolver para ajustes/ }).check();
  await registrar.click();
  await expect(page.getByRole('alert')).toContainText('Descreva o que o estudante precisa ajustar');
  await page.getByLabel('Justificativa', { exact: true }).fill('Incluir a ficha catalográfica.');
  await accessible(page, 'rf15-conferencia');
  await registrar.click();
  await expect(page.getByText('Devolvida para ajustes', { exact: true }).first()).toBeVisible();
  await page.getByRole('button', { name: 'Sair da conta' }).click();

  await login(page, 'correcoes@uea.edu.br');
  await page.getByRole('link', { name: 'Atas e correções', exact: true }).click();
  await expect(page.getByText('Ajustes solicitados (versão 1)', { exact: true })).toBeVisible();
  await enviar('2');
  await page.getByRole('button', { name: 'Sair da conta' }).click();

  await login(page, 'professora@uea.edu.br');
  await conferir();
  await page.getByRole('radio', { name: /Aceitar entrega/ }).check();
  await registrar.click();
  await expect(page.getByText('Liberada para lançamento', { exact: true })).toBeVisible();
  await expect(page.getByText(/O trabalho está concluído/)).toBeVisible();
});

test('RF18: consulta com filtros e exporta os relatórios em PDF e CSV', async ({ page }) => {
  // Em um notebook de tela baixa, o último item do menu continua alcançável.
  await page.setViewportSize({ width: 1366, height: 620 });
  await login(page, 'professora@uea.edu.br');
  await page.getByRole('link', { name: 'Relatórios', exact: true }).click();
  await expect(page.getByRole('link', { name: 'Relatórios', exact: true })).toBeInViewport();
  await page.screenshot({ path: 'test-results/rf18-menu.png' });
  const select = page.getByLabel('Relatório', { exact: true });
  await expect(select.getByRole('option')).toHaveCount(5);
  for (const value of await select
    .getByRole('option')
    .evaluateAll((items) => items.map((item) => (item as HTMLOptionElement).value))) {
    await select.selectOption(value);
    await expect(page.getByText(/^\d+ registro\(s\)$/)).toBeVisible();
  }
  await select.selectOption('modalidades');
  await page.getByLabel('Período letivo', { exact: true }).selectOption('2026/2');
  await expect(page.getByRole('table')).toBeVisible();
  for (const format of ['PDF', 'CSV']) {
    const [download] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('button', { name: `Exportar ${format}`, exact: true }).click(),
    ]);
    expect(download.suggestedFilename()).toBe(`modalidades.${format.toLowerCase()}`);
  }
  await accessible(page, 'rf18');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: /menu/i }).click();
  await expect(page.getByRole('link', { name: 'Relatórios', exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await page.screenshot({ path: 'test-results/rf18-menu-mobile.png' });
});
