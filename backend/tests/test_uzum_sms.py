"""Tests for the Uzum Bank Visa SMS parser.

Sample texts follow the real SMS formats, with synthetic names, cards and
amounts (this repository is public).
"""

from __future__ import annotations

import pytest

from backend.services.uzum_sms import parse_uzum_sms

RECEIVED_AT = "2026-12-02 14:05"


def parse(text):
    return parse_uzum_sms(text, RECEIVED_AT)


# ---------------------------------------------------------------------------
# English format (current)
# ---------------------------------------------------------------------------

def test_purchase_is_debit_with_merchant_and_balance():
    tx = parse("Purchase, card *1234: 2500,00 UZS, UB OPLATA ATTO. Available balance: 5193,11 UZS")

    assert tx == {
        "type": "debit",
        "description": "Purchase",
        "amount": 2500.00,
        "currency": "UZS",
        "card": "***1234",
        "merchant": "UB OPLATA ATTO",
        "timestamp": RECEIVED_AT,
        "balance": 5193.11,
        "raw_message": "Purchase, card *1234: 2500,00 UZS, UB OPLATA ATTO. Available balance: 5193,11 UZS",
    }


def test_withdrawal_with_sum_currency_normalises_to_uzs():
    tx = parse("Withdrawal, card *1234: 137846,72 sum, ENEBA.COM. Available: 47710,40 sum")

    assert tx["type"] == "debit"
    assert tx["description"] == "Withdrawal"
    assert tx["amount"] == 137846.72
    assert tx["currency"] == "UZS"
    assert tx["merchant"] == "ENEBA.COM"
    assert tx["balance"] == 47710.40


def test_withdrawal_merchant_with_slash_and_space():
    tx = parse("Withdrawal, card *1234: 25399,00 sum, SGL/Telegram Premium. Available: 11377,51 sum")

    assert tx["merchant"] == "SGL/Telegram Premium"
    assert tx["amount"] == 25399.00


def test_top_up_from_own_card_is_credit_with_source_as_merchant():
    tx = parse(
        "Top-up, card *1234: 180657,23 sum from UZUMBANK UZCARD to VISAUZUM. "
        "Available balance: 185557,12 sum"
    )

    assert tx["type"] == "credit"
    assert tx["description"] == "Top-up"
    assert tx["amount"] == 180657.23
    assert tx["merchant"] == "UZUMBANK UZCARD to VISAUZUM"
    assert tx["balance"] == 185557.12


def test_top_up_from_person():
    tx = parse("Top-up, card *1234: 88000,00 UZS from IVANOV IVAN. Available balance: 88953,06 UZS")

    assert tx["type"] == "credit"
    assert tx["merchant"] == "IVANOV IVAN"
    assert tx["currency"] == "UZS"


def test_cashback_is_credit():
    tx = parse("Cashback top-up from Uzum Bank: 1700,00 UZS, Card *1234. Available balance: 6893,11 UZS")

    assert tx["type"] == "credit"
    assert tx["description"] == "Cashback"
    assert tx["amount"] == 1700.00
    assert tx["card"] == "***1234"
    assert tx["merchant"] == "Uzum Bank"
    assert tx["balance"] == 6893.11


def test_card_credited_two_line_format_without_decimals():
    tx = parse("Card credited\n10 000 UZS from IVANOV IVAN, card *1234. Available: 575 343,74 UZS")

    assert tx["type"] == "credit"
    assert tx["description"] == "Card credited"
    assert tx["amount"] == 10000.00
    assert tx["currency"] == "UZS"
    assert tx["merchant"] == "IVANOV IVAN"
    assert tx["card"] == "***1234"
    assert tx["balance"] == 575343.74


def test_transfer_sent_is_debit_with_destination_as_merchant():
    tx = parse(
        "Transfer sent\n500\xa0000 UZS, card *1234, P2P VISAUZUM TO UZCARD. "
        "Available: 75\xa0343,74 UZS\n"
    )

    assert tx["type"] == "debit"
    assert tx["description"] == "Transfer sent"
    assert tx["amount"] == 500000.00
    assert tx["card"] == "***1234"
    assert tx["merchant"] == "P2P VISAUZUM TO UZCARD"
    assert tx["balance"] == 75343.74


