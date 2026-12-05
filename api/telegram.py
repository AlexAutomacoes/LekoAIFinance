"""
Endpoint serverless (Vercel) — Webhook do Telegram.

O Telegram envia um POST com o "update" a cada mensagem. Esta função parseia o update,
delega o roteamento para a Camada 2 (`process_message`) e envia as respostas de volta via
Telegram Bot API. Não importa python-telegram-bot (cold start mais leve).

URL pública: https://<projeto>.vercel.app/api/telegram
"""
import os
import json
import logging
import urllib.request
import urllib.parse
from http.server import BaseHTTPRequestHandler

import httpx

from tools.message_handler import process_message

logging.basicConfig(level=logging.INFO)

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET")
API_BASE = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"


def send_message(chat_id: int, text: str) -> None:
    """Envia uma mensagem de texto via Telegram Bot API (stdlib, sem deps)."""
    payload = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode("utf-8")
    req = urllib.request.Request(f"{API_BASE}/sendMessage", data=payload)
    try:
        urllib.request.urlopen(req, timeout=15)
    except Exception as e:
        logging.error(f"Falha ao enviar mensagem ao Telegram: {e}")


def send_document(chat_id: int, file_path: str, caption: str = "") -> None:
    """
    Envia um arquivo (PDF ou Excel) via Telegram Bot API usando multipart/form-data.
    """
    try:
        filename = os.path.basename(file_path)
        is_excel = file_path.endswith(".xlsx")
        mime_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if is_excel else "application/pdf"
        
        logging.info(f"Tentando enviar documento {filename} ({mime_type}) para chat_id {chat_id}")
        
        with open(file_path, "rb") as f:
            files = {"document": (filename, f.read(), mime_type)}
            data = {"chat_id": str(chat_id)}
            if caption:
                data["caption"] = caption
            res = httpx.post(f"{API_BASE}/sendDocument", data=data, files=files, timeout=30)
            logging.info(f"Resposta do sendDocument: status={res.status_code}, body={res.text}")
    except Exception as e:
        logging.error(f"Falha ao enviar documento ao Telegram: {e}", exc_info=True)


