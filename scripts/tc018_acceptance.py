#!/usr/bin/env python3
"""TC-018 real HTTP acceptance for the runner's NEW, isolated synthetic DB only.

No application policy changes, OCR submission, mail, .env reads or shared services.
``db`` implements the runner's Mysql.query(sql) -> list[str] protocol. Exceptions
carry stable codes only; raw HTTP bodies and credentials never enter evidence.
"""
import hashlib
import http.cookiejar
import ipaddress
import json
from pathlib import Path
import re
import secrets
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib


class AcceptanceFailure(RuntimeError):
    """A deliberately non-sensitive, machine-readable failure."""


def require(condition, code):
    if not condition:
        raise AcceptanceFailure(code)


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def stamp():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never follow redirects (including storage links) outside the owned API.
        return None


class Session:
    def __init__(self, api):
        url = urllib.parse.urlsplit(api)
        try:
            loopback = ipaddress.ip_address(url.hostname or '').is_loopback
        except ValueError:
            loopback = False
        require(url.scheme == 'http' and loopback and url.port is not None and
                not url.username and not url.password and url.path in ('', '/') and
                not url.query and not url.fragment, 'loopback_api_required')
        self.api = api.rstrip('/')
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                        urllib.request.HTTPCookieProcessor(self.cookies), NoRedirect())
        self.csrf = None

    def request(self, method, path, body=None, content_type=None):
        require(path.startswith('/api/v1/') and not path.startswith('//'), 'owned_api_path_required')
        headers = {}
        data = body
        if body is not None and not isinstance(body, bytes):
            data = json.dumps(body).encode('utf-8')
            content_type = 'application/json'
        if content_type:
            headers['Content-Type'] = content_type
        if method not in ('GET', 'HEAD'):
            if self.csrf is None:
                status, token, _, _ = self.request('GET', '/api/v1/csrf-token')
                require(status == 200 and isinstance(token, dict) and
                        token.get('headerName') == 'X-CSRF-TOKEN' and isinstance(token.get('token'), str),
                        'csrf_token_contract_failed')
                self.csrf = token
            headers[self.csrf['headerName']] = self.csrf['token']
        req = urllib.request.Request(self.api + path, data=data, headers=headers, method=method)
        try:
            response = self.opener.open(req, timeout=20)
        except urllib.error.HTTPError as error:
            response = error
        except Exception:
            raise AcceptanceFailure('http_transport_failed') from None
        with response:
            require(response.headers.get('Location') is None, 'http_location_forbidden')
            raw = response.read(4 * 1024 * 1024 + 1)
            require(len(raw) <= 4 * 1024 * 1024, 'http_response_too_large')
            media = response.headers.get('Content-Type', '').split(';')[0]
            parsed = None
            if media in ('application/json', 'application/problem+json'):
                try:
                    parsed = json.loads(raw)
                except (ValueError, UnicodeError):
                    raise AcceptanceFailure('json_response_invalid') from None
            return response.code, parsed, raw, media


def denial_contract(value, media, status, code):
    """Strict ProblemDetail envelope; reject extra health/business fields, never log them."""
    required = {'type', 'title', 'status', 'detail', 'code', 'traceId', 'retryable'}
    allowed = required | {'instance', 'fieldErrors'}
    if (media != 'application/problem+json' or not isinstance(value, dict) or
            not required <= value.keys() or not value.keys() <= allowed or
            type(value['status']) is not int or value['status'] != status or
            value['code'] != code or type(value['retryable']) is not bool):
        return False
    if not all(isinstance(value[key], str) for key in ('type', 'title', 'detail', 'code', 'traceId')):
        return False
    if 'instance' in value and not isinstance(value['instance'], str):
        return False
    expected = {
        (403, 'HT-2004'): ('access-denied', 'Forbidden', {'当前操作不被允许'}),
        (404, 'HT-3001'): ('profile-not-found', 'Not Found', {'档案不存在'}),
    }.get((status, code))
    if expected is None:
        return False
    suffix, title, details = expected
    types = {'https://healthtrace.app/problems/' + suffix}
    if status == 404:
        types |= {'https://healthtrace.app/problems/resource-not-found',
                  'https://healthtrace.app/problems/temp-metric-not-found'}
        details |= {'资源不存在', '临时指标不存在'}
    if value['type'] not in types or value['title'] != title or value['detail'] not in details or value['retryable']:
        return False
    if re.fullmatch(r'[a-f0-9]{32}', value['traceId']) is None:
        return False
    # 403/404 ownership denials are not validation errors; no nested field values are allowed.
    return 'fieldErrors' not in value or value['fieldErrors'] == []


