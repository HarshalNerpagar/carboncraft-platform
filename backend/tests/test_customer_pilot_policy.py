"""Run with unittest: pure policy tests deliberately avoid app startup imports."""
import importlib.util
from dataclasses import replace
from pathlib import Path
import sys
import unittest

from pydantic import ValidationError


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_path = Path(__file__).resolve().parents[1] / "app/services/customer_pilot_policy.py"
_spec = importlib.util.spec_from_file_location("pilot_policy_under_test", _path)
policy = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = policy
_spec.loader.exec_module(policy)


def spec(**changes):
    values = dict(tier="classic", service="self", custom=False, pickup=False,
                  discount=0, payment_plan="advance")
    return policy.QuoteSpec(**(values | changes))


def proposal(**changes):
    values = dict(reply="Haan, aapka design dekh kar sahi option bata sakte hain.",
                  memory_summary="Customer prefers Roman-script Hinglish.", quote=None,
                  design_ids=[], design_request=None, lead=None, resource_ids=[], button_ids=[], tasks=[], request_human=False, payment_offer=False, shipping_address=None)
    return policy.PilotProposal(**(values | changes))


class QuotePolicyTests(unittest.TestCase):
    def test_nested_response_schema_is_strict_and_typed(self):
        def walk(node):
            if isinstance(node, dict):
                if node.get("type") == "object":
                    self.assertEqual(set(node.get("required", [])), set(node.get("properties", {})))
                    self.assertIs(node.get("additionalProperties"), False)
                if "const" in node:
                    self.assertIn("type", node)
                for value in node.values(): walk(value)
            elif isinstance(node, list):
                for value in node: walk(value)
        walk(policy.PilotProposal.model_json_schema())

    def test_price_answers_do_not_require_checkout_choices(self):
        rendered = policy.render_reply("*DIY*: {{custom_self}}\n*Full service*: {{custom_full}}\nPickup optional: {{pickup_fee}}", None)
        self.assertIn("₹3,999", rendered)
        self.assertIn("₹4,499", rendered)
        self.assertIn("₹400", rendered)
        self.assertNotIn("{{", rendered)

    def test_unrequested_quote_is_not_appended_to_reply(self):
        self.assertEqual(policy.render_reply("UPI is supported.", policy.compute_quote(spec())), "UPI is supported.")

    def test_inline_advance_breakdown_and_approved_link(self):
        q = policy.compute_quote(spec(service="full", custom=True, pickup=True))
        body = policy.render_reply("Advance *{{quote_upfront}}*, balance *{{quote_balance}}*, total *{{quote_total}}*.", q)
        self.assertEqual(body, "Advance *₹1,400*, balance *₹3,499*, total *₹4,899*.")
        self.assertNotIn("TEST QUOTE", body)
        self.assertEqual(policy.render_reply("{{transfer_guide}}", None), policy.LINK_SLOTS["transfer_guide"])

    def test_unknown_or_uncalculated_price_slots_fail_closed(self):
        for body in ["{{offer_price}}", "{{quote_total}}", "{{classic_full}"]:
            with self.assertRaises(ValueError):
                policy.render_reply(body, None)

    def test_tone_does_not_block_but_resources_remain_trusted(self):
        for body in ["Bhai ye dekho", "Hey bro", "भाई देखो"]:
            self.assertEqual(policy.validate_reply_text(body), body)
        for fields in [{"resource_ids": ["arbitrary_video"]}, {"button_ids": ["pay_now"]}]:
            with self.assertRaises(ValidationError):
                proposal(**fields)

    def test_classic_discretionary_floors_and_pickup_separation(self):
        diy = policy.compute_quote(spec(discount=500))
        full = policy.compute_quote(spec(service="full", pickup=True, discount=500))
        self.assertEqual((diy.card_total_paise, diy.pay_now_paise, diy.balance_paise),
                         (249900, 100000, 149900))
        self.assertEqual((full.card_total_paise, full.pickup_fee_paise, full.total_paise),
                         (299900, 40000, 339900))
        self.assertEqual((full.pay_now_paise, full.balance_paise), (140000, 199900))

    def test_custom_full_price_and_full_payment(self):
        quote = policy.compute_quote(spec(service="full", custom=True, pickup=True,
                                          discount=500, payment_plan="full"))
        self.assertEqual((quote.card_total_paise, quote.total_paise), (399900, 439900))
        self.assertEqual((quote.pay_now_paise, quote.balance_paise), (439900, 0))

    def test_cod_matches_storefront_whole_rupee_rounding(self):
        quote = policy.compute_quote(spec(payment_plan="cod"))
        self.assertEqual((quote.balance_paise, quote.cod_surcharge_paise, quote.total_paise),
                         (239900, 40000, 339900))
        pickup = policy.compute_quote(spec(service="full", pickup=True, payment_plan="cod"))
        no_pickup = policy.compute_quote(spec(service="full", payment_plan="cod"))
        self.assertEqual(pickup.cod_surcharge_paise, no_pickup.cod_surcharge_paise)
        self.assertEqual(pickup.total_paise - no_pickup.total_paise, 40000)
        self.assertEqual(pickup.pay_now_paise - no_pickup.pay_now_paise, 40000)

    def test_tapnpay_uses_its_own_deposit(self):
        quote = policy.compute_quote(spec(tier="tapnpay", service="full", pickup=True))
        self.assertEqual((quote.total_paise, quote.pay_now_paise, quote.balance_paise),
                         (739900, 240000, 499900))

    def test_invalid_combinations_do_not_silently_change_customer_choice(self):
        for values in [dict(tier="tapnpay"), dict(tier="tapnpay", service="full", custom=True, discount=1),
                       dict(tier="tapnpay", service="self", custom=True),
                       dict(tier="tapnpay", service="full", discount=1), dict(pickup=True),
                       dict(discount=-1), dict(discount=501), dict(discount="500"),
                       dict(discount=True), dict(discount=10.5), dict(custom="false"),
                       dict(quantity=2), dict(currency="AED")]:
            with self.subTest(values=values), self.assertRaises(ValidationError):
                spec(**values)

    def test_every_supported_quote_reconciles(self):
        for tier, service, custom in [("classic", "self", False), ("classic", "self", True),
                                      ("classic", "full", False), ("classic", "full", True),
                                      ("tapnpay", "full", False), ("tapnpay", "full", True)]:
            for plan in ["advance", "cod", "full"]:
                for discount in ([0] if tier == "tapnpay" else [0, 1, 499, 500]):
                    for pickup in ([False, True] if service == "full" else [False]):
                        q = policy.compute_quote(spec(tier=tier, service=service, custom=custom,
                                                      payment_plan=plan, discount=discount, pickup=pickup))
                        self.assertEqual(q.total_paise, q.pay_now_paise + q.balance_paise)
                        self.assertEqual(q.total_paise, q.card_total_paise + q.pickup_fee_paise + q.cod_surcharge_paise)
                        self.assertTrue(all(isinstance(v, int) for k, v in vars(q).items() if k.endswith("_paise")))

    def test_revalidate_mutation_and_reject_forged_breakdown(self):
        chosen = spec()
        chosen.discount = 99999
        with self.assertRaises(ValidationError):
            policy.compute_quote(chosen)
        quote = policy.compute_quote(spec())
        with self.assertRaises(ValueError):
            policy.format_quote(replace(quote, total_paise=1))

    def test_quote_explicit_simulation_and_shipping(self):
        text = policy.format_quote(policy.compute_quote(spec(service="full", discount=500)))
        self.assertIn("₹2,999", text)
        self.assertIn("courier's fee is separate", text)
        self.assertIn("Simulation only", text)
        self.assertIn("Finished-card return shipping: free", text)


