"""Offline stdlib tests; these tests do not claim real TC-018 execution."""
import hashlib
import http.server
import json
from pathlib import Path
import struct
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import zlib

import tc018_acceptance as tc


class ScriptedSession:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def request(self, method, path, body=None, content_type=None):
        self.calls.append((method, path))
        return next(self.responses)


def response(status, body=None, raw=None, media='application/json'):
    return status, body, raw if raw is not None else json.dumps(body).encode(), media


def problem(status=403, code='HT-2004', **extra):
    body = {'type': 'https://healthtrace.app/problems/' + ('access-denied' if status == 403 else 'resource-not-found'),
            'title': 'Forbidden' if status == 403 else 'Not Found', 'status': status,
            'detail': '当前操作不被允许' if status == 403 else '资源不存在', 'code': code,
            'traceId': 'a' * 32, 'retryable': False}
    body.update(extra)
    return response(status, body, media='application/problem+json')


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.e = tc.Evidence(self.root, 'a' * 32)

    def read_result(self):
        return json.loads((self.root / 'tc018-result.json').read_text(encoding='utf-8'))

    def test_initial_result_is_explicitly_failed_and_ledger_is_json_safe(self):
        self.assertFalse(self.read_result()['passed'])
        self.assertEqual(json.loads((self.root / 'tc018-owned.json').read_text())['user_ids'], [])

    def test_admin_leak_stops_before_second_user(self):
        owner = ScriptedSession([response(200, {'private': 'secret-response'})])
        admin = ScriptedSession([response(200, {'private': 'secret-response'})])
        other = ScriptedSession([])
        with self.assertRaisesRegex(tc.AcceptanceFailure, '^admin_patient_access_leak$'):
            tc.isolate_read(self.e, owner, admin, other, '/api/v1/reports/9/draft', '/api/v1/reports/{reportId}/draft')
        self.assertEqual(other.calls, [])
        steps = self.read_result()['steps']
        self.assertEqual([x['actual_status'] for x in steps], [200, 200])
        self.assertNotIn('secret-response', json.dumps(steps))

    def test_cross_user_leak_stops_and_evidence_is_sanitized(self):
        owner = ScriptedSession([response(200, {'title': 'synthetic-health-content'})])
        admin = ScriptedSession([problem()])
        other = ScriptedSession([response(200, {'title': 'secret-user-body'})])
        with self.assertRaisesRegex(tc.AcceptanceFailure, '^cross_user_access_leak$'):
            tc.isolate_read(self.e, owner, admin, other, '/api/v1/reports/9/draft', '/api/v1/reports/{reportId}/draft')
        result = json.dumps(self.read_result())
        for secret in ('synthetic-health-content', 'secret-admin-body', 'secret-user-body', '/reports/9/'):
            self.assertNotIn(secret, result)
        self.assertEqual(self.read_result()['steps'][-1]['status'], 'failed')

    def test_denials_reject_extra_business_fields_and_stop(self):
        for status, actor, leak_code in ((403, 'admin', 'admin_patient_access_leak'),
                                          (404, 'second_user', 'cross_user_access_leak')):
            with self.subTest(status=status):
                owner = ScriptedSession([response(200, {})])
                admin = ScriptedSession([problem(patientName='secret-health')] if status == 403 else [problem()])
                other = ScriptedSession([] if status == 403 else [problem(404, 'HT-3001', patientName='secret-health')])
                with self.assertRaisesRegex(tc.AcceptanceFailure, '^' + leak_code + '$'):
                    tc.isolate_read(self.e, owner, admin, other, '/api/v1/reports/9/draft', '/api/v1/reports/{reportId}/draft')
                self.assertEqual(len(other.calls), 0 if status == 403 else 1)
                serialized = json.dumps(self.read_result())
                self.assertNotIn('patientName', serialized)
                self.assertNotIn('secret-health', serialized)
                self.assertEqual(self.read_result()['steps'][-1]['actor'], actor)

    def test_denial_rejects_sensitive_detail_wrong_media_and_nested_values(self):
        for candidate in (problem(detail='secret-health'), problem(title={'health': 'secret'}),
                          problem(fieldErrors=[{'patient': 'secret'}]), problem(instance='/secret-health'),
                          response(403, problem()[1], media='application/json')):
            with self.subTest(candidate=candidate):
                with self.assertRaisesRegex(tc.AcceptanceFailure, '^admin_patient_access_leak$'):
                    self.e.check(ScriptedSession([candidate]), 'admin', 'GET', '/api/v1/reports/9/draft',
                                 '/api/v1/reports/{reportId}/draft', 403, error_code='HT-2004', leak_code='admin_patient_access_leak')
                self.assertNotIn('secret-health', json.dumps(self.read_result()))

    def test_strict_valid_denials_allow_only_safe_problem_contract(self):
        for status, code in ((403, 'HT-2004'), (404, 'HT-3001')):
            candidate = problem(status, code)
            self.assertTrue(tc.denial_contract(candidate[1], candidate[3], status, code))
            self.e.check(ScriptedSession([candidate]), 'reader', 'GET', '/api/v1/reports/9/draft',
                         '/api/v1/reports/{reportId}/draft', status, error_code=code)

    def test_wrong_error_code_is_not_a_success(self):
        admin = ScriptedSession([response(403, {'code': 'HT-2005'})])
        with self.assertRaisesRegex(tc.AcceptanceFailure, '^admin_patient_access_leak$'):
            self.e.check(admin, 'admin', 'GET', '/api/v1/patient-profiles/5', '/api/v1/patient-profiles/{profileId}',
                         403, error_code='HT-2004', leak_code='admin_patient_access_leak')

    def test_content_assertions_persist_boolean_not_response(self):
        secret = 'credentials-cookies-tokens-raw-health'
        session = ScriptedSession([response(200, {'unexpected': secret})])
        with self.assertRaisesRegex(tc.AcceptanceFailure, '^content_assertion_failed$'):
            self.e.check(session, 'owner', 'GET', '/api/v1/reports/7/draft', '/api/v1/reports/{reportId}/draft',
                         assertion=lambda p, *_: p['nonexistent'])
        value = self.read_result()
        self.assertFalse(value['steps'][0]['content_assertions'][0]['passed'])
        self.assertNotIn(secret, json.dumps(value))

    def test_invitation_ledger_saved_before_contract_assertion_failure(self):
        # A short token violates the contract, but its exact ID+digest MUST remain cleanable.
        session = ScriptedSession([response(201, {'id': 77, 'plainToken': 'short'})])
        with self.assertRaises(tc.AcceptanceFailure):
            tc.invitation(self.e, session, Mock())
        owned = json.loads((self.root / 'tc018-owned.json').read_text())
        self.assertEqual(owned['invitation_codes'], [{'id': 77, 'code_digest': hashlib.sha256(b'short').hexdigest()}])
        self.assertNotIn('short', json.dumps(owned))

    def test_execute_stops_before_fixture_creation_on_admin_leak_and_saves_finally(self):
        db = Mock()
        def query(sql):
            if sql == 'SELECT run_id FROM dev_reset_fixture':
                return ['a' * 32]
            if sql == 'SELECT status,role FROM account WHERE id=202':
                return ['ACTIVE\tUSER']
            raise AssertionError('unexpected SQL')
        db.query.side_effect = query
        admin = ScriptedSession([response(200, {'secret': 'never-persist-this'})])
        owner = ScriptedSession([response(200, {'id': 303}), response(200, {'id': 303})])
        other = ScriptedSession([])
        with patch.object(tc, 'Session', side_effect=[admin, owner, other]), patch.object(tc, 'login', side_effect=[201, 202, 202]):
            with self.assertRaisesRegex(tc.AcceptanceFailure, '^admin_patient_access_leak$'):
                tc.execute('http://127.0.0.1:9000', db, 'a' * 32, 'admin-secret', 'admin-password',
                           'user-secret', 'user-password', self.root)
        value = self.read_result()
        self.assertFalse(value['passed'])
        self.assertEqual(value['failure_code'], 'admin_patient_access_leak')
        self.assertIn('finished_at', value)
        self.assertEqual(value['ownership']['resource_ids']['reports'], [])
        self.assertEqual(other.calls, [])
        for secret in ('never-persist-this', 'admin-secret', 'admin-password', 'user-secret', 'user-password'):
            self.assertNotIn(secret, json.dumps(value))
        self.assertFalse(any('INSERT' in c.args[0] or 'UPDATE' in c.args[0] for c in db.query.call_args_list))

    def test_arbitrary_exceptions_do_not_leak_messages(self):
        db = Mock()
        db.query.side_effect = RuntimeError('password=secret raw-response')
        with self.assertRaisesRegex(tc.AcceptanceFailure, '^tc018_internal_failure$'):
            tc.execute('http://127.0.0.1:9000', db, 'a' * 32, '', '', '', '', self.root)
        self.assertNotIn('password=secret', json.dumps(self.read_result()))

    def test_full_state_hash_detects_noncount_mutations(self):
        db = Mock()
        db.query.side_effect = [['1\tdigest\tunused'], ['1\tdigest\tused']]
        self.assertNotEqual(tc.state_hash(db, 'invitation'), tc.state_hash(db, 'invitation'))
        with self.assertRaises(tc.AcceptanceFailure):
            tc.state_hash(db, 'account')

    def test_loopback_only_and_redirects_denied(self):
        for api in ('http://example.com:80', 'http://localhost:80', 'http://127.0.0.1',
                    'https://127.0.0.1:80', 'http://name:pass@127.0.0.1:80', 'http://127.0.0.1:80/api'):
            with self.subTest(api=api), self.assertRaises(tc.AcceptanceFailure):
                tc.Session(api)
        self.assertIsNone(tc.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://example.com'))

    def test_png_is_valid_and_multipart_contains_both_binary_parts(self):
        image = tc.png('one')
        self.assertTrue(image.startswith(b'\x89PNG\r\n\x1a\n'))
        self.assertNotEqual(image, tc.png('two'))
        offset = 8
        decoded = None
        while offset < len(image):
            size = struct.unpack('!I', image[offset:offset + 4])[0]
            kind, data = image[offset + 4:offset + 8], image[offset + 8:offset + 8 + size]
            crc = struct.unpack('!I', image[offset + 8 + size:offset + 12 + size])[0]
            self.assertEqual(crc, zlib.crc32(kind + data) & 0xffffffff)
            if kind == b'IDAT':
                decoded = zlib.decompress(data)
            offset += size + 12
        self.assertEqual(len(decoded), 14)
        payload, media = tc.multipart(image)
        self.assertEqual(payload.count(image), 2)
        self.assertIn(b'name="original"', payload)
        self.assertIn(b'name="preview"', payload)
        self.assertTrue(media.startswith('multipart/form-data; boundary='))

    def test_real_urllib_distinct_cookie_jars_csrf_and_problem_json(self):
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == '/api/v1/csrf-token':
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Set-Cookie', 'owned=csrf; Path=/')
                    self.end_headers()
                    self.wfile.write(b'{"headerName":"X-CSRF-TOKEN","token":"not-in-evidence"}')
                else:
                    self.send_response(403)
                    self.send_header('Content-Type', 'application/problem+json')
                    self.end_headers()
                    self.wfile.write(b'{"code":"HT-2004","detail":"secret"}')

            def do_POST(self):
                good = self.headers.get('X-CSRF-TOKEN') == 'not-in-evidence' and self.headers.get('Cookie') == 'owned=csrf'
                self.send_response(200 if good else 400)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(b'{}')
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            api = 'http://127.0.0.1:' + str(server.server_port)
            first, second = tc.Session(api), tc.Session(api)
            self.assertIsNot(first.cookies, second.cookies)
            self.assertEqual(first.request('POST', '/api/v1/probe', {})[0], 200)
            self.assertEqual(len(list(first.cookies)), 1)
            self.assertEqual(len(list(second.cookies)), 0)
            status, parsed, _, media = first.request('GET', '/api/v1/forbidden')
            self.assertEqual((status, parsed['code'], media), (403, 'HT-2004', 'application/problem+json'))
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=5)


if __name__ == '__main__':
    unittest.main()
