"""Unit and API integration tests for the Hidden Fee Detection System (Phase 1)."""
from datetime import date
from decimal import Decimal as D

import pytest

from app.services.hidden_fee_engine import (
    UNVERIFIED_COST_NOTICE,
    HiddenFeeInput,
    analyze_hidden_fees,
)

API = "/api/v1/hidden-fees"


def by_cat(result):
    return {c.category: c for c in result.charges}


# =============================================================================
# 1. Pure Deterministic Calculation Engine Tests (all 6 required scenarios)
# =============================================================================


def test_scenario_1_no_additional_fees():
    res = analyze_hidden_fees(
        HiddenFeeInput(
            foreign_currency="USD",
            foreign_amount=D("100"),
            actual_inr_debit=D("8500.00"),
            reference_rate=D("85.00"),
            reference_rate_source="user_provided",
            reference_rate_date=date(2026, 12, 10),
        )
    )
    assert res.reference_inr_amount == D("8500.00")
    assert res.total_additional_cost_inr == D("0.00")
    assert res.identifiable_charges_inr == D("0.00")
    assert res.unexplained_difference_inr == D("0.00")
    assert res.effective_exchange_rate == D("85.000000")
    assert res.analysis_status == "complete"
    assert res.charges == []
    assert res.unverified_cost_notice is None


def test_scenario_2_foreign_transaction_fee():
    res = analyze_hidden_fees(
        HiddenFeeInput(
            foreign_currency="USD",
            foreign_amount=D("100"),
            actual_inr_debit=D("8797.50"),
            reference_rate=D("85.00"),
            reference_rate_source="provider_historical",
            reference_rate_date=date(2026, 12, 10),
            foreign_tx_fee_inr=D("297.50"),
        )
    )
    cats = by_cat(res)
    assert res.reference_inr_amount == D("8500.00")
    assert res.total_additional_cost_inr == D("297.50")
    assert cats["foreign_transaction_fee"].amount_inr == D("297.50")
    assert cats["foreign_transaction_fee"].status == "user_provided"
    assert "gst" not in cats  # GST must NEVER be assumed without user input or verified rule
    assert res.identifiable_charges_inr == D("297.50")
    assert res.unexplained_difference_inr == D("0.00")
    assert res.analysis_status == "complete"


def test_scenario_3_separately_reported_gst():
    res = analyze_hidden_fees(
        HiddenFeeInput(
            foreign_currency="USD",
            foreign_amount=D("100"),
            actual_inr_debit=D("8851.05"),
            reference_rate=D("85.00"),
            reference_rate_source="user_provided",
            foreign_tx_fee_inr=D("297.50"),
            gst_inr=D("53.55"),
        )
    )
    cats = by_cat(res)
    assert cats["foreign_transaction_fee"].amount_inr == D("297.50")
    assert cats["gst"].amount_inr == D("53.55")
    assert cats["gst"].status == "user_provided"
    assert res.identifiable_charges_inr == D("351.05")
    assert res.unexplained_difference_inr == D("0.00")
    assert res.analysis_status == "complete"


def test_verified_gst_rule_only_when_explicitly_provided():
    res = analyze_hidden_fees(
        HiddenFeeInput(
            foreign_currency="USD",
            foreign_amount=D("100"),
            actual_inr_debit=D("8851.05"),
            reference_rate=D("85.00"),
            reference_rate_source="user_provided",
            foreign_tx_fee_inr=D("297.50"),
            verified_gst_pct=D("18"),
            verified_gst_source="Official CBIC GST Notification",
        )
    )
    cats = by_cat(res)
    assert cats["gst"].amount_inr == D("53.55")
    assert cats["gst"].status == "verified"
    assert res.unexplained_difference_inr == D("0.00")


