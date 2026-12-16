from pathlib import Path
import re

from marketing.sections import secure


def test_payment_marks_are_local_and_labelled():
    section = secure()
    marks = re.findall(r'<img class="pay-logo" src="(/static/payments/[^"]+)" alt="([^"]+)"', section)
    assert [label for _, label in marks] == [
        "Apple Pay", "Google Pay", "Visa", "Mastercard", "American Express", "Discover",
    ]
    for asset, _ in marks:
        assert (Path(__file__).resolve().parents[1] / asset.removeprefix("/")).is_file()
    assert "Secure Checkout With Stripe" in section
    assert 'src="/static/payments/stripe.svg" alt=""' in section
    assert 'src="/static/payments/klarna.svg" alt=""' in section
    assert "appears at checkout when available." in section
