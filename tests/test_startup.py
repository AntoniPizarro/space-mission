import json
import os
import runpy
import unittest
from unittest.mock import patch

import config
from service.bot_decisions import choose_with_ollama


class StartupTests(unittest.TestCase):
    def test_scripts_ignore_environment_and_do_not_load_dotenv(self):
        legacy = {
            "FLASK_DEBUG": "1", "SPACE_MISSION_WEB_PORT": "8888",
            "SPACE_MISSION_API_PORT": "8889", "SPACE_MISSION_OLLAMA_MODEL": "ignored",
        }
        with patch.dict(os.environ, legacy), patch.object(config, "OLLAMA_MODEL", None):
            for entrypoint, port in (("app", 5000), ("server", 5500)):
                with self.subTest(entrypoint=entrypoint), patch("flask.Flask.run") as run:
                    module = runpy.run_module(entrypoint, run_name="__main__")
                    run.assert_called_once_with(host="127.0.0.1", port=port, debug=False, load_dotenv=False)
                    self.assertIsNone(module["app"].config.get("BOT_DECISIONS"))

    def test_web_uses_module_configuration(self):
        with (
            patch.multiple(config, WEB_PORT=8888, GAME_DATABASE="other.sqlite3", OLLAMA_MODEL="local:test"),
            patch("service.bot_decisions.OllamaDecisions") as advisor,
            patch("flask.Flask.run") as run,
        ):
            module = runpy.run_module("app", run_name="__main__")
            run.assert_called_once_with(host="127.0.0.1", port=8888, debug=False, load_dotenv=False)
            advisor.assert_called_once_with("local:test")
            self.assertIs(module["app"].config["BOT_DECISIONS"], advisor.return_value)
            self.assertEqual(module["app"].config["GAME_DATABASE"], "other.sqlite3")

    def test_invalid_api_port_exits_before_starting_the_server(self):
        for value in ("5500", False, 0, 65536):
            with (
                self.subTest(value=value),
                patch.object(config, "API_PORT", value),
                patch("flask.Flask.run") as run,
                self.assertRaisesRegex(SystemExit, r"config\.API_PORT"),
            ):
                runpy.run_module("server", run_name="__main__")
            run.assert_not_called()

    def test_ollama_requests_use_module_connection_and_inference_settings(self):
        options = {"temperature": 0.2, "num_predict": 20, "num_ctx": 1024}
        with (
            patch.multiple(config, OLLAMA_PORT=11435, OLLAMA_TIMEOUT=2, OLLAMA_OPTIONS=options),
            patch("service.bot_decisions.HTTPConnection") as connect,
        ):
            connection = connect.return_value
            response = connection.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b'{"response": "{\\"choice\\": \\"esperar\\"}"}'
            waiting = {"esperar": {"gasto_fijo_hasta_turno_siguiente": 1290}}
            context = {"contrato": "Ensayo", "estrategia": "Suborbital", "capital": 1000, "segundos_simulados_actuales": 0}
            self.assertEqual(choose_with_ollama("local:test", context, waiting), "esperar")
            connect.assert_called_once_with("127.0.0.1", 11435, timeout=2)
            body = json.loads(connection.request.call_args.args[2])
            self.assertEqual(body["options"], options)
            self.assertIs(body["think"], False)
