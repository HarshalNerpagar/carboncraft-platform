"""Unit tests for the lost-sale autopsy: masking, extraction shape, output schema validation, report. Stdlib only,
no database, no network, no model calls:

    python3 -m unittest discover -s ops/autopsy -p 'test_*.py' -v
"""
import json
import re
import subprocess
import sys
import unittest
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyst  # noqa: E402
import autopsy  # noqa: E402
import extract  # noqa: E402
from mask import looks_like_address, mask, name_parts  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


class MaskTest(unittest.TestCase):
    def test_customer_name_and_parts(self):
        self.assertEqual(mask('Rohit bhai, Verma ji here', names=['Rohit Verma']), '[NAME] bhai, [NAME] ji here')
        self.assertEqual(mask('ROHIT VERMA', names=['Rohit Verma']), '[NAME]')

    def test_short_and_common_parts_are_not_names(self):
        self.assertEqual(name_parts('Mr Al Gold'), [])
        self.assertEqual(mask('gold card please', names=['Gold King']), 'gold card please')

    def test_name_intros(self):
        self.assertEqual(mask('my name is Suresh Kumar'), 'my name is [NAME]')
        self.assertEqual(mask('mera naam Anil hai'), 'mera naam [NAME]')
        self.assertEqual(mask('Name on card: AMIT SHARMA'), 'Name on card: [NAME]')
        self.assertEqual(mask('what name do you want on the card'), 'what name do you want on the card')

    def test_staff_names(self):
        self.assertEqual(mask('Priya from the team here', staff=['Priya Sharma']), '[STAFF] from the team here')

    def test_payee(self):
        self.assertEqual(mask('The UPI app should show *Asha Devi Rao*. Please check', payees=[]),
                         'The UPI app should show *[PAYEE]*. Please check')
        self.assertEqual(mask('पैसे Asha Devi Rao को जाएंगे', payees=['Asha Devi Rao']), 'पैसे [PAYEE] को जाएंगे')

    def test_contacts(self):
        self.assertEqual(mask('call +91 98765 43210'), 'call [PHONE]')
        self.assertEqual(mask('call 9876543210 now'), 'call [PHONE] now')
        self.assertEqual(mask('mail rohit.v@gmail.com'), 'mail [EMAIL]')
        self.assertEqual(mask('upi rohit123@okaxis done'), 'upi [UPI_ID] done')
        self.assertEqual(mask('pay upi://pay?pa=abc@ybl&pn=X'), 'pay [UPI_LINK]')
        self.assertEqual(mask('see https://carboncraft.in/p?ref=abc'), 'see [LINK carboncraft.in]')
        self.assertEqual(mask('card 4111 1111 1111 1111'), 'card [PHONE]')
        self.assertEqual(mask('ref 1234567'), 'ref [NUMBER]')

    def test_pin_and_address(self):
        self.assertEqual(mask('pin 302017 hai'), 'pin [PIN] hai')
        self.assertTrue(looks_like_address('Flat 4B, Shanti Nagar, near the temple, Jaipur'))
        self.assertTrue(mask('H.No 12, Sector 5, Gurgaon 122001').startswith('[ADDRESS REDACTED'))
        self.assertFalse(looks_like_address('near the end of the month is fine'))

    def test_amounts_and_dates_stay(self):
        text = 'Rs 2,999 or ₹3,999, discount 500, 22 Nov 14:05, 2 cards, order in 3 days'
        self.assertEqual(mask(text), text)


class FakeDb:
    """Answers extract's queries by a keyword in the SQL."""

    def __init__(self, rows):
        self.rows_by_key, self.sql = rows, []

    def rows(self, sql):
        self.sql.append(sql)
        for key, rows in self.rows_by_key.items():
            if key in sql:
                return rows
        return []


CID1, CID2, CID3 = ('11111111-1111-1111-1111-111111111111', '22222222-2222-2222-2222-222222222222',
                    '33333333-3333-3333-3333-333333333333')
