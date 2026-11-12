import httpx
import pytest

from app import signal_setup as S


@pytest.fixture()
def calls(monkeypatch):
    seen = []

    def handler(request):
        seen.append((request.method, request.url.raw_path.decode().split("?")[0] if "/join" in request.url.path else request.url.path,
                     request.content.decode() or None))
        if request.url.path.startswith("/v1/groups/"):
            return httpx.Response(200, json=[{"id": "group.abcdEFGH1234==", "name": "AfD-Monitor Alarme"}])
        if "captcha-noetig" in request.url.path:
            return httpx.Response(400, json={"error": "Captcha required for verification"})
        return httpx.Response(201 if request.method == "POST" else 204)
    real = httpx.Client
    monkeypatch.setattr(S.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setenv("SIGNAL_API_URL", "http://signal:8080")
    return seen


def test_register_verify_profile(calls, capsys):
    assert S.main(["register", "+49 151 12345678", "--captcha", " signalcaptcha://abc "]) == 0
    assert calls[-1] == ("POST", "/v1/register/+4915112345678", '{"use_voice":false,"captcha":"signalcaptcha://abc"}')
    assert S.main(["verify", "+4915112345678", "123-456"]) == 0
    assert calls[-1][:2] == ("POST", "/v1/register/+4915112345678/verify/123456")
    assert S.main(["profile", "+4915112345678", "AfD-Monitor Alarme"]) == 0
    assert calls[-1] == ("PUT", "/v1/profiles/+4915112345678", '{"name":"AfD-Monitor Alarme"}')


def test_groups_lists_ids(calls, capsys):
    assert S.main(["groups", "+4915112345678"]) == 0
    assert "group.abcdEFGH1234==   AfD-Monitor Alarme" in capsys.readouterr().out


def test_bad_number_and_captcha_hint(calls, capsys):
    with pytest.raises(SystemExit):
        S.main(["register", "015112345678"])
    assert calls == []


def test_join_group(calls):
    assert S.main(["join", "+4915112345678", "group.abc/DEF+=="]) == 0
    assert calls[-1][:2] == ("POST", "/v1/groups/+4915112345678/group.abc%2FDEF%2B%3D%3D/join")


def test_pin_privacy_link_devices(calls, capsys):
    n = "+4915112345678"
    assert S.main(["pin", n, "482915"]) == 0
    assert calls[-1] == ("POST", f"/v1/accounts/{n}/pin", '{"pin":"482915"}')
    assert S.main(["privacy", n]) == 0
    assert calls[-1] == ("PUT", f"/v1/accounts/{n}/settings", '{"discoverable_by_number":false,"share_number":false}')
    assert S.main(["link", n, " sgnl://linkdevice?uuid=abc&pub_key=xyz "]) == 0
    assert calls[-1] == ("POST", f"/v1/devices/{n}", '{"uri":"sgnl://linkdevice?uuid=abc&pub_key=xyz"}')
    with pytest.raises(SystemExit):
        S.main(["link", n, "https://example.org"])
    with pytest.raises(SystemExit):
        S.main(["unlink", n, "1"])
    assert S.main(["unlink", n, "2"]) == 0
    assert calls[-1][:2] == ("DELETE", f"/v1/devices/{n}/2")


def test_username_prints_env_lines(monkeypatch, capsys):
    def handler(request):
        return httpx.Response(201, json={"username": "crisisindata.42", "username_link": "https://signal.me/#eu/abc"})
    real = httpx.Client
    monkeypatch.setattr(S.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    assert S.main(["username", "+4915112345678", "@crisisindata"]) == 0
    out = capsys.readouterr().out
    assert "SIGNAL_USERNAME=crisisindata.42" in out and "SIGNAL_URL=https://signal.me/#eu/abc" in out
