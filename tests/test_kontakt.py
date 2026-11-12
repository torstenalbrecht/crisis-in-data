import os

os.environ.setdefault("DATABASE_URL", "sqlite://")


def _client():
    from fastapi.testclient import TestClient
    from app import main
    return TestClient(main.app)


def _settings(monkeypatch, **kw):
    from app import config
    config.get_settings.cache_clear()
    for k, v in kw.items():
        monkeypatch.setenv(k, v)
    return config


def test_signal_link_validation(monkeypatch):
    cfg = _settings(monkeypatch)
    S = cfg.Settings
    ok = S(database_url="x", signal_url="https://signal.me/#eu/AbC123_-xyz")
    assert ok.signal_link == "https://signal.me/#eu/AbC123_-xyz"
    for bad in ("", "http://signal.me/#eu/abc", "https://evil.example/#eu/abc",
                "javascript:alert(1)", "https://signal.me/#eu/a\"onmouseover=\"x"):
        assert S(database_url="x", signal_url=bad).signal_link == ""


def test_kontakt_page_with_and_without_signal(monkeypatch):
    c = _client()
    cfg = _settings(monkeypatch, SIGNAL_URL="https://signal.me/#eu/AbC123", SIGNAL_USERNAME="cid.01")
    r = c.get("/kontakt")
    assert r.status_code == 200
    assert "https://signal.me/#eu/AbC123" in r.text and "cid.01" in r.text
    assert "kontakt@crisisindata.org" in r.text
    assert 'href="/kontakt"' in r.text                      # Footer-Link
    cfg.get_settings.cache_clear()
    monkeypatch.delenv("SIGNAL_URL")
    monkeypatch.delenv("SIGNAL_USERNAME")
    r = c.get("/kontakt")
    assert r.status_code == 200 and "signal.me" not in r.text and "kontakt@crisisindata.org" in r.text
    cfg.get_settings.cache_clear()


def test_kontakt_in_sitemap_and_robots():
    from app.seo import STATIC_PAGES
    assert any(p == "/kontakt" for p, _ in STATIC_PAGES)
    robots = _client().get("/robots.txt").text
    assert "Allow: /" in robots and "Disallow: /kontakt" not in robots


def test_social_footer_meta_and_atproto(monkeypatch):
    from app import config
    config.get_settings.cache_clear()
    monkeypatch.setenv("MASTODON_PROFILE_URL", "https://mastodon.social/@crisisindata")
    monkeypatch.setenv("FEDIVERSE_CREATOR", "@crisisindata@mastodon.social")
    monkeypatch.setenv("BLUESKY_HANDLE", "@crisisindata.org")
    monkeypatch.setenv("BLUESKY_DID", "did:plc:abc123xyz")
    c = _client()
    html = c.get("/kontakt").text
    assert '<meta name="fediverse:creator" content="@crisisindata@mastodon.social">' in html
    assert 'href="https://mastodon.social/@crisisindata" rel="me noopener"' in html
    assert 'href="https://bsky.app/profile/crisisindata.org" rel="me noopener"' in html
    r = c.get("/.well-known/atproto-did")
    assert r.status_code == 200 and r.text == "did:plc:abc123xyz"
    config.get_settings.cache_clear()
    monkeypatch.delenv("BLUESKY_DID")
    assert c.get("/.well-known/atproto-did").status_code == 404
    config.get_settings.cache_clear()


def test_social_values_are_validated():
    from app.config import Settings
    s = Settings(database_url="x", mastodon_profile_url="javascript:alert(1)",
                 fediverse_creator='"><script>', bluesky_handle='x" onclick="y', bluesky_did="nope")
    assert s.mastodon_link == "" and s.fediverse_creator_ok == "" and s.bluesky_link == "" and s.bluesky_did_ok == ""


_PUB = "-----BEGIN PGP PUBLIC KEY BLOCK-----\n\nmQENBFakeKeyDataOnly\n-----END PGP PUBLIC KEY BLOCK-----\n"