def test_scenario_4_different_bank_conversion_rate_and_no_double_counting():
    # Bank converted at 86.20 (120 INR spread) + separate 100 FX fee + 18 GST = 8738 total
    res = analyze_hidden_fees(
        HiddenFeeInput(
            foreign_currency="USD",
            foreign_amount=D("100"),
            actual_inr_debit=D("8738.00"),
            reference_rate=D("85.00"),
            reference_rate_source="provider_historical",
            reference_rate_date=date(2026, 12, 10),
            bank_exchange_rate=D("86.20"),
            foreign_tx_fee_inr=D("100.00"),
            gst_inr=D("18.00"),
        )
    )
    cats = by_cat(res)
    assert res.exchange_rate_diff == D("1.200000")
    assert res.exchange_rate_diff_inr == D("120.00")
    assert cats["currency_conversion_difference"].amount_inr == D("120.00")
    assert cats["currency_conversion_difference"].status == "estimated"  # never labelled verified!
    assert cats["foreign_transaction_fee"].amount_inr == D("100.00")
    assert cats["gst"].amount_inr == D("18.00")
    assert res.identifiable_charges_inr == D("238.00")
    assert res.unexplained_difference_inr == D("0.00")
    assert res.analysis_status == "complete"

    # Double-count prevention when fees are already embedded in the bank's quoted rate:
    # Bank all-in rate = 87.38 -> raw diff = 238.00, of which 118.00 are separately reported fees.
    # Pure rate spread = 120.00; total identifiable MUST stay 238.00 (NOT 356.00!).
    embedded = analyze_hidden_fees(
        HiddenFeeInput(
            foreign_currency="USD",
            foreign_amount=D("100"),
            actual_inr_debit=D("8738.00"),
            reference_rate=D("85.00"),
            reference_rate_source="user_provided",
            bank_exchange_rate=D("87.38"),
            foreign_tx_fee_inr=D("100.00"),
            gst_inr=D("18.00"),
            fees_included_in_bank_rate=True,
        )
    )
    ecats = by_cat(embedded)
    assert ecats["currency_conversion_difference"].amount_inr == D("120.00")
    assert embedded.identifiable_charges_inr == D("238.00")
    assert embedded.unexplained_difference_inr == D("0.00")
    assert embedded.analysis_status == "complete"


def test_double_count_warning_when_rate_plus_fees_exceed_actual_debit():
    res = analyze_hidden_fees(
        HiddenFeeInput(
            foreign_currency="USD",
            foreign_amount=D("100"),
            actual_inr_debit=D("8738.00"),
            reference_rate=D("85.00"),
            reference_rate_source="user_provided",
            bank_exchange_rate=D("87.38"),  # already includes the fees, but user forgot to check the box
            foreign_tx_fee_inr=D("100.00"),
            gst_inr=D("18.00"),
            fees_included_in_bank_rate=False,
        )
    )
    assert any("double-counting" in w for w in res.warnings)
    assert res.analysis_status == "partial"


def test_scenario_5_incomplete_information_missing_reference_rate():
    res = analyze_hidden_fees(
        HiddenFeeInput(
            foreign_currency="EUR",
            foreign_amount=D("50"),
            actual_inr_debit=D("4800.00"),
            reference_rate=None,
            reference_rate_source="unavailable",
            other_charges_inr=D("50.00"),
        )
    )
    assert res.reference_inr_amount is None
    assert res.total_additional_cost_inr is None
    assert res.unexplained_difference_inr is None
    assert res.identifiable_charges_inr == D("50.00")
    assert res.effective_exchange_rate == D("96.000000")
    assert res.analysis_status == "incomplete_data"
    assert any("No reference exchange rate" in w for w in res.warnings)


def test_scenario_6_unexplained_difference_shows_required_notice():
    res = analyze_hidden_fees(
        HiddenFeeInput(
            foreign_currency="USD",
            foreign_amount=D("100"),
            actual_inr_debit=D("8920.00"),
            reference_rate=D("85.00"),
            reference_rate_source="provider_historical",
            reference_rate_date=date(2026, 12, 10),
        )
    )
    cats = by_cat(res)
    assert res.total_additional_cost_inr == D("420.00")
    assert res.identifiable_charges_inr == D("0.00")
    assert res.unexplained_difference_inr == D("420.00")
    assert cats["unexplained_difference"].amount_inr == D("420.00")
    assert cats["unexplained_difference"].status == "unexplained"
    assert res.unverified_cost_notice == UNVERIFIED_COST_NOTICE
    assert UNVERIFIED_COST_NOTICE in res.explanation.unexplained_note
    assert res.analysis_status == "unverified_difference"
    assert len(res.explanation.improvement_suggestions) >= 2


def test_engine_rejects_invalid_values():
    with pytest.raises(ValueError):
        analyze_hidden_fees(HiddenFeeInput("USD", D("0"), D("100")))
    with pytest.raises(ValueError):
        analyze_hidden_fees(HiddenFeeInput("USD", D("10"), D("-5")))
    with pytest.raises(ValueError):
        analyze_hidden_fees(HiddenFeeInput("USD", D("10"), D("900"), foreign_tx_fee_inr=D("-1")))


# =============================================================================
# 2. FastAPI Endpoint Integration & Auth Isolation Tests
# =============================================================================