def send_message_with_buttons(chat_id: int, text: str, data_inicio: str, data_fim: str) -> None:
    """Envia uma mensagem com botões Inline via Telegram Bot API."""
    keyboard = {
        "inline_keyboard": [
            [
                {"text": "📄 PDF", "callback_data": f"fmt_pdf|{data_inicio}|{data_fim}"},
                {"text": "📊 Excel", "callback_data": f"fmt_excel|{data_inicio}|{data_fim}"},
            ]
        ]
    }
    payload = json.dumps({
        "chat_id": chat_id,
        "text": text,
        "reply_markup": keyboard
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{API_BASE}/sendMessage",
        data=payload,
        headers={"Content-Type": "application/json"}
    )
    try:
        urllib.request.urlopen(req, timeout=15)
    except Exception as e:
        logging.error(f"Falha ao enviar botões ao Telegram: {e}")


# 4º botão do menu de planos (ver message_handler._menu_planos)
BOTAO_GRATIS = {
    "escolher": {"text": "🆓 Grátis — R$ 0", "callback_data": "free|escolher"},
    "aguardar": {"text": "⏳ Aguardar o próximo mês", "callback_data": "free|aguardar"},
}


def send_plan_buttons(chat_id: int, text: str, gratis: str = None) -> None:
    """Envia os botões dos planos pagos (+ o do Grátis/"aguardar", quando pedido)."""
    linhas = [
        [{"text": "Plus mensal — R$ 14,90", "callback_data": "buy|plus_monthly"}],
        [{"text": "Plus anual — R$ 119", "callback_data": "buy|plus_annual"}],
        [{"text": "Vitalício — R$ 200", "callback_data": "buy|lifetime"}],
    ]
    if gratis in BOTAO_GRATIS:
        linhas.append([BOTAO_GRATIS[gratis]])
    keyboard = {"inline_keyboard": linhas}
    payload = json.dumps({"chat_id": chat_id, "text": text, "reply_markup": keyboard}).encode("utf-8")
    req = urllib.request.Request(f"{API_BASE}/sendMessage", data=payload,
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=15)
    except Exception as e:
        logging.error(f"Falha ao enviar botões de planos: {e}")

def send_link_button(chat_id: int, text: str, label: str, url: str) -> None:
    """Envia um botão que ABRE UMA URL (checkout da Stripe) — não gera callback."""
    keyboard = {"inline_keyboard": [[{"text": label, "url": url}]]}
    payload = json.dumps({"chat_id": chat_id, "text": text, "reply_markup": keyboard}).encode("utf-8")
    req = urllib.request.Request(f"{API_BASE}/sendMessage", data=payload,
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=15)
    except Exception as e:
        logging.error(f"Falha ao enviar botão de link: {e}")


def send_buttons(chat_id: int, text: str, botoes: list) -> None:
    """
    Botões genéricos: `botoes` é uma lista de LINHAS, cada linha uma lista de
    {"texto", "dados"} (dados = callback_data). Usado pelo editar/excluir.
    """
    linhas = [[{"text": b["texto"], "callback_data": b["dados"]} for b in linha]
              for linha in botoes]
    payload = json.dumps({"chat_id": chat_id, "text": text,
                          "reply_markup": {"inline_keyboard": linhas}}).encode("utf-8")
    req = urllib.request.Request(f"{API_BASE}/sendMessage", data=payload,
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=15)
    except Exception as e:
        logging.error(f"Falha ao enviar botões: {e}")


def enviar_respostas(chat_id: int, respostas) -> None:
    """
    Manda ao Telegram o que a Camada 2 devolveu: texto (str) ou "control dict".
    Um ponto só porque os três caminhos — mensagem de texto, clique de formato e
    clique de plano — produzem os mesmos tipos de resposta.
    """
    for resposta in respostas:
        if not isinstance(resposta, dict):
            send_message(chat_id, resposta)
            continue

        tipo = resposta.get("tipo")
        if tipo == "documento":
            send_document(chat_id, resposta["caminho"], resposta.get("legenda", ""))
        elif tipo == "botoes_formato":
            send_message_with_buttons(chat_id, resposta["mensagem"],
                                      resposta["data_inicio"], resposta["data_fim"])
        elif tipo == "botoes_planos":
            send_plan_buttons(chat_id, resposta["mensagem"], resposta.get("gratis"))
        elif tipo == "botao_link":
            send_link_button(chat_id, resposta["mensagem"],
                             resposta["texto_botao"], resposta["url"])
        elif tipo == "botoes":
            send_buttons(chat_id, resposta["mensagem"], resposta["botoes"])
        else:
            logging.warning(f"Tipo de resposta desconhecido: {tipo}")


def baixar_arquivo(file_id: str) -> bytes:
    """
    Baixa um arquivo que o usuário mandou (extrato). O Telegram não entrega o
    conteúdo no update, só o file_id: primeiro o getFile diz onde ele está,
    depois vem o download. Sem log da URL — ela carrega o token do bot.
    """
    res = httpx.get(f"{API_BASE}/getFile", params={"file_id": file_id}, timeout=5)
    res.raise_for_status()
    caminho = res.json()["result"]["file_path"]
    arquivo = httpx.get(f"https://api.telegram.org/file/bot{TELEGRAM_TOKEN}/{caminho}", timeout=5)
    arquivo.raise_for_status()
    return arquivo.content


def answer_callback_query(callback_query_id: str) -> None:
    """Responde o callback query para tirar o estado de carregamento do botão no Telegram."""
    payload = json.dumps({"callback_query_id": callback_query_id}).encode("utf-8")
    req = urllib.request.Request(
        f"{API_BASE}/answerCallbackQuery",
        data=payload,
        headers={"Content-Type": "application/json"}
    )
    try:
        urllib.request.urlopen(req, timeout=15)
    except Exception as e:
        logging.error(f"Falha ao responder callbackquery ao Telegram: {e}")


class handler(BaseHTTPRequestHandler):
    def _reply(self, status: int, body: str = "") -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        if body:
            self.wfile.write(body.encode("utf-8"))

    # ----- Dispatcher: rotas /api/chamados* vao para o servico de chamados -----
    def _is_chamados(self) -> bool:
        return urllib.parse.urlparse(self.path).path.startswith("/api/chamados")

    def _is_pagamento(self) -> bool:
        return urllib.parse.urlparse(self.path).path.startswith("/api/pagamento")

    def _is_notificacoes(self) -> bool:
        return urllib.parse.urlparse(self.path).path.startswith("/api/notificacoes")

    def _reply_json(self, status: int, body) -> None:
        self.send_response(status)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body, ensure_ascii=False, default=str).encode("utf-8"))

    def do_OPTIONS(self):
        # Preflight CORS (usado apenas pelas rotas de chamados)
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()

    def _chamados_get(self):
        from tools import chamados_service
        parsed = urllib.parse.urlparse(self.path)
        params = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        if params.get("action") == "me":
            status, body = chamados_service.me(self.headers)
        elif params.get("action") == "stats":
            status, body = chamados_service.stats(self.headers)
        else:
            status, body = chamados_service.list_chamados(self.headers, params)
        self._reply_json(status, body)

    def _chamados_post(self):
        from tools import chamados_service
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length)) if length else {}
        except Exception as e:
            return self._reply_json(400, {"error": f"JSON invalido: {e}"})

        method = str(body.pop("_method", "POST")).upper()
        if method == "PATCH":
            status, resp = chamados_service.patch(self.headers, body)
        elif method == "DELETE":
            status, resp = chamados_service.delete(self.headers, body)
        else:
            status, resp = chamados_service.create(self.headers, body)
        self._reply_json(status, resp)

    def _pagamento_post(self):
        from tools import payment_service
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b""
        parsed = urllib.parse.urlparse(self.path)
        query = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        try:
            status, corpo, notificar = payment_service.handle_webhook(self.headers, raw, query)
        except Exception as e:
            logging.error(f"erro no webhook de pagamento: {e}", exc_info=True)
            status, corpo, notificar = 200, {"error": "interno"}, None  # 200 evita reenvio em loop
        self._reply_json(status, corpo)          # responde rápido primeiro
        if notificar:                            # só então avisa o usuário no Telegram
            send_message(notificar["telegram_id"], notificar["texto"])
            if notificar.get("manual"):          # 1ª ativação: manda o manual junto
                from tools.message_handler import resposta_manual
                enviar_respostas(notificar["telegram_id"], resposta_manual())

    def _notificacoes_post(self):
        from tools import notificacoes_service
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length)) if length else {}
        except Exception as e:
            return self._reply_json(400, {"error": f"JSON invalido: {e}"})
        try:
            status, resp = notificacoes_service.processar_rodada(self.headers, body)
        except Exception as e:
            logging.error(f"erro em /api/notificacoes: {e}", exc_info=True)
            status, resp = 500, {"error": str(e)}
        self._reply_json(status, resp)

    def do_GET(self):
        if self._is_chamados():
            return self._chamados_get()
        # Healthcheck simples (útil para verificar o deploy no navegador)
        self._reply(200, "LekoAIFinance webhook ativo.")

    def do_POST(self):
        if self._is_chamados():
            return self._chamados_post()
        if self._is_pagamento():
            return self._pagamento_post()
        if self._is_notificacoes():
            return self._notificacoes_post()
        try:
            # Segurança: se o WEBHOOK_SECRET estiver configurado, SEMPRE exigir o header correto.
            if WEBHOOK_SECRET:
                recebido = self.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
                if recebido != WEBHOOK_SECRET:
                    self._reply(401, "unauthorized")
                    return

            try:
                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length) if length else b"{}"
                update = json.loads(body)
            except Exception as e:
                logging.error(f"Update inválido: {e}")
                self._reply(200, "ok")  # 200 evita reenvios do Telegram
                return

            # Trata clique em botões inline (callback_query)
            if "callback_query" in update:
                cb = update["callback_query"]
                answer_callback_query(cb["id"])

                data = cb.get("data", "")
                user = cb.get("from", {})
                message_obj = cb.get("message", {})
                chat_id = message_obj.get("chat", {}).get("id") or user.get("id")

                logging.info(f"Recebido callback_query: data={data}, chat_id={chat_id}")

                if data.startswith("fmt_") and chat_id:
                    partes = data.split("|")
                    formato = "pdf" if partes[0] == "fmt_pdf" else "excel"
                    data_inicio = partes[1]
                    data_fim = partes[2]

                    from tools.db_manager import get_or_create_user
                    from tools.message_handler import gerar_relatorio_por_formato

                    internal_id = get_or_create_user(telegram_id=user.get("id", chat_id), name=user.get("first_name", ""))
                    respostas = gerar_relatorio_por_formato(
                        user_id=internal_id,
                        first_name=user.get("first_name", ""),
                        data_inicio=data_inicio,
                        data_fim=data_fim,
                        formato=formato,
                    )
                    enviar_respostas(chat_id, respostas)

                # Clique no plano: manda o botão do checkout da Stripe.
                # pay_pix|/pay_card| são os botões da era AbacatePay — continuam
                # respondendo para quem clicar numa mensagem antiga do chat.
                if data.startswith(("buy|", "pay_pix|", "pay_card|")) and chat_id:
                    plano = data.split("|", 1)[1]
                    from tools.message_handler import gerar_escolha_pagamento
                    enviar_respostas(chat_id, gerar_escolha_pagamento(plano, user.get("id", chat_id)))

                # Escolheu o Grátis no menu de entrada / "aguardar o próximo mês"
                if data == "free|escolher" and chat_id:
                    from tools.message_handler import escolher_plano_gratis
                    enviar_respostas(chat_id, escolher_plano_gratis(user.get("id", chat_id),
                                                                    user.get("first_name", "")))
                if data == "free|aguardar" and chat_id:
                    from tools.message_handler import aguardar_proximo_mes
                    enviar_respostas(chat_id, aguardar_proximo_mes())

                # Editar/excluir lançamento (ver message_handler.tratar_clique_lancamento)
                if data.startswith("g|") and chat_id:
                    from tools.message_handler import tratar_clique_lancamento
                    enviar_respostas(chat_id, tratar_clique_lancamento(
                        data, user.get("id", chat_id), user.get("first_name", "")))

                # Categorias personalizadas (ver message_handler.tratar_clique_categoria)
                if data.startswith("c|") and chat_id:
                    from tools.message_handler import tratar_clique_categoria
                    enviar_respostas(chat_id, tratar_clique_categoria(
                        data, user.get("id", chat_id), user.get("first_name", "")))

                # Importar extrato (ver message_handler.tratar_clique_importacao)
                if data.startswith("x|") and chat_id:
                    from tools.message_handler import tratar_clique_importacao
                    enviar_respostas(chat_id, tratar_clique_importacao(
                        data, user.get("id", chat_id), user.get("first_name", "")))

                self._reply(200, "ok")
                return

            message = update.get("message") or update.get("edited_message")

            # Arquivo enviado (extrato bancário). Só `message`: um documento
            # "editado" não é um extrato novo.
            if update.get("message") and "document" in message:
                doc = message["document"]
                user = message.get("from", {})
                from tools.message_handler import processar_extrato
                enviar_respostas(message["chat"]["id"], processar_extrato(
                    doc.get("file_name") or "", doc.get("file_size") or 0,
                    lambda: baixar_arquivo(doc["file_id"]),
                    user.get("id", message["chat"]["id"]), user.get("first_name", "")))
                self._reply(200, "ok")
                return

            if not message or "text" not in message:
                self._reply(200, "ok")  # ignora updates sem texto (stickers, etc.)
                return

            chat_id = message["chat"]["id"]
            text = message["text"]
            user = message.get("from", {})
            telegram_id = user.get("id", chat_id)
            first_name = user.get("first_name", "")

            enviar_respostas(chat_id, process_message(text, telegram_id, first_name))

            self._reply(200, "ok")
        except Exception as err:
            logging.error(f"Erro inesperado no webhook: {err}", exc_info=True)
            self._reply(200, "ok")


