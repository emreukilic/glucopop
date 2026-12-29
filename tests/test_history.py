"""The curve's readings, and the sign-in quirks the phone app learned first."""

from __future__ import annotations

import time

import pytest

from glucopop.sources import AuthError, SourceError, create
from glucopop.sources.base import clean_history
from glucopop.sources.eversense import parse_time, to_mgdl
from glucopop.sources.medtrum import pick_series
from glucopop.sources.nightscout import address, trend_of
from test_sources import FakeResp, FakeSession

NOW = time.time()
MS = int(NOW * 1000)


def with_routes(sid, cfg, routes):
    src = create(sid, cfg)
    src.session = FakeSession(routes)
    return src


# ------------------------------------------------------------------ dexcom
def dexcom(cfg=None, **answers):
    rows = [{"WT": f"Date({MS - i * 300_000})", "Value": 100 + i, "Trend": "Flat"} for i in range(5)]
    return with_routes("dexcom", {"username": "u", "password": "p", "region": "ous", **(cfg or {})}, {
        ("POST", "AuthenticatePublisherAccount"): FakeResp(answers.get("account", "acc")),
        ("POST", "LoginPublisherAccountById"): FakeResp(answers.get("session", "sess")),
        ("POST", "ReadPublisherLatestGlucoseValues"): FakeResp(answers.get("rows", rows)),
    })


def test_dexcom_history_is_oldest_first():
    assert [v for _, v in dexcom().history(3)] == [104, 103, 102, 101, 100]


def test_dexcom_ids_may_come_wrapped():
    src = dexcom(account={"accountId": "abc"}, session={"SessionId": "xyz"})
    src.latest()
    assert src.account_id == "abc" and src.session_id == "xyz"


def test_dexcom_japan_signs_in_with_its_own_application_id():
    src = dexcom({"region": "jp"})
    src.connect()
    assert all(c[2]["json"]["applicationId"].startswith("d8665ade") for c in src.session.calls)


def test_a_value_past_the_sensor_is_held_at_its_edge():
    r = dexcom(rows=[{"WT": f"Date({MS})", "Value": 480, "Trend": "Flat"}]).latest()
    assert (r.mgdl, r.clipped, r.value_text("mg/dL")) == (400, "high", ">400")
    r = dexcom(rows=[{"WT": f"Date({MS})", "Value": 39, "Trend": "Flat"}]).latest()
    assert r.value_text("mg/dL") == "<40"


# ------------------------------------------------------------------ libre
def llu(names, patient="", graph=None):
    ts = time.strftime("%m/%d/%Y %I:%M:%S %p", time.gmtime(NOW - 60))
    conns = [{"patientId": f"id-{n}", "firstName": n, "lastName": "",
              "glucoseMeasurement": {"ValueInMgPerDl": 90 + i, "FactoryTimestamp": ts}} for i, n in enumerate(names)]
    return with_routes("libre", {"username": "u", "password": "p", "patient": patient}, {
        ("POST", "/llu/auth/login"): FakeResp({"status": 0, "data": {"authTicket": {"token": "t"}, "user": {"id": "i"}}}),
        ("GET", "/graph"): FakeResp({"status": 0, "data": {"graphData": graph or []}}),
        ("GET", "/llu/connections"): FakeResp({"status": 0, "data": conns}),
    })


def test_libre_history_reads_the_graph_of_the_person_shown():
    ts = time.strftime("%m/%d/%Y %I:%M:%S %p", time.gmtime(NOW - 900))
    src = llu(["Ada"], graph=[{"FactoryTimestamp": ts, "ValueInMgPerDl": 111}])
    assert [v for _, v in src.history(3)] == [111]
    assert any("/llu/connections/id-Ada/graph" in u for _, u, _ in src.session.calls)


def test_libre_stays_with_the_same_person_when_the_list_grows():
    src = llu(["Ada"])
    assert src.latest().person == "Ada"
    src.session = llu(["Bo", "Ada"]).session
    assert src.latest().person == "Ada"


def test_libre_never_guesses_between_several_people():
    with pytest.raises(SourceError, match="follow_pick"):
        llu(["Ada", "Bo"], patient="Cem").latest()
    assert llu(["Ada"], patient="Cem").latest().person == "Ada"


# ------------------------------------------------------------------ medtrum
def patient(status, login=None):
    return with_routes("medtrum", {"username": "u", "password": "p"}, {
        ("POST", "/v3/api/v2.0/login"): login or FakeResp({"error": 0, "uid": 7, "realname": "E"}),
        ("GET", "/status"): status,
    })


def day(n=6):
    return [{"updateTime": NOW - i * 120, "glucose": 6.0 + i / 10} for i in range(n)]


def test_medtrum_signs_in_again_when_the_session_ended_in_a_200():
    answers = [FakeResp({"error": 1001, "msg": "Oturum süresi doldu"}),
               FakeResp({"error": 0, "data": {"sensor_status": {"glucose": 5.0, "updateTime": NOW, "glucoseRate": 0}}})]
    assert patient(lambda: answers.pop(0)).latest().mgdl == 90


def test_medtrum_a_refused_retry_is_a_clash_not_a_wrong_password():
    logins = [FakeResp({"error": 0, "uid": 7}), FakeResp({"error": 5, "msg": "x"})]
    src = patient(FakeResp({"error": 1001}), lambda: logins.pop(0))
    with pytest.raises(SourceError, match="session_expired") as e:
        src.latest()
    assert not isinstance(e.value, AuthError)