def test_hidden_fee_api_analyze_history_detail_delete(client, user_headers):
    payload = {
        "description": "AWS Cloud Invoice",
        "bank_name": "HDFC Bank",
        "card_type": "credit",
        "foreign_currency": "USD",
        "foreign_amount": "100",
        "transaction_date": "2026-12-10",
        "reference_exchange_rate": "85.00",
        "bank_exchange_rate": "86.00",
        "actual_inr_debit": "8850.00",
        "foreign_tx_fee_inr": "150.00",
        "gst_inr": "27.00",
    }
    r = client.post(f"{API}/analyze", headers=user_headers, json=payload)
    assert r.status_code == 201, r.text
    b = r.json()
    tx_id = b["id"]
    assert D(b["reference_inr_amount"]) == D("8500.00")
    assert D(b["exchange_rate_diff_inr"]) == D("100.00")
    assert D(b["identifiable_charges_inr"]) == D("277.00")
    assert D(b["unexplained_difference_inr"]) == D("73.00")
    assert b["unverified_cost_notice"] == UNVERIFIED_COST_NOTICE
    assert b["analysis_status"] == "partial"

    # History contains the record
    hist = client.get(f"{API}/history", headers=user_headers)
    assert hist.status_code == 200
    assert any(item["id"] == tx_id for item in hist.json())

    # Single report retrieval works
    detail = client.get(f"{API}/{tx_id}", headers=user_headers)
    assert detail.status_code == 200
    assert detail.json()["description"] == "AWS Cloud Invoice"

    # Another user cannot read or delete this record
    other = client.post(
        "/api/v1/auth/register",
        json={"email": "hfd_other@example.com", "password": "Passw0rdPassw0rd", "full_name": "Other"},
    ).json()
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get(f"{API}/{tx_id}", headers=other_headers).status_code == 404
    assert client.delete(f"{API}/{tx_id}", headers=other_headers).status_code == 404

    # Owner can delete
    assert client.delete(f"{API}/{tx_id}", headers=user_headers).status_code == 204
    assert client.get(f"{API}/{tx_id}", headers=user_headers).status_code == 404


def test_hidden_fee_api_auto_fetches_reference_rate_and_handles_offline_provider(client, user_headers, fake_provider):
    base_payload = {
        "description": "European Train Ticket",
        "bank_name": "ICICI Bank",
        "card_type": "debit",
        "foreign_currency": "EUR",
        "foreign_amount": "50",
        "transaction_date": "2026-12-10",
        "actual_inr_debit": "4850.00",
    }
    r = client.post(f"{API}/analyze", headers=user_headers, json=base_payload)
    assert r.status_code == 201, r.text
    assert r.json()["reference_exchange_rate"] is not None
    assert r.json()["reference_rate_source"] in ("provider_historical", "provider_latest")

    # When provider fails and no rate is stored for THB, API must NOT fabricate a rate — returns incomplete_data
    fake_provider.fail = True
    offline = client.post(
        f"{API}/analyze",
        headers=user_headers,
        json={**base_payload, "foreign_currency": "THB", "actual_inr_debit": "200.00"},
    )
    assert offline.status_code == 201, offline.text
    ob = offline.json()
    assert ob["reference_exchange_rate"] is None
    assert ob["analysis_status"] == "incomplete_data"


def test_hidden_fee_api_open_mode_and_validates_inputs(client, user_headers, monkeypatch):
    from app.core.config import get_settings

    # Open mode works without a token
    assert client.get(f"{API}/history").status_code == 200

    bad_cases = [
        {"description": "x", "bank_name": "HDFC", "card_type": "credit", "foreign_currency": "INR",
         "foreign_amount": "10", "transaction_date": "2026-12-10", "actual_inr_debit": "10"},
        {"description": "x", "bank_name": "HDFC", "card_type": "credit", "foreign_currency": "USD",
         "foreign_amount": "-10", "transaction_date": "2026-12-10", "actual_inr_debit": "900"},
        {"description": "x", "bank_name": "HDFC", "card_type": "credit", "foreign_currency": "USD",
         "foreign_amount": "10", "transaction_date": "2099-01-01", "actual_inr_debit": "900"},
    ]
    for body in bad_cases:
        assert client.post(f"{API}/analyze", headers=user_headers, json=body).status_code == 422, body

    # Strict mode rejects missing token
    monkeypatch.setattr(get_settings(), "require_auth", True)
    assert client.get(f"{API}/history").status_code == 401
    assert client.post(f"{API}/analyze", json={}).status_code == 401
