"""D-069: offline concurrency, durable budget reservations, stop and recovery regressions.
Run: python -m tests.test_parallel_providers. No external network or model calls.
"""
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

os.environ['WFD_DATA_DIR'] = tempfile.mkdtemp(prefix='wfd-parallel-')
for key in ('ANTHROPIC_API_KEY', 'OPENAI_API_KEY', 'EMBEDDING_MODEL', 'TAVILY_API_KEY', 'BRAVE_API_KEY'):
    os.environ.pop(key, None)

def blocked(*args, **kwargs):
    raise AssertionError('External network forbidden')
socket.socket.connect = blocked

from app import coding, db, jobs, research
from app.config import DEFAULT_SETTINGS
from app.server import bootstrap_schema


class Fake:
    supports_schema = False

    def __init__(self, provider, barrier=None, fail=False):
        self.provider = provider
        self.model = 'claude-sonnet-5-5' if provider == 'anthropic' else 'gpt-6.1-sol'
        self.barrier, self.fail, self.calls = barrier, fail, 0
        self.prompts = []

    def generation_settings(self):
        return {'test': True}

    def complete(self, system, user, max_tokens=4000, max_attempts=1):
        self.calls += 1
        self.prompts.append((system, user))
        if self.barrier:
            self.barrier.wait(timeout=5)
        if self.fail:
            raise RuntimeError('adapter broke after sending')
        names = [line.split('### ')[1].split('  (')[0].strip() for line in user.splitlines()
                 if line.startswith('### ')]
        return {'text': json.dumps({'results': [{'variable': name, 'value': '',
                'evidence_status': 'INSUFFICIENT', 'evidence': [], 'rationale': 'No evidence.',
                'missing_evidence': 'More sources needed.'} for name in names]}),
                'input_tokens': 1000, 'output_tokens': 200, 'stop_reason': 'end_turn', 'attempts': 1}


class ParallelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.conn()
        bootstrap_schema()

    def setUp(self):
        db.ex('DELETE FROM cache')
        self.settings = {**DEFAULT_SETTINGS, 'parallel_independent_providers': True}
        sid = coding.active_schema()['id']
        cid = db.insert('cases', {'name': 'Test flood', 'location': 'Texas', 'date_text': '2025',
                        'details': '', 'known_links': '', 'aliases': '', 'schema_version_id': sid,
                        'settings_json': json.dumps(self.settings), 'identity_json': '{}'})
        research.ingest_manual(cid, 'text', {'text': 'Texas residents received no warning during the flood. ' * 30})
        self.case = db.q1('SELECT * FROM cases WHERE id=?', (cid,))
        self.statuses = []

    def run_plan(self, clients, settings=None, cancelled=lambda: False):
        return coding.run_coding_plan(self.case, settings or self.settings,
                 [(c, 'independent') for c in clients], None, lambda *a: None, 100,
                 variables=['COUNTRY', 'CITY_OR_TOWN'], mode='dual_independent',
                 cancelled=cancelled, on_status=lambda *a, **kw: self.statuses.append((a, kw)))

    def test_real_pipeline_overlaps_and_keeps_versions(self):
        barrier = threading.Barrier(2)
        a, b = Fake('anthropic', barrier), Fake('openai', barrier)
        rep = self.run_plan([a, b])
        self.assertEqual(rep['execution'], 'parallel')
        self.assertEqual([a.calls, b.calls], [1, 1])
        self.assertEqual(a.prompts, b.prompts)
        self.assertGreaterEqual(rep['duration_s'], 0)
        runs = db.q('SELECT * FROM runs WHERE case_id=?', (self.case['id'],))
        self.assertEqual(len({r['evidence_snapshot_id'] for r in runs}), 1)
        self.assertEqual(len({r['analysis_spec_id'] for r in runs}), 1)
        self.assertTrue(all(r['independent'] for r in runs))
        again = self.run_plan([Fake('anthropic'), Fake('openai')])
        self.assertEqual(again['cache_hits'], 2)
        self.assertEqual(again['calls'], 0)
        self.assertEqual(db.q1('SELECT COUNT(*) n FROM reviews')['n'], 0)

    def test_default_and_resume_remain_sequential(self):
        self.assertFalse(DEFAULT_SETTINGS['parallel_independent_providers'])
        self.assertEqual(self.run_plan([Fake('anthropic'), Fake('openai')],
                         {**self.settings, 'parallel_independent_providers': False})['execution'], 'sequential')
        self.assertFalse(coding.parallel_plan_enabled(self.settings, [(Fake('openai'), 'independent')]))
        self.assertFalse(coding.parallel_plan_enabled(self.settings,
                         [(Fake('anthropic'), 'primary'), (Fake('openai'), 'reviewer')]))

    def test_provider_failure_keeps_other_result(self):
        rep = self.run_plan([Fake('anthropic', fail=True), Fake('openai')])
        self.assertEqual(rep['failed_calls'], 1)
        rows = db.q('SELECT * FROM suggestions WHERE case_id=?', (self.case['id'],))
        self.assertTrue(any(r['provider'] == 'openai' and r['status'] != 'model_error' for r in rows))
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM model_calls WHERE status='sending'")['n'], 0)

    def test_cancel_before_send(self):
        a, b = Fake('anthropic'), Fake('openai')
        rep = self.run_plan([a, b], cancelled=lambda: True)
        self.assertEqual(a.calls + b.calls, 0)
        self.assertTrue(all(p['stopped'] for p in rep['providers']))

    def test_one_provider_stop_and_resume(self):
        a, b = Fake('anthropic'), Fake('openai')
        with patch.object(coding, 'provider_stop_reason', side_effect=lambda job, prov: 'stop' if prov == 'openai' else None):
            rep = self.run_plan([a, b])
        self.assertEqual([a.calls, b.calls], [1, 0])
        self.assertFalse(rep['providers'][0]['stopped'])
        self.assertTrue(rep['providers'][1]['stopped'])
        resumed = self.run_plan([Fake('openai')])
        self.assertEqual(resumed['execution'], 'sequential')
        self.assertEqual(resumed['calls'], 1)
        self.assertEqual(len(db.q("SELECT * FROM suggestions WHERE case_id=? AND provider='anthropic'",
                                 (self.case['id'],))), 2)

    def test_unexpected_failure_drains_other_worker(self):
        barrier = threading.Barrier(2)
        completed = threading.Event()
        real = coding.run_coding
        def run(*args, **kwargs):
            client = args[2]
            barrier.wait(5)
            if client.provider == 'anthropic':
                raise ValueError('unexpected local error')
            result = real(*args, **kwargs)
            completed.set()
            return result
        with patch.object(coding, 'run_coding', side_effect=run):
            with self.assertRaises(ValueError):
                self.run_plan([Fake('anthropic'), Fake('openai')])
        self.assertTrue(completed.is_set())
        self.assertTrue(any(args == ('anthropic', 'failed') for args, _ in self.statuses))
        self.assertTrue(any(args == ('openai', 'done') for args, _ in self.statuses))

    def test_local_failure_settles_outstanding_reservation(self):
        real = coding.run_coding
        def run(*args, **kwargs):
            client = args[2]
            if client.provider == 'anthropic':
                coding._record_call({'case_id': self.case['id'], 'group_id': kwargs['group_id'],
                    'provider': client.provider, 'model': client.model, 'status': 'sending',
                    'http_attempts': 1, 'cost_usd': .3})
                raise ValueError('local failure after reservation')
            return real(*args, **kwargs)
        with patch.object(coding, 'run_coding', side_effect=run):
            with self.assertRaises(ValueError):
                self.run_plan([Fake('anthropic'), Fake('openai')])
        self.assertEqual(db.q1("SELECT COUNT(*) n FROM model_calls WHERE case_id=? AND status='sending'",
                              (self.case['id'],))['n'], 0)
        self.assertTrue(db.q1("SELECT id FROM usage WHERE case_id=? AND provider='anthropic'",
                              (self.case['id'],)))

    def test_atomic_budget_wait_settle_no_double_count(self):
        limits = coding.CaseLimits(self.case['id'], self.settings, 1.0)
        call = {'case_id': self.case['id'], 'provider': 'anthropic', 'model': 'test'}
        first, _, why = limits.reserve('anthropic', .7, call, 1)
        self.assertIsNone(why)
        ready = threading.Event()
        def reserve_second():
            ready.set()
            return limits.reserve('openai', .7, {**call, 'provider': 'openai'}, 1)
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(reserve_second)
            self.assertTrue(ready.wait(2))
            self.assertAlmostEqual(coding.case_ledger(self.case['id'])['spent_total'], .7)
            self.assertFalse(future.done())
            db.update('model_calls', first, {'status': 'received', 'cost_usd': .2})
            # Before usage is written, the received row still counts.
            self.assertAlmostEqual(coding.case_ledger(self.case['id'])['spent_total'], .2)
            db.insert('usage', {'case_id': self.case['id'], 'kind': 'model', 'provider': 'anthropic',
                              'cost_usd': .2, 'call_id': first})
            second, _, why = future.result(3)
        self.assertIsNone(why)
        self.assertIsNotNone(second)
        self.assertAlmostEqual(coding.case_ledger(self.case['id'])['spent_total'], .9)
        db.update('model_calls', second, {'status': 'error', 'cost_usd': 0})
        blocked_id, _, why = limits.reserve('openai', .9, {**call, 'provider': 'openai'}, 1)
        self.assertIsNone(blocked_id)
        self.assertIn('budget', why)

    def test_attempt_reservations_and_wait_cancellation(self):
        limits = coding.CaseLimits(self.case['id'], {**self.settings, 'max_model_attempts_per_case': 2}, 100)
        call = {'case_id': self.case['id'], 'provider': 'anthropic', 'model': 'test'}
        first, attempts, _ = limits.reserve('anthropic', .1, call, 4)
        self.assertEqual(attempts, 2)
        self.assertEqual(limits.remaining_attempts('openai'), 0)
        result = limits.reserve('openai', .1, call, 3, stop_check=lambda: 'cancelled')
        self.assertEqual(result, (None, 0, 'cancelled'))
        db.update('model_calls', first, {'status': 'error', 'cost_usd': 0, 'http_attempts': 1})
        second, attempts, why = limits.reserve('openai', .1, {**call, 'provider': 'openai'}, 3)
        self.assertIsNone(why)
        self.assertEqual(attempts, 1)
        db.update('model_calls', second, {'status': 'error', 'cost_usd': 0})

    def test_restart_recovers_both_reservations(self):
        call = {'case_id': self.case['id'], 'model': 'test', 'status': 'sending',
                'cost_usd': .3, 'http_attempts': 1, 'batch_no': 1}
        for provider in ('anthropic', 'openai'):
            coding._record_call({**call, 'provider': provider})
        self.assertAlmostEqual(coding.case_ledger(self.case['id'])['spent_total'], .6)
        result = jobs.recover_interrupted()
        self.assertEqual(result['interrupted_calls'], 2)
        self.assertAlmostEqual(coding.case_ledger(self.case['id'])['spent_total'], .6)
        self.assertEqual(jobs.recover_interrupted()['interrupted_calls'], 0)


if __name__ == '__main__':
    unittest.main()