CUS1, CUS2, CUS3 = ('aaaaaaaa-1111-1111-1111-111111111111', 'aaaaaaaa-2222-2222-2222-222222222222',
                    'aaaaaaaa-3333-3333-3333-333333333333')


def fake_db():
    return FakeDb({
        "bool_or(kind = 'qr') qr_sent": [
            {'cid': CID1, 'customer_id': CUS1, 'first_at': '2026-11-22T08:00:00.12+00:00', 'quote_sent': True, 'qr_sent': True,
             'design_chosen': False, 'last_quote_paise': 349900, 'paid': False},
            {'cid': CID3, 'customer_id': CUS3, 'first_at': '2026-11-22T09:00:00+00:00', 'quote_sent': True, 'qr_sent': False,
             'design_chosen': True, 'last_quote_paise': 299900, 'paid': True}],
        'select distinct on (cv.id) cv.id cid': [
            {'cid': CID2, 'customer_id': CUS2, 'first_at': '2026-11-22T10:00:00+00:00', 'amt': 1000}],
        'customer_name': [
            {'cid': CID1, 'customer_name': 'Rohit Verma', 'source': 'whatsapp', 'ad_slug': None, 'started_at': '2026-11-21T08:00:00+00:00',
             'brain': 'owner', 'lead': {'intent': 'buying', 'heat': 'hot', 'owner': 'pilot'}, 'other_names': ['Neha Verma']},
            {'cid': CID2, 'customer_name': 'Kiran', 'source': 'instagram', 'ad_slug': 'reel-arrival', 'started_at': '2026-11-22T06:00:00+00:00',
             'brain': 'base', 'lead': None, 'other_names': None}],
        "r.quote->>'total_paise' total_paise": [
            {'cid': CID1, 'at': '2026-11-22T08:00:00+00:00', 'total_paise': '349900', 'pay_now_paise': '100000', 'discount_paise': '0',
             'tier': 'classic', 'custom': 'false', 'service': 'full', 'payment_plan': 'advance', 'quantity': '1'}],
        "then 'direct_qr'": [{'cid': CID1, 'at': '2026-11-22T08:30:00+00:00', 'kind': 'qr'}],
        'coalesce(p.verified_amount, p.amount) amount': [
            {'customer_id': CUS2, 'created_at': '2026-11-22T09:50:00+00:00', 'verified_at': '2026-11-22T10:00:00+00:00',
             'status': 'success', 'payment_type': 'advance', 'amount': '1000.00'}],
        'row_number() over': [
            {'cid': CID1, 'created_at': '2026-11-22T07:59:00+00:00', 'who': 'customer', 'kind': 'text',
             'content': 'Hi I am Rohit, my number 9876543210, wife Neha wants one too'},
            {'cid': CID1, 'created_at': '2026-11-22T08:00:00+00:00', 'who': 'ai', 'kind': 'text', 'content': 'Total is ₹3,499 for full service'},
            {'cid': CID1, 'created_at': '2026-11-22T08:31:00+00:00', 'who': 'customer', 'kind': 'audio', 'content': '/media/x.ogg'},
            {'cid': CID1, 'created_at': '2026-11-22T08:40:00+00:00', 'who': 'agent', 'kind': 'text', 'content': 'Priya here from the team'},
            {'cid': CID1, 'created_at': '2026-11-22T08:41:00+00:00', 'who': 'ai', 'kind': 'text', 'content': 'Rao ji ke account mein jayega'},
            {'cid': CID2, 'created_at': '2026-11-22T09:40:00+00:00', 'who': 'customer', 'kind': 'image', 'content': 'https://x/y.jpg'}],
        'from agents': [{'name': 'Priya Sharma'}],
        'from upi_profiles': [{'name': 'Asha Devi Rao'}],
        'from customer_pilot_lessons': [{'id': 'ac19afe3', 'status': 'live', 'source': 'founder', 'situation': 's', 'lesson': 'l'}],
    })


