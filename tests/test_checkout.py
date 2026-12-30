"""A free trial and a purchase from the conversation, against a fake checkout."""

import requests

from checkleaked_spotify_mcp.config import MISSING_KEY_MESSAGE
from conftest import call, call_error, load, make_server, ok

TOKEN = "t" * 32
NEW_KEY = "sapi_" + "ab" * 32
OWN_KEY = "sapi_" + "12" * 32
TRIAL = "trial_" + "a1" * 12
ARTISTS = {"artists": ["4q3ewBCX7sLwd24euuV69X"]}


def data(body, status=200):
    return (status, {"success": True, "data": body}, {})


def refused(error, status=400):
    return (status, {"success": False, "error": error}, {})


GUIDE = data(
    {
        "currency": "USD",
        "payment": "One-time payment.",
        "packs": [{"requests": 100000, "paypalUsd": 18}],
        "topUpPrices": "top-up note",
        "otherAmounts": {},
        "links": {},
        "freeTrial": {"requests": 500, "validDays": 7, "howTo": ["POST ..."]},
    }
)
ORDER = data({"orderId": "pp_ORDER1", "token": TOKEN, "payUrl": "https://pay.example/1", "amount": 18, "currency": "USD", "requests": 100000}, 201)
WAITING = data({"status": "awaiting_payment", "note": "Not paid yet."})
PAID = data({"status": "paid", "apiKey": NEW_KEY, "requests": 100000, "expiresAt": "2027-04-26T00:00:00.000Z"})
READY = data({"status": "ready", "apiKey": NEW_KEY, "requests": 500, "expiresAt": "2027-01-06T00:00:00.000Z"})


def shop(env=None, **changes):
    routes = {
        "/artists": ok(load("artists_stats.json")),
        "/api/agent": GUIDE,
        "/api/agent/orders": ORDER,
        "/api/agent/orders/status": WAITING,
        "/api/agent/trials": data({"trialId": TRIAL, "token": TOKEN, "status": "awaiting_code"}, 201),
        "/api/agent/trials/confirm": READY,
        "/api/agent/trials/key": READY,
    }
    server, session = make_server(routes, env={} if env is None else env)
    session.routes.update(changes)
    return server, session


def test_a_missing_key_says_how_to_go_on():
    server, session = shop()
    assert call_error(server, "get_artists_stats", ARTISTS) == MISSING_KEY_MESSAGE
    for tool in ("start_trial", "confirm_trial", "list_plans", "buy_requests"):
        assert tool in MISSING_KEY_MESSAGE
    assert session.calls == []


def test_free_trial():
    server, session = shop()
    plans = call(server, "list_plans", {})
    assert plans["freeTrial"]["requests"] == 500 and "howTo" not in plans["freeTrial"]

    started = call(server, "start_trial", {"email": "a@example.com"})
    assert started["purchase"] == f"{TRIAL}~{TOKEN}"
    assert session.calls[-1]["body"]["email"] == "a@example.com"
    assert session.calls[-1]["body"]["client"].startswith("checkleaked-spotify-mcp/")

    session.routes["/api/agent/trials/confirm"] = refused("That code does not open this trial.")
    wrong = call_error(server, "confirm_trial", {"purchase": started["purchase"], "code": "000000"})
    assert wrong == "That code does not open this trial."
    assert call_error(server, "get_artists_stats", ARTISTS) == MISSING_KEY_MESSAGE

    session.routes["/api/agent/trials/confirm"] = READY
    confirmed = call(server, "confirm_trial", {"purchase": started["purchase"], "code": "042917"})
    assert confirmed["status"] == "ready" and NEW_KEY not in str(confirmed)
    assert "SPOTIFY_API_KEY" in confirmed["next"]
    assert session.calls[-1]["body"] == {"trialId": TRIAL, "token": TOKEN, "code": "042917"}

    # The same server, without a restart.
    call(server, "get_artists_stats", ARTISTS)
    assert session.calls[-1]["headers"]["x-rapidapi-key"] == NEW_KEY
    assert session.calls[-1]["base"] == "https://spotify-proxy.checkleaked.cc"
    assert "already has a key" in call_error(server, "start_trial", {"email": "a@example.com"})


def test_a_trial_comes_back_after_a_restart():
    server, session = shop()
    status = call(server, "purchase_status", {"purchase": f"{TRIAL}~{TOKEN}"})
    assert status["status"] == "ready" and session.calls[-1]["path"] == "/api/agent/trials/key"
    call(server, "get_artists_stats", ARTISTS)
    assert session.calls[-1]["headers"]["x-rapidapi-key"] == NEW_KEY


