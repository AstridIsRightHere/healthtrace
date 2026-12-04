#!/usr/bin/env python3
"""Explicit real-MySQL integration runner. Creates ONLY a NEW disposable Docker container.
Requires existing mysql:8.4 image and running Docker (never pulls/starts Docker).
Artifacts/backups/data stay in the explicit external D: directory. Own container removed in finally.
Usage: python -B scripts/dev_reset_integration.py --artifacts <explicit-new-external-D-drive-directory>
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from unittest.mock import patch
from types import SimpleNamespace
import dev_reset as reset


def run(cmd, **kw):
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **kw)
    reset.require(result.returncode == 0, 'integration_command_failed')
    return result.stdout


def cleanup(db, owned, env):
    try:
        if db is not None:
            db.close()
    finally:
        if owned:
            # Exact immutable id returned by our own docker run, never a discovered/shared container.
            run(['docker', 'rm', '-f', owned], env=env)


def seed(db):
    db.query("""INSERT INTO account(id,email_ciphertext,email_index,password_hash,status,role,created_at,updated_at)
      VALUES (13,X'00',REPEAT('a',64),'synthetic','ACTIVE','USER',NOW(),NOW()),
      (20,X'00',REPEAT('b',64),'synthetic','ACTIVE','USER',NOW(),NOW()),
      (40,X'00',REPEAT('c',64),'synthetic','ACTIVE','ADMIN',NOW(),NOW()),
      (30,X'00',REPEAT('d',64),'synthetic','ACTIVE','USER',NOW(),NOW()),
      (31,X'00',REPEAT('e',64),'synthetic','ACTIVE','USER',NOW(),NOW());
      INSERT INTO patient_profile(id,status,created_at,updated_at) VALUES(300,'ACTIVE',NOW(),NOW());
      INSERT INTO profile_access(id,account_id,profile_id,relationship,access_status,created_at,updated_at)
      VALUES(1,30,300,'SELF','ACTIVE',NOW(),NOW());
      INSERT INTO report(id,profile_id,created_by,processing_status,visibility_status,created_at,updated_at)
      VALUES(1,300,30,'CONFIRMED','NORMAL',NOW(),NOW());
      INSERT INTO photo(id,report_id,profile_id,object_key,content_digest,media_type,byte_size,page_order,storage_status,created_at,updated_at)
      VALUES(1,1,300,'synthetic/a.enc','synthetic','image/png',1,1,'COMPLETE',NOW(),NOW());
      INSERT INTO report_revision(id,report_id,actor_account_id,from_version,to_version,change_payload,created_at)
      VALUES(1,1,30,0,1,X'00',NOW());
      INSERT INTO observation(id,report_id,original_name,original_value,result_kind,status,row_order,retired_revision_id,retired_at,created_at,updated_at)
      VALUES(1,1,'synthetic','synthetic','UNKNOWN','SUPERSEDED',1,1,NOW(),NOW(),NOW());
      INSERT INTO observation(id,report_id,original_name,original_value,result_kind,status,row_order,supersedes_id,created_revision_id,created_at,updated_at)
      VALUES(2,1,'synthetic','synthetic','UNKNOWN','FORMAL',2,1,1,NOW(),NOW());
      INSERT INTO temp_metric(id,profile_id,display_name,name_key,unit_key,origin_observation_id,created_at,updated_at)
      VALUES(1,300,'synthetic','synthetic','',2,NOW(),NOW());
      UPDATE observation SET temp_metric_id=1 WHERE id=2;
      INSERT INTO followed_metric(profile_id,temp_metric_id,sort_order,created_at) VALUES(300,1,0,NOW());
      INSERT INTO visit(id,profile_id,created_by,visit_date,hospital_text,created_at,updated_at)
      VALUES(1,300,30,CURRENT_DATE(),'synthetic',NOW(),NOW());
      INSERT INTO visit_report VALUES(1,1,NOW());
      INSERT INTO consent_record(id,account_id,profile_id,purpose,subject_role,notice_version,decision,recorded_at)
      VALUES(1,30,300,'OCR_PROCESSING','SELF','synthetic','GRANTED',NOW());
      INSERT INTO ocr_job(id,report_id,provider,consent_record_id,consent_declared_at,created_by,status,created_at,updated_at)
      VALUES(1,1,'synthetic',1,NOW(),30,'SUCCEEDED',NOW(),NOW());
      INSERT INTO auth_token(account_id,purpose,token_digest,expires_at,created_at,updated_at)
      VALUES(30,'EMAIL_VERIFICATION','synthetic',NOW(),NOW(),NOW());
      INSERT INTO invitation(id,issuer_account_id,token_digest,used_by,created_at,updated_at)
      VALUES(2,30,'synthetic-internal',30,NOW(),NOW());
      INSERT INTO audit_event(action,outcome,occurred_at) VALUES('SYNTHETIC','SUCCESS',NOW());
      INSERT INTO deletion_ledger(event_type,subject_digest,status,requested_at) VALUES('REPORT_PURGE',REPEAT('a',64),'COMPLETED',NOW());
      INSERT INTO storage_purge_task(object_key,created_at) VALUES('synthetic/untouched.enc',NOW())""")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--artifacts', required=True)
    args = p.parse_args()
    root = reset.external_path(args.artifacts)
    reset.require(not root.exists(), 'integration_artifact_directory_must_be_new')
    root.mkdir(parents=True)
    (root / 'data').mkdir()
    encrypted = root / 'a.enc'
    encrypted.write_bytes(b'synthetic-encrypted-placeholder-not-a-real-patient-file')
    original_hash = hashlib.sha256(encrypted.read_bytes()).hexdigest()
    run_id = secrets.token_hex(16)
    container = 'ht-dev-reset-' + run_id[:12]
    env = os.environ.copy()
    env.update(MYSQL_ROOT_PASSWORD=secrets.token_urlsafe(32))
    env['MYSQL_PWD'] = env['MYSQL_ROOT_PASSWORD']
    env.update(HT_DEV_RESET_DATABASE=reset.DATABASE, HT_DEV_RESET_HOST='127.0.0.1',
               HT_DEV_RESET_USER='root', HT_DEV_RESET_PORT='3306')
    os.environ.update({k: env[k] for k in ('MYSQL_PWD', 'HT_DEV_RESET_DATABASE', 'HT_DEV_RESET_HOST', 'HT_DEV_RESET_USER', 'HT_DEV_RESET_PORT')})
    owned = None
    db = None
    evidence = []
    try:
        run(['docker', 'image', 'inspect', 'mysql:8.4'])
        owned = run(['docker', 'run', '-d', '--name', container, '-e', 'MYSQL_ROOT_PASSWORD',
                     '--mount', 'type=bind,source=' + str(root / 'data') + ',target=/var/lib/mysql',
                     'mysql:8.4'], env=env).decode().strip()
        reset.require(len(owned) == 64, 'container_identity_missing')
        for _ in range(120):
            ready = subprocess.run(['docker', 'exec', '-e', 'MYSQL_PWD', container, 'mysqladmin',
                                    '--no-defaults', '-h127.0.0.1', '-uroot', 'ping'],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
            if ready.returncode == 0:
                break
            time.sleep(1)
        else:
            raise reset.Refused('mysql_start_timeout')
        # No published host port; only the owned container is reachable by this executor.
        run(['docker', 'exec', '-i', '-e', 'MYSQL_PWD', container, 'mysql', '--no-defaults', '-h127.0.0.1', '-uroot'],
            input=('CREATE DATABASE ' + reset.DATABASE + ';').encode(), env=env)
        migrations = reset.REPO / 'backend/src/main/resources/db/migration'
        sql = ''
        for version in range(1, 15):
            files = list(migrations.glob('V' + str(version) + '__*.sql'))
            reset.require(len(files) == 1, 'migration_missing')
            sql += files[0].read_text(encoding='utf-8') + '\n'
        run(['docker', 'exec', '-i', '-e', 'MYSQL_PWD', container, 'mysql', '--no-defaults', '-h127.0.0.1', '-uroot', reset.DATABASE], input=sql.encode(), env=env)
        opts = SimpleNamespace(docker_container=container, mysql='mysql', mysqldump='mysqldump',
                               accounts=[30], keep=[], output='', backup=None, synthetic_run=run_id, apply=False)
        db = reset.Mysql(opts)
        db.query('CREATE TABLE dev_reset_fixture (run_id CHAR(32) NOT NULL) ENGINE=InnoDB')
        db.query("INSERT INTO dev_reset_fixture VALUES ('" + run_id + "')")
        seed(db)
        def snapshot():
            # Hash opaque dump, never emit rows/credentials to output.
            return hashlib.sha256(run(reset.command(opts, dump=True) + ['--skip-comments', '--skip-dump-date'], env=env)).hexdigest()
        before = snapshot()
        accounts_before = [{'id': int(line.split('\t')[0]), 'role': line.split('\t')[1]}
                           for line in db.query('SELECT id, role FROM account ORDER BY id')]
        opts.output = str(root / 'dryrun.json')
        reset.execute(opts)
        assert before == snapshot()
        evidence.append('default dryrun: complete dump unchanged')
        for target in (13, 20, 40, 30):
            opts.accounts = [target]
            opts.keep = [30] if target == 30 else []
            opts.output = str(root / ('protected-' + str(target) + '.json'))
            try:
                reset.execute(opts)
                raise AssertionError('protected target accepted')
            except reset.Refused:
                pass
        opts.accounts, opts.keep = [30], []
        evidence.append('13/20/ADMIN/keep targets refused')
        db.query("INSERT INTO profile_access(id,account_id,profile_id,relationship,access_status,created_at,updated_at) VALUES(2,31,300,'OTHER','REVOKED',NOW(),NOW())")
        opts.output = str(root / 'shared.json')
        try:
            reset.execute(opts)
            raise AssertionError('shared profile accepted')
        except reset.Refused:
            pass
        db.query('DELETE FROM profile_access WHERE id=2')
        db.query("INSERT INTO invitation(id,issuer_account_id,token_digest,used_by,created_at,updated_at) VALUES(1,30,'synthetic',13,NOW(),NOW())")
        opts.output = str(root / 'invitation.json')
        try:
            reset.execute(opts)
            raise AssertionError('protected invitation accepted')
        except reset.Refused:
            pass
        db.query('DELETE FROM invitation WHERE id=1')
        evidence.append('shared historical access and protected invitation boundaries refused')
        # A real SQL failure after first DML must abort connection and roll back that DML.
        baseline = snapshot()
        db.query('START TRANSACTION')
        rows, fks = reset.load(db, True)
        selected, _ = reset.plan(rows, fks, {30}, set())
        statements = reset.delete_sql(selected)
        db.query(statements[0])
        try:
            db.query('DELETE FROM dev_reset_nonexistent_table')
            raise AssertionError('fault injection did not fail')
        except reset.Refused:
            pass
        db.close()
        db = reset.Mysql(opts)
        assert baseline == snapshot()
        evidence.append('real SQL error after cycle-breaking DML: complete dump unchanged (rollback)')
        opts.apply = True
        db.query('CREATE DATABASE healthtrace_dev_reset_inbound_test')
        db.query('CREATE TABLE healthtrace_dev_reset_inbound_test.guard (id BIGINT PRIMARY KEY, account_id BIGINT, FOREIGN KEY(account_id) REFERENCES healthtrace_dev_reset_test.account(id) ON DELETE CASCADE) ENGINE=InnoDB')
        db.query('INSERT INTO healthtrace_dev_reset_inbound_test.guard VALUES(1,30)')
        opts.output, opts.backup = str(root / 'inbound-refused.json'), str(root / 'before-inbound-refused.sql')
        inbound_baseline = snapshot()
        try:
            reset.execute(opts)
            raise AssertionError('external cascade accepted')
        except reset.Refused:
            pass
        assert inbound_baseline == snapshot()
        assert db.query('SELECT COUNT(*) FROM healthtrace_dev_reset_inbound_test.guard') == ['1']
        db.query('DROP DATABASE healthtrace_dev_reset_inbound_test')
        evidence.append('external schema inbound ON DELETE CASCADE: backed-up apply refused, both schemas unchanged')
        db.query("UPDATE photo SET object_key='' WHERE id=1")
        opts.output, opts.backup = str(root / 'bad-key.json'), str(root / 'before-bad-key.sql')
        bad_key_baseline = snapshot()
        try:
            reset.execute(opts)
            raise AssertionError('bad object key accepted')
        except reset.Refused:
            pass
        assert bad_key_baseline == snapshot()
        db.query("UPDATE photo SET object_key='synthetic/a.enc' WHERE id=1")
        evidence.append('object key collection failure: backed-up apply refused, complete dump unchanged')
        opts.output, opts.backup = str(root / 'failed-apply.json'), str(root / 'before-failed-apply.sql')
        actual_delete_sql = reset.delete_sql
        def injected_failure(selected):
            statements = actual_delete_sql(selected)
            return statements[:1] + ['DELETE FROM dev_reset_nonexistent_table'] + statements[1:]
        with patch.object(reset, 'delete_sql', side_effect=injected_failure):
            try:
                reset.execute(opts)
                raise AssertionError('apply fault injection did not fail')
            except reset.Refused:
                pass
        assert baseline == snapshot()
        evidence.append('execute apply SQL fault after first DML: rollback verified by complete dump')
        opts.output, opts.backup = str(root / 'apply.json'), str(root / 'before-apply.sql')
        real_open = Path.open
        def output_failure(path, mode='r', *a, **kw):
            if path == Path(opts.output) and mode == 'w':
                raise OSError('synthetic output fault')
            return real_open(path, mode, *a, **kw)
        with patch.object(Path, 'open', output_failure):
            try:
                reset.execute(opts)
                raise AssertionError('post-commit output injection did not fail')
            except OSError:
                pass
        evidence.append('post-commit output failure: explicit COMMITTED diagnostic, database remains committed')
        assert db.query('SELECT id FROM account ORDER BY id') == ['13', '20', '31', '40']
        assert db.query('SELECT COUNT(*) FROM observation') == ['0']
        for table in ('audit_event', 'deletion_ledger', 'storage_purge_task'):
            assert db.query('SELECT COUNT(*) FROM ' + table) == ['1']
        assert json.loads((root / 'apply.json').read_text())['candidate_orphan_object_keys'] == ['synthetic/a.enc']
        opts.output, opts.backup = str(root / 'repeat.json'), str(root / 'before-repeat.sql')
        reset.execute(opts)
        assert all(x == 0 for x in json.loads((root / 'repeat.json').read_text())['counts'].values())
        assert hashlib.sha256(encrypted.read_bytes()).hexdigest() == original_hash
        evidence.extend(['apply with backup: revision chain deleted, protected accounts retained, audit/ledger/outbox untouched',
                         'repeated apply: all zero counts; synthetic encrypted file unchanged'])
        (root / 'evidence.json').write_text(json.dumps({'passed': evidence, 'database': reset.DATABASE,
            'accounts_before': accounts_before,
            'accounts_after': [{'id': int(line.split('\t')[0]), 'role': line.split('\t')[1]}
                               for line in db.query('SELECT id, role FROM account ORDER BY id')],
            'dryrun_dump_sha256_before_and_after': before, 'rollback_dump_sha256_before_and_after': baseline,
            'encrypted_placeholder_sha256_before_and_after': original_hash}, indent=2), encoding='utf-8')
    finally:
        cleanup(db, owned, env)
    print(json.dumps({'passed': evidence}))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('INTEGRATION_FAILED:' + (str(error) if isinstance(error, reset.Refused) else type(error).__name__), file=sys.stderr)
        sys.exit(2)
