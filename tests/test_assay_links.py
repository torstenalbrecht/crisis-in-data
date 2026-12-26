"""Assay laeuft als eigener Dienst unter /assay/; die Website verlinkt ihn und erklaert ihn im Datenschutz."""
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from app import main

ROOT = Path(main.__file__).parent.parent


def test_nav_and_privacy_link_assay():
    c = TestClient(main.app)
    page = c.get("/methodik").text
    assert '<a href="/assay/">Assay</a>' in page
    priv = c.get("/datenschutz").text
    assert 'id="assay"' in priv and "never on disk" in priv


def test_compose_keeps_assay_offline():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    assert compose["networks"]["assay-inside"]["internal"] is True
    assay = compose["services"]["assay"]
    assert assay["networks"] == ["assay-inside"] and "ports" not in assay
    assert assay["environment"]["ASSAY_BASE_PATH"] == "/assay"
    assert compose["services"]["assay-gateway"]["ports"] == ["127.0.0.1:8078:8080"]
