"""Protect the accuracy and placement of the public insurance section."""
import re

from marketing import page


def test_homepage_shows_tlc_black_car_minimums():
    html = page.render()
    match = re.search(r'<section[^>]*id="insurance"[^>]*>(.*?)</section>', html, re.S)
    assert match, 'Homepage must show commercial insurance coverage'
    assert html.count('id="insurance"') == 1
    section = match.group(1)
    for limit in ('$100,000', '$300,000', '$10,000'):
        assert limit in section
    assert 'Personal Injury Protection' in section
    assert 'minimums' in section
    assert 'black cars' in section
    assert '1–7 passengers' in section
    assert 'policy terms' in section
    assert 'https://www.nyc.gov/site/tlc/vehicles/get-a-for-hire-vehicle-license.page' in section
    assert html.index('id="insurance"') < html.index('id="secure"')