def test_medtrum_history_finds_the_series():
    src = patient(FakeResp({"error": 0, "data": {"sensor_status": {"glucose": 6}, "list": day()}}))
    got = src.history(3)
    assert len(got) == 6 and got[-1][1] == pytest.approx(108)


def test_medtrum_series_unit_is_decided_for_the_whole_series():
    lows = [{"time": NOW - 600, "sg": 39}, {"time": NOW - 300, "sg": 120}, {"time": NOW, "sg": 0}]
    assert [v for _, v in pick_series({"d": lows})] == [39, 120, 0]
    assert pick_series({"d": [[NOW * 1000, 5.5], [NOW * 1000 - 1, 0]]})[0] == (pytest.approx(NOW, abs=.01), 99)


def test_medtrum_follow_history_skips_the_warm_up():
    src = with_routes("medtrum", {"username": "u", "password": "p", "account_type": "follow"}, {
        ("POST", "/mobile/ajax/login"): FakeResp({"res": "OK"}),
        ("GET", "/mobile/ajax/logindata"): FakeResp({"monitorlist": [
            {"username": "kid", "sensor_status": {"glucose": 5, "updateTime": NOW, "glucoseRate": 0}}]}),
        ("GET", "/mobile/ajax/download"): FakeResp({"res": "OK", "data": [
            [1, NOW - 600, 0, 7.0, "C", 0], [2, NOW - 300, 0, 9.0, "H", 0], [3, NOW, 0, 5.0, "C", 0]]}),
    })
    assert [v for _, v in src.history(3)] == [126, 90]


# ------------------------------------------------------------------ nightscout
def test_nightscout_addresses():
    assert address("https://me.ns.10be.de/?token=a-b1") == ("https://me.ns.10be.de", "a-b1")
    assert address("me.example/demo/api/v1/entries.json") == ("https://me.example/demo", "")
    assert address("http://192.168.1.4:17580/") == ("http://192.168.1.4:17580", "")


def test_nightscout_medtronic_bridge_arrows_are_a_step_steeper():
    assert trend_of({"direction": "SingleDown", "device": "connect-guardian"}) == "FortyFiveDown"
    assert trend_of({"direction": "SingleDown", "device": "xDrip"}) == "SingleDown"
    assert trend_of({"direction": "TripleUp"}) == "DoubleUp"
    assert trend_of({"direction": "sideways"}) == "NONE"


def test_nightscout_history():
    src = with_routes("nightscout", {"url": "https://x.example"}, {
        ("GET", "/entries/sgv.json"): FakeResp([{"date": MS - i * 300_000, "sgv": 100 + i} for i in range(4)])})
    assert [v for _, v in src.history(3)] == [103, 102, 101, 100]


# ------------------------------------------------------------------ eversense
def eversense(rows, patient="", token=None):
    return with_routes("eversense", {"username": "u", "password": "p", "patient": patient}, {
        ("POST", "/connect/token"): token or FakeResp({"access_token": "t", "expires_in": 3600}),
        ("GET", "GetFollowingPatientList"): rows if callable(rows) else FakeResp(rows),
    })


def wearer(name, **over):
    return {"UserName": name + "@x", "FirstName": name, "LastName": "",
            "CGTime": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(NOW - 60)),
            "CurrentGlucose": 104, "GlucoseTrend": 5, **over}


def test_eversense_reading():
    r = eversense([wearer("Ada")]).latest()
    assert (r.mgdl, r.trend, r.person) == (104, "SingleUp", "Ada") and r.age_seconds < 90


def test_eversense_errors():
    with pytest.raises(SourceError, match="eversense_no_follow"):
        eversense([]).latest()
    with pytest.raises(SourceError, match="no_data"):
        eversense([wearer("Ada", CGTime="0001-01-01T00:00:00")]).latest()
    with pytest.raises(AuthError, match="eversense_refused"):
        eversense([], token=FakeResp({"error": "invalid_client"}, 400)).connect()
    with pytest.raises(AuthError, match="invalid_credentials"):
        eversense([], token=FakeResp({"error": "invalid_grant"}, 400)).connect()
    with pytest.raises(SourceError, match="follow_pick"):
        eversense([wearer("Ada"), wearer("Bo")], patient="Cem").latest()
    src = eversense(lambda: FakeResp({}, 401))
    with pytest.raises(AuthError, match="eversense_denied"):
        src.latest()
    assert sum("/connect/token" in u for _, u, _ in src.session.calls) == 2


def test_eversense_time_and_unit():
    assert parse_time("2026-09-29T05:10:00.123") == parse_time("2026-09-29T08:10:00+03:00") == parse_time("2026-09-29T05:10Z")
    assert to_mgdl("5.5") == 99 and to_mgdl(40) == 40 and to_mgdl(None) != to_mgdl(None)


# ------------------------------------------------------------------ all
def test_clean_history():
    base = 1_800_000_000.0
    pts = [(base, 100), (base + 1, 101), (base - 5 * 3600, 90), (base - 600, 5), (base - 900, "x"),
           (None, 100), (base - 1200, 99)]
    assert clean_history(pts, 3, base) == [(base - 1200, 99), (base, 100)]
