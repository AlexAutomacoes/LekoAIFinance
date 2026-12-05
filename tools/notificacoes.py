"""
Regras puras de notificações de inatividade (estilo Duolingo / Leco).

Módulo PURO: não faz chamadas de rede nem fala com o banco. Recebe a linha do
usuário e a data/hora atual, decide se deve notificar e monta o texto ideal
considerando:
  - Marco de inatividade: 3, 7, 14 ou 30 dias sem usar (fuso America/Sao_Paulo)
  - Turno do disparo: manhã (06h-08h), meio do dia (12h-13h) ou noite (18h-19h)
  - Plano do usuário: Pago (foco em hábito) vs Grátis (hábito + convite ao Plus)
"""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

FUSO_SP = ZoneInfo("America/Sao_Paulo")

MARCOS_INATIVIDADE = (3, 7, 14, 30)
TURNOS_VALIDOS = ("manha", "meio_dia", "noite")


def parse_iso(valor) -> datetime | None:
    """Converte string ISO (ou datetime) para datetime aware em UTC."""
    if not valor:
        return None
    if isinstance(valor, datetime):
        return valor if valor.tzinfo else valor.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def dias_sem_uso(user_row: dict, agora: datetime | None = None) -> int | None:
    """
    Calcula quantos dias corridos (em America/Sao_Paulo) se passaram desde a
    última atividade do usuário (ou criação da conta, se nunca interagiu depois).
    """
    agora = agora or datetime.now(timezone.utc)
    if agora.tzinfo is None:
        agora = agora.replace(tzinfo=timezone.utc)

    ref = parse_iso(user_row.get("ultimo_uso_em")) or parse_iso(user_row.get("created_at"))
    if ref is None:
        return None

    data_ref = ref.astimezone(FUSO_SP).date()
    data_agora = agora.astimezone(FUSO_SP).date()
    return max(0, (data_agora - data_ref).days)


def eh_plano_pago(user_row: dict, agora: datetime | None = None) -> bool:
    """True se o usuário está em um plano pago ativo (ou lifetime)."""
    plan = (user_row.get("plan_type") or "free").strip().lower()
    if plan == "free":
        return False
    if plan == "lifetime":
        return True
    exp = parse_iso(user_row.get("subscription_expires_at"))
    if exp is None:
        return True
    agora = agora or datetime.now(timezone.utc)
    if agora.tzinfo is None:
        agora = agora.replace(tzinfo=timezone.utc)
    return exp > agora


def marco_para_notificar(user_row: dict, agora: datetime | None = None) -> int | None:
    """
    Devolve o marco (3, 7, 14 ou 30) a notificar agora, ou None se não deve enviar.

    Regras:
      1. Usuário precisa ter notificacoes_ativas != False.
      2. Usuário precisa ter escolhido um plano (plano_escolhido_em ou plano pago)
         para não incomodar quem apenas abriu /start e não concluiu o onboarding.
      3. Nunca envia duas vezes no mesmo dia (America/Sao_Paulo).
      4. Escolhe o MAIOR marco atingido (dias >= M) que ainda não foi enviado.
    """
    if user_row.get("notificacoes_ativas") is False:
        return None

    if not user_row.get("telegram_id"):
        return None

    plan = (user_row.get("plan_type") or "free").strip().lower()
    if plan == "free" and not user_row.get("plano_escolhido_em"):
        return None

    agora = agora or datetime.now(timezone.utc)
    if agora.tzinfo is None:
        agora = agora.replace(tzinfo=timezone.utc)

    ultima_notif_em = parse_iso(user_row.get("ultima_notificacao_em"))
    if ultima_notif_em is not None:
        if ultima_notif_em.astimezone(FUSO_SP).date() == agora.astimezone(FUSO_SP).date():
            return None

    dias = dias_sem_uso(user_row, agora=agora)
    if dias is None:
        return None

    ultimo_marco = user_row.get("ultima_notificacao_dias")
    ultimo_marco = int(ultimo_marco) if ultimo_marco is not None else 0

    elegiveis = [m for m in MARCOS_INATIVIDADE if dias >= m and m > ultimo_marco]
    return max(elegiveis) if elegiveis else None


