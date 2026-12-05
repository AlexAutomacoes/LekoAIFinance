# LekoAIFinance 🤖💰

Assistente financeiro inteligente via **Telegram** para cadastro rápido de entradas e
saídas em linguagem natural, com geração de relatórios e dicas financeiras personalizadas.

Basta enviar mensagens como *"Gastei 50 no mercado"* ou *"relatório de junho"* — a IA
interpreta, registra no banco e responde de forma conversacional.

---

## ✨ Funcionalidades

- **Cadastro automático de usuário** via Telegram (`/start`).
- **Registro de transações** em linguagem natural (entrada/saída, valor, categoria, data).
- **Fluxo conversacional** que pede dados quando faltam informações (zero adivinhação).
- **Relatórios por período** (extrato de entradas/saídas + saldo).
- **Dicas financeiras personalizadas** geradas a partir dos dados reais do usuário (RAG).

## 🏗️ Arquitetura (A.N.T. — 3 Camadas)

O projeto separa responsabilidades para maximizar a confiabilidade: o LLM é usado apenas
para interpretar intenção; o armazenamento e a comunicação são determinísticos.

| Camada | Responsabilidade | Arquivos |
|--------|------------------|----------|
| **1 — Arquitetura** | POPs (procedimentos) em Markdown | [`architecture/`](architecture/) |
| **2 — Navegação (IA)** | Interpreta a mensagem e decide a ação (Groq / Llama 3.3) | [`tools/llm_router.py`](tools/llm_router.py) |
| **3 — Ferramentas** | Telegram + Supabase (determinístico) | [`tools/telegram_bot.py`](tools/telegram_bot.py), [`tools/db_manager.py`](tools/db_manager.py) |

> O contexto completo do projeto (schemas de dados, regras, invariantes, paywall e
> segurança) está em [`AGENTS.md`](AGENTS.md) — é também o que os agentes de IA leem.

## 🧰 Stack