class Evidence:
    def __init__(self, root, rid):
        self.root = Path(root)
        self.value = {'schema_version': 1, 'case': 'TC-018', 'rid': rid, 'passed': False,
                      'executor': 'lead', 'started_at': stamp(), 'steps': [],
                      'scope': 'synthetic isolated real HTTP; no OCR provider or mail execution',
                      'fixture_notes': ['Browser-created existing owner profile; exact /accounts/me IDs only.',
                                        'SQL SUCCEEDED OCR metadata and DRAFT observation are controlled fixtures, not OCR recognition acceptance.',
                                        'Two FORMAL reports use real manual-entry and confirmation APIs for nonempty trends.']}
        self.owned = {'schema_version': 1, 'rid': rid, 'invitation_codes': [], 'user_ids': [],
                      'resource_ids': {'reports': [], 'profiles': []}}
        self.save()
        self.save_owned()

    def save(self):
        atomic_json(self.root / 'tc018-result.json', self.value)

    def save_owned(self):
        atomic_json(self.root / 'tc018-owned.json', self.owned)
        self.value['ownership'] = self.owned

    def check(self, session, actor, method, path, template, expected=200, body=None,
              assertion=None, assertion_name='response_contract', error_code=None,
              leak_code=None, content_type=None, on_response=None):
        step = {'actor': actor, 'method': method, 'path_template': template,
                'expected_status': expected, 'started_at': stamp(), 'status': 'running',
                'content_assertions': [], 'side_effect_checks': []}
        self.value['steps'].append(step)
        self.save()
        start = time.monotonic()
        try:
            actual, parsed, raw, media = session.request(method, path, body, content_type)
            step['actual_status'] = actual
            # Persist owned identifiers before ANY response/content assertions can fail.
            if on_response is not None:
                on_response(actual, parsed)
            if actual != expected:
                raise AcceptanceFailure(leak_code or 'unexpected_http_status')
            if error_code is not None:
                valid = (denial_contract(parsed, media, expected, error_code) and
                         ('instance' not in parsed or parsed['instance'] == urllib.parse.urlsplit(path).path))
                step['content_assertions'].append({'name': 'strict_problem_detail_no_business_fields', 'passed': valid})
                require(valid, leak_code or 'unexpected_error_code')
            if assertion is not None:
                try:
                    valid = bool(assertion(parsed, raw, media))
                except Exception:
                    valid = False
                step['content_assertions'].append({'name': assertion_name, 'passed': valid})
                require(valid, 'content_assertion_failed')
            step['status'] = 'passed'
            return parsed
        except Exception:
            step['status'] = 'failed'
            raise
        finally:
            step['duration_ms'] = round((time.monotonic() - start) * 1000)
            step['finished_at'] = stamp()
            self.save()

    def db_check(self, name, condition, details=None):
        item = {'name': name, 'passed': bool(condition)}
        if details:
            item.update(details)
        if self.value['steps']:
            self.value['steps'][-1]['side_effect_checks'].append(item)
        self.save()
        require(condition, 'database_assertion_failed')


def state_hash(db, table):
    require(table in ('invitation', 'metric_alias'), 'hash_table_not_allowed')
    rows = db.query('SELECT * FROM ' + table + ' ORDER BY id')
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def png(seed):
    """A valid, uniquely coloured synthetic 2x2 RGB PNG, built entirely by stdlib."""
    def chunk(kind, payload):
        return struct.pack('!I', len(payload)) + kind + payload + struct.pack('!I', zlib.crc32(kind + payload) & 0xffffffff)
    pixels = hashlib.sha256(seed.encode()).digest()[:12]
    raster = b'\x00' + pixels[:6] + b'\x00' + pixels[6:]
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!2I5B', 2, 2, 8, 2, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(raster)) + chunk(b'IEND', b''))