def turno_atual(agora: datetime | None = None) -> str:
    """Infere o turno ('manha', 'meio_dia' ou 'noite') pela hora em São Paulo."""
    agora = agora or datetime.now(timezone.utc)
    if agora.tzinfo is None:
        agora = agora.replace(tzinfo=timezone.utc)
    hora = agora.astimezone(FUSO_SP).hour
    if hora < 11:
        return "manha"
    if hora < 17:
        return "meio_dia"
    return "noite"


def _saudacao(nome: str, turno: str) -> str:
    primeiro_nome = (nome or "").strip().split()[0] if (nome or "").strip() else ""
    prefixo = {
        "manha": "Bom dia",
        "meio_dia": "Boa tarde",
        "noite": "Boa noite",
    }.get(turno, "Oi")
    return f"{prefixo}, {primeiro_nome}" if primeiro_nome else prefixo


_CORPOS_PAGO = {
    3: (
        "faz 3 dias que a gente não conversa! 👀\n"
        "Passando rapidinho só pra lembrar: anotar um cafezinho ou um Uber na hora "
        "leva 5 segundos e mantém seu controle financeiro redondinho.\n\n"
        "Teve algum gasto nesses dias? É só mandar por aqui!"
    ),
    7: (
        "já se foram 7 dias sem nenhum lançamento seu por aqui... 🤨\n"
        "O Leco já tá começando a achar que você fez voto de silêncio financeiro! "
        "Bora colocar essa semana em dia antes que os gastos sumam da memória?"
    ),
    14: (
        "14 dias sumido(a)! O Leco quase mandou colocar cartaz de 'procura-se' por você 😅\n"
        "Duas semanas sem anotar faz diferença no fim do mês. "
        "Manda um gasto de hoje — mesmo que seja só um lanche — pra gente retomar o ritmo!"
    ),
    30: (
        "30 dias sem notícias suas por aqui... 🫠\n"
        "Prometo que este é o último lembrete por enquanto — não quero ser chato, "
        "só quero ver suas contas no azul. Quando quiser voltar a organizar tudo com o Leco, "
        "é só mandar um 'oi'!"
    ),
}

_CORPOS_GRATIS = {
    3: (
        "faz 3 dias que você não passa por aqui! 👀\n"
        "Anote qualquer gasto rápido por mensagem pra não perder o controle da semana.\n\n"
        "💡 Dica: no LekoAI Plus você libera lançamentos ilimitados, relatórios completos e "
        "importação de extrato bancário. Conheça os planos em /assinaturas."
    ),
    7: (
        "uma semana inteira sem registrar nenhum gasto por aqui... 🤨\n"
        "O Leco tá de olho! Que tal anotar o que saiu hoje pra manter o hábito?\n\n"
        "✨ Se quiser ir além dos 20 lançamentos do plano Grátis e ter relatórios sem limite, "
        "dê uma olhada no LekoAI Plus em /assinaturas."
    ),
    14: (
        "14 dias sumido(a)! O Leco já tá quase colocando cartaz de 'procura-se' por você 😅\n"
        "Bora retomar seu controle financeiro hoje com uma mensagem rápida!\n\n"
        "🚀 Aproveite para turbinar sua rotina: o LekoAI Plus libera importação de extrato OFX, "
        "categorias extras e suporte prioritário. Veja em /assinaturas."
    ),
    30: (
        "30 dias sem notícias suas por aqui... 🫠\n"
        "Este é o último lembrete por enquanto. Quando quiser retomar suas finanças, "
        "é só mandar um 'oi' para o Leco!\n\n"
        "E se quiser voltar já no modo completo (lançamentos e relatórios ilimitados), "
        "os planos do LekoAI Plus estão em /assinaturas."
    ),
}


def montar_mensagem(user_row: dict, marco: int, turno: str = "noite",
                    agora: datetime | None = None) -> str:
    """Monta a mensagem final no tom do Leco para o marco e plano do usuário."""
    if turno not in TURNOS_VALIDOS:
        turno = turno_atual(agora)
    saudacao = _saudacao(user_row.get("name") or "", turno)
    tabela = _CORPOS_PAGO if eh_plano_pago(user_row, agora=agora) else _CORPOS_GRATIS
    corpo = tabela.get(marco) or tabela[3]
    return f"{saudacao}! {corpo}"
