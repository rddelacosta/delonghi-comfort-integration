"""De'Longhi login and the options screen, with a fake De'Longhi cloud.

Run: pytest -o asyncio_mode=auto tests/test_login_and_options.py
Needs pytest-homeassistant-custom-component, and an empty
custom_components/__init__.py while the tests run (do not commit it).
The pages are stand-ins, so these cannot prove a login to the real service.
"""
import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.delonghi_comfort.api import DeLonghiAPI
from custom_components.delonghi_comfort.const import API_KEY, DOMAIN

OIDC = f"https://fidm.eu1.gigya.com/oidc/op/v1.0/{API_KEY}"
CONSENT = "https://aylaopenid.delonghigroup.com/OIDCConsentPage.php"
SIG = "aB3/x+Yz9="


# The kit's own versions need Bluetooth packages that these tests do not use.
@pytest.fixture
def mock_bluetooth_adapters():
    yield


@pytest.fixture
def mock_bleak_scanner_start():
    yield


@pytest.fixture
def disable_bluetooth_auto_recovery():
    yield


def fake_cloud(mock, consent_page):
    mock.get(f"{OIDC}/authorize", status=302, headers={"Location": "https://x/?context=ctx"})
    mock.get(
        "https://socialize.eu1.gigya.com/socialize.getIDs",
        json={"ucid": "u", "gmid": "g", "gmidTicket": "t"},
    )
    mock.post(
        "https://accounts.eu1.gigya.com/accounts.login",
        json={"statusCode": 200, "sessionInfo": {"login_token": "lt"}},
    )
    mock.post(
        "https://socialize.eu1.gigya.com/socialize.getUserInfo",
        json={"UID": "uid", "UIDSignature": "us", "signatureTimestamp": "1"},
    )
    mock.get(CONSENT, text=consent_page)
    mock.get(
        f"{OIDC}/authorize/continue",
        status=302,
        headers={"Location": "https://google.it/?code=abc"},
    )
    mock.post(f"{OIDC}/token", json={"access_token": "idp"})
    mock.post(
        "https://user-field-eu.aylanetworks.com/api/v1/token_sign_in",
        json={"access_token": "ayla", "refresh_token": "refresh"},
    )


def page(line):
    return (
        "<html><script>\nconst consentObj2 = {\"scope\": \"openid\"};\n"
        f"{line}\nconst other = 'no'; const more = \"no\";\n</script></html>"
    )


async def login(hass, mock, consent_page):
    fake_cloud(mock, consent_page)
    api = DeLonghiAPI("a@example.com", "pw", async_get_clientsession(hass))
    return await api.authenticate(), api


@pytest.mark.parametrize(
    "line",
    [
        f"const consentObj2Sig = '{SIG}';",
        f'const consentObj2Sig = "{SIG}";',
        f'const consentObj2Sig="{SIG}";',
        f"let consentObj2Sig  =  '{SIG}'",
        'const consentObj2Sig = "' + SIG.replace("/", "\\/") + '";',
    ],
    ids=["old-single", "new-double", "no-spaces", "let", "escaped-slash"],
)
async def test_login_sends_the_exact_signature(hass, aioclient_mock, line):
    ok, api = await login(hass, aioclient_mock, page(line))
    assert ok and api.access_token == "ayla" and api.refresh_token == "refresh"
    sent = [
        url.query["sig"]
        for _, url, _, _ in aioclient_mock.mock_calls
        if url.path.endswith("/authorize/continue")
    ]
    assert sent == [SIG]


@pytest.mark.parametrize(
    "line", ["", 'const consentObj2Sig = "";', "const consentObj2SigOld = 'x';"]
)
async def test_unreadable_page_fails_with_a_clear_message(
    hass, aioclient_mock, caplog, line
):
    ok, api = await login(hass, aioclient_mock, page(line))
    assert not ok and api.access_token is None
    assert "consent page" in caplog.text
    assert "list index out of range" not in caplog.text
    assert not any(
        url.path.endswith("/authorize/continue")
        for _, url, _, _ in aioclient_mock.mock_calls
    )


async def test_options_screen_opens_and_saves(hass, enable_custom_integrations):
    entry = MockConfigEntry(domain=DOMAIN, options={"scan_interval": 30})
    entry.add_to_hass(hass)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    assert form["type"] == "form"
    key = next(iter(form["data_schema"].schema))
    assert key == "scan_interval" and key.default() == 30
    done = await hass.config_entries.options.async_configure(
        form["flow_id"], {"scan_interval": 60}
    )
    assert done["type"] == "create_entry"
    assert entry.options == {"scan_interval": 60}
