"""Unit tests for the pure calculation engine (Decimal accuracy, rounding, no double counting)."""
from decimal import Decimal as D

import pytest

from app.services.calculator_engine import ExtraCharge, FeeRule, calculate_cost, money, to_decimal


def lines(bd):
    return {li.key: li for li in bd.line_items}


def test_separate_markup_with_gst_is_itemised_and_exact():
    bd = calculate_cost(foreign_amount=D("1000"), reference_rate=D("85.00"), rule=FeeRule(markup_pct=D("3.5")))
    li = lines(bd)
    assert li["converted"].amount_inr == D("85000.00")
    assert li["markup"].amount_inr == D("2975.00")
    assert li["gst"].amount_inr == D("535.50")  # 18% of markup only, not of principal
    assert bd.total_inr == D("88510.50")
    assert bd.effective_rate == D("88.510500")
    assert bd.reference_inr == D("85000.00")
    assert bd.overhead_inr == D("3510.50")
    assert bd.overhead_pct == D("4.13")


def test_itemised_lines_always_sum_to_total():
    for amount in (D("0.01"), D("12.34"), D("999.99"), D("123456.78")):
        for rate in (D("83.4567"), D("0.0057"), D("108.123456")):
            rule = FeeRule(markup_pct=D("3.5"), fee_pct=D("1"), fee_fixed_inr=D("10"), fee_min_inr=D("20"))
            bd = calculate_cost(foreign_amount=amount, reference_rate=rate, rule=rule)
            assert bd.total_inr == sum(li.amount_inr for li in bd.line_items if li.charged)
            assert all(li.amount_inr == li.amount_inr.quantize(D("0.01")) for li in bd.line_items)


def test_embedded_margin_is_not_double_counted():
    rule = FeeRule(markup_pct=D("1.5"), markup_application="embedded_in_rate")
    bd = calculate_cost(foreign_amount=D("1000"), reference_rate=D("85.00"), rule=rule)
    li = lines(bd)
    assert li["converted"].amount_inr == D("86275.00")  # 85 * 1.015, margin already inside
    assert li["markup_included"].charged is False
    assert li["markup_included"].amount_inr == D("1275.00")
    assert li["gst"].amount_inr == D("229.50")  # GST on the margin portion
    assert bd.total_inr == D("86504.50")  # margin counted exactly once


def test_embedded_and_separate_give_same_total_for_same_percentage():
    sep = calculate_cost(foreign_amount=D("500"), reference_rate=D("85"), rule=FeeRule(markup_pct=D("2")))
    emb = calculate_cost(
        foreign_amount=D("500"), reference_rate=D("85"),
        rule=FeeRule(markup_pct=D("2"), markup_application="embedded_in_rate"),
    )
    assert sep.total_inr == emb.total_inr


def test_rounding_is_half_up_not_bankers():
    assert money(D("0.125")) == D("0.13")
    assert money(D("0.135")) == D("0.14")
    assert money(D("2.675")) == D("2.68")  # float math would give 2.67
    bd = calculate_cost(foreign_amount=D("1"), reference_rate=D("0.125"), rule=None)
    assert bd.total_inr == D("0.13")


def test_floats_do_not_leak_binary_error():
    assert to_decimal(0.1) + to_decimal(0.2) == D("0.3")


def test_fee_min_and_max_clamp():
    low = calculate_cost(foreign_amount=D("10"), reference_rate=D("85"),
                         rule=FeeRule(fee_pct=D("1"), fee_min_inr=D("50"), fee_max_inr=D("500")))
    assert lines(low)["fee"].amount_inr == D("50.00")  # 1% of 850 = 8.50 -> min 50
    assert lines(low)["gst"].amount_inr == D("9.00")
    high = calculate_cost(foreign_amount=D("10000"), reference_rate=D("85"),
                          rule=FeeRule(fee_pct=D("1"), fee_min_inr=D("50"), fee_max_inr=D("500")))
    assert lines(high)["fee"].amount_inr == D("500.00")  # 1% of 850000 = 8500 -> max 500


def test_fixed_fee_and_markup_combine_then_gst_applies_once():
    bd = calculate_cost(foreign_amount=D("100"), reference_rate=D("80"),
                        rule=FeeRule(markup_pct=D("1"), fee_fixed_inr=D("75")))
    li = lines(bd)
    assert li["markup"].amount_inr == D("80.00")
    assert li["fee"].amount_inr == D("75.00")
    assert li["gst"].amount_inr == D("27.90")  # 18% of (80 + 75)
    assert bd.total_inr == D("8000.00") + D("80.00") + D("75.00") + D("27.90")


def test_gst_never_applies_to_principal():
    bd = calculate_cost(foreign_amount=D("1000"), reference_rate=D("85"), rule=FeeRule())
    assert "gst" not in lines(bd)
    assert bd.total_inr == bd.reference_inr


def test_conversion_rate_override_changes_principal_but_not_reference():
    bd = calculate_cost(foreign_amount=D("100"), reference_rate=D("85"), rule=FeeRule(markup_pct=D("2")),
                        conversion_rate_override=D("86"))
    assert bd.reference_inr == D("8500.00")
    assert lines(bd)["converted"].amount_inr == D("8600.00")
    assert lines(bd)["markup"].amount_inr == D("172.00")
    assert bd.conversion_rate_source == "user_supplied"


def test_no_rule_is_pure_reference_conversion():
    bd = calculate_cost(foreign_amount=D("10"), reference_rate=D("85.5"), rule=None)
    assert bd.total_inr == D("855.00") and len(bd.line_items) == 1


def test_extra_charges_are_added_untaxed():
    bd = calculate_cost(foreign_amount=D("100"), reference_rate=D("80"), rule=FeeRule(markup_pct=D("2")),
                        extra_charges=[ExtraCharge("ATM operator fee", D("150"))])
    assert lines(bd)["gst"].amount_inr == D("28.80")  # unaffected by the extra charge
    assert bd.total_inr == D("8000") + D("160") + D("28.80") + D("150")


@pytest.mark.parametrize("amount,rate", [(D("0"), D("85")), (D("-5"), D("85")), (D("10"), D("0")), (D("10"), D("-1"))])
def test_invalid_inputs_rejected(amount, rate):
    with pytest.raises(ValueError):
        calculate_cost(foreign_amount=amount, reference_rate=rate, rule=None)


def test_negative_rule_values_rejected():
    with pytest.raises(ValueError):
        FeeRule(markup_pct=D("-1"))
    with pytest.raises(ValueError):
        FeeRule(markup_application="bogus")


def test_negative_extra_charge_rejected():
    with pytest.raises(ValueError):
        calculate_cost(foreign_amount=D("1"), reference_rate=D("1"), rule=None,
                       extra_charges=[ExtraCharge("x", D("-1"))])


def test_total_never_below_reference_for_nonnegative_fees():
    for markup in ("0", "0.5", "1.99", "3.5"):
        bd = calculate_cost(foreign_amount=D("77.77"), reference_rate=D("84.1234"), rule=FeeRule(markup_pct=D(markup)))
        assert bd.total_inr >= bd.reference_inr


def test_very_large_and_very_small_amounts_keep_precision():
    big = calculate_cost(foreign_amount=D("999999999.9999"), reference_rate=D("85.123456"), rule=FeeRule(markup_pct=D("3.5")))
    assert big.total_inr == sum(li.amount_inr for li in big.line_items if li.charged)
    tiny = calculate_cost(foreign_amount=D("0.0001"), reference_rate=D("85"), rule=None)
    assert tiny.total_inr == D("0.01")