def test_buy_a_new_key():
    server, session = shop()
    assert "email" in call_error(server, "buy_requests", {"requests": 100000})
    bought = call(server, "buy_requests", {"requests": 100000, "email": "a@example.com"})
    assert (bought["purchase"], bought["payUrl"], bought["amount"]) == (f"pp_ORDER1~{TOKEN}", "https://pay.example/1", 18)
    body = session.calls[-1]["body"]
    assert (body["requests"], body["payWith"], body["email"]) == (100000, "paypal", "a@example.com") and "apiKey" not in body

    waiting = call(server, "purchase_status", {"purchase": bought["purchase"], "wait_seconds": 0})
    assert waiting == {"status": "awaiting_payment", "note": "Not paid yet."}

    answers = [WAITING, WAITING, PAID]
    session.routes["/api/agent/orders/status"] = lambda _query: answers.pop(0)
    paid = call(server, "purchase_status", {"purchase": bought["purchase"], "wait_seconds": 5})
    assert paid["status"] == "paid" and paid["key_request_limit"] == 100000 and NEW_KEY not in str(paid)
    call(server, "get_artists_stats", ARTISTS)
    assert session.calls[-1]["headers"]["x-rapidapi-key"] == NEW_KEY

    session.routes["/api/agent/orders/status"] = PAID
    shown = call(server, "purchase_status", {"purchase": bought["purchase"], "include_key": True})
    assert shown["api_key"] == NEW_KEY


def test_a_purchase_takes_over_from_the_trial_and_never_the_reverse():
    trial_key = "sapi_" + "cd" * 32
    ready = data({"status": "ready", "apiKey": trial_key, "requests": 500})
    server, session = shop(**{"/api/agent/trials/confirm": ready, "/api/agent/trials/key": ready})

    def key_in_use():
        call(server, "get_artists_stats", ARTISTS)
        return session.calls[-1]["headers"]["x-rapidapi-key"]

    bought = call(server, "buy_requests", {"requests": 100000, "email": "a@example.com"})
    trial = call(server, "start_trial", {"email": "a@example.com"})
    call(server, "confirm_trial", {"purchase": trial["purchase"], "code": "042917"})
    assert key_in_use() == trial_key

    session.routes["/api/agent/orders/status"] = PAID
    paid = call(server, "purchase_status", {"purchase": bought["purchase"]})
    assert "now use this key" in paid["next"]
    assert key_in_use() == NEW_KEY

    old = call(server, "purchase_status", {"purchase": trial["purchase"]})
    assert "keeps it" in old["next"]
    assert key_in_use() == NEW_KEY


def test_top_up_the_key_of_the_server():
    server, session = shop({"SPOTIFY_API_KEY": OWN_KEY})
    plans = call(server, "list_plans", {})
    assert plans["topUpPrices"] == "top-up note" and "freeTrial" not in plans
    call(server, "buy_requests", {"requests": 100000, "pay_with": "crypto"})
    assert session.calls[-1]["body"]["apiKey"] == OWN_KEY


def test_another_key_never_replaces_the_one_of_the_server():
    server, session = shop({"SPOTIFY_API_KEY": OWN_KEY})
    session.routes["/api/agent/orders/status"] = PAID
    for purchase in (f"{TRIAL}~{TOKEN}", f"pp_ORDER1~{TOKEN}"):
        assert "keeps it" in call(server, "purchase_status", {"purchase": purchase})["next"]
    call(server, "get_artists_stats", ARTISTS)
    assert session.calls[-1]["headers"]["x-rapidapi-key"] == OWN_KEY
    call(server, "buy_requests", {"requests": 100000})
    assert session.calls[-1]["body"]["apiKey"] == OWN_KEY


def test_a_rapidapi_key_never_reaches_the_checkout():
    for env in ({"SPOTIFY_API_KEY": "rapid-key"}, {"SPOTIFY_API_KEY": "rapid-key", "SPOTIFY_API_PROVIDER": "direct"}):
        server, session = shop(env)
        call(server, "list_plans", {})
        call(server, "buy_requests", {"requests": 100000, "email": "a@example.com"})
        call(server, "start_trial", {"email": "a@example.com"})
        assert len(session.calls) == 3
        assert all("rapid-key" not in str(sent) for sent in session.calls)


def test_what_the_checkout_refuses_and_what_is_not_a_purchase():
    server, session = shop()
    session.routes["/api/agent/orders"] = refused("7 requests are not sold as one order. The next amount sold is 20000.")
    assert "20000" in call_error(server, "buy_requests", {"requests": 7, "email": "a@example.com"})
    before = len(session.calls)
    assert "not a purchase id" in call_error(server, "purchase_status", {"purchase": "nope"})
    assert "not a free trial" in call_error(server, "confirm_trial", {"purchase": f"pp_ORDER1~{TOKEN}", "code": "042917"})
    assert len(session.calls) == before


def test_checkout_out_of_reach():
    def down(_query):
        raise requests.ConnectionError("secret address")

    server, session = shop()
    for path in ("/api/agent/orders", "/api/agent/orders/status", "/api/agent/trials"):
        session.routes[path] = down
    opened = call_error(server, "buy_requests", {"requests": 100000, "email": "a@example.com"})
    assert "nothing was charged" in opened and "secret" not in opened
    status = call_error(server, "purchase_status", {"purchase": f"pp_ORDER1~{TOKEN}"})
    assert "not known where this stands" in status and "charged" not in status
    trial = call_error(server, "start_trial", {"email": "a@example.com"})
    assert "not known whether the mail was sent" in trial and "charged" not in trial
    session.routes["/api/agent/orders"] = (503, "<html>down</html>", {})
    assert "nothing was charged" in call_error(server, "buy_requests", {"requests": 100000, "email": "a@example.com"})