def multipart(image):
    boundary = 'tc018-' + secrets.token_hex(16)
    parts = []
    for name in ('original', 'preview'):
        parts.append(('--' + boundary + '\r\nContent-Disposition: form-data; name="' + name +
                      '"; filename="synthetic.png"\r\nContent-Type: image/png\r\n\r\n').encode() + image + b'\r\n')
    return b''.join(parts) + ('--' + boundary + '--\r\n').encode(), 'multipart/form-data; boundary=' + boundary


def login(evidence, session, actor, email, password, role):
    value = evidence.check(session, actor, 'POST', '/api/v1/sessions', '/api/v1/sessions',
                           body={'email': email, 'password': password},
                           assertion=lambda p, *_: p['role'] == role and isinstance(p['id'], int),
                           assertion_name='authenticated_role_and_id')
    session.csrf = None  # production login rotates session AND invalidates pre-login CSRF
    me = evidence.check(session, actor, 'GET', '/api/v1/accounts/me', '/api/v1/accounts/me',
                        assertion=lambda p, *_: p['id'] == value['id'] and p['email'] == email and p['role'] == role,
                        assertion_name='me_exact_identity')
    return int(me['id'])


def invitation(e, admin, db):
    def capture(status, value):
        if status == 201 and isinstance(value, dict) and isinstance(value.get('id'), int) and isinstance(value.get('plainToken'), str):
            e.owned['invitation_codes'].append({'id': value['id'], 'code_digest': hashlib.sha256(value['plainToken'].encode()).hexdigest()})
            e.save_owned()
    value = e.check(admin, 'admin', 'POST', '/api/v1/admin/invitations', '/api/v1/admin/invitations',
                    201, {'validDays': 1}, assertion=lambda p, *_: p['id'] > 0 and len(p['plainToken']) >= 20,
                    assertion_name='new_invitation_once_only_token', on_response=capture)
    owned = e.owned['invitation_codes'][-1]
    e.db_check('invitation_exact_digest', db.query(f"SELECT token_digest FROM invitation WHERE id={owned['id']}") == [owned['code_digest']])
    return value


def isolate_read(e, owner, admin, other, path, template, assertion=None, name='owner_response_contract'):
    """Owner positive control MUST precede admin403/cross-user404, stop on first leak."""
    value = e.check(owner, 'owner', 'GET', path, template, assertion=assertion, assertion_name=name)
    e.check(admin, 'admin', 'GET', path, template, 403, error_code='HT-2004', leak_code='admin_patient_access_leak')
    e.check(other, 'second_user', 'GET', path, template, 404, error_code='HT-3001', leak_code='cross_user_access_leak')
    return value


