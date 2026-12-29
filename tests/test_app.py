import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import app as web_app
from server import app as api_app
from service.agency import found_agency
from service.game_store import game


class WebTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "test.sqlite3"
        with game(path, write=True) as state:
            found_agency(state, {"nombre": "Prueba", "emblema": "orbit", "color": "blue"})
        settings = patch.dict(web_app.config, {"GAME_DATABASE": path})
        settings.start()
        self.addCleanup(settings.stop)
        self.client = web_app.test_client()

    def test_catalog_replaces_old_parts_with_documented_real_components(self):
        response = self.client.get("/catalogo")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("<title>Space Mission</title>", html)
        for name in ("CAPSTONE", "Electron · Kick Stage", "Zefiro-40", "James Webb"):
            self.assertIn(name, html)
        for old in ("COPT-I", "PROBE-I", "Tank (L)", "Engine P-1"):
            self.assertNotIn(old, html)
        sources = re.findall(r'<a href="(https://[^"]+)">Ficha original:', html)
        self.assertGreaterEqual(len(sources), 30)

    def test_category_only_shows_matching_parts(self):
        part_by_category = {
            "cargas-utiles": "CAPSTONE",
            "primeras-etapas": "Primera etapa</dd>",
            "etapas-superiores": "Electron · Kick Stage",
        }
        for slug, expected in part_by_category.items():
            with self.subTest(category=slug):
                response = self.client.get("/", query_string={"category": slug})
                self.assertEqual(response.status_code, 200)
                html = response.get_data(as_text=True)
                self.assertIn(expected, html)
                for other in set(part_by_category.values()) - {expected}:
                    self.assertNotIn(other, html)

    def test_unknown_or_empty_category_returns_bad_request(self):
        for category in ("sin-categoria", ""):
            with self.subTest(category=category):
                response = self.client.get("/", query_string={"category": category})
                self.assertEqual(response.status_code, 400)

    def test_existing_web_and_api_endpoints_are_still_available(self):
        site = self.client.get("/site")
        api = api_app.test_client().get("/")
        self.assertEqual(site.status_code, 200)
        self.assertEqual(site.get_data(as_text=True), "Space Mission")
        self.assertEqual(api.status_code, 200)
        self.assertEqual(api.get_data(as_text=True), "Proyecto FLASK")
