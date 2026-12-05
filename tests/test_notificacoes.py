"""
Testes das notificações de inatividade (regras puras + serviço HTTP).
Sem rede: Supabase e Telegram são dublês.

    python -m unittest tests/test_notificacoes.py -v
"""
import os
import sys
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import notificacoes as nt  # noqa: E402
from tools import notificacoes_service as ns  # noqa: E402

AGORA = datetime(2026, 12, 10, 21, 30, tzinfo=timezone.utc)  # 18h30 BRT


def _user(**extra):
    base = {
        "id": 10,
        "telegram_id": 555000,
        "name": "Felipe Silva",
        "plan_type": "plus_monthly",
        "subscription_expires_at": "2027-01-01T00:00:00+00:00",
        "plano_escolhido_em": "2026-11-01T12:00:00+00:00",
        "created_at": "2026-11-01T12:00:00+00:00",
        "ultimo_uso_em": (AGORA - timedelta(days=3)).isoformat(),
        "ultima_notificacao_dias": None,
        "ultima_notificacao_em": None,
        "notificacoes_ativas": True,
    }
    base.update(extra)
    return base


class TestRegrasPuras(unittest.TestCase):

    def test_marcos_3_7_14_30(self):
        for dias, esperado in [(0, None), (2, None), (3, 3), (5, 3), (7, 7),
                               (10, 7), (14, 14), (29, 14), (30, 30), (60, 30)]:
            u = _user(ultimo_uso_em=(AGORA - timedelta(days=dias)).isoformat())
            self.assertEqual(nt.marco_para_notificar(u, agora=AGORA), esperado, f"dias={dias}")

    def test_nao_repete_marco_ja_enviado(self):
        u = _user(
            ultimo_uso_em=(AGORA - timedelta(days=5)).isoformat(),
            ultima_notificacao_dias=3,
            ultima_notificacao_em=(AGORA - timedelta(days=2)).isoformat(),
        )
        self.assertIsNone(nt.marco_para_notificar(u, agora=AGORA))

    def test_avanca_para_proximo_marco(self):
        u = _user(
            ultimo_uso_em=(AGORA - timedelta(days=7)).isoformat(),
            ultima_notificacao_dias=3,
            ultima_notificacao_em=(AGORA - timedelta(days=4)).isoformat(),
        )
        self.assertEqual(nt.marco_para_notificar(u, agora=AGORA), 7)

    def test_nao_envia_duas_vezes_no_mesmo_dia_brt(self):
        u = _user(
            ultimo_uso_em=(AGORA - timedelta(days=14)).isoformat(),
            ultima_notificacao_dias=7,
            ultima_notificacao_em=(AGORA - timedelta(hours=6)).isoformat(),  # mesmo dia em SP
        )
        self.assertIsNone(nt.marco_para_notificar(u, agora=AGORA))

    def test_ignora_quem_nao_escolheu_plano(self):
        u = _user(plan_type="free", plano_escolhido_em=None)
        self.assertIsNone(nt.marco_para_notificar(u, agora=AGORA))

    def test_inclui_plano_gratis_que_ja_escolheu_plano(self):
        u = _user(plan_type="free", plano_escolhido_em="2026-11-01T12:00:00+00:00")
        self.assertEqual(nt.marco_para_notificar(u, agora=AGORA), 3)

    def test_ignora_notificacoes_desativadas(self):
        u = _user(notificacoes_ativas=False)
        self.assertIsNone(nt.marco_para_notificar(u, agora=AGORA))

    def test_mensagem_gratis_convida_para_plus_com_assinaturas(self):
        u = _user(plan_type="free")
        for m in nt.MARCOS_INATIVIDADE:
            txt = nt.montar_mensagem(u, m, turno="manha", agora=AGORA)
            self.assertTrue(txt.startswith("Bom dia, Felipe!"))
            self.assertIn("/assinaturas", txt)

    def test_mensagem_pago_nao_pede_upgrade_e_respeita_turno(self):
        u = _user(plan_type="plus_annual")
        txt_noite = nt.montar_mensagem(u, 7, turno="noite", agora=AGORA)
        self.assertTrue(txt_noite.startswith("Boa noite, Felipe!"))
        self.assertNotIn("/assinaturas", txt_noite)

        txt_tarde = nt.montar_mensagem(u, 14, turno="meio_dia", agora=AGORA)
        self.assertTrue(txt_tarde.startswith("Boa tarde, Felipe!"))

    def test_turno_atual_por_hora_sp(self):
        self.assertEqual(nt.turno_atual(datetime(2026, 12, 10, 9, 30, tzinfo=timezone.utc)), "manha")
        self.assertEqual(nt.turno_atual(datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)), "meio_dia")
        self.assertEqual(nt.turno_atual(datetime(2026, 12, 10, 21, 30, tzinfo=timezone.utc)), "noite")


