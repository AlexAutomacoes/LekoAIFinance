-- ============================================================================
-- Etapa 7 — Notificações de inatividade (retenção estilo Duolingo / Leco)
-- LekoAI Finance
--
-- Seguro e idempotente: só ADICIONA (nada é apagado). Pode rodar mais de uma vez.
-- Rodar no SQL Editor do Supabase (projeto "Agente Financeiro") ANTES do deploy.
-- ============================================================================

-- Data/hora da última interação real do usuário no bot (mensagem, clique ou extrato).
alter table public.users
  add column if not exists ultimo_uso_em timestamptz;

-- Maior marco de inatividade já notificado (3, 7, 14 ou 30). Volta para NULL
-- quando o usuário volta a usar o bot, reiniciando o ciclo.
alter table public.users
  add column if not exists ultima_notificacao_dias integer;

-- Carimbo de quando a última notificação foi enviada (evita envio duplo no dia).
alter table public.users
  add column if not exists ultima_notificacao_em timestamptz;

-- Desativado automaticamente caso o usuário bloqueie o bot no Telegram (403).
alter table public.users
  add column if not exists notificacoes_ativas boolean not null default true;

-- Índice parcial para acelerar a busca diária de usuários aptos a notificação.
create index if not exists users_notificacoes_ativas_idx
  on public.users (ultimo_uso_em)
  where notificacoes_ativas = true;
