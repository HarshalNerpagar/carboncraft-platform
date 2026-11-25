import json

from app.services.customer_pilot import SYSTEM_PROMPT, OWNER_POLICY, business_memory


def test_both_brains_never_park_a_buyer_behind_a_pending_item():
    for policy in (SYSTEM_PROMPT, OWNER_POLICY):
        assert 'Nothing pending comes before the advance' in policy and 'gets that line and the QR offer, not agreement' in policy
        assert 'AT THE CLOSE:' in policy and '{{redo_fee}} redo, not a risk warning' in policy
        assert 'still gets one short last line' in policy
        assert 'Routine previews are background sales help' not in policy


def test_refund_fact_leads_with_the_full_refund_and_keeps_cancelling_for_when_asked():
    refunds = json.dumps(business_memory())
    assert 'say it whenever the advance comes up' in refunds and 'said only if they ask about cancelling' in refunds