- **Python 3** (ambiente virtual `.venv`)
- [python-telegram-bot](https://github.com/python-telegram-bot/python-telegram-bot) `22.7`
- [Groq](https://groq.com/) — modelo `openai/gpt-oss-120b` (Camada 2; configurável via `GROQ_MODEL`)
- [Supabase](https://supabase.com/) — banco de dados em nuvem (Fonte da Verdade)
- `python-dotenv` para variáveis de ambiente

## 📋 Pré-requisitos

- Python 3.10+
- Um bot do Telegram (token via [@BotFather](https://t.me/BotFather))
- Um projeto no Supabase com as tabelas `users` e `gastos` (ver
  [`architecture/pop_camada3_dados.md`](architecture/pop_camada3_dados.md))
- Uma chave de API da [Groq](https://console.groq.com/keys)

## 🚀 Setup local

```bash
# 1. Clonar o repositório
git clone https://github.com/AlexAutomacoes/LekoAIFinance.git
cd LekoAIFinance

# 2. Criar e ativar o ambiente virtual
python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# Linux/macOS:
source .venv/bin/activate

# 3. Instalar as dependências
pip install -r requirements.txt

# 4. Configurar as variáveis de ambiente
#    Copie o modelo e preencha com seus valores
cp .env.example .env   # (no Windows: copy .env.example .env)
```

### Variáveis de ambiente

Preencha o arquivo `.env` (modelo em [`.env.example`](.env.example)):

| Variável | Descrição |
|----------|-----------|
| `TELEGRAM_BOT_TOKEN` | Token do bot, obtido no @BotFather |
| `SUPABASE_URL` | URL do projeto Supabase |
| `SUPABASE_KEY` | ⚠️ Chave **secreta** (`service_role` / `sb_secret_…`) — ignora o RLS. Só no servidor, **nunca** em arquivo de frontend |
| `GROQ_API_KEY` | Chave de API da Groq |
| `WEBHOOK_SECRET` | Segredo do webhook do Telegram (header `X-Telegram-Bot-Api-Secret-Token`) |
| `DASHBOARD_TOKEN` | Protege a escrita em `/api/chamados`. **Obrigatório**: sem ele a escrita é negada |

> 🔒 O `.env` está no `.gitignore` e **nunca** deve ser versionado.

> ⚠️ A `SUPABASE_KEY` é secreta, apesar do nome genérico. A chave que pode ficar
> exposta no navegador é a *publicável* (`sb_publishable_…`), que é outra coisa.
> Confundir as duas dá acesso total ao banco a qualquer visitante.

### Acesso ao dashboard de testes (`/dashboard`)

O dashboard é **restrito**. Leitura e escrita exigem credencial, e existem dois tipos:

| Quem | Credencial | Como se obtém |
|------|-----------|---------------|
| Pessoas | Login (e-mail + senha) via Supabase Auth | Convite de um admin — ver abaixo |
| GitHub Actions | `DASHBOARD_TOKEN` | Variável de ambiente (um CI não faz login) |

Estar no Supabase Auth **não basta**: o e-mail também precisa estar na tabela
`dashboard_usuarios`, com `role`:

- `admin` — lê e escreve (resolver, ignorar, deletar)
- `leitor` — somente leitura; os botões de escrita não aparecem

São duas camadas porque o projeto Supabase pode ter usuários criados para outros
fins, e nenhum deles deve ganhar acesso ao dashboard sem alguém decidir isso.

**Para liberar alguém:**

1. Painel do Supabase → *Authentication* → *Users* → **Add user**, marcando
   *Auto Confirm User* (sem isso o login fica travado esperando confirmação)
2. `insert into dashboard_usuarios (email, role) values (lower('pessoa@ex.com'), 'admin');`

**Para revogar:** `delete from dashboard_usuarios where email = lower('pessoa@ex.com');`
A conta continua existindo no Auth, mas perde o acesso ao dashboard.

> 🔒 O cadastro público **precisa** estar desligado em *Authentication → Sign In /
> Providers → Email → "Allow new users to sign up"*. Ligado, qualquer pessoa se
> registra sozinha. Detalhes e SQL em [`sql/etapa0c_usuarios_dashboard.sql`](sql/etapa0c_usuarios_dashboard.sql).

## ▶️ Como rodar

A partir da raiz do projeto (com o `.venv` ativado):

```bash
python -m tools.telegram_bot
```

O bot inicia em modo *polling* e fica aguardando mensagens. No Telegram, envie `/start`
para se cadastrar e comece a registrar suas finanças.

> ⚠️ O `run_polling()` é um processo de longa duração, usado para **desenvolvimento
> local**. Em produção o bot roda na Vercel via **webhook** (ver abaixo).

## ☁️ Deploy na Vercel (Webhook)

Em produção o bot roda como função **serverless** na Vercel, no modo **webhook**: o Telegram
faz um `POST` para [`api/telegram.py`](api/telegram.py) a cada mensagem. A lógica é a mesma
do modo local — ambos chamam `process_message` em [`tools/message_handler.py`](tools/message_handler.py).

Passo a passo completo em [`architecture/pop_deploy_vercel.md`](architecture/pop_deploy_vercel.md). Resumo:

1. Importe o repositório na Vercel (*Add New Project*).
2. Configure as variáveis de ambiente (as 4 do `.env` + `WEBHOOK_SECRET`).
3. Faça o deploy e registre o webhook:
   ```bash
   curl "https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://<projeto>.vercel.app/api/telegram&secret_token=<WEBHOOK_SECRET>"
   ```

> ⚠️ Polling e webhook são **mutuamente exclusivos** no mesmo token. Com o webhook ativo,
> o `run_polling()` local para de receber mensagens. Para voltar ao local: `deleteWebhook`.

## 💬 Exemplos de uso no bot

| Você envia | O bot faz |
|-----------|-----------|
| `/start` | Cadastra/confirma seu usuário |
| `Gastei 35,50 com Uber` | Registra uma saída (Transporte) |
| `Recebi 2000 de salário` | Registra uma entrada |
| `comprei um lanche` | Pede os dados que faltam |
| `relatório de junho` | Gera o extrato do período + dicas |

## 📁 Estrutura

```
LekoAIFinance/
├── AGENTS.md            # Contexto do projeto (schemas, regras, invariantes, paywall)
├── README.md            # Este arquivo
├── .env.example         # Modelo de variáveis de ambiente
├── requirements.txt     # Dependências Python
├── vercel.json          # Config do deploy serverless
├── api/
│   └── telegram.py      # Entrypoint ÚNICO da Vercel (telegram/chamados/pagamento)
├── architecture/        # Camada 1 — POPs (procedimentos operacionais)
├── sql/                 # Migrações do Supabase (idempotentes e aditivas)
├── public/
│   └── dashboard.html   # Dashboard de chamados
├── agentes/             # Agentes de suporte N1 (produção no GitHub Actions + CLI local)
│   ├── suporte_n1_triagem.py
│   ├── suporte_n1.py
│   └── suporte-n1.json
├── tests/               # Suíte de testes unitários + teste manual do quiz
└── tools/               # Camadas 2 e 3 — Python (IA, Telegram, Supabase, pagamento)
    ├── message_handler.py
    ├── llm_router.py
    ├── db_manager.py
    ├── subscription.py
    ├── extrato.py
    ├── payment_service.py
    ├── chamados_service.py
    ├── quiz_link.py
    ├── pdf_report.py
    ├── excel_report.py
    └── telegram_bot.py
```