# ---------------------------------------------------------------------------
# Two-line format (current): title line, then "amount, card *NNNN, ..."
# ---------------------------------------------------------------------------

NEW_PURCHASE_BODY = "2\xa0500 UZS, card *4321, OOO EXAMPLE MERCHANT T. Available: 68\xa0743,74 UZS"


@pytest.mark.parametrize("separator", ["\n", "\r\n", " "])
def test_two_line_purchase_is_debit_with_merchant_and_balance(separator):
    text = "Purchase" + separator + NEW_PURCHASE_BODY

    tx = parse(text)

    assert tx == {
        "type": "debit",
        "description": "Purchase",
        "amount": 2500.00,
        "currency": "UZS",
        "card": "***4321",
        "merchant": "OOO EXAMPLE MERCHANT T",
        "timestamp": RECEIVED_AT,
        "balance": 68743.74,
        "raw_message": text.translate({0xA0: " "}),
    }


@pytest.mark.parametrize("space", [" ", "\xa0", " "])
def test_two_line_purchase_accepts_every_thousands_separator(space):
    tx = parse(
        "Purchase\n1{0}250{0}000,50 UZS, card *4321, SHOP. Available: 2{0}000{0}000 UZS".format(space)
    )

    assert tx["amount"] == 1250000.50
    assert tx["balance"] == 2000000.00


def test_two_line_purchase_merchant_with_dots_and_commas_ends_at_last_available():
    tx = parse(
        "Purchase\n15 000,00 UZS, card *4321, EXAMPLE.COM, LLC. T. "
        "Available: 53 743,74 UZS"
    )

    assert tx["merchant"] == "EXAMPLE.COM, LLC. T"
    assert tx["amount"] == 15000.00
    assert tx["balance"] == 53743.74


def test_two_line_purchase_in_foreign_currency():
    tx = parse("Purchase\n4,99 USD, card *4321, EXAMPLE STORE. Available: 9 000,00 UZS")

    assert tx["currency"] == "USD"
    assert tx["amount"] == 4.99
    assert tx["balance"] == 9000.00


def test_two_line_withdrawal_is_debit():
    tx = parse("Withdrawal\n300 000 UZS, card *4321, ATM EXAMPLE BRANCH. Available: 40 000,00 UZS")

    assert tx["type"] == "debit"
    assert tx["description"] == "Withdrawal"
    assert tx["amount"] == 300000.00
    assert tx["merchant"] == "ATM EXAMPLE BRANCH"


@pytest.mark.parametrize("separator", ["\n", "\r\n", " "])
def test_cashback_credited_is_credit_from_uzum_bank(separator):
    tx = parse("Cashback credited" + separator + "1\xa0700 UZS, card *4321. Available: 70\xa0443,74 UZS")

    assert tx["type"] == "credit"
    assert tx["description"] == "Cashback credited"
    assert tx["amount"] == 1700.00
    assert tx["currency"] == "UZS"
    assert tx["card"] == "***4321"
    assert tx["merchant"] == "Uzum Bank"
    assert tx["balance"] == 70443.74


def test_transfer_to_uzcard_with_space_separator():
    tx = parse("Transfer sent 5 000 UZS, card *4321, P2P EXAMPLE TO UZCARD. Available: 75 343,74 UZS")

    assert tx["type"] == "debit"
    assert tx["description"] == "Transfer sent"
    assert tx["amount"] == 5000.00
    assert tx["merchant"] == "P2P EXAMPLE TO UZCARD"
    assert tx["balance"] == 75343.74


def test_non_breaking_space_thousands_separator():
    # Real Uzum SMS use U+00A0 between thousands groups.
    tx = parse("Card credited\n10\xa0000 UZS from IVANOV IVAN, card *1234. Available: 575\xa0343,74 UZS\n")

    assert tx["amount"] == 10000.00
    assert tx["balance"] == 575343.74


def test_narrow_no_break_space_thousands_separator():
    tx = parse("Purchase, card *1234: 1 250,00 UZS, SHOP. Available balance: 2 000,00 UZS")

    assert tx["amount"] == 1250.00


