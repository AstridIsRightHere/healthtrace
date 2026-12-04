#!/usr/bin/env python3
"""Explicit disposable real E2E. No .env, shared DB, Docker startup/pull or builds.
Requires an existing backend jar, MySQL image, frontend dependencies and browser.
All runtime files go to a NEW external D: directory. Never cleans via FR-017.
"""
import argparse
import base64
import hashlib
import http.cookiejar
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import time
from types import SimpleNamespace
import urllib.request
import dev_reset as reset


def require(ok, code):
    reset.require(ok, code)


def run(cmd, env, data=None):
    p = subprocess.run(cmd, input=data, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    require(p.returncode == 0, 'owned_command_failed')
    return p.stdout.decode('utf-8').strip()


def port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def wait_http(url, process):
    for _ in range(150):
        require(process.poll() is None, 'owned_server_exited')
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=2) as response:
                if response.status == 200:
                    return
        except (OSError, ValueError):
            time.sleep(1)
    raise reset.Refused('owned_server_timeout')


def stop(process):
    if process and process.poll() is None:
        if os.name == 'nt':
            # Native Windows descendants (Vite/rolldown) must not outlive the owned PID.
            result = subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            require(result.returncode == 0 or process.poll() is not None, 'owned_process_tree_stop_failed')
        else:
            process.terminate()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--artifacts', required=True)
    p.add_argument('--jar', required=True)
    p.add_argument('--image', default='mysql:8.4')
    p.add_argument('--java', default='java')
    p.add_argument('--node', default='node')
    p.add_argument('--chrome', required=True)
    p.add_argument('--playwright-module', required=True)
    p.add_argument('--inject-browser-failure', action='store_true', help='prove finally cleanup after profile creation')
    p.add_argument('--tc018', action='store_true', help='run formal TC-018 against owned existing resources after browser smoke')
    args = p.parse_args()
    root = reset.external_path(args.artifacts)
    require(root.drive.upper() == 'D:', 'D_drive_required')
    require(not root.exists(), 'new_artifact_directory_required')
    jar = Path(args.jar).resolve()
    require(jar.is_file(), 'existing_backend_jar_required')
    frontend = reset.REPO / 'frontend'
    require((frontend / 'node_modules/vite/bin/vite.js').is_file(), 'existing_vite_required')
    require((frontend / 'e2e/real-e2e.mjs').is_file(), 'real_browser_script_required')
    root.mkdir(parents=True)
    for folder in ('mysql', 'storage', 'tmp', 'cache', 'shots'):
        (root / folder).mkdir()
    rid = secrets.token_hex(16)
    # Do not inherit application DB/mail/bootstrap settings or E2E targets.
    env = {k: v for k, v in os.environ.items() if not (
        k.upper().startswith(('DB_', 'HT_', 'E2E_', 'SPRING_', 'MYSQL_', 'VITE_', 'LOGGING_', 'HEALTHTRACE_', 'SERVER_')) or
        k.upper() in {'JAVA_TOOL_OPTIONS', 'JDK_JAVA_OPTIONS', '_JAVA_OPTIONS', 'JAVA_OPTS', 'CLASSPATH', 'NODE_OPTIONS',
                      'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY'})}
    env.update(TEMP=str(root / 'tmp'), TMP=str(root / 'tmp'), TMPDIR=str(root / 'tmp'),
               MYSQL_ROOT_PASSWORD=secrets.token_urlsafe(32), MYSQL_DATABASE=reset.DATABASE,
               MYSQL_USER='e2e_app', MYSQL_PASSWORD=secrets.token_urlsafe(32))
    env['MYSQL_PWD'] = env['MYSQL_ROOT_PASSWORD']
    os.environ.update(MYSQL_PWD=env['MYSQL_PWD'], HT_DEV_RESET_DATABASE=reset.DATABASE,
                      HT_DEV_RESET_HOST='127.0.0.1', HT_DEV_RESET_PORT='3306', HT_DEV_RESET_USER='root')
    container = None
    backend = vite = None
    db = None
    handles = []
    cleanup_error = None
    verification_error = None
    browser_ok = False
    acceptance_ok = not args.tc018
    ledger = {'run': rid, 'accounts': [], 'profiles': []}
    evidence = {'run': rid, 'passed': False, 'cleanup': 'not_started'}
    opts = None
    invitations = []
    try:
        run(['docker', 'image', 'inspect', args.image], env)
        # Loopback-only ephemeral host port. No Compose/.env/default shared volume.
        container = run(['docker', 'run', '-d', '--name', 'ht-real-e2e-' + rid,
                         '--label', 'healthtrace.e2e.run=' + rid,
                         '-e', 'MYSQL_ROOT_PASSWORD', '-e', 'MYSQL_DATABASE', '-e', 'MYSQL_USER', '-e', 'MYSQL_PASSWORD',
                         '-p', '127.0.0.1::3306', '--mount', 'type=bind,source=' + str(root / 'mysql') + ',target=/var/lib/mysql',
                         args.image, '--character-set-server=utf8mb4', '--collation-server=utf8mb4_0900_ai_ci'], env)
        require(re.fullmatch('[a-f0-9]{64}', container) is not None, 'owned_container_id_required')
        for _ in range(150):
            ready = subprocess.run(['docker', 'exec', '-e', 'MYSQL_PWD', container, 'mysqladmin',
                                    '--no-defaults', '-h127.0.0.1', '-uroot', 'ping'], env=env,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if ready.returncode == 0:
                break
            time.sleep(1)
        else:
            raise reset.Refused('mysql_start_timeout')
        published = run(['docker', 'port', container, '3306/tcp'], env)
        require(re.fullmatch(r'127\.0\.0\.1:\d+', published) is not None, 'loopback_publish_required')
        dbport = int(published.split(':')[1])
        identity = json.loads(run(['docker', 'inspect', container], env))[0]
        require(identity['Id'] == container and identity['Config']['Labels'].get('healthtrace.e2e.run') == rid,
                'owned_container_label_mismatch')
        require(identity['NetworkSettings']['Ports']['3306/tcp'] == [{'HostIp': '127.0.0.1', 'HostPort': str(dbport)}],
                'owned_database_mapping_mismatch')
        # Prove target DB is freshly empty before allowing Flyway/backend startup.
        empty = run(['docker', 'exec', '-e', 'MYSQL_PWD', container, 'mysql', '--no-defaults', '-uroot',
                     '--batch', '--skip-column-names', reset.DATABASE, '-e',
                     'SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()'], env)
        require(empty == '0', 'fresh_empty_schema_required')
        apiport, webport = port(), port()
        env.update(SPRING_PROFILES_ACTIVE='dev', DB_URL=f'jdbc:mysql://127.0.0.1:{dbport}/{reset.DATABASE}?serverTimezone=UTC',
                   DB_USERNAME='e2e_app', DB_PASSWORD=env['MYSQL_PASSWORD'], HT_STORAGE_TYPE='local',
                   HT_STORAGE_LOCAL_ROOT=str(root / 'storage'), HT_BAIDU_OCR_API_KEY='synthetic-not-a-real-key',
                   HT_BAIDU_OCR_SECRET_KEY='synthetic-not-a-real-secret', HT_BOOTSTRAP_ADMIN_EMAIL='',
                   SERVER_PORT=str(apiport), SERVER_ADDRESS='127.0.0.1')
        for key in ('HT_EMAIL_ENCRYPTION_KEY', 'HT_EMAIL_INDEX_KEY', 'HT_STORAGE_ENCRYPTION_KEY', 'HT_OCR_ENCRYPTION_KEY'):
            env[key] = base64.b64encode(secrets.token_bytes(32)).decode()
        backendlog = root / 'backend.log'
        log = backendlog.open('wb'); handles.append(log)
        backend = subprocess.Popen([args.java, '-Djava.io.tmpdir=' + str(root / 'tmp'), '-jar', str(jar),
                                    '--spring.config.location=classpath:/application.yml,classpath:/application-dev.yml',
                                    '--spring.profiles.active=dev', '--server.address=127.0.0.1', '--server.port=' + str(apiport)],
                                   env=env, cwd=root, stdout=log, stderr=subprocess.STDOUT)
        api = f'http://127.0.0.1:{apiport}'
        wait_http(api + '/api/v1/csrf-token', backend)
        opts = SimpleNamespace(docker_container=container, mysql='mysql', mysqldump='mysqldump',
                               accounts=[], keep=[], output='', backup=None, synthetic_run=rid, apply=False)
        db = reset.Mysql(opts)
        require(db.query('SELECT COUNT(*) FROM account') == ['0'], 'new_empty_database_required')
        db.query('CREATE TABLE dev_reset_fixture(run_id CHAR(32) NOT NULL) ENGINE=InnoDB')
        db.query("INSERT INTO dev_reset_fixture VALUES ('" + rid + "')")
        # Non-login synthetic issuer: no usable credential, encrypted email or real identity.
        db.query("INSERT INTO account(id,email_ciphertext,email_index,password_hash,status,role,created_at,updated_at) "
                 "VALUES(100,X'00',REPEAT('0',64),'!disabled-synthetic-issuer','CLOSED','USER',UTC_TIMESTAMP(),UTC_TIMESTAMP())")
        admincode, usercode = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        for code in (admincode, usercode):
            digest = hashlib.sha256(code.encode()).hexdigest()
            rows = db.query("INSERT INTO invitation(issuer_account_id,token_digest,expires_at,created_at,updated_at) VALUES(100,'" + digest + "',DATE_ADD(UTC_TIMESTAMP(),INTERVAL 1 HOUR),UTC_TIMESTAMP(),UTC_TIMESTAMP()); SELECT LAST_INSERT_ID()")
            invitations.append((int(rows[-1]), digest))
        adminemail = 'admin@' + rid + '.invalid'
        useremail = 'user@' + rid + '.invalid'
        adminpass, userpass = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        csrf = json.loads(client.open(api + '/api/v1/csrf-token').read())
        request = urllib.request.Request(api + '/api/v1/accounts', data=json.dumps({
            'invitationCode': admincode, 'email': adminemail, 'password': adminpass}).encode(),
            headers={'Content-Type': 'application/json', csrf['headerName']: csrf['token']}, method='POST')
        admin = json.loads(client.open(request).read())
        aid = int(admin['id'])
        require(aid > 100 and aid not in {13, 20, 21}, 'synthetic_admin_id_required')
        # Password hash/email encryption are generated by the production register service.
        require(db.query(f"SELECT status,role,password_hash LIKE '$2%' FROM account WHERE id={aid}") == ['UNVERIFIED\tUSER\t1'], 'synthetic_registration_required')
        db.query(f"UPDATE account SET email_verified_at=UTC_TIMESTAMP(),status='ACTIVE',role='ADMIN',updated_at=UTC_TIMESTAMP() WHERE id={aid} AND status='UNVERIFIED' AND role='USER'; SELECT ROW_COUNT()")
        require(db.query(f"SELECT status,role FROM account WHERE id={aid}") == ['ACTIVE\tADMIN'], 'synthetic_admin_promotion_failed')
        config = root / 'vite.config.mjs'
        config.write_text('import original from ' + json.dumps((frontend / 'vite.config.ts').as_uri()) + ';\n' +
                          'export default {...original,root:' + json.dumps(str(frontend)) + ',envDir:false,cacheDir:' + json.dumps(str(root / 'cache')) +
                          ',server:{host:"127.0.0.1",port:' + str(webport) + ',strictPort:true,proxy:{"/api":{target:' + json.dumps(api) + ',changeOrigin:false}}}};\n', encoding='utf-8')
        vitelog = (root / 'vite.log').open('wb'); handles.append(vitelog)
        vite = subprocess.Popen([args.node, str(frontend / 'node_modules/vite/bin/vite.js'), '--config', str(config), '--configLoader', 'bundle'],
                                env=env, cwd=root, stdout=vitelog, stderr=subprocess.STDOUT)
        base = f'http://127.0.0.1:{webport}'
        wait_http(base, vite)
        env.update(E2E_MODE='real', E2E_SYNTHETIC_RUN=rid, E2E_RUN_ID=rid, E2E_RUNNER_PID=str(os.getpid()), E2E_BASE_URL=base, E2E_API_URL=api,
                   E2E_ADMIN_EMAIL=adminemail, E2E_ADMIN_PASSWORD=adminpass, E2E_USER_EMAIL=useremail,
                   E2E_USER_PASSWORD=userpass, E2E_INVITATION_CODE=usercode, E2E_BACKEND_LOG=str(backendlog),
                   E2E_RESULT_FILE=str(root / 'browser-result.json'), E2E_ARTIFACTS_DIR=str(root),
                   E2E_SHOT_DIR=str(root / 'shots'), CHROME_PATH=args.chrome, PLAYWRIGHT_MODULE=args.playwright_module)
        browserlog = (root / 'browser.log').open('wb'); handles.append(browserlog)
        if args.inject_browser_failure:
            env['E2E_INJECT_FAILURE'] = 'after-profile'
        result = subprocess.run([args.node, str(frontend / 'e2e/real-e2e.mjs')], env=env, cwd=root,
                                input=rid.encode('ascii'), stdout=browserlog, stderr=subprocess.STDOUT)
        evidence['browser_exit_code'] = result.returncode
        browser_ok = result.returncode == 0
        browserlog.flush()
        output = (root / 'browser.log').read_text(encoding='utf-8', errors='replace')
        if any(secret in output for secret in (adminpass, userpass, admincode, usercode)):
            browser_ok = False
            evidence['browser_log_secret_scan'] = 'failed'
            raise reset.Refused('browser_log_contains_secret')
        evidence['browser_log_secret_scan'] = 'passed'
        require(browser_ok, 'browser_e2e_failed')
        if args.tc018:
            import tc018_acceptance
            acceptance = tc018_acceptance.execute(api, db, rid, adminemail, adminpass, useremail, userpass, root)
            acceptance_ok = acceptance.get('passed') is True
            evidence['tc018_passed'] = acceptance_ok
            require(evidence['tc018_passed'], 'tc018_not_verified')
    finally:
        # Offline reset: terminate our own PIDs only; no HTTP注销 or shared process killing.
        offline = True
        for process in (vite, backend):
            try:
                stop(process)
            except Exception as error:
                cleanup_error = error
                offline = False
        if db and offline:
            try:
                # Ledger from DB uses exact unique invitation digests, also when browser failed mid-register.
                users = []
                for invitation_id, digest in invitations:
                    rows = db.query(f"SELECT used_by FROM invitation WHERE id={invitation_id} AND token_digest='{digest}' AND issuer_account_id=100")
                    require(len(rows) == 1, 'owned_invitation_missing')
                    if rows[0] != 'NULL':
                        account_id = int(rows[0])
                        require(account_id > 100 and account_id not in {13, 20, 21}, 'owned_account_id_required')
                        role = db.query(f'SELECT role FROM account WHERE id={account_id}')
                        if role == ['USER']:
                            users.append(account_id)
                if browser_ok and len(users) != 1:
                    verification_error = reset.Refused('exactly_one_user_required')
                    evidence['verification_error'] = 'exactly_one_user_required'
                browser_users = set(users)
                # Additional TC-018 invitations are recorded immediately on creation, even on failure.
                # Trust neither arbitrary IDs nor a directory-wide/name-prefix search for ownership.
                owned_file = root / 'tc018-owned.json'
                extra_invitations = []
                if args.tc018 and owned_file.is_file():
                    owned_ledger = json.loads(owned_file.read_text(encoding='utf-8'))
                    require(owned_ledger.get('rid') == rid and owned_ledger.get('schema_version') == 1,
                            'tc018_ownership_run_mismatch')
                    extra_users = set()
                    for invitation in owned_ledger.get('invitation_codes', []):
                        iid, digest = invitation['id'], invitation['code_digest']
                        require(type(iid) is int and iid > 0 and re.fullmatch('[a-f0-9]{64}', digest) is not None,
                                'tc018_invitation_identity_invalid')
                        rows = db.query(f"SELECT used_by FROM invitation WHERE id={iid} AND token_digest='{digest}' AND issuer_account_id={aid}")
                        require(len(rows) == 1, 'tc018_owned_invitation_missing')
                        if rows[0] != 'NULL':
                            uid = int(rows[0])
                            require(uid > 100 and uid not in {13, 20, 21, aid} and
                                    db.query(f'SELECT role FROM account WHERE id={uid}') == ['USER'],
                                    'tc018_owned_user_required')
                            extra_users.add(uid)
                        extra_invitations.append((iid, digest))
                    require(set(owned_ledger.get('user_ids', [])) <= extra_users, 'tc018_user_invitation_mismatch')
                    users = sorted(set(users) | extra_users)
                # Remove only exact owned invitation boundaries; ADMIN itself remains protected.
                for invitation_id, digest in invitations:
                    db.query(f"DELETE FROM invitation WHERE id={invitation_id} AND token_digest='{digest}' AND issuer_account_id=100")
                for invitation_id, digest in extra_invitations:
                    db.query(f"DELETE FROM invitation WHERE id={invitation_id} AND token_digest='{digest}' AND issuer_account_id={aid}")
                for account_id in users:
                    profiles = [int(x) for x in db.query(f'SELECT profile_id FROM profile_access WHERE account_id={account_id}')]
                    # Verification failures must NOT skip the independent exact-ID reset.
                    try:
                        tokens = re.findall(r'to=u\*\*\*@' + rid + r'\.invalid link=/verify-email\?token=([A-Za-z0-9_-]+)', backendlog.read_text(encoding='utf-8', errors='replace')) if account_id in browser_users else []
                        require(tokens or account_id not in browser_users, 'user_verification_mail_missing')
                        for token in tokens:
                            digest = hashlib.sha256(token.encode()).hexdigest()
                            require(db.query(f"SELECT account_id,purpose FROM auth_token WHERE token_digest='{digest}'") == [f'{account_id}\tEMAIL_VERIFICATION'], 'mail_token_account_mismatch')
                        resultfile = root / 'browser-result.json'
                        require(resultfile.is_file(), 'browser_ledger_required')
                        ledger = json.loads(resultfile.read_text(encoding='utf-8'))
                        require(ledger.get('run') == rid, 'browser_ledger_run_mismatch')
                        require(set(ledger.get('accounts', [])) <= browser_users, 'browser_ledger_account_mismatch')
                        if account_id in browser_users:
                            require(set(ledger.get('profiles', [])) <= set(profiles), 'browser_ledger_profile_mismatch')
                        if browser_ok and account_id in browser_users:
                            require(ledger.get('passed') is True and ledger.get('widths') == [390, 1280], 'browser_success_ledger_required')
                            require(ledger.get('accounts') == [account_id] and bool(profiles) and
                                    set(ledger.get('profiles', [])) == set(profiles), 'browser_complete_ledger_required')
                    except Exception as error:
                        verification_error = error
                        evidence['verification_code'] = str(error) if isinstance(error, reset.Refused) else type(error).__name__
                    opts.accounts = [account_id]
                    opts.output = str(root / f'cleanup-{account_id}.json')
                    opts.backup = str(root / f'before-cleanup-{account_id}.sql')
                    opts.apply = True
                    reset.execute(opts)
                    require(db.query(f'SELECT COUNT(*) FROM account WHERE id={account_id}') == ['0'], 'account_cleanup_residue')
                    require(db.query(f'SELECT COUNT(*) FROM auth_token WHERE account_id={account_id}') == ['0'], 'token_cleanup_residue')
                    for profile_id in profiles:
                        for table in ('patient_profile', 'profile_access', 'report', 'photo', 'visit', 'consent_record', 'temp_metric', 'followed_metric'):
                            column = 'id' if table == 'patient_profile' else 'profile_id'
                            require(db.query(f'SELECT COUNT(*) FROM {table} WHERE {column}={profile_id}') == ['0'], 'profile_cleanup_residue')
                evidence.update(cleanup='verified', cleaned_accounts=users, mail_tokens_bound_to_exact_user=verification_error is None and bool(users))
            except Exception as error:
                cleanup_error = error
                evidence['cleanup'] = 'failed:' + type(error).__name__
            finally:
                try:
                    db.close()
                except Exception as error:
                    cleanup_error = error
        elif db:
            evidence['cleanup'] = 'refused:not_offline'
            try:
                db.close()
            except Exception as error:
                cleanup_error = error
        for handle in handles:
            try:
                handle.close()
            except Exception as error:
                cleanup_error = error
        if container:
            try:
                run(['docker', 'rm', '-f', container], env)
                evidence['owned_container_removed'] = True
            except Exception as error:
                cleanup_error = error
                evidence['owned_container_removed'] = False
        evidence['passed'] = browser_ok and acceptance_ok and cleanup_error is None and verification_error is None and evidence.get('cleanup') == 'verified'
        (root / 'runner-result.json').write_text(json.dumps(evidence, indent=2), encoding='utf-8')
        if cleanup_error:
            raise reset.Refused('owned_cleanup_failed_see_D_artifact') from None
    require(evidence['passed'], 'real_e2e_not_verified')
    print(json.dumps(evidence))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('REAL_E2E_FAILED:' + (str(error) if isinstance(error, reset.Refused) else type(error).__name__), file=sys.stderr)
        sys.exit(2)