class TestNotificacoesService(unittest.TestCase):

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {
            "DASHBOARD_TOKEN": "segredo-ok",
            "CRON_SECRET": "",
            "TELEGRAM_BOT_TOKEN": "tg-token",
        })
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_falha_fechada_sem_token(self):
        status, _ = ns.processar_rodada({}, {}, agora=AGORA)
        self.assertEqual(status, 401)

    def test_falha_fechada_se_nenhum_segredo_configurado(self):
        with mock.patch.dict(os.environ, {"DASHBOARD_TOKEN": "", "CRON_SECRET": ""}):
            status, _ = ns.processar_rodada({"Authorization": "Bearer qualquer"}, {}, agora=AGORA)
        self.assertEqual(status, 401)

    def test_envia_e_marca_no_banco(self):
        usuarios = [
            _user(id=1, telegram_id=111, ultimo_uso_em=(AGORA - timedelta(days=3)).isoformat()),
            _user(id=2, telegram_id=222, ultimo_uso_em=(AGORA - timedelta(days=1)).isoformat()),
        ]
        with mock.patch.object(ns.db_manager, "listar_usuarios_para_notificar", return_value=usuarios), \
             mock.patch.object(ns.db_manager, "marcar_notificacao_enviada") as mock_marcar, \
             mock.patch.object(ns, "_enviar_telegram", return_value=(True, 200)) as mock_tg:
            status, corpo = ns.processar_rodada(
                {"Authorization": "Bearer segredo-ok"}, {"turno": "noite"}, agora=AGORA
            )
        self.assertEqual(status, 200)
        self.assertEqual(corpo["enviados"], 1)
        self.assertEqual(corpo["avaliados"], 2)
        mock_tg.assert_called_once()
        mock_marcar.assert_called_once_with(1, 3)

    def test_403_do_telegram_desativa_notificacoes_do_usuario(self):
        usuarios = [_user(id=9, telegram_id=999, ultimo_uso_em=(AGORA - timedelta(days=7)).isoformat())]
        with mock.patch.object(ns.db_manager, "listar_usuarios_para_notificar", return_value=usuarios), \
             mock.patch.object(ns.db_manager, "desativar_notificacoes_usuario") as mock_desativar, \
             mock.patch.object(ns.db_manager, "marcar_notificacao_enviada") as mock_marcar, \
             mock.patch.object(ns, "_enviar_telegram", return_value=(False, 403)):
            status, corpo = ns.processar_rodada({"Authorization": "Bearer segredo-ok"}, {}, agora=AGORA)
        self.assertEqual(status, 200)
        self.assertEqual(corpo["bloqueados"], 1)
        self.assertEqual(corpo["enviados"], 0)
        mock_desativar.assert_called_once_with(9)
        mock_marcar.assert_not_called()

    def test_dry_run_nao_envia_nem_grava(self):
        usuarios = [_user(id=1, telegram_id=111, ultimo_uso_em=(AGORA - timedelta(days=14)).isoformat())]
        with mock.patch.object(ns.db_manager, "listar_usuarios_para_notificar", return_value=usuarios), \
             mock.patch.object(ns.db_manager, "marcar_notificacao_enviada") as mock_marcar, \
             mock.patch.object(ns, "_enviar_telegram") as mock_tg:
            status, corpo = ns.processar_rodada(
                {"Authorization": "Bearer segredo-ok"}, {"dry_run": True}, agora=AGORA
            )
        self.assertEqual(status, 200)
        self.assertTrue(corpo["dry_run"])
        self.assertEqual(corpo["enviados"], 1)
        mock_tg.assert_not_called()
        mock_marcar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