class ExtractTest(unittest.TestCase):
    def test_bundle_is_masked_and_shaped(self):
        bundle, private, stats = extract.extract(fake_db(), date(2026, 11, 22), limit=30, controls=5, repo='/nonexistent',
                                                 now=datetime(2026, 11, 23, 2, 30, tzinfo=extract.IST))
        self.assertEqual(stats, {'intent_chats': 2, 'paid_intent_chats': 1, 'lost_found': 1, 'lost_picked': 1, 'controls_picked': 1})
        self.assertEqual([c['alias'] for c in bundle['chats']], ['c01', 'c02'])
        self.assertEqual([c['outcome'] for c in bundle['chats']], ['lost', 'paid_control'])
        blob = json.dumps(bundle, ensure_ascii=False)
        for raw in ('Rohit', 'Neha', 'Priya', 'Asha', 'Rao', '9876543210', 'Kiran', CID1, CUS1, CID2):
            self.assertNotIn(raw, blob)
        c1 = bundle['chats'][0]
        self.assertEqual(c1['brain'], 'owner')
        self.assertEqual(c1['last_quote_rupees'], 3499)
        self.assertEqual(c1['quotes'][0]['total_rupees'], 3499)
        self.assertEqual([m['who'] for m in c1['transcript']], ['customer', 'mira', 'customer', 'staff', 'mira'])
        self.assertEqual(c1['transcript'][4]['text'], '[PAYEE] ji ke account mein jayega')
        self.assertEqual(c1['transcript'][0]['text'], 'Hi I am [NAME], my number [PHONE], wife [NAME] wants one too')
        self.assertEqual(c1['transcript'][1]['t'], '22 Nov 13:30')
        self.assertEqual(c1['transcript'][2]['text'], '[voice note]')
        self.assertEqual(c1['transcript'][3]['text'], '[STAFF] here from the team')
        c2 = bundle['chats'][1]
        self.assertEqual(c2['paid_rupees'], 1000)
        self.assertEqual(c2['lead_source'], 'instagram ad:reel-arrival')
        self.assertEqual(c2['transcript'][0]['text'], '[image]')
        self.assertEqual(private['c01']['conversation_id'], CID1)
        self.assertEqual(bundle['existing_lessons'][0]['id'], 'ac19afe3')

    def test_sql_is_read_only_and_ids_are_checked(self):
        db = fake_db()
        extract.extract(db, date(2026, 11, 22), repo='/nonexistent')
        for sql in db.sql:
            self.assertNotRegex(sql.lower(), r'\b(insert|update|delete|alter|drop|truncate|grant)\b')
        self.assertEqual(extract.uuids(["x'; drop table y; --", CID1]), f"array['{CID1}']::uuid[]")

    def test_trim_keeps_head_and_tail(self):
        msgs = [{'t': str(i), 'who': 'customer', 'text': str(i)} for i in range(200)]
        out = extract.trim(msgs)
        self.assertEqual(len(out), extract.MAX_MESSAGES + 1)
        self.assertEqual(out[20]['text'], '[110 messages omitted]')
        self.assertEqual(out[-1]['text'], '199')

    def test_window_is_ist_day(self):
        a, b = extract.window(date(2026, 11, 22))
        self.assertEqual(extract.ts(a), "'2026-11-21 18:30:00+00'")
        self.assertEqual(extract.ts(b), "'2026-11-22 18:30:00+00'")


def good_chat(alias='c01', outcome='lost', **kw):
    lost = outcome == 'lost'
    return {'alias': alias, 'outcome': outcome, 'stage_lost': 'qr' if lost else 'none',
            'primary_cause': 'qr_moment' if lost else 'none', 'secondary_causes': [],
            'evidence': [{'who': 'customer', 'quote': 'is this your personal account?'}],
            'should_have': 'Explain who receives the money and when the order is confirmed.' if lost else '',
            'fix_type': 'lesson' if lost else 'none', 'lesson_hint': 'Say who receives the money.' if lost else '',
            'what_worked': '', 'confidence': 'medium', **kw}


