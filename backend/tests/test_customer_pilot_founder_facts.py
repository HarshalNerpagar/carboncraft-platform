from app.services.customer_pilot import SYSTEM_PROMPT, OWNER_POLICY
from app.services.customer_pilot_policy import render_reply


def test_founder_fact_slots_render_trusted_amounts():
    assert render_reply("Dummy chip {{dummy_chip}}, shipping ₹{{intl_shipping}}", None) == "Dummy chip ₹300, shipping ₹3,000–₹5,000"
    assert render_reply("Redo {{redo_fee}} {{youtube_channel}}", None) == "Redo ₹500 https://www.youtube.com/@CarbonCraft-in"


def test_both_brains_carry_founder_facts():
    for policy in (SYSTEM_PROMPT, OWNER_POLICY):
        assert "FOUNDER FACTS" in policy and "{{dummy_chip}}" in policy and "{{intl_shipping}}" in policy
        assert "guarantee" in policy and "no written date guarantee" not in policy