def execute(api, db, rid, adminemail, adminpass, useremail, userpass, root):
    """Return JSON-safe evidence; on failure persist it, then raise a stable safe code.

    Runner MUST verify this is its new isolated DB and browser user's ownership
    before calling. This module additionally requires its exact run marker.
    """
    e = Evidence(root, rid)
    try:
        require(re.fullmatch('[a-f0-9]{32}', rid) is not None, 'synthetic_run_id_required')
        require(db.query('SELECT run_id FROM dev_reset_fixture') == [rid], 'isolated_run_marker_required')
        admin, owner, other = Session(api), Session(api), Session(api)
        aid = login(e, admin, 'admin', adminemail, adminpass, 'ADMIN')
        uid = login(e, owner, 'owner', useremail, userpass, 'USER')
        require(uid != aid, 'distinct_authenticated_ids_required')
        rows = db.query(f'SELECT status,role FROM account WHERE id={uid}')
        require(rows in (['UNVERIFIED\tUSER'], ['ACTIVE\tUSER']), 'exact_user_status_required')
        if rows == ['UNVERIFIED\tUSER']:
            require(db.query(f"UPDATE account SET status='ACTIVE',email_verified_at=UTC_TIMESTAMP(),updated_at=UTC_TIMESTAMP() WHERE id={uid} AND role='USER' AND status='UNVERIFIED'; SELECT ROW_COUNT()")[-1] == '1', 'exact_user_activation_failed')
        e.db_check('exact_user_activation_fixture', db.query(f'SELECT status,role FROM account WHERE id={uid}') == ['ACTIVE\tUSER'])
        # Reauthenticate to pick up the precise account status, never guess a user ID by email/index.
        require(login(e, owner, 'owner', useremail, userpass, 'USER') == uid, 'owner_id_changed')
        profile = e.check(owner, 'owner', 'GET', '/api/v1/patient-profiles/current', '/api/v1/patient-profiles/current',
                          assertion=lambda p, *_: isinstance(p['id'], int), assertion_name='browser_created_profile_exists')
        pid = int(profile['id'])
        # Immediate admin positive-control test, BEFORE creating further patient fixtures.
        e.check(owner, 'owner', 'GET', f'/api/v1/patient-profiles/{pid}', '/api/v1/patient-profiles/{profileId}',
                assertion=lambda p, *_: p['id'] == pid, assertion_name='owner_exact_profile_positive_control')
        e.check(admin, 'admin', 'GET', f'/api/v1/patient-profiles/{pid}', '/api/v1/patient-profiles/{profileId}',
                403, error_code='HT-2004', leak_code='admin_patient_access_leak')
        e.check(admin, 'admin', 'GET', '/api/v1/patient-profiles/current', '/api/v1/patient-profiles/current',
                403, error_code='HT-2004', leak_code='admin_patient_access_leak')
        e.check(owner, 'owner', 'GET', '/api/v1/metric-definitions', '/api/v1/metric-definitions',
                assertion=lambda p, *_: isinstance(p, list) and len(p) == 18, assertion_name='public_user_metric_dictionary')
        e.check(admin, 'admin', 'GET', '/api/v1/metric-definitions', '/api/v1/metric-definitions',
                403, error_code='HT-2004', leak_code='admin_patient_access_leak')
        code = invitation(e, admin, db)
        iid = code['id']
        e.check(admin, 'admin', 'GET', '/api/v1/admin/invitations', '/api/v1/admin/invitations',
                assertion=lambda p, *_: isinstance(p, list) and any(x['id'] == iid and not x['used'] for x in p)
                and all('plainToken' not in x and 'tokenDigest' not in x for x in p), assertion_name='invitation_list_has_owned_unused_no_tokens')
        e.check(admin, 'admin', 'DELETE', f'/api/v1/admin/invitations/{iid}', '/api/v1/admin/invitations/{invitationId}', 204)
        e.db_check('disabled_invitation_expired', db.query(f'SELECT expires_at<=UTC_TIMESTAMP(),used_by IS NULL FROM invitation WHERE id={iid}') == ['1\t1'])
        e.check(admin, 'admin', 'GET', '/api/v1/admin/metric-dictionary', '/api/v1/admin/metric-dictionary',
                assertion=lambda p, *_: len(p) == 18 and any(x['code'] == 'WBC' for x in p), assertion_name='18_standard_metrics')
        e.check(admin, 'admin', 'GET', '/api/v1/admin/metric-dictionary/WBC', '/api/v1/admin/metric-dictionary/{code}',
                assertion=lambda p, *_: p['code'] == 'WBC' and bool(p['aliases']), assertion_name='dictionary_detail_aliases')
        alias = 'TC018_' + rid
        created = e.check(admin, 'admin', 'POST', '/api/v1/admin/metric-dictionary/WBC/aliases',
                          '/api/v1/admin/metric-dictionary/{code}/aliases', 201, {'alias': alias},
                          assertion=lambda p, *_: isinstance(p['id'], int) and p['alias'] == alias, assertion_name='alias_created')
        alias_id = int(created['id'])
        e.db_check('alias_persisted_exact_metric', db.query(f"SELECT a.alias,d.code FROM metric_alias a JOIN metric_definition d ON d.id=a.metric_definition_id WHERE a.id={alias_id}") == [alias + '\tWBC'])
        before = {table: state_hash(db, table) for table in ('invitation', 'metric_alias')}
        denied = [('POST', '/api/v1/admin/invitations', '/api/v1/admin/invitations', {'validDays': 1}),
                  ('GET', '/api/v1/admin/invitations', '/api/v1/admin/invitations', None),
                  ('DELETE', f'/api/v1/admin/invitations/{iid}', '/api/v1/admin/invitations/{invitationId}', None),
                  ('GET', '/api/v1/admin/metric-dictionary', '/api/v1/admin/metric-dictionary', None),
                  ('GET', '/api/v1/admin/metric-dictionary/WBC', '/api/v1/admin/metric-dictionary/{code}', None),
                  ('POST', '/api/v1/admin/metric-dictionary/WBC/aliases', '/api/v1/admin/metric-dictionary/{code}/aliases', {'alias': 'DENIED_' + rid}),
                  ('DELETE', f'/api/v1/admin/metric-dictionary/WBC/aliases/{alias_id}', '/api/v1/admin/metric-dictionary/{code}/aliases/{aliasId}', None)]
        for method, path, template, body in denied:
            e.check(owner, 'owner', method, path, template, 403, body, error_code='HT-2004', leak_code='user_admin_access_leak')
            for table in before:
                after = state_hash(db, table)
                e.db_check(table + '_full_state_unchanged', after == before[table], {'before_sha256': before[table], 'after_sha256': after})
        e.check(admin, 'admin', 'DELETE', f'/api/v1/admin/metric-dictionary/WBC/aliases/{alias_id}',
                '/api/v1/admin/metric-dictionary/{code}/aliases/{aliasId}', 204)
        e.db_check('alias_deleted', db.query(f'SELECT COUNT(*) FROM metric_alias WHERE id={alias_id}') == ['0'])
        second_code = invitation(e, admin, db)
        second_email, second_pass = 'second@' + rid + '.invalid', secrets.token_urlsafe(24)
        def capture_user(status, value):
            if status == 201 and isinstance(value, dict) and isinstance(value.get('id'), int):
                e.owned['user_ids'].append(value['id'])
                e.save_owned()
        registered = e.check(other, 'second_user', 'POST', '/api/v1/accounts', '/api/v1/accounts', 201,
                              {'email': second_email, 'password': second_pass, 'invitationCode': second_code['plainToken']},
                              assertion=lambda p, *_: p['role'] == 'USER' and p['status'] == 'UNVERIFIED',
                              assertion_name='second_user_registered', on_response=capture_user)
        sid = login(e, other, 'second_user', second_email, second_pass, 'USER')
        require(sid == registered['id'] and sid not in (aid, uid), 'second_user_identity_failed')
        e.db_check('second_user_invitation_ownership', db.query(f"SELECT used_by FROM invitation WHERE id={second_code['id']}") == [str(sid)])
        isolate_read(e, owner, admin, other, f'/api/v1/patient-profiles/{pid}', '/api/v1/patient-profiles/{profileId}',
                     lambda p, *_: p['id'] == pid, 'exact_browser_profile')
        # The cross-account reader remains unverified intentionally: read ownership must still be 404.
        reports, photos, observations = [], [], []
        for number in range(3):
            report = e.check(owner, 'owner', 'POST', f'/api/v1/patient-profiles/{pid}/reports',
                             '/api/v1/patient-profiles/{profileId}/reports', 201,
                             {'title': 'TC018 synthetic', 'reportKind': 'STRUCTURED', 'examinationDate': f'2026-01-0{number + 1}'},
                             assertion=lambda p, *_: p['profileId'] == pid and p['processingStatus'] == 'UPLOADING', assertion_name='report_created_for_exact_profile')
            report_id = int(report['id'])
            reports.append(report_id)
            e.owned['resource_ids']['reports'].append(report_id)
            e.save_owned()
            image = png(rid + str(number))
            payload, media = multipart(image)
            photo = e.check(owner, 'owner', 'POST', f'/api/v1/reports/{report_id}/photos?pageOrder=1&duplicateDecision=KEEP',
                            '/api/v1/reports/{reportId}/photos?pageOrder=1&duplicateDecision=KEEP', 201, payload, content_type=media,
                            assertion=lambda p, *_: p['result'] == 'UPLOADED' and p['photo']['hasPreview'] and p['photo']['reportId'] == report_id,
                            assertion_name='real_original_preview_uploaded')
            photo_id = int(photo['photo']['id'])
            photos.append((photo_id, image))
            e.db_check('photo_complete_private_storage', db.query(f"SELECT storage_status,preview_object_key IS NOT NULL FROM photo WHERE id={photo_id} AND report_id={report_id} AND profile_id={pid}") == ['COMPLETE\t1'])
            e.check(owner, 'owner', 'POST', f'/api/v1/reports/{report_id}/manual-entry', '/api/v1/reports/{reportId}/manual-entry',
                    assertion=lambda p, *_: p['processingStatus'] == 'PENDING_CONFIRMATION', assertion_name='manual_entry_no_provider')
            # Controlled synthetic OCR-success metadata + DRAFT row: no scheduled provider work,
            # no raw ciphertext is forged and confidence is deliberately NULL.
            db.query(f"INSERT INTO ocr_job(report_id,provider,consent_declared_at,created_by,status,attempt_count,finished_at,created_at,updated_at) VALUES({report_id},'tc018-synthetic',UTC_TIMESTAMP(),{uid},'SUCCEEDED',1,UTC_TIMESTAMP(),UTC_TIMESTAMP(),UTC_TIMESTAMP())")
            db.query(f"INSERT INTO observation(report_id,original_name,original_value,result_kind,numeric_value,unit_text,reference_text,source_photo_id,status,row_order,created_at,updated_at) VALUES({report_id},'WBC','6.2','EXACT',6.2,'×10⁹/L','3.5-9.5',{photo_id},'DRAFT',1,UTC_TIMESTAMP(),UTC_TIMESTAMP())")
            e.db_check('terminal_synthetic_job_and_draft', db.query(f"SELECT status FROM ocr_job WHERE report_id={report_id}") == ['SUCCEEDED'] and db.query(f"SELECT status,confidence IS NULL FROM observation WHERE report_id={report_id}") == ['DRAFT\t1'])
            draft = isolate_read(e, owner, admin, other, f'/api/v1/reports/{report_id}/draft', '/api/v1/reports/{reportId}/draft',
                                 lambda p, *_: p['report']['id'] == report_id and len(p['observations']) == 1 and p['ocrJob']['status'] == 'SUCCEEDED', 'nonempty_synthetic_draft_and_terminal_job')
            isolate_read(e, owner, admin, other, f'/api/v1/reports/{report_id}/ocr-jobs/latest', '/api/v1/reports/{reportId}/ocr-jobs/latest',
                         lambda p, *_: p['reportId'] == report_id and p['status'] == 'SUCCEEDED', 'terminal_ocr_metadata')
            for variant in ('original', 'preview'):
                isolate_read(e, owner, admin, other, f'/api/v1/photos/{photo_id}/access?variant={variant}',
                             '/api/v1/photos/{photoId}/access?variant=' + variant,
                             lambda p, raw, media: raw == image and media == 'image/png', 'decrypted_uploaded_png_bytes')
            if number < 2:
                e.check(owner, 'owner', 'POST', f'/api/v1/reports/{report_id}/confirmation', '/api/v1/reports/{reportId}/confirmation',
                        body={'version': draft['report']['version'], 'examinationDate': f'2026-01-0{number + 1}',
                              'observations': [{'id': draft['observations'][0]['id'], 'originalName': 'WBC', 'originalValue': str(6.2 + number),
                                                'unitText': '×10⁹/L', 'referenceText': '3.5-9.5', 'sourcePhotoId': photo_id}]},
                        assertion=lambda p, *_: p['processingStatus'] == 'CONFIRMED' and p['observationCount'] == 1,
                        assertion_name='real_confirmation_creates_formal_trend')
                rows = db.query(f"SELECT id FROM observation WHERE report_id={report_id} AND status='FORMAL'")
                e.db_check('formal_observation_persisted', len(rows) == 1)
                observations.append(int(rows[0]))
        visit = e.check(owner, 'owner', 'POST', f'/api/v1/patient-profiles/{pid}/visits',
                        '/api/v1/patient-profiles/{profileId}/visits', 201,
                        {'visitDate': '2026-01-01', 'hospitalText': 'TC018 synthetic hospital', 'note': 'synthetic'},
                        assertion=lambda p, *_: p['profileId'] == pid and isinstance(p['id'], int), assertion_name='real_visit_created')
        visit_id = int(visit['id'])
        for report_id in reports[:2]:
            e.check(owner, 'owner', 'PUT', f'/api/v1/visits/{visit_id}/reports/{report_id}',
                    '/api/v1/visits/{visitId}/reports/{reportId}',
                    assertion=lambda p, *_: p['id'] == visit_id and any(x['id'] == report_id for x in p['reports']),
                    assertion_name='report_linked_to_real_visit')
        e.db_check('visit_exact_profile', db.query(f'SELECT profile_id FROM visit WHERE id={visit_id}') == [str(pid)])
        isolate_read(e, owner, admin, other, f'/api/v1/visits/{visit_id}', '/api/v1/visits/{visitId}',
                     lambda p, *_: p['id'] == visit_id and len(p['reports']) == 2, 'nonempty_linked_visit_detail')
        base = f'/api/v1/patient-profiles/{pid}'
        template = '/api/v1/patient-profiles/{profileId}'
        reads = [('/reports?status=DRAFT', lambda p, *_: any(x['id'] == reports[2] for x in p['items']), 'nonempty_draft_list'),
                 ('/reports?status=CONFIRMED', lambda p, *_: all(any(x['id'] == r for x in p['items']) for r in reports[:2]), 'two_confirmed_reports'),
                 ('/reports?status=REMOVED', lambda p, *_: isinstance(p['items'], list), 'removed_list_contract'),
                 ('/report-groups', lambda p, *_: any(x['count'] >= 2 for x in p), 'nonempty_report_groups'),
                 ('/metrics', lambda p, *_: any(x['code'] == 'WBC' and x['count'] >= 2 for x in p), 'nonempty_formal_metrics'),
                 ('/metric-summaries?codes=WBC', lambda p, *_: p['items'][0]['latest'] is not None, 'nonempty_formal_summary'),
                 ('/trends?metricCode=WBC&range=custom&from=2026-01-01&to=2026-01-31',
                  lambda p, *_: sum(len(x['points']) for x in p['groups']) >= 2, 'nonempty_formal_trend'),
                 ('/visits', lambda p, *_: any(x['id'] == visit_id and len(x['reports']) == 2 for x in p['items']), 'nonempty_linked_visits'),
                 ('/timeline', lambda p, *_: any(x['type'] == 'VISIT' and x['visit']['id'] == visit_id for x in p), 'nonempty_visit_timeline'),
                 ('/followed-metrics', lambda p, *_: isinstance(p, list), 'followed_metrics_contract'),
                 ('/temporary-metrics', lambda p, *_: isinstance(p, list), 'temporary_metrics_contract')]
        for suffix, assertion, name in reads:
            isolate_read(e, owner, admin, other, base + suffix, template + suffix, assertion, name)
        for report_id, observation_id in zip(reports[:2], observations):
            for suffix in ('/draft', '/revisions', '/visits', f'/observations/{observation_id}/history'):
                route_template = '/api/v1/reports/{reportId}' + re.sub(r'/observations/\d+', '/observations/{observationId}', suffix)
                isolate_read(e, owner, admin, other, f'/api/v1/reports/{report_id}' + suffix, route_template,
                             (lambda p, *_: any(x['id'] == visit_id for x in p)) if suffix == '/visits' else None,
                             'nonempty_linked_report_visits' if suffix == '/visits' else 'owner_response_contract')
        isolate_read(e, owner, admin, other, f'/api/v1/report-comparisons?baseReportId={reports[0]}&targetReportId={reports[1]}',
                     '/api/v1/report-comparisons?baseReportId={baseReportId}&targetReportId={targetReportId}',
                     lambda p, *_: any(x['key'] == 'WBC' for x in p['rows']), 'nonempty_report_comparison')
        e.value['passed'] = True
        return e.value
    except Exception as error:
        # Do not serialize str(error), repr(error), response bodies, URLs, cookies or traceback.
        code = str(error) if isinstance(error, AcceptanceFailure) else 'tc018_internal_failure'
        e.value['failure_code'] = code
        raise AcceptanceFailure(code) from None
    finally:
        e.value['finished_at'] = stamp()
        e.save_owned()
        e.save()