def good_night(**kw):
    return {'summary': 'Two chats died at the payment step.', 'patterns': [
        {'cause': 'qr_moment', 'aliases': ['c01', 'c02'], 'description': 'payee unexplained'}],
        'candidates': [{'situation': 'The customer is about to pay and asks who receives the money',
                        'lesson': 'Say plainly that the founder receives it and when the order is confirmed, because an '
                                  'unexplained personal payee reads as a scam.',
                        'stages': ['close'], 'cause': 'qr_moment', 'case_aliases': ['c01', 'c02'], 'evidence': 'c01, c02 asked',
                        'counterexample': 'A repeat buyer', 'evaluation_scenario': 'Customer: whose account is this?',
                        'coverage_check': 'ac19afe3 is about pictures'}],
        'fact_gaps': [], 'code_issues': [], 'founder_questions': [], **kw}


class SchemaTest(unittest.TestCase):
    def test_schemas_serialise_for_the_cli(self):
        for schema in (analyst.CHAT_SCHEMA, analyst.NIGHT_SCHEMA):
            self.assertEqual(json.loads(json.dumps(schema)), schema)

    def test_valid_chat(self):
        chat = {'alias': 'c01', 'outcome': 'lost'}
        self.assertEqual(analyst.chat_errors(good_chat(), chat), [])
        self.assertEqual(analyst.chat_errors(good_chat('c02', 'paid_control'), {'alias': 'c02', 'outcome': 'paid_control'}), [])

    def test_invalid_chat(self):
        chat = {'alias': 'c01', 'outcome': 'lost'}
        self.assertTrue(analyst.chat_errors(good_chat(primary_cause='bad_cause'), chat))
        self.assertTrue(analyst.chat_errors(good_chat(extra=1), chat))
        self.assertTrue(analyst.chat_errors({k: v for k, v in good_chat().items() if k != 'evidence'}, chat))
        self.assertTrue(analyst.chat_errors(good_chat(evidence=[]), chat))
        self.assertTrue(analyst.chat_errors(good_chat(evidence=[{'who': 'mira', 'quote': 'x' * 201}]), chat))
        self.assertTrue(analyst.chat_errors(good_chat(secondary_causes=['cod', 'cod', 'cod']), chat))
        self.assertTrue(analyst.chat_errors(good_chat(alias='c09'), chat))
        self.assertTrue(analyst.chat_errors(good_chat(primary_cause='none'), chat))
        self.assertTrue(analyst.chat_errors(good_chat(fix_type='code'), chat))  # lesson_hint without a lesson fix
        self.assertTrue(analyst.chat_errors(good_chat('c01', 'paid_control'), chat))

    def test_night_candidate_rules(self):
        diags = [good_chat('c01'), good_chat('c02'), good_chat('c03', 'paid_control')]
        self.assertEqual(analyst.night_errors(good_night(), diags), [])
        one = good_night()
        one['candidates'][0]['case_aliases'] = ['c01', 'c03']  # a control does not count
        self.assertTrue(analyst.night_errors(one, diags))
        unknown = good_night()
        unknown['candidates'][0]['case_aliases'] = ['c01', 'c77']
        self.assertTrue(analyst.night_errors(unknown, diags))
        three = good_night()
        three['candidates'] = three['candidates'] * 3
        self.assertTrue(analyst.night_errors(three, diags))
        failed = [good_chat('c01'), {'alias': 'c02', 'outcome': 'lost', 'error': 'x'}]
        self.assertTrue(analyst.night_errors(good_night(), failed))
        self.assertEqual(analyst.night_errors(good_night(candidates=[]), diags), [])

    def test_lesson_stages_match_the_backend(self):
        src = REPO / 'backend/app/services/customer_pilot_policy.py'
        if not src.exists():
            self.skipTest('backend not in this checkout')
        m = re.search(r"^Stage = Literal\[(.*?)\]", src.read_text(), re.M)
        self.assertEqual(tuple(re.findall(r"'(\w+)'", m.group(1))), analyst.LESSON_STAGES)

    def test_local_duplicate_check(self):
        existing = [{'id': 'x1', 'lesson': 'Say plainly that the founder receives it and when the order is confirmed'}]
        self.assertTrue(analyst.local_candidate_check(good_night()['candidates'][0], existing).startswith('covered_by:x1'))
        self.assertEqual(analyst.local_candidate_check(good_night()['candidates'][0], [{'id': 'y', 'lesson': 'Send pictures early'}]), '')


