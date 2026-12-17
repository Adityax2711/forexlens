# How international card charges work

## Reference rate versus the rate you are charged
A reference (mid-market) exchange rate is a benchmark published by a data provider or central bank. It is not a rate at which you can transact. The card network (Visa, Mastercard, RuPay) converts the foreign amount using its own conversion rate for the processing date, and your issuing bank then adds its own charges. ForexLens shows reference rates for orientation and uses them as the estimated conversion rate unless you enter a rate yourself.

## Forex markup
The forex markup (also called a cross-currency markup or foreign currency markup) is a percentage that the issuing bank charges on the converted transaction value. It differs by bank and by card variant. The markup is usually charged as a separate line item on the card statement, in addition to the network's conversion. Always check the markup for your exact card in the bank's schedule of charges or Most Important Terms and Conditions (MITC).

## GST on forex charges
Goods and Services Tax is charged on the bank's fees and markup for forex transactions, not on the principal amount being converted. ForexLens applies the GST percentage stored in each card's fee rule to the sum of the markup and any transaction fee. Confirm the current rate and how it is shown on your statement.

## Foreign transaction fees
Some cards charge a flat or percentage transaction fee in addition to, or instead of, a markup. Some debit cards charge a flat fee for foreign ATM withdrawals. ForexLens stores each of these as separate, configurable fields so the same charge is never counted twice.

## Rates that already include a margin
Prepaid forex cards often quote a rate that already contains the issuer's margin. In that case the margin must not be added a second time. ForexLens marks such cards as having the margin embedded in the rate, shows the margin for transparency, and does not add it again to the total.

# Why your final amount can differ from an estimate

## Why is my international transaction more expensive?
An international card payment usually costs more than multiplying the foreign price by a mid-market exchange rate because of four layers: (1) the card network's conversion rate on the settlement date can differ from the mid-market reference rate, (2) your issuing bank adds a forex markup (commonly 1.99% to 3.5% on Indian credit and debit cards), (3) GST (typically 18%) is charged on the bank's markup and any transaction fees, and (4) optional merchant/ATM operator surcharges or Dynamic Currency Conversion (paying in INR abroad) can add further cost. Use the ForexLens Cost Calculator to see each layer itemized using exact Decimal math.

## Settlement timing
A card transaction is authorised first and settled later, often one or more days afterwards. The conversion rate used is the network's rate for the processing or settlement date, which can differ from the rate on the day you paid. Weekends and holidays can lengthen the gap.

## Network rate and bank rounding
The card network's rate is not published in advance through a public free feed that ForexLens can rely on. Banks may also round individual lines differently. For these reasons ForexLens presents an estimate, never a guaranteed amount. Only the amount posted by your issuing bank is the actual final settlement amount.

## Conversion via an intermediate currency
Some issuers or networks convert a foreign currency into US dollars first and then into rupees. If your card terms describe this, the effective conversion can differ from a direct conversion between the two currencies. Check your card's terms.

## Charges outside the card issuer's control
Merchants, payment gateways and ATM operators can add their own fees. These are not part of the issuing bank's schedule of charges. You can enter known extra charges in the ForexLens calculator, and they are added to the total without any tax.

# Dynamic currency conversion

## Paying in rupees abroad
When a merchant or ATM abroad offers to charge you in Indian rupees instead of the local currency, that is called Dynamic Currency Conversion (DCC). The conversion is done by the merchant's or acquirer's service rather than by your card network, and its rate often includes an additional margin. Many consumers find the local-currency option cheaper, but this depends on the specific rates offered. DCC charges are not modelled in ForexLens calculations.

# Taxes and remittance rules

## Tax collected at source
Some international payments from India can attract Tax Collected at Source (TCS) under the Liberalised Remittance Scheme, depending on the purpose, the amount and the rules in force at the time. These rules change. ForexLens does not include TCS in its estimates. Check current rules with your bank or the tax authority.

# Using ForexLens estimates

## What the calculator shows
The calculator separates four things: the reference rate, the estimated conversion rate, the estimated total in rupees, and the actual final settlement amount. Only the first three are available before payment. The fourth is determined by the issuing bank when the transaction posts.

## Verification status of fee data
Every fee record in ForexLens carries a verification status. Verified means the values were matched to an official bank document. Unverified means they came from secondary sources and still need checking. Demo means illustrative values that are not from any bank. ForexLens will not guess a charge when a card has no fee data for the selected transaction type.
