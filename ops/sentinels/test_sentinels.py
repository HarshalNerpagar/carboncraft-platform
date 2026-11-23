"""Unit tests for the sentinel dedupe and threshold logic. Stdlib only, no database, no network:

    python3 -m unittest discover -s ops/sentinels -p 'test_*.py' -v
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402
import probes  # noqa: E402
import sentinels  # noqa: E402
from engine import Result, decide  # noqa: E402

H = 3600
IST = timezone(timedelta(hours=5, minutes=30))


def run_seq(results, *, start=1_800_000_000, step=300, **kw):
    """Feed results through decide every `step` seconds. -> list of actions."""
    st, actions, now = {}, [], start
    for r in results:
        a, st = decide(st, r, now, **kw)
        actions.append(a)
        now += step
    return actions, st


class Dedupe(unittest.TestCase):
    def fire(self, level='x', items=('a',), **kw):
        return Result(True, 'text', level=level, items=list(items), **kw)

    def test_first_fire_pages_then_silent(self):
        actions, st = run_seq([self.fire()] * 5)
        self.assertEqual(actions, ['page', None, None, None, None])
        self.assertTrue(st['firing'])

    def test_text_change_alone_does_not_repage(self):
        r1, r2 = self.fire(), Result(True, 'count went 7 -> 8', level='x', items=['a'])
        actions, _ = run_seq([r1, r2])
        self.assertEqual(actions, ['page', None])

    def test_reminder_after_24h_unchanged(self):
        st = {}
        a, st = decide(st, self.fire(), 0)
        a, st = decide(st, self.fire(), 23 * H)
        self.assertIsNone(a)
        a, st = decide(st, self.fire(), 24 * H)
        self.assertEqual(a, 'repage')
        a, st = decide(st, self.fire(), 25 * H)
        self.assertIsNone(a)

    def test_repage_none_never_reminds(self):
        st = {}
        a, st = decide(st, self.fire(), 0, repage_hours=None)
        a, st = decide(st, self.fire(), 100 * H, repage_hours=None)
        self.assertIsNone(a)

    def test_new_item_inside_24h_is_held_then_paged_when_due(self):
        st = {}
        a, st = decide(st, self.fire(items=['a']), 0)
        a, st = decide(st, self.fire(items=['a', 'b']), 2 * H)
        self.assertEqual(a, 'held')
        self.assertTrue(st['held'])
        a, st = decide(st, self.fire(items=['a', 'b']), 3 * H)
        self.assertIsNone(a)  # still held, no second notice
        a, st = decide(st, self.fire(items=['a', 'b']), 24 * H)
        self.assertEqual(a, 'page')
        self.assertFalse(st['held'])

    def test_items_shrinking_is_silent(self):
        st = {}
        a, st = decide(st, self.fire(items=['a', 'b']), 0)
        a, st = decide(st, self.fire(items=['a']), H)
        self.assertIsNone(a)
        self.assertEqual(st['items'], ['a'])

    def test_escalation_pages_inside_cap(self):
        levels = ('stop_line', 'will_exhaust', 'exhausted')
        st = {}
        a, st = decide(st, self.fire('stop_line', ()), 0, levels=levels)
        a, st = decide(st, self.fire('exhausted', ()), H, levels=levels)
        self.assertEqual(a, 'page')
        a, st = decide(st, self.fire('stop_line', ()), 2 * H, levels=levels)  # de-escalation: held, not paged
        self.assertEqual(a, 'held')

    def test_resolved_needs_two_ok_runs_and_only_after_a_page(self):
        ok = Result(False)
        actions, st = run_seq([self.fire(), ok, ok, ok])
        self.assertEqual(actions, ['page', None, 'resolved', None])
        self.assertFalse(st['firing'])
        actions, _ = run_seq([ok, ok])
        self.assertEqual(actions, [None, None])

    def test_flap_inside_clear_window_does_not_resolve_or_repage(self):
        ok = Result(False)
        actions, _ = run_seq([self.fire(), ok, self.fire(), ok, self.fire()])
        self.assertEqual(actions, ['page', None, None, None, None])

    def test_digest_severity_never_pages(self):
        actions, st = run_seq([self.fire(severity='digest')] * 3 + [Result(False)] * 3)
        self.assertEqual(actions, [None] * 6)
        r = self.fire()
        a, _ = decide({}, r, 0, severity='digest')
        self.assertIsNone(a)

    def test_severity_override_to_page(self):
        a, _ = decide({}, self.fire(severity='page'), 0, severity='digest')
        self.assertEqual(a, 'page')

    def test_fingerprint_is_order_independent(self):
        self.assertEqual(engine.fingerprint('x', ['b', 'a']), engine.fingerprint('x', ['a', 'b']))
        self.assertNotEqual(engine.fingerprint('x', ['a']), engine.fingerprint('y', ['a']))

    def test_probe_error_pages_once_after_streak(self):
        st, actions = {}, []
        for i in range(8):
            a, st = engine.record_error(st, i, 'boom')
            actions.append(a)
        self.assertEqual(actions.count('page'), 1)
        self.assertEqual(actions.index('page'), engine.ERROR_PAGE_AFTER - 1)

    def test_autopsy_line_in_digest_only_when_fresh(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'latest.txt'
            self.assertIsNone(sentinels.autopsy_line(2_000_000_000, path))
            path.write_text('2026-11-22: 5/41 lost chats analysed\n')
            os.utime(path, (2_000_000_000, 2_000_000_000))
            self.assertEqual(sentinels.autopsy_line(2_000_000_000 + 3600, path), 'Lost-sale autopsy 2026-11-22: 5/41 lost chats analysed')
            self.assertIsNone(sentinels.autopsy_line(2_000_000_000 + 37 * 3600, path))
            with mock.patch.object(sentinels, 'AUTOPSY_LATEST', path):
                text = sentinels.digest({'probes': {}}, {}, 2_000_000_000 + 60)
            self.assertTrue(text.endswith('Lost-sale autopsy 2026-11-22: 5/41 lost chats analysed'))
            with mock.patch.object(sentinels, 'AUTOPSY_LATEST', Path(d) / 'missing.txt'):
                self.assertNotIn('autopsy', sentinels.digest({'probes': {}}, {}, 2_000_000_000 + 60))

    def test_due_daily_and_weekly(self):
        before = datetime(2026, 11, 23, 8, 29, tzinfo=IST)
        after = datetime(2026, 11, 23, 8, 31, tzinfo=IST)
        self.assertFalse(engine.due_daily(before, (8, 30), None)[0])
        due, key = engine.due_daily(after, (8, 30), None)
        self.assertTrue(due)
        self.assertFalse(engine.due_daily(after, (8, 30), key)[0])
        mon = datetime(2026, 11, 23, 9, 5, tzinfo=IST)  # a Monday
        due, wk = engine.due_weekly(mon, 0, (9, 0), None)
        self.assertTrue(due)
        self.assertFalse(engine.due_weekly(mon + timedelta(days=1), 0, (9, 0), None)[0])
        self.assertFalse(engine.due_weekly(mon, 0, (9, 0), wk)[0])


class Thresholds(unittest.TestCase):
    NOW = 1_795_000_000

    def test_quota_levels(self):
        reset = self.NOW + 65 * H
        self.assertEqual(probes.quota_eval(87, reset, self.NOW, 0.15, 60)[0], 'stop_line')
        self.assertEqual(probes.quota_eval(87, reset, self.NOW, 0.5, 60)[0], 'will_exhaust')   # 87 + 32 > 100
        self.assertEqual(probes.quota_eval(99.5, reset, self.NOW, 0, 60)[0], 'exhausted')
        self.assertEqual(probes.quota_eval(60, reset, self.NOW, 0.1, 60)[0], '')
        self.assertEqual(probes.quota_eval(80, self.NOW + 40 * H, self.NOW, 0, 60)[0], '')     # < 2 days left
        self.assertEqual(probes.quota_eval(60, reset, self.NOW, 0, 3600)[0], 'stale')
        self.assertEqual(probes.quota_eval(95, self.NOW + 2 * H, self.NOW, 10, 60)[0], '')     # reset first

    def test_slope(self):
        pts = [(0, 60.0), (H, 61.0), (2 * H, 62.0)]
        self.assertAlmostEqual(probes.slope(pts), 1.0)
        self.assertIsNone(probes.slope([(0, 1.0)]))
        self.assertIsNone(probes.slope([(5, 1.0), (5, 2.0)]))

    def series(self, values_by_offset, day):
        return {day - timedelta(days=o): v for o, v in values_by_offset.items()}

    def test_source_drop(self):
        day = date(2026, 11, 22)
        flat = {o: 100 for o in range(1, 40)}
        self.assertIsNone(probes.source_down(self.series({0: 60, **flat}, day), day))
        hit = probes.source_down(self.series({0: 40, **flat}, day), day)
        self.assertEqual(hit[0], 'drop')

    def test_source_small_baseline_is_ignored(self):
        day = date(2026, 11, 22)
        tiny = {o: 6 for o in range(1, 40)}
        self.assertIsNone(probes.source_down(self.series({0: 0, **tiny}, day), day))

    def test_source_dead_like_ig_organic_social(self):
        # measured: 63, 166, 184, 54 sessions on Nov 10-13, then 1, 0, ... 0, 1 (prod website_events)
        day = date(2026, 11, 22)
        burst = {(day - date(2026, 11, d)).days: n for d, n in ((10, 63), (11, 166), (12, 184), (13, 54), (14, 1), (22, 1))}
        hit = probes.source_down(self.series(burst, day), day)
        self.assertEqual(hit[0], 'dead')

    def test_source_weekday_baseline_blocks_weekly_dip(self):
        day = date(2026, 11, 22)  # a Sunday; Sundays are always low for this source
        vals = {o: (20 if o % 7 == 0 else 100) for o in range(1, 40)}
        self.assertIsNone(probes.source_down(self.series({0: 20, **vals}, day), day))

    def test_design_disk_hours(self):
        self.assertTrue(probes.design_eval(3, 5))
        self.assertFalse(probes.design_eval(2, 0))
        self.assertFalse(probes.design_eval(3, 20))
        self.assertEqual(probes.disk_level(84.9), '')
        self.assertEqual(probes.disk_level(86), 'disk_high')
        self.assertEqual(probes.disk_level(93), 'disk_critical')
        self.assertTrue(probes.in_hours(datetime(2026, 11, 23, 9, 0, tzinfo=IST)))
        self.assertFalse(probes.in_hours(datetime(2026, 11, 23, 23, 0, tzinfo=IST)))

    LOG = ['2026-11-23 13:30:40 [info     ] stuck_snapshot                 checked_at=2026-11-23T13:30:40+00:00 '
           'deferral_items_24h=1 intent_unowned={u} inv1_unanswered={a} inv2_no_end=0 recovery_notices_24h=0',
           '13:30:40:   0.30s <- cron:stuck_snapshot_task *']

    def snaps(self, *pairs):
        lines = []
        for u, a in pairs:
            lines += [self.LOG[0].format(u=u, a=a), self.LOG[1]]
        return probes.parse_kv_log(lines)

    def test_stuck_snapshot_parse_and_eval(self):
        s = self.snaps((1, 0), (1, 0), (1, 0))
        self.assertEqual(len(s), 3)  # the arq timing line has no key=value pairs
        self.assertEqual(probes.stuck_eval(s), 'intent_unowned')
        self.assertEqual(probes.stuck_eval(self.snaps((0, 0), (1, 0), (1, 0))), '')
        self.assertEqual(probes.stuck_eval(self.snaps((0, 3), (0, 4), (0, 3))), 'unanswered')
        self.assertEqual(probes.stuck_eval(self.snaps((1, 0))), '')  # not enough history yet
        self.assertEqual(probes.stuck_eval([]), 'snapshot_missing')

    def test_offsite_log_scan(self):
        lines = ['[2026-11-10 12:01:31] [SUCCESS] Offsite sync complete - backups exist on two separate machines']
        lines += [f'[2026-11-23 {h:02d}:02:02] [ERROR] Offsite host is 99% full (limit 85%) - refusing to sync' for h in range(24)] * 3000
        lines += ['[2026-11-23 23:02:02] [ERROR] OFFSITE SYNC FAILED - backups exist ONLY on this VPS']
        with tempfile.NamedTemporaryFile('w', delete=False) as f:
            f.write('\n'.join(lines) + '\n')
        try:
            when, err = probes.last_success_in_log(f.name, chunk=4096)
            self.assertEqual(when, '2026-11-10 12:01:31')
            self.assertIn('99% full', err)
            with open(f.name, 'w') as g:
                g.write('[2026-11-23 10:00:00] [ERROR] nope\n')
            self.assertEqual(probes.last_success_in_log(f.name)[0], None)
        finally:
            os.unlink(f.name)
        self.assertIsNone(probes.last_success_in_log('/nonexistent/log')[0])

    def test_git_blob_sha_matches_git(self):
        self.assertEqual(probes.git_blob_sha(b''), 'e69de29bb2d1d6434b8b29ae775ad8c2e48c5391')


class FakeProbe:
    def __init__(self, id, results, severity='page'):
        self.id, self.results, self.severity = id, list(results), severity
        self.every_min, self.owner, self.runbook, self.levels, self.repage_hours = 5, 'eng', 'do the thing', (), 24

    def run(self, ctx):
        r = self.results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class EndToEnd(unittest.TestCase):
    """run() with fake probes: no telegram config -> file outbox; state persists between runs."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.env = {'SENTINELS_STATE_DIR': self.dir}
        patches = [mock.patch.object(sentinels.engine, 'due_daily', return_value=(False, 'k')),
                   mock.patch.object(sentinels.engine, 'due_weekly', return_value=(False, 'k')),
                   mock.patch.dict(os.environ, {'SENTINELS_ENV_FILE': '/nonexistent'})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def cycle(self, fakes, *extra):
        with mock.patch.object(sentinels.probes_mod, 'PROBES', fakes), mock.patch.object(sentinels, 'load_env', return_value=dict(self.env)):
            sentinels.main(['--once', '--state-dir', self.dir, *extra])

    def outbox(self):
        p = Path(self.dir, 'outbox.log')
        return p.read_text() if p.exists() else ''

    def test_page_dedupe_resolve_via_file_fallback(self):
        fire = Result(True, '7 pickups stuck', level='stuck', items=['a'])
        fake = FakeProbe('pickup_stuck', [fire, fire, Result(False), Result(False)])
        for _ in range(4):
            fake.every_min = 0
            self.cycle([fake])
        out = self.outbox()
        self.assertEqual(out.count('[PAGE] pickup_stuck'), 1)
        self.assertEqual(out.count('[RESOLVED] pickup_stuck'), 1)
        state = json.loads(Path(self.dir, 'state.json').read_text())
        self.assertFalse(state['probes']['pickup_stuck']['firing'])

    def test_dry_run_writes_nothing(self):
        fake = FakeProbe('disk', [Result(True, 'disk 90%', level='disk_high')])
        with mock.patch('sys.stdout') as out:
            self.cycle([fake], '--dry-run')
        self.assertFalse(Path(self.dir, 'state.json').exists())
        self.assertEqual(self.outbox(), '')
        self.assertIn('[PAGE] disk', ''.join(c.args[0] for c in out.write.call_args_list))

    def test_probe_exception_is_contained(self):
        good = FakeProbe('disk', [Result(True, 'disk 90%', level='disk_high')])
        bad = FakeProbe('quota', [RuntimeError('psql down')])
        with mock.patch('sys.stderr'):
            self.cycle([bad, good])
        self.assertIn('[PAGE] disk', self.outbox())
        state = json.loads(Path(self.dir, 'state.json').read_text())
        self.assertEqual(state['probes']['quota']['errors'], 1)

    def test_telegram_failure_falls_back_to_file(self):
        fb = sentinels.FileNotifier(Path(self.dir, 'outbox.log'))
        tg = sentinels.TelegramNotifier('TOKEN', '123', fb)
        with mock.patch('urllib.request.urlopen', side_effect=OSError('no route')), mock.patch('sys.stderr') as err:
            tg.send('hello')
        self.assertIn('[telegram failed] hello', self.outbox())
        self.assertNotIn('TOKEN', ''.join(c.args[0] for c in err.write.call_args_list))

    def test_telegram_thread_id_posts_into_topic(self):
        sent = []

        class Resp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=0):
            sent.append(req.data.decode())
            return Resp()

        fb = sentinels.FileNotifier(Path(self.dir, 'outbox.log'))
        env = {'SENTINELS_TELEGRAM_BOT_TOKEN': 't', 'SENTINELS_TELEGRAM_CHAT_ID': '-100123',
               'SENTINELS_TELEGRAM_THREAD_ID': '42'}
        tg = sentinels.notifier_for(env, 'auto', self.dir)
        self.assertEqual(tg.thread_id, '42')
        with mock.patch('urllib.request.urlopen', side_effect=fake_urlopen):
            tg.send('hello')
            sentinels.TelegramNotifier('t', '-100123', fb).send('general')
        self.assertIn('message_thread_id=42', sent[0])
        self.assertNotIn('message_thread_id', sent[1])

    def test_notifier_selection(self):
        self.assertIsInstance(sentinels.notifier_for({}, 'auto', self.dir), sentinels.FileNotifier)
        env = {'SENTINELS_TELEGRAM_BOT_TOKEN': 't', 'SENTINELS_TELEGRAM_CHAT_ID': '1'}
        self.assertIsInstance(sentinels.notifier_for(env, 'auto', self.dir), sentinels.TelegramNotifier)
        self.assertIsInstance(sentinels.notifier_for(env, 'file', self.dir), sentinels.FileNotifier)
        with mock.patch('sys.stderr'):
            self.assertIsInstance(sentinels.notifier_for({}, 'telegram', self.dir), sentinels.FileNotifier)


if __name__ == '__main__':
    unittest.main()