class FakeRunner:
    def __init__(self, outputs):
        self.outputs, self.calls = list(outputs), []

    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        out = self.outputs.pop(0)
        if isinstance(out, dict):
            return SimpleNamespace(returncode=0, stdout=json.dumps(out), stderr='')
        return out


def cli_result(structured, cost=0.01):
    return {'type': 'result', 'subtype': 'success', 'is_error': False, 'structured_output': structured, 'duration_ms': 900,
            'total_cost_usd': cost, 'modelUsage': {'claude-sonnet-5-5': {'inputTokens': 10, 'outputTokens': 50,
                                                                         'cacheReadInputTokens': 100, 'cacheCreationInputTokens': 0,
                                                                         'costUSD': cost}}}


class AnalystTest(unittest.TestCase):
    def test_command_has_no_tools_and_a_schema(self):
        cmd = analyst.claude_cmd('sonnet', 'p', analyst.CHAT_SCHEMA)
        self.assertEqual(cmd[cmd.index('--tools') + 1], '')
        self.assertIn('--json-schema', cmd)
        self.assertIn('--strict-mcp-config', cmd)
        self.assertEqual(cmd[cmd.index('--model') + 1], 'sonnet')
        self.assertNotIn('--dangerously-skip-permissions', cmd)
        env = analyst.claude_env('tok', '/h')
        self.assertNotIn('ANTHROPIC_API_KEY', env)

    def test_retry_once_then_accept(self):
        chat = {'alias': 'c01', 'outcome': 'lost'}
        runner = FakeRunner([cli_result(good_chat(primary_cause='none')), cli_result(good_chat())])
        d = analyst.diagnose(chat, {}, '/tmp', runner)
        self.assertNotIn('error', d)
        self.assertEqual(len(runner.calls), 2)
        self.assertIn('previous answer was invalid', runner.calls[1][1]['input'])

    def test_two_failures_mark_the_chat(self):
        chat = {'alias': 'c01', 'outcome': 'lost'}
        bad = SimpleNamespace(returncode=1, stdout='not json', stderr='boom')
        d = analyst.diagnose(chat, {}, '/tmp', FakeRunner([bad, bad]))
        self.assertIn('error', d)

    def test_usage_limit_stops_the_night(self):
        limited = SimpleNamespace(returncode=1, stdout=json.dumps({'is_error': True, 'result': 'Claude usage limit reached'}), stderr='')
        bundle = {'date': '2026-11-22', 'chats': [{'alias': 'c01', 'outcome': 'lost', 'brain': 'owner'}], 'existing_lessons': []}
        out = analyst.analyse(bundle, 'tok', '/tmp', workers=1, runner=FakeRunner([limited]))
        self.assertTrue(out['stopped'].startswith('usage limit'))
        self.assertIsNone(out['night'])

    def test_full_night_with_fakes(self):
        bundle = {'date': '2026-11-22', 'existing_lessons': [], 'chats': [
            {'alias': 'c01', 'outcome': 'lost', 'brain': 'owner'}, {'alias': 'c02', 'outcome': 'lost', 'brain': 'base'}]}
        runner = FakeRunner([cli_result(good_chat('c01')), cli_result(good_chat('c02')), cli_result(good_night())])
        out = analyst.analyse(bundle, 'tok', '/tmp', workers=1, runner=runner)
        self.assertEqual(out['stopped'], '')
        self.assertEqual(len(out['night']['candidates']), 1)
        night_input = json.loads(runner.calls[2][1]['input'])
        self.assertEqual(night_input['counts_by_cause_and_brain'], {'qr_moment|owner': 1, 'qr_moment|base': 1})
        self.assertEqual(runner.calls[2][0][runner.calls[2][0].index('--model') + 1], 'opus')


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.bundle = {'date': '2026-11-22', 'window_ist': ['a', 'b'], 'cutoff': 'c', 'existing_lessons': [], 'chats': [
            {'alias': 'c01', 'outcome': 'lost', 'brain': 'owner', 'lead_source': 'whatsapp', 'last_quote_rupees': 3499,
             'events_in_window': {'quote_sent': True, 'qr_sent': True, 'design_chosen': False}},
            {'alias': 'c02', 'outcome': 'lost', 'brain': 'base', 'lead_source': 'instagram', 'last_quote_rupees': 2999,
             'events_in_window': {'quote_sent': True, 'qr_sent': False, 'design_chosen': False}},
            {'alias': 'c03', 'outcome': 'paid_control', 'brain': 'owner', 'lead_source': 'whatsapp', 'paid_rupees': 1000,
             'last_quote_rupees': None, 'events_in_window': {'quote_sent': False, 'qr_sent': False, 'design_chosen': False}}]}
        self.analysis = {'diagnoses': [good_chat('c01', _calls=[{'duration_ms': 1000, 'model_usage': cli_result({})['modelUsage']}]),
                                       good_chat('c02', primary_cause='cod'), good_chat('c03', 'paid_control')],
                         'night': good_night(), 'stopped': ''}
        self.private = {'c01': {'conversation_id': CID1}, 'c02': {'conversation_id': CID2}, 'c03': {'conversation_id': CID3}}

    def test_leak_table(self):
        t = autopsy.leak_table(self.bundle, self.analysis['diagnoses'])
        self.assertEqual(t, {'qr_moment': {'owner': 1, 'base': 0, 'total': 1, 'rupees': 3499},
                             'cod': {'owner': 0, 'base': 1, 'total': 1, 'rupees': 2999}})

    def test_report_and_latest_line(self):
        args = SimpleNamespace(limit=5, controls=5, write_candidates=False)
        stats = {'intent_chats': 3, 'paid_intent_chats': 0, 'lost_found': 2, 'lost_picked': 2, 'controls_picked': 1}
        cands = [dict(good_night()['candidates'][0], backend_ok=True, stored=False)]
        r = autopsy.build_report(date(2026, 11, 22), self.bundle, self.private, stats, self.analysis, cands, args)
        self.assertEqual(r['counts']['rupees_at_stake'], 6498)
        self.assertEqual(r['chats'][0]['conversation'], CID1[:8])
        self.assertNotIn('_calls', json.dumps(r['chats']))
        md = autopsy.render_md(r)
        self.assertIn('| qr_moment | 1 | 0 | 1 | Rs 3,499 |', md)
        self.assertIn('passes the backend checks (not written', md)
        line = autopsy.latest_line(r, '/x.md')
        self.assertIn('2/2 lost chats analysed', line)
        self.assertIn('1 candidate(s), not written', line)
        self.assertNotIn('\n', line)

    def test_candidates_go_through_the_backend_once(self):
        calls = []

        def runner(cmd, **kw):
            calls.append((cmd, kw))
            self.assertIn('PAYLOAD = json.loads(', kw['input'])
            payload = json.loads(json.loads(re.search(r'PAYLOAD = json.loads\((".*")\)', kw['input']).group(1)))
            self.assertFalse(payload['write'])
            self.assertEqual(payload['conversations'], {'c01': CID1, 'c02': CID2})
            return SimpleNamespace(returncode=0, stderr='', stdout='log line\nAUTOPSY_RESULT ' + json.dumps(
                [{'key': 'k0', 'ok': False, 'stored': False, 'reason': 'money_topic'}]))
        out = autopsy.prepare_candidates(date(2026, 11, 22), self.bundle, self.private, self.analysis, False, runner)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0][:5], ['docker', 'exec', '-i', '-w', '/app'])
        self.assertEqual(out[0]['refused'], 'money_topic')
        self.assertNotIn('key', out[0])

    def test_ingest_script_compiles(self):
        compile((Path(autopsy.HERE) / 'ingest_candidates.py').read_text(), 'ingest_candidates.py', 'exec')


if __name__ == '__main__':
    unittest.main()