def test_pgp_key_served_and_shown(monkeypatch, tmp_path):
    from app import config
    f = tmp_path / "pub.asc"
    f.write_text(_PUB)
    config.get_settings.cache_clear()
    monkeypatch.setenv("PGP_KEY_FILE", str(f))
    monkeypatch.setenv("PGP_FINGERPRINT", "ABCD EF01 2345 6789 ABCD  EF01 2345 6789 ABCD EF01")
    c = _client()
    r = c.get("/pgp.asc")
    assert r.status_code == 200 and "BEGIN PGP PUBLIC KEY BLOCK" in r.text
    assert r.headers["content-type"].startswith("application/pgp-keys")
    page = c.get("/kontakt").text
    assert "/pgp.asc" in page and "ABCDEF0123456789ABCDEF0123456789ABCDEF01" in page
    config.get_settings.cache_clear()


def test_pgp_private_key_never_served(monkeypatch, tmp_path):
    from app import config
    f = tmp_path / "oops.asc"
    marker = "PGP PRIVATE " + "KEY BLOCK-----"           # zusammengesetzt, damit Secret-Scanner nicht anschlagen
    f.write_text(f"-----BEGIN {marker}\nsecret\n-----END {marker}\n")
    config.get_settings.cache_clear()
    monkeypatch.setenv("PGP_KEY_FILE", str(f))
    c = _client()
    assert c.get("/pgp.asc").status_code == 404
    assert "PGP" not in c.get("/kontakt").text
    config.get_settings.cache_clear()


def test_pgp_hidden_without_file(monkeypatch):
    from app import config
    config.get_settings.cache_clear()
    monkeypatch.setenv("PGP_KEY_FILE", "/nonexistent/key.asc")
    c = _client()
    assert c.get("/pgp.asc").status_code == 404
    assert "gpg --import" not in c.get("/kontakt").text
    config.get_settings.cache_clear()


ONION = "http://" + "a" * 56 + ".onion"


def test_globaleaks_validation(monkeypatch):
    S = _settings(monkeypatch).Settings
    ok = S(database_url="x", globaleaks_url="https://hinweise.crisisindata.org", globaleaks_onion=ONION)
    assert ok.globaleaks_link == "https://hinweise.crisisindata.org" and ok.globaleaks_onion_link == ONION
    for bad in ("http://hinweise.crisisindata.org", "javascript:alert(1)", 'https://x.de/"onclick="a'):
        assert S(database_url="x", globaleaks_url=bad).globaleaks_link == ""
    assert S(database_url="x", globaleaks_onion="http://kurz.onion").globaleaks_onion_link == ""


def test_globaleaks_hidden_when_not_configured(monkeypatch):
    cfg = _settings(monkeypatch)
    c = _client()
    assert "/hinweis" not in c.get("/kontakt").text
    r = c.get("/hinweis", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/kontakt"
    cfg.get_settings.cache_clear()


def test_globaleaks_shown_prominently(monkeypatch):
    cfg = _settings(monkeypatch, GLOBALEAKS_URL="https://hinweise.crisisindata.org", GLOBALEAKS_ONION=ONION)
    c = _client()
    k = c.get("/kontakt").text
    assert 'href="/hinweis"' in k and "Anonymer Hinweis" in k
    h = c.get("/hinweis")
    assert h.status_code == 200 and ONION in h.text and "https://hinweise.crisisindata.org" in h.text
    assert "Empfangscode" in h.text
    on = c.get("/hinweis", headers={"host": "a" * 56 + ".onion"}).text
    assert "https://hinweise.crisisindata.org" not in on and ONION in on    # auf Tor nur Onion-Link
    en = c.get("/en/hinweis").text
    assert "receipt code" in en and 'lang="en"' in en
    cfg.get_settings.cache_clear()


def test_methodik_page(monkeypatch):
    from app import config
    config.get_settings.cache_clear()
    monkeypatch.setenv("SOURCE_REPO_URL", "https://gitlab.com/beispiel/crisisindata")
    c = _client()
    r = c.get("/methodik")
    assert r.status_code == 200 and "Tech for Palestine" in r.text and "Einsatz von KI" in r.text
    assert "gitlab.com/beispiel/crisisindata" in r.text
    assert 'href="/methodik"' in r.text                                  # Footer-Link
    en = c.get("/en/methodik")
    assert en.status_code == 200 and "Death tolls are counts of reports" in en.text
    monkeypatch.setenv("SOURCE_REPO_URL", "javascript:alert(1)")
    config.get_settings.cache_clear()
    assert "javascript:" not in c.get("/methodik").text
    config.get_settings.cache_clear()
