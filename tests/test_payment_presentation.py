"""Regression checks for Celeste's payment and cancellation presentation."""
from marketing import sections, page
import landing_pages

def test_payment_copy_and_logos():
    html = sections.secure()
    assert "Your quote is your receipt." in html
    assert "industry-standard encryption" in html
    assert "installments with Klarna" in html
    assert 'data-policy="title"' in html and 'data-policy="summary"' in html
    for asset in ("visa.svg", "mastercard.svg", "amex.svg", "discover.jpg",
                  "apple-pay.svg", "google-pay.svg", "klarna.svg", "stripe.svg"):
        assert html.count(asset) == 1
    assert "never receives" not in html

def test_payment_styles_on_pages_using_section():
    for html in (page.render(), page.render_landing(landing_pages.PAGES[0])):
        assert 'id="secure"' in html
        assert ".payment-marks{" in html
        assert 'class="payment-trust"' in html
