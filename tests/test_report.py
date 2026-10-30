import pytest

from teji.report import inr


@pytest.mark.parametrize(
    ("amount", "text"),
    [
        (0, "₹0"),
        (999, "₹999"),
        (1000, "₹1,000"),
        (110758.4, "₹1,10,758"),
        (12345678, "₹1,23,45,678"),
        (-50204, "-₹50,204"),
        (None, "n/a"),
    ],
)
def test_indian_digit_grouping(amount, text):
    assert inr(amount) == text


def test_decimals():
    assert inr(38.003, 2) == "₹38.00"
    assert inr(123456.789, 2) == "₹1,23,456.79"