def test_card_credited_with_crlf_line_break():
    tx = parse("Card credited\r\n500,50 UZS from SHOP, card *1234. Available: 1 000 UZS")

    assert tx["amount"] == 500.50
    assert tx["balance"] == 1000.00


# ---------------------------------------------------------------------------
# Transliterated Russian format (older)
# ---------------------------------------------------------------------------

def test_spisanie_in_usd_keeps_currency_and_uzs_balance():
    tx = parse("Spisanie, karta ****1234: 4.99 USD, APPLE.COM/BILL, IE. Dostupno: 574.56 UZS")

    assert tx["type"] == "debit"
    assert tx["description"] == "Spisanie"
    assert tx["amount"] == 4.99
    assert tx["currency"] == "USD"
    assert tx["card"] == "***1234"
    assert tx["merchant"] == "APPLE.COM/BILL, IE"
    assert tx["balance"] == 574.56


def test_spisanie_merchant_with_asterisk():
    tx = parse("Spisanie, karta ****1234: 0.46 USD, WL *Steam Purchase, US. Dostupno: 4899.89 UZS")

    assert tx["merchant"] == "WL *Steam Purchase, US"


def test_popolnenie_is_credit():
    tx = parse(
        "Popolnenie ot UZUMBANK UZCARD to VISAUZUM, UZ na 62000.00 UZS, karta ****1234. "
        "Dostupno: 62000.00 UZS"
    )

    assert tx["type"] == "credit"
    assert tx["description"] == "Popolnenie"
    assert tx["amount"] == 62000.00
    assert tx["merchant"] == "UZUMBANK UZCARD to VISAUZUM, UZ"
    assert tx["card"] == "***1234"
    assert tx["balance"] == 62000.00


def test_vozvrat_refund_is_credit():
    tx = parse("Vozvrat, karta ****1234: 4850.00 UZS, UZUM TEZKOR, UZ. Dostupno: 8103.97 UZS")

    assert tx["type"] == "credit"
    assert tx["description"] == "Vozvrat"
    assert tx["amount"] == 4850.00
    assert tx["merchant"] == "UZUM TEZKOR, UZ"


# ---------------------------------------------------------------------------
# Amount formats
# ---------------------------------------------------------------------------

def test_amount_with_space_thousands_separator():
    tx = parse("Purchase, card *1234: 1 250 000,50 UZS, SHOP. Available balance: 2 000 000,00 UZS")

    assert tx["amount"] == 1250000.50
    assert tx["balance"] == 2000000.00


def test_surrounding_whitespace_is_ignored():
    tx = parse("  Purchase, card *1234: 10,00 UZS, SHOP. Available balance: 20,00 UZS\n")

    assert tx["amount"] == 10.00


# ---------------------------------------------------------------------------
# Messages that are not transactions
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "Payment failed, card *1234: 15999,00 UZS, YANDEX.PLUS - please top up your balance",
    "Payment failed, card *1234: 35969,25 sum - please top up your balance",
    "Transfer failed, card *1234: 75,00 USD - please top up your balance",
    "Transaction failed, card *1234: 24000,00 UZS - incorrect PIN",
    "Ne udalos' oplatit' 2.99 USD s karty ****1234 - popolnite schyot",
    "11111 - kod dlya podtverzhdeniya oplaty na summu 2.99 USD na SHOP (karta *1234). "
    "Nikomu ne soobshchajte etot kod!",
    "22222 - Uzum Bank confirmation code. Payment of 0,00 USD, SHOP, card *1234. "
    "Do not share this code with anyone!",
    "Card *1234 has been added to your profile. If this wasn't you, contact support",
    "PIN code for your card *1234 has been changed",
    "Pozhaluysta, proydite korotkiy opros: https://example.com/s=abc",
    "Кэшбэк до 10% в любимых магазинах! Оформите карту Uzum Bank: https://example.com",
    "Purchase\nОплачивайте покупки картой и получайте кэшбэк до 5 000 UZS",
    "Cashback credited\nУзнайте больше о кэшбэке в приложении",
    "Purchase failed\n2 500 UZS, card *4321, SHOP - please top up your balance",
    "",
    "   ",
])
def test_non_transaction_messages_return_none(text):
    assert parse(text) is None


def test_non_string_returns_none():
    assert parse_uzum_sms(None, RECEIVED_AT) is None
