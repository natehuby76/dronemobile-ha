"""The real integration and library against a made-up DroneMobile. No network, no car."""
import json
import types

import pytest
import custom_components.drone_mobile.config_flow  # noqa: F401  loads ours before the test kit looks for its own
from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from pytest_homeassistant_custom_component.common import MockConfigEntry

DOMAIN = "drone_mobile"
LOGIN = {
    CONF_USERNAME: "me@example.com",
    CONF_PASSWORD: "pw",
    "units": "Metric",
    "update_interval": 5,
    "override_lock_state_check": False,
}
CAR = {
    "id": 7,
    "vehicle_id": 7,
    "device_key": "abc",
    "vehicle_name": "Test Car",
    "vehicle_year": 2020,
    "vehicle_make": "Make",
    "vehicle_model": "Model",
    "last_known_state": {
        "controller": {
            "armed": True,
            "door_open": False,
            "hood_open": False,
            "trunk_open": False,
            "engine_on": False,
            "ignition_on": False,
            "main_battery_voltage": 12.6,
            "current_temperature": 4,
        }
    },
}


class FakeDroneMobile:
    """Like the real one, a code only works for the login that caused it."""

    def __init__(self):
        self.kind = "SMS_MFA"
        self.codes, self.dead, self.posts, self.logins, self.phone = {}, set(), [], 0, None

    def post(self, url, json=None, headers=None, timeout=None, **_):
        self.posts.append((url, json))
        if json.get("AuthFlow") == "USER_PASSWORD_AUTH":
            if json["AuthParameters"]["PASSWORD"] != "pw":
                return reply(400, {"__type": "NotAuthorizedException"})
            self.logins += 1
            if self.kind is None:
                return reply(200, tokens())
            session = f"session{self.logins}"
            self.phone = self.codes[session] = f"{100000 + self.logins * 111}"
            return reply(200, {"ChallengeName": self.kind, "Session": session, "ChallengeParameters": {}})
        if "ChallengeName" in json:
            session, answers = json["Session"], json["ChallengeResponses"]
            code = answers.get("SMS_MFA_CODE") or answers.get("SOFTWARE_TOKEN_MFA_CODE")
            if session in self.dead:
                return reply(400, {"__type": "NotAuthorizedException", "message": "Invalid session"})
            if code != self.codes[session]:
                return reply(400, {"__type": "CodeMismatchException"})
            return reply(200, tokens())
        raise AssertionError(f"unexpected call to {url}")

    def get(self, url, **_):
        return reply(200, {"results": [CAR]})


def tokens():
    return {
        "AuthenticationResult": {
            "AccessToken": "a", "IdToken": "i", "RefreshToken": "r", "ExpiresIn": 3600, "TokenType": "Bearer",
        }
    }


def reply(status, body):
    return types.SimpleNamespace(
        status_code=status, json=lambda: json.loads(json.dumps(body)), text=str(body), content=b"x"
    )


@pytest.fixture(autouse=True)
def fake(monkeypatch, enable_custom_integrations, hass, tmp_path):
    server = FakeDroneMobile()
    monkeypatch.setattr("requests.post", server.post)
    monkeypatch.setattr("requests.Session.get", lambda _self, url, **kw: server.get(url, **kw))
    for where in ("custom_components.drone_mobile", "custom_components.drone_mobile.config_flow"):
        monkeypatch.setattr(f"{where}.token_storage_dir", lambda _hass: tmp_path)
    return server


async def start(hass, **changes):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}, data={**LOGIN, **changes}
    )


async def enter(hass, flow, **data):
    return await hass.config_entries.flow.async_configure(flow["flow_id"], data)


@pytest.mark.parametrize("kind", ["SMS_MFA", "SOFTWARE_TOKEN_MFA"])
async def test_first_code_works_and_only_one_is_sent(hass, fake, kind):
    fake.kind = kind
    flow = await start(hass)
    assert flow["step_id"] == "mfa"
    flow = await enter(hass, flow, mfa_code=f" {fake.phone[:3]} {fake.phone[3:]} ")
    assert flow["step_id"] == "select_vehicle"
    assert fake.logins == 1
    flow = await enter(hass, flow, vehicle_id=7)
    assert flow["type"] == "create_entry"
    await hass.async_block_till_done()
    assert hass.config_entries.async_entries(DOMAIN)[0].state is config_entries.ConfigEntryState.LOADED
    assert [s for s in hass.states.async_all("lock")]
    # signing in and loading never sends the car anything
    assert all(set(body) & {"AuthFlow", "ChallengeName"} for _, body in fake.posts)


async def test_wrong_code_keeps_the_same_text_valid(hass, fake):
    flow = await start(hass)
    good = fake.phone
    for bad in ("000000", "12", "abcdef"):
        flow = await enter(hass, flow, mfa_code=bad)
        assert flow["errors"] == {"mfa_code": "invalid_mfa_code"}
    assert fake.logins == 1
    assert (await enter(hass, flow, mfa_code=good))["step_id"] == "select_vehicle"


async def test_timed_out_sign_in_sends_one_new_code(hass, fake):
    flow = await start(hass)
    fake.dead.add("session1")
    flow = await enter(hass, flow, mfa_code=fake.phone)
    assert flow["errors"] == {"base": "mfa_new_code"}
    assert fake.logins == 2
    assert (await enter(hass, flow, mfa_code=fake.phone))["step_id"] == "select_vehicle"


async def test_no_second_factor_and_wrong_password(hass, fake):
    assert (await start(hass, password="nope"))["errors"] == {"base": "invalid_auth"}
    fake.kind = None
    assert (await start(hass))["step_id"] == "select_vehicle"


async def test_signing_in_again_and_options(hass, fake):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="drone_mobile_vehicle_7", title="Car",
        data={CONF_USERNAME: "me@example.com", CONF_PASSWORD: "old", "vehicle_id": 7},
    )
    entry.add_to_hass(hass)
    flow = await entry.start_reauth_flow(hass)
    assert flow["step_id"] == "reauth_confirm"
    flow = await enter(hass, flow, password="pw")
    assert flow["step_id"] == "mfa"
    flow = await enter(hass, flow, mfa_code=fake.phone)
    assert (flow["type"], flow["reason"]) == ("abort", "reauth_successful")
    assert entry.data[CONF_PASSWORD] == "pw"
    await hass.async_block_till_done()
    options = await hass.config_entries.options.async_init(entry.entry_id)
    assert options["step_id"] == "init"