class ProposalPolicyTests(unittest.TestCase):
    def test_card_website_lettering_is_design_content(self):
        request = policy.DesignRequest(brief='Keep ICICI bank branding and print www.icicibank.com on the custom back. Use SECURITY CODE placeholders.', finish_id='CC-BLANK-01')
        self.assertIn('www.icicibank.com', request.brief)

    def test_website_lettering_does_not_allow_real_card_credentials(self):
        for sensitive in ['CVV 123', 'card number 4242 4242 4242 4242']:
            with self.assertRaises(ValidationError):
                policy.DesignRequest(brief='Print www.icicibank.com and ' + sensitive, finish_id='CC-BLANK-01')

    def test_model_currency_prefix_and_markdown_keep_trusted_amount(self):
        quote = policy.compute_quote(spec(discount=500))
        text = policy.render_reply("₹{{quote_discount}} discount. Total **{{quote_total}}**.", quote)
        self.assertEqual(text, "₹500 discount. Total *₹2,499*.")

    def test_schema_has_only_required_closed_contracts(self):
        schema = policy.PilotProposal.model_json_schema()
        for item in [schema, *schema["$defs"].values()]:
            if item.get("type") == "object":
                self.assertIs(item["additionalProperties"], False)
                self.assertEqual(set(item["required"]), set(item["properties"]))

    def test_valid_json_and_hinglish(self):
        p = proposal(quote=spec(), design_ids=["a-design_12"], tasks=[dict(
            kind="design_review", title="Check custom engraving", summary="Customer requests a fine-line design.")])
        self.assertEqual(policy.PilotProposal.model_validate_json(p.model_dump_json()), p)

    def test_no_arbitrary_tools_or_unbounded_actions(self):
        for values in [dict(tool="exec"), dict(request_human="false"), dict(reply=" "),
                       dict(design_ids=["a"] * 4), dict(design_ids=["a", "a"]),
                       dict(design_ids=["../../secrets"]), dict(reply="x" * 1601),
                       dict(tasks=[dict(kind="refund", title="Refund", summary="Issue cash")]),
                       dict(tasks=[dict(kind="callback", title="Call", summary="Call requested")] * 4)]:
            with self.subTest(values=values), self.assertRaises(ValidationError):
                proposal(**values)

    def test_no_model_links_or_money_literals(self):
        for reply in ["Pay https://evil.test", "Cost ₹2999", "Rs. 2999",
                      "INR 2,999", "Send 2999 rupees", "www.example.xyz", "Pay example.xyz"]:
            with self.subTest(reply=reply), self.assertRaises(ValidationError):
                proposal(reply=reply)

    def test_exact_approved_links_render_without_a_format_failure(self):
        for url in ['carboncraft.in', 'https://carboncraft.in', 'http://carboncraft.in/',
                    'www.carboncraft.in', 'https://CARBONCRAFT.IN/', '{{website}}']:
            self.assertEqual(policy.render_reply('Website: ' + url, None), 'Website: https://carboncraft.in')
        for key, url in policy.LINK_SLOTS.items():
            self.assertEqual(policy.render_reply(url, None), url)
            self.assertEqual(policy.render_reply('{{' + key + '}}', None), url)
        self.assertEqual(policy.render_reply('Visit *carboncraft.in*.', None), 'Visit *https://carboncraft.in*.')

    def test_public_link_matching_does_not_trust_domain_prefixes(self):
        for url in ['https://carboncraft.in.evil.test', 'carboncraft.in@evil.test',
                    'https://carboncraft.in/checkout?amount=1', 'https://carboncraft.in?next=evil.test',
                    'https://carboncraft.in/#evil', 'https://carboncraft.in:9000',
                    'https://evil.test/carboncraft.in', 'https://carboncraft.in\\@evil.test',
                    'https://carboncraft.in/%2f%2fevil.test', 'https://carboncraft.in/unknown',
                    'https://carboncraft.in@evil.test', 'https://carboncraft.in:invalid']:
            with self.subTest(url=url), self.assertRaises(ValidationError):
                proposal(reply='Visit ' + url)

    def test_sensitive_reply_rejected_but_internal_metadata_minimised(self):
        for secret in ["4111 1111 1111 1111", "4111-1111-1111-1111", "cvv: 123", "PIN 1234", "OTP is 123456", "password: hello-secret"]:
            with self.subTest(secret=secret):
                with self.assertRaises(ValidationError):
                    proposal(reply=secret)
                value = proposal(memory_summary=secret, tasks=[dict(kind="other", title="Review", summary=secret)],
                    lead=dict(heat="hot", intent="buying", goal=secret, reason=secret, next_action=secret))
                for text in [value.memory_summary, value.tasks[0].summary, value.lead.goal, value.lead.reason, value.lead.next_action]:
                    self.assertNotEqual(text, secret)
                    self.assertIn("[REDACTED", text)

    def test_input_redaction_without_interpreting_payment_as_verified(self):
        text = policy.redact_sensitive_text("Paid 2999; card 4111\u200b1111\u200b1111\u200b1111 and PIN: 1234")
        self.assertEqual(text, "Paid 2999; card [REDACTED_CARD_NUMBER] and [REDACTED_SECRET]")
        self.assertEqual(policy.redact_sensitive_text("Paid ₹2,999, please check."), "Paid ₹2,999, please check.")

    def test_safety_guidance_without_values_is_allowed(self):
        text = "Please never share your PIN or CVV in chat."
        self.assertEqual(proposal(reply=text).reply, text)


if __name__ == "__main__":
    unittest.main()


def test_conversational_address_is_style_guidance_not_execution_failure():
    from app.services.customer_pilot_policy import validate_reply_text
    for value in ['Ji bhai, aapki photo mil gayi.', 'The customer said bro; draft a polite reply.', 'भाई, अपनी चिप की फोटो भेजिए।']:
        assert validate_reply_text(value) == value


def test_explicit_postal_pin_does_not_block_a_reply_but_bank_pin_stays_private():
    for text in ['Delivery PIN code: 522237', 'shipping PIN 522237', 'Postal PIN: 110001', 'courier address PIN code 400001']:
        assert proposal(reply=text, memory_summary=text).reply == text
    for text in ['PIN 522237', 'Card PIN code 522237', 'OTP 522237', 'Delivery PIN 1234', 'Delivery PIN code 522237; CVV 123']:
        with __import__('pytest').raises(ValidationError):
            proposal(reply=text)
