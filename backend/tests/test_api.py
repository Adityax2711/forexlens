"""Integration tests through the HTTP API (in-memory DB, fake provider)."""
from decimal import Decimal as D

API = "/api/v1"


# ------------------------------------------------------------------------ auth
def test_register_login_me_flow(client):
    r = client.post(f"{API}/auth/register", json={"email": "Flow@Example.com", "password": "Passw0rdPassw0rd", "full_name": "Flow"})
    assert r.status_code == 201
    assert r.json()["user"]["email"] == "flow@example.com"
    assert "password" not in r.text
    login = client.post(f"{API}/auth/login", json={"email": "flow@example.com", "password": "Passw0rdPassw0rd"})
    assert login.status_code == 200
    me = client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
    assert me.status_code == 200 and me.json()["full_name"] == "Flow"


def test_duplicate_registration_conflicts(client, user_headers):
    email = client.get(f"{API}/users/me", headers=user_headers).json()["email"]
    r = client.post(f"{API}/auth/register", json={"email": email, "password": "Passw0rdPassw0rd", "full_name": "Dup"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "conflict"


def test_wrong_password_and_unknown_user_look_identical(client, user_headers):
    email = client.get(f"{API}/users/me", headers=user_headers).json()["email"]
    a = client.post(f"{API}/auth/login", json={"email": email, "password": "nope-nope-123"})
    b = client.post(f"{API}/auth/login", json={"email": "ghost@example.com", "password": "nope-nope-123"})
    assert a.status_code == b.status_code == 401
    assert a.json()["error"]["message"] == b.json()["error"]["message"]


def test_weak_or_invalid_registration_rejected(client):
    for body in (
        {"email": "a@example.com", "password": "short1", "full_name": "A"},
        {"email": "a@example.com", "password": "onlyletterslongpassword", "full_name": "A"},
        {"email": "not-an-email", "password": "Passw0rdPassw0rd", "full_name": "A"},
        {"email": "a@example.com", "password": "Passw0rdPassw0rd", "full_name": "   "},
    ):
        r = client.post(f"{API}/auth/register", json=body)
        assert r.status_code == 422, body
        assert r.json()["error"]["code"] == "validation_error"


def test_open_workspace_mode_and_optional_strict_auth(client, monkeypatch):
    from app.core.config import get_settings

    # Default open mode: workspace routes work without a token
    assert client.get(f"{API}/users/me").status_code == 200
    assert client.get(f"{API}/watchlist").status_code == 200
    assert client.get(f"{API}/forex/calculations").status_code == 200

    # Strict mode when REQUIRE_AUTH=true
    monkeypatch.setattr(get_settings(), "require_auth", True)
    for method, path in (("get", "/users/me"), ("get", "/watchlist"), ("post", "/assistant/chat"),
                         ("get", "/forex/calculations"), ("get", "/notifications")):
        r = getattr(client, method)(f"{API}{path}")
        assert r.status_code == 401, path
    assert client.get(f"{API}/users/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_password_is_stored_as_argon2(client, user_headers):
    from sqlalchemy import select

    from app.database.session import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        hashes = db.scalars(select(User.password_hash)).all()
    assert hashes and all(h.startswith("$argon2id$") for h in hashes)


# ------------------------------------------------------------------ calculator
def test_calculate_with_card_returns_itemised_breakdown(client, card_ids):
    r = client.post(f"{API}/forex/calculate", json={"amount": "1000", "source_currency": "USD", "card_id": card_ids["sbi-card-standard"]})
    assert r.status_code == 200, r.text
    b = r.json()
    items = {i["key"]: D(i["amount_inr"]) for i in b["line_items"]}
    assert items == {"converted": D("85000.00"), "markup": D("2975.00"), "gst": D("535.50")}
    assert D(b["total_cost"]) == D("88510.50")
    assert D(b["effective_rate"]) == D("88.5105")
    c = b["concepts"]
    assert c["actual_settlement_amount"] is None  # never claimed
    assert D(c["reference_rate"]) == D("85")
    assert "may differ" in b["disclaimer"]
    assert b["rate"]["provider"] == "fake" and b["rate"]["fetched_at"]
    # unverified data must be flagged to the user
    assert any("not been verified" in w for w in b["warnings"])
    assert b["fee_data"]["verification_status"] == "unverified"


def test_demo_card_is_labelled_demo(client, card_ids):
    r = client.post(f"{API}/forex/calculate", json={"amount": "100", "source_currency": "EUR", "card_id": card_ids["demo-hdfc-debit"]})
    b = r.json()
    assert b["fee_data"]["is_demo"] is True and b["fee_data"]["verification_status"] == "demo"
    assert any("DEMO" in w for w in b["warnings"])


def test_calculate_without_card_is_reference_conversion_only(client):
    r = client.post(f"{API}/forex/calculate", json={"amount": "10", "source_currency": "USD"})
    b = r.json()
    assert r.status_code == 200 and D(b["total_cost"]) == D("850.00") and b["fee_data"] is None
    assert any("reference conversion only" in a for a in b["assumptions"])


def test_calculation_is_saved_for_logged_in_user(client, user_headers, card_ids):
    r = client.post(f"{API}/forex/calculate", headers=user_headers,
                    json={"amount": "50", "source_currency": "GBP", "card_id": card_ids["icici-coral"]})
    assert r.json()["id"]
    recent = client.get(f"{API}/forex/calculations", headers=user_headers).json()
    assert recent[0]["id"] == r.json()["id"] and recent[0]["card_name"] == "ICICI Bank Coral Credit Card"
    again = client.get(f"{API}/forex/calculations/{r.json()['id']}", headers=user_headers)
    assert again.status_code == 200 and again.json()["total_cost"] == r.json()["total_cost"]


def test_other_users_cannot_read_my_calculation(client, user_headers):
    calc = client.post(f"{API}/forex/calculate", headers=user_headers, json={"amount": "5", "source_currency": "USD"}).json()
    other = client.post(f"{API}/auth/register", json={"email": "other@example.com", "password": "Passw0rdPassw0rd", "full_name": "O"}).json()
    h = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get(f"{API}/forex/calculations/{calc['id']}", headers=h).status_code == 404


def test_missing_fee_data_is_reported_not_guessed(client, card_ids):
    r = client.post(f"{API}/forex/calculate", json={"amount": "100", "source_currency": "USD", "card_id": card_ids["hdfc-regalia-gold"], "transaction_type": "atm"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "missing_data"


def test_atm_rule_used_when_present(client, card_ids):
    r = client.post(f"{API}/forex/calculate", json={"amount": "100", "source_currency": "USD", "card_id": card_ids["demo-hdfc-debit"], "transaction_type": "atm"})
    items = {i["key"]: D(i["amount_inr"]) for i in r.json()["line_items"]}
    assert items["fee"] == D("125.00")


def test_invalid_inputs(client):
    base = {"amount": "10", "source_currency": "USD"}
    cases = [
        ({**base, "amount": "0"}, 422), ({**base, "amount": "-5"}, 422), ({**base, "amount": "abc"}, 422),
        ({**base, "amount": "1e30"}, 422), ({**base, "source_currency": "XYZ"}, 422),
        ({**base, "source_currency": "US"}, 422), ({**base, "source_currency": "INR"}, 422),
        ({**base, "amount": "10.12345"}, 422), ({**base, "card_id": 999999}, 404),
        ({**base, "conversion_rate_override": "-1"}, 422), ({**base, "transaction_type": "wire"}, 422),
        ({**base, "additional_charges": [{"label": "x", "amount_inr": "-5"}]}, 422),
    ]
    for body, status in cases:
        r = client.post(f"{API}/forex/calculate", json=body)
        assert r.status_code == status, (body, r.text)


def test_currency_decimal_precision_enforced(client):
    r = client.post(f"{API}/forex/calculate", json={"amount": "1000.5", "source_currency": "JPY"})
    assert r.status_code == 422 and "decimal" in r.json()["error"]["message"]
    assert client.post(f"{API}/forex/calculate", json={"amount": "1000", "source_currency": "JPY"}).status_code == 200


def test_card_fees_require_inr_settlement(client, card_ids):
    r = client.post(f"{API}/forex/calculate", json={"amount": "10", "source_currency": "USD", "destination_currency": "EUR", "card_id": card_ids["icici-coral"]})
    assert r.status_code == 422


def test_user_supplied_rate_and_extra_charges(client, card_ids):
    r = client.post(f"{API}/forex/calculate", json={
        "amount": "100", "source_currency": "USD", "card_id": card_ids["icici-coral"],
        "conversion_rate_override": "86", "additional_charges": [{"label": "ATM operator fee", "amount_inr": "150"}]})
    b = r.json()
    items = {i["key"]: D(i["amount_inr"]) for i in b["line_items"]}
    assert items["converted"] == D("8600.00") and items["extra_0"] == D("150.00")
    assert b["concepts"]["estimated_conversion_rate_source"] == "user_supplied"
    assert D(b["concepts"]["reference_rate"]) == D("85")


# --------------------------------------------------------- provider failures
def test_provider_down_without_stored_rate_is_a_clean_503(client, fake_provider):
    fake_provider.fail = True
    r = client.post(f"{API}/forex/calculate", json={"amount": "10", "source_currency": "CHF"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "provider_unavailable"


def test_provider_down_falls_back_to_last_stored_rate_and_says_so(client, fake_provider):
    assert client.post(f"{API}/forex/calculate", json={"amount": "10", "source_currency": "AUD"}).status_code == 200
    from app.core.cache import get_cache

    get_cache().clear()  # force a provider call
    fake_provider.fail = True
    r = client.post(f"{API}/forex/calculate", json={"amount": "10", "source_currency": "AUD"})
    assert r.status_code == 200
    b = r.json()
    assert b["rate"]["is_stale"] is True and "unavailable" in b["rate"]["stale_reason"]
    assert any("unavailable" in w for w in b["warnings"])


def test_rates_are_cached(client, fake_provider):
    client.post(f"{API}/forex/calculate", json={"amount": "1", "source_currency": "CAD"})
    n = fake_provider.calls
    client.post(f"{API}/forex/calculate", json={"amount": "2", "source_currency": "CAD"})
    assert fake_provider.calls == n


def test_demo_fallback_is_off_by_default_and_labelled_when_on(client, fake_provider, monkeypatch):
    from app.core.config import get_settings
    from app.models import ExchangeRate  # noqa: F401

    fake_provider.fail = True
    r = client.post(f"{API}/forex/calculate", json={"amount": "10", "source_currency": "SGD"})
    assert r.status_code == 503
    monkeypatch.setattr(get_settings(), "allow_demo_rate_fallback", True)
    r = client.post(f"{API}/forex/calculate", json={"amount": "10", "source_currency": "NZD"})
    assert r.status_code == 200 and r.json()["rate"]["is_demo"] is True
    assert any("DEMO" in w for w in r.json()["warnings"])


def test_reported_transaction_compares_to_estimate(client, user_headers, card_ids):
    calc = client.post(f"{API}/forex/calculate", headers=user_headers,
                       json={"amount": "100", "source_currency": "USD", "card_id": card_ids["icici-coral"]}).json()
    r = client.post(f"{API}/forex/transactions", headers=user_headers, json={
        "calculation_id": calc["id"], "source_currency": "USD", "amount": "100",
        "actual_inr_charged": "8900.00", "transaction_date": "2026-12-10"})
    assert r.status_code == 201
    assert D(r.json()["difference_inr"]) == D("8900.00") - D(calc["total_cost"])
    assert len(client.get(f"{API}/forex/transactions", headers=user_headers).json()) == 1


# ------------------------------------------------------------------ comparison
def test_compare_ranks_by_total_cost_and_flags_lowest(client):
    r = client.post(f"{API}/cards/compare", json={"amount": "1000", "source_currency": "USD"})
    assert r.status_code == 200, r.text
    b = r.json()
    totals = [D(row["total_cost"]) for row in b["rows"]]
    assert totals == sorted(totals) and len(totals) >= 8
    assert [row["rank"] for row in b["rows"]] == list(range(1, len(totals) + 1))
    assert b["rows"][0]["is_lowest"] and D(b["rows"][0]["extra_vs_cheapest"]) == 0
    assert D(b["max_savings"]) == totals[-1] - totals[0]
    assert D(b["rows"][1]["extra_vs_cheapest"]) == totals[1] - totals[0]
    assert all(row["fee_data"]["verification_status"] in ("unverified", "demo", "verified") for row in b["rows"])


def test_compare_known_ordering_for_unverified_cards(client):
    b = client.post(f"{API}/cards/compare", json={"amount": "1000", "source_currency": "USD", "include_demo": False}).json()
    names = [r["card"]["name"] for r in b["rows"]]
    # 1.99% (SBI ELITE) < 2% (HDFC Regalia Gold, ICICI Emeralde) < 3.5%
    assert names[0] == "SBI Card ELITE"
    assert set(names[1:3]) == {"HDFC Regalia Gold Credit Card", "ICICI Bank Emeralde Credit Card"}
    assert all(not r["card"]["is_demo"] for r in b["rows"])


def test_compare_filters_by_type_and_bank(client):
    rows = client.post(f"{API}/cards/compare", json={"amount": "10", "source_currency": "EUR", "card_types": ["forex"]}).json()["rows"]
    assert rows and all(r["card"]["card_type"] == "forex" for r in rows)
    bank_id = client.get(f"{API}/banks").json()[0]["id"]
    rows = client.post(f"{API}/cards/compare", json={"amount": "10", "source_currency": "EUR", "bank_id": bank_id}).json()["rows"]
    assert all(r["card"]["bank_id"] == bank_id for r in rows)


def test_compare_atm_lists_cards_without_atm_data_as_unavailable(client):
    b = client.post(f"{API}/cards/compare", json={"amount": "100", "source_currency": "USD", "transaction_type": "atm"}).json()
    assert [r["card"]["slug"] for r in b["rows"]] == ["demo-hdfc-debit"]
    assert len(b["unavailable"]) >= 5 and all("No atm fee data" in u["reason"] for u in b["unavailable"])


def test_compare_validation_and_empty_results(client):
    assert client.post(f"{API}/cards/compare", json={"amount": "-1", "source_currency": "USD"}).status_code == 422
    assert client.post(f"{API}/cards/compare", json={"amount": "1", "source_currency": "ZZZ"}).status_code == 422
    assert client.post(f"{API}/cards/compare", json={"amount": "1", "source_currency": "USD", "bank_id": 99999}).status_code == 404


def test_compare_with_provider_down(client, fake_provider):
    fake_provider.fail = True
    assert client.post(f"{API}/cards/compare", json={"amount": "1", "source_currency": "THB"}).status_code == 503


def test_embedded_margin_card_in_compare_is_not_double_counted(client):
    b = client.post(f"{API}/cards/compare", json={"amount": "1000", "source_currency": "USD", "card_types": ["forex"]}).json()
    row = next(r for r in b["rows"] if "ICICI Bank Forex" in r["card"]["name"])
    keys = [i["key"] for i in row["line_items"]]
    assert "markup" not in keys and "markup_included" in keys
    assert D(row["total_cost"]) == D("86504.50")


def test_banks_and_cards_listing(client):
    banks = client.get(f"{API}/banks").json()
    assert {b["name"] for b in banks} >= {"HDFC Bank", "ICICI Bank", "SBI Card"}
    no_demo = client.get(f"{API}/cards?include_demo=false").json()
    assert no_demo and all(not c["is_demo"] for c in no_demo)
    assert all(c["current_rule"] for c in no_demo)


# --------------------------------------------------------------------- tracker
def test_tracker_rates_include_changes(client):
    b = client.get(f"{API}/tracker/rates?currencies=USD,EUR").json()
    assert {r["base"] for r in b["rates"]} == {"USD", "EUR"}
    usd = next(r for r in b["rates"] if r["base"] == "USD")
    assert D(usd["rate"]) == D("85") and usd["change_1d_pct"] is not None and usd["change_30d_pct"] is not None
    assert "not the rate your bank" in b["note"]


def test_tracker_rates_partial_failure_reports_errors(client):
    b = client.get(f"{API}/tracker/rates?currencies=USD,CNY&include_changes=false").json()
    assert [r["base"] for r in b["rates"]] == ["USD"]
    assert b["errors"] and b["errors"][0]["pair"] == "CNY/INR"


def test_history_endpoints(client):
    for path in (f"{API}/tracker/history?base=USD&days=30", f"{API}/forex/history?base=USD&quote=INR&days=14"):
        b = client.get(path).json()
        assert len(b["points"]) > 5 and b["high"] >= b["low"] and b["change_pct"] is not None
    assert client.get(f"{API}/tracker/history?base=USD&quote=USD").status_code == 422
    assert client.get(f"{API}/tracker/history?base=USD&days=1").status_code == 422
    assert client.get(f"{API}/tracker/history?base=XXX").status_code == 422


def test_history_failure_is_clean(client, fake_provider):
    fake_provider.fail = True
    assert client.get(f"{API}/tracker/history?base=HKD&days=20").status_code == 503


def test_fee_tracker_shows_status_and_no_fake_verification(client):
    b = client.get(f"{API}/tracker/fees").json()
    assert b["changes"] and b["latest_verified_update"] is None  # nothing is verified, and we say so
    assert {c["verification_status"] for c in b["changes"]} == {"unverified", "demo"}
    assert "unverified" in b["note"].lower()
    assert all(c["is_demo"] is False for c in client.get(f"{API}/tracker/fees?include_demo=false").json()["changes"])


def test_watchlist_crud_and_validation(client, user_headers):
    r = client.post(f"{API}/watchlist", headers=user_headers, json={"base": "usd"})
    assert r.status_code == 201 and r.json()["base"] == "USD" and D(r.json()["current_rate"]) == D("85")
    assert client.post(f"{API}/watchlist", headers=user_headers, json={"base": "USD"}).status_code == 409
    assert client.post(f"{API}/watchlist", headers=user_headers, json={"base": "EUR", "alert_above": "90", "alert_below": "95"}).status_code == 422
    assert client.post(f"{API}/watchlist", headers=user_headers, json={"base": "INR", "quote": "INR"}).status_code == 422
    assert client.post(f"{API}/watchlist", headers=user_headers, json={"base": "ZZZ"}).status_code == 422
    items = client.get(f"{API}/watchlist", headers=user_headers).json()
    assert len(items) == 1
    patched = client.patch(f"{API}/watchlist/{items[0]['id']}", headers=user_headers, json={"alert_above": "100"})
    assert patched.status_code == 200 and D(patched.json()["alert_above"]) == 100
    assert client.delete(f"{API}/watchlist/{items[0]['id']}", headers=user_headers).status_code == 204
    assert client.get(f"{API}/watchlist", headers=user_headers).json() == []


def test_watchlist_is_per_user(client, user_headers):
    item = client.post(f"{API}/watchlist", headers=user_headers, json={"base": "GBP"}).json()
    other = client.post(f"{API}/auth/register", json={"email": "w2@example.com", "password": "Passw0rdPassw0rd", "full_name": "W"}).json()
    h = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.delete(f"{API}/watchlist/{item['id']}", headers=h).status_code == 404
    assert client.get(f"{API}/watchlist", headers=h).json() == []


def test_rate_alert_creates_one_notification_per_crossing(client, user_headers, fake_provider):
    client.post(f"{API}/watchlist", headers=user_headers, json={"base": "EUR", "alert_above": "90"})  # EUR/INR is 92
    notes = client.get(f"{API}/notifications", headers=user_headers).json()
    assert len(notes) == 1 and notes[0]["kind"] == "rate_alert" and "not a guaranteed" in notes[0]["body"]
    assert len(client.get(f"{API}/notifications", headers=user_headers).json()) == 1  # no spam on re-check
    # leave the zone, then cross again -> a second alert
    from app.core.cache import get_cache

    fake_provider.overrides[("EUR", "INR")] = D("88")
    get_cache().clear()
    client.get(f"{API}/notifications", headers=user_headers)
    fake_provider.overrides[("EUR", "INR")] = D("93")
    get_cache().clear()
    assert len(client.get(f"{API}/notifications", headers=user_headers).json()) == 2
    nid = notes[0]["id"]
    assert client.post(f"{API}/notifications/{nid}/read", headers=user_headers).json()["is_read"] is True
    assert client.post(f"{API}/notifications/read-all", headers=user_headers).status_code == 204
    assert client.get(f"{API}/notifications?unread_only=true", headers=user_headers).json() == []


# ------------------------------------------------------------------- assistant
def test_assistant_answers_from_documents_with_citations(client, user_headers):
    r = client.post(f"{API}/assistant/chat", headers=user_headers, json={"message": "What is forex markup?"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["grounded"] is True and b["citations"] and b["provider"] == "none"
    assert any("markup" in (c["heading"] or "").lower() or "markup" in c["snippet"].lower() for c in b["citations"])
    assert all(c["verification_status"] in ("verified", "unverified", "demo") for c in b["citations"])
    assert "may differ" in b["disclaimer"]


def test_assistant_uses_card_fee_documents_and_states_verification(client, user_headers):
    b = client.post(f"{API}/assistant/chat", headers=user_headers, json={"message": "What is the forex markup on SBI Card ELITE?"}).json()
    assert "1.99" in b["answer"] and "UNVERIFIED" in b["answer"]


def test_assistant_refuses_instead_of_inventing(client, user_headers):
    b = client.post(f"{API}/assistant/chat", headers=user_headers, json={"message": "Who will win the cricket world cup?"}).json()
    assert b["grounded"] is False and b["citations"] == [] and "won't guess" in b["answer"]


def test_assistant_explains_a_calculation(client, user_headers, card_ids):
    calc = client.post(f"{API}/forex/calculate", headers=user_headers, json={"amount": "1000", "source_currency": "USD", "card_id": card_ids["icici-coral"]}).json()
    b = client.post(f"{API}/assistant/chat", headers=user_headers, json={"message": "Explain my result", "calculation_id": calc["id"]}).json()
    assert b["grounded"] is True
    assert "88,510.50" in b["answer"] and "GST" in b["answer"] and "estimate" in b["answer"]


def test_assistant_conversation_history_and_isolation(client, user_headers):
    first = client.post(f"{API}/assistant/chat", headers=user_headers, json={"message": "Explain GST on forex charges"}).json()
    client.post(f"{API}/assistant/chat", headers=user_headers, json={"message": "Why can settlement differ?", "conversation_id": first["conversation_id"]})
    msgs = client.get(f"{API}/assistant/conversations/{first['conversation_id']}/messages", headers=user_headers).json()
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    other = client.post(f"{API}/auth/register", json={"email": "c2@example.com", "password": "Passw0rdPassw0rd", "full_name": "C"}).json()
    h = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get(f"{API}/assistant/conversations/{first['conversation_id']}/messages", headers=h).status_code == 404
    assert client.post(f"{API}/assistant/chat", headers=h, json={"message": "hi", "conversation_id": first["conversation_id"]}).status_code == 404


def test_assistant_input_validation(client, user_headers):
    assert client.post(f"{API}/assistant/chat", headers=user_headers, json={"message": ""}).status_code == 422
    assert client.post(f"{API}/assistant/chat", headers=user_headers, json={"message": "x" * 2001}).status_code == 422


def test_llm_provider_is_used_when_configured_and_failure_falls_back(client, user_headers):
    from app.integrations.llm import LLMError, LLMProvider
    from app.services import ai_service

    seen = {}

    class Stub(LLMProvider):
        name = "stub"

        def generate(self, system, history, user):
            seen["system"], seen["user"] = system, user
            return "Markup is a bank charge [1]."

    class Broken(Stub):
        def generate(self, *a):
            raise LLMError("boom")

    from app.database.session import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        u = db.query(User).first()
        out = ai_service.chat(db, u, ai_service.ChatIn(message="what is forex markup"), llm=Stub())
        assert out.provider == "stub" and out.answer.startswith("Markup")
        assert "Never invent a bank charge" in seen["system"] and "SOURCES:" in seen["user"]
        out2 = ai_service.chat(db, u, ai_service.ChatIn(message="what is forex markup"), llm=Broken())
        assert out2.provider == "none" and "retrieval-only" in out2.answer


def test_llm_not_called_when_nothing_retrieved(client, user_headers):
    from app.integrations.llm import LLMProvider
    from app.services import ai_service

    class Boom(LLMProvider):
        name = "boom"

        def generate(self, *a):
            raise AssertionError("LLM must not be called without grounding")

    from app.database.session import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        out = ai_service.chat(db, db.query(User).first(), ai_service.ChatIn(message="best pizza in Mumbai"), llm=Boom())
    assert out.grounded is False


# -------------------------------------------------------------------- platform
def test_rate_limiting(client, monkeypatch):
    from app.core.cache import get_cache
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "auth_rate_limit_per_minute", 3)
    get_cache().clear()
    codes = [client.post(f"{API}/auth/login", json={"email": "x@example.com", "password": "whatever123"}).status_code for _ in range(5)]
    assert codes[:3] == [401] * 3 and codes[3:] == [429, 429]
    get_cache().clear()


def test_security_headers_and_cors(client):
    r = client.get(f"{API}/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
    bad = client.get(f"{API}/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in bad.headers


def test_unknown_route_and_openapi_docs(client):
    assert client.get(f"{API}/nope").status_code == 404
    spec = client.get("/openapi.json").json()
    paths = set(spec["paths"])
    for p in ("/api/v1/auth/register", "/api/v1/auth/login", "/api/v1/users/me", "/api/v1/forex/calculate",
              "/api/v1/forex/rates", "/api/v1/forex/history", "/api/v1/banks", "/api/v1/cards", "/api/v1/cards/compare",
              "/api/v1/assistant/chat", "/api/v1/tracker/rates", "/api/v1/tracker/history", "/api/v1/tracker/fees",
              "/api/v1/watchlist"):
        assert p in paths, p
    assert client.get("/docs").status_code == 200


def test_forex_rates_endpoint(client):
    b = client.get(f"{API}/forex/rates?base=USD&quotes=INR,EUR").json()
    assert {r["quote"] for r in b["rates"]} == {"INR", "EUR"}
    assert client.get(f"{API}/forex/rates?base=US").status_code == 422


# --------------------------------------------------------- Phase 2 additions
def test_custom_markup_and_gst_override_uses_decimal_engine(client):
    r = client.post(
        f"{API}/forex/calculate",
        json={"amount": "1000", "source_currency": "USD", "custom_markup_pct": "2.5", "custom_gst_pct": "18"},
    )
    assert r.status_code == 200, r.text
    b = r.json()
    items = {i["key"]: D(i["amount_inr"]) for i in b["line_items"]}
    assert items == {"converted": D("85000.00"), "markup": D("2125.00"), "gst": D("382.50")}
    assert D(b["total_cost"]) == D("87507.50")
    assert any("Custom markup" in a for a in b["assumptions"])


def test_custom_markup_validation_and_non_inr_rejected(client):
    assert client.post(f"{API}/forex/calculate", json={"amount": "100", "source_currency": "USD", "custom_markup_pct": "-1"}).status_code == 422
    assert client.post(f"{API}/forex/calculate", json={"amount": "100", "source_currency": "USD", "custom_markup_pct": "101"}).status_code == 422
    assert client.post(f"{API}/forex/calculate", json={"amount": "100", "source_currency": "USD", "destination_currency": "EUR", "custom_markup_pct": "2"}).status_code == 422


def test_cards_expose_joining_and_annual_fees_without_inventing_missing_ones(client):
    cards = {c["slug"]: c for c in client.get(f"{API}/cards").json()}
    assert D(cards["icici-coral"]["joining_fee_inr"]) == D("500.00")
    assert D(cards["icici-emeralde"]["annual_fee_inr"]) == D("12000.00")
    assert cards["hdfc-regalia-gold"]["joining_fee_inr"] is None  # never invented


def test_assistant_answers_all_phase2_questions_with_grounding(client, user_headers):
    questions = [
        "Why is my international transaction more expensive?",
        "Explain forex markup.",
        "Compare international card fees.",
        "Explain the difference between reference and settlement rates.",
    ]
    for q in questions:
        r = client.post(f"{API}/assistant/chat", headers=user_headers, json={"message": q})
        assert r.status_code == 200, q
        b = r.json()
        assert b["grounded"] is True, q
        if "Compare" in q:
            assert "SBI Card ELITE" in b["answer"] and "DEMO DATA" in b["answer"]
