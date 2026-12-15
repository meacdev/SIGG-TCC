export type Descriptors = { exemplar: string; competente: string; necessita_trabalho: string };
export type Concept = { chave: keyof Descriptors; nome: string; minimo: string; maximo: string };

export const decimal = (value: string | number) =>
  Number(value).toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 2 });

export const conceptBand = (concept: Concept) =>
  `${concept.nome}: notas de ${decimal(concept.minimo)} a ${decimal(concept.maximo)}`;
