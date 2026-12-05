"""
Serviço de Notificações de Inatividade — regra de negócio isolada do HTTP.

Despachado por `api/telegram.py` na rota `POST /api/notificacoes`.
Retorna sempre `(status_http: int, corpo: dict)` sem tocar no objeto HTTP.

Segurança (falha fechada):
  Exige `Authorization: Bearer <token>` batendo com `CRON_SECRET` ou
  `DASHBOARD_TOKEN`. Se nenhum segredo estiver configurado, nega tudo.
"""
import json
import logging
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from tools import db_manager, notificacoes


def _token_valido(headers) -> bool:
    """Valida Bearer token contra CRON_SECRET ou DASHBOARD_TOKEN (falha fechada)."""
    auth = ""
    if headers:
        auth = headers.get("Authorization") or headers.get("authorization") or ""
    if not auth.startswith("Bearer "):
        return False
    recebido = auth[len("Bearer "):].strip()
    if not recebido:
        return False

    candidatos = [
        os.environ.get("CRON_SECRET", "").strip(),
        os.environ.get("DASHBOARD_TOKEN", "").strip(),
    ]
    candidatos = [c for c in candidatos if c]
    if not candidatos:
        return False
    return any(secrets.compare_digest(recebido, c) for c in candidatos)


def _enviar_telegram(chat_id: int, texto: str, token: str) -> tuple[bool, int]:
    """
    Envia uma mensagem via Telegram Bot API.
    Retorna `(True, 200)` no sucesso ou `(False, status_http)` na falha.
    """
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = urllib.parse.urlencode({"chat_id": chat_id, "text": texto}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return resp.status == 200, resp.status
    except urllib.error.HTTPError as e:
        return False, e.code
    except Exception as e:  # noqa: BLE001
        logging.warning(f"Erro ao enviar notificação para {chat_id}: {e}")
        return False, 0


def processar_rodada(headers, body: dict | None = None,
                     agora: datetime | None = None) -> tuple[int, dict]:
    """Executa uma rodada de notificações de inatividade."""
    if not _token_valido(headers):
        return 401, {"error": "Não autorizado."}

    token_bot = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    body = body if isinstance(body, dict) else {}
    dry_run = bool(body.get("dry_run", False))
    if not token_bot and not dry_run:
        return 500, {"error": "TELEGRAM_BOT_TOKEN ausente no ambiente."}

    agora = agora or datetime.now(timezone.utc)
    turno = body.get("turno") or notificacoes.turno_atual(agora)
    if turno not in notificacoes.TURNOS_VALIDOS:
        turno = notificacoes.turno_atual(agora)

    usuarios = db_manager.listar_usuarios_para_notificar()
    enviados, bloqueados, falhas = 0, 0, 0
    detalhes = []

    for u in usuarios:
        marco = notificacoes.marco_para_notificar(u, agora=agora)
        if marco is None:
            continue

        msg = notificacoes.montar_mensagem(u, marco, turno=turno, agora=agora)
        if dry_run:
            enviados += 1
            detalhes.append({"user_id": u["id"], "marco": marco, "dry_run": True})
            continue

        ok, status_tg = _enviar_telegram(int(u["telegram_id"]), msg, token_bot)
        if ok:
            db_manager.marcar_notificacao_enviada(u["id"], marco)
            enviados += 1
        elif status_tg == 403:
            # Usuário bloqueou o bot: desativa para não tentar nas próximas rodadas.
            db_manager.desativar_notificacoes_usuario(u["id"])
            bloqueados += 1
        else:
            falhas += 1

    resp = {
        "ok": True,
        "turno": turno,
        "dry_run": dry_run,
        "avaliados": len(usuarios),
        "enviados": enviados,
        "bloqueados": bloqueados,
        "falhas": falhas,
    }
    if dry_run:
        resp["detalhes"] = detalhes
    return 200, resp
