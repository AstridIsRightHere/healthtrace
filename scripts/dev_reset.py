#!/usr/bin/env python3
"""Fail-closed reset for an OFFLINE, disposable synthetic MySQL 8 test database.
No .env loading, application calls, filesystem-object deletion, DDL or dependency installs.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid

DATABASE = 'healthtrace_dev_reset_test'
REPO = Path(__file__).resolve().parents[1]
TABLES = ('account', 'invitation', 'auth_token', 'patient_profile', 'profile_access',
          'report', 'photo', 'ocr_job', 'observation', 'visit', 'visit_report',
          'consent_record', 'report_revision', 'followed_metric', 'temp_metric')
UNTOUCHED = {'audit_event', 'deletion_ledger', 'storage_purge_task',
             'metric_definition', 'metric_alias', 'flyway_schema_history', 'dev_reset_fixture'}
ORDER = ('visit_report', 'observation', 'report_revision', 'ocr_job', 'photo',
         'report', 'visit', 'followed_metric', 'temp_metric', 'consent_record',
         'profile_access', 'patient_profile', 'auth_token', 'invitation', 'account')


class Refused(Exception):
    pass


def require(condition, code):
    if not condition:
        raise Refused(code)


def external_path(value):
    require(Path(value).is_absolute(), 'explicit_absolute_artifact_path_required')
    path = Path(value).resolve()
    require(path != REPO and REPO not in path.parents,
            'artifact_path_must_be_outside_repository')
    require(path.drive.upper() != 'C:', 'artifact_path_must_not_use_C_drive')
    return path


def config(args):
    require(os.environ.get('HT_DEV_RESET_DATABASE') == DATABASE, 'explicit_database_required')
    require(os.environ.get('HT_DEV_RESET_HOST') in {'127.0.0.1', '::1'}, 'loopback_host_required')
    require(os.environ.get('HT_DEV_RESET_USER'), 'explicit_user_required')
    require('MYSQL_PWD' in os.environ, 'MYSQL_PWD_required')
    require(re.fullmatch(r'[0-9]{1,5}', os.environ.get('HT_DEV_RESET_PORT', '')) is not None,
            'explicit_port_required')
    require(0 < int(os.environ['HT_DEV_RESET_PORT']) < 65536, 'invalid_port')
    if args.docker_container:
        require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', args.docker_container), 'invalid_container')


def command(args, dump=False):
    binary = args.mysqldump if dump else args.mysql
    prefix = ['docker', 'exec', '-i', '-e', 'MYSQL_PWD', args.docker_container] if args.docker_container else []
    base = prefix + [binary, '--no-defaults', '--protocol=TCP',
                     '--host=' + os.environ['HT_DEV_RESET_HOST'],
                     '--port=' + os.environ['HT_DEV_RESET_PORT'],
                     '--user=' + os.environ['HT_DEV_RESET_USER']]
    if dump:
        return base + ['--single-transaction', '--skip-lock-tables', '--hex-blob',
                       '--no-tablespaces', '--set-gtid-purged=OFF', DATABASE]
    return base + ['--batch', '--raw', '--skip-column-names', '--unbuffered',
                   '--default-character-set=utf8mb4', DATABASE]


class Mysql:
    def __init__(self, args):
        # Never echo stderr: MySQL errors can contain row contents or credentials.
        self.process = subprocess.Popen(command(args), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, text=True, encoding='utf-8')

    def query(self, sql):
        marker = 'RESET_END_' + uuid.uuid4().hex
        try:
            self.process.stdin.write(sql + ";\nSELECT '" + marker + "';\n")
            self.process.stdin.flush()
            result = []
            for line in self.process.stdout:
                line = line.rstrip('\r\n')
                if line == marker:
                    return result
                result.append(line)
        except (OSError, BrokenPipeError):
            pass
        raise Refused('mysql_query_failed_transaction_not_confirmed')

    def close(self):
        try:
            self.process.stdin.close()  # disconnect rolls an open transaction back
        except OSError:
            pass  # mysql may already have exited after an SQL error
        self.process.wait(timeout=30)


def json_query(db, sql):
    return [json.loads(line) for line in db.query(sql)]


def load(db, apply):
    require(db.query('SELECT DATABASE(), @@FOREIGN_KEY_CHECKS') == [DATABASE + '\t1'],
            'database_or_foreign_key_checks_mismatch')
    tables = set(db.query('SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()'))
    require(set(TABLES) <= tables and tables <= set(TABLES) | UNTOUCHED, 'unexpected_schema_tables')
    engines = db.query("SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND (ENGINE IS NULL OR ENGINE <> 'InnoDB' OR TABLE_TYPE <> 'BASE TABLE')")
    require(not engines, 'non_transactional_tables_refused')
    require(not db.query('SELECT TRIGGER_NAME FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA=DATABASE()'),
            'triggers_refused')
    # INFORMATION_SCHEMA is privilege filtered. Require the isolated test server's root identity,
    # with global visibility, rather than pretending a scoped application user can prove absence.
    require(db.query("SELECT SUBSTRING_INDEX(CURRENT_USER(),'@',1)") == ['root'],
            'isolated_test_root_visibility_required')
    grants = db.query('SHOW GRANTS FOR CURRENT_USER()')
    require(any(' ON *.* TO ' in line and line.startswith('GRANT ') and
                ('ALL PRIVILEGES' in line.split(' ON ')[0] or
                 {'SELECT', 'REFERENCES', 'TRIGGER'} <= set(line[6:].split(' ON ')[0].split(', ')))
                for line in grants), 'global_metadata_visibility_required')
    require(not db.query('SELECT TABLE_NAME FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA=DATABASE() AND REFERENCED_TABLE_SCHEMA <> DATABASE()'),
            'cross_database_fk_refused')
    require(not db.query('SELECT TABLE_NAME FROM information_schema.KEY_COLUMN_USAGE WHERE REFERENCED_TABLE_SCHEMA=DATABASE() AND TABLE_SCHEMA<>DATABASE()'),
            'external_inbound_fk_refused')
    fks = json_query(db, "SELECT JSON_ARRAY(TABLE_NAME,COLUMN_NAME,REFERENCED_TABLE_NAME,REFERENCED_COLUMN_NAME) FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA=DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL")
    expected = {
        'invitation': {'issuer_account_id': 'account', 'used_by': 'account'},
        'auth_token': {'account_id': 'account'},
        'profile_access': {'account_id': 'account', 'profile_id': 'patient_profile'},
        'report': {'profile_id': 'patient_profile', 'created_by': 'account', 'confirmed_by': 'account'},
        'photo': {'report_id': 'report', 'profile_id': 'patient_profile'},
        'ocr_job': {'report_id': 'report', 'created_by': 'account', 'consent_record_id': 'consent_record'},
        'observation': {'report_id': 'report', 'source_photo_id': 'photo', 'supersedes_id': 'observation',
                        'created_revision_id': 'report_revision', 'retired_revision_id': 'report_revision',
                        'temp_metric_id': 'temp_metric'},
        'visit': {'profile_id': 'patient_profile', 'created_by': 'account'},
        'visit_report': {'visit_id': 'visit', 'report_id': 'report'},
        'consent_record': {'account_id': 'account', 'profile_id': 'patient_profile'},
        'report_revision': {'report_id': 'report', 'actor_account_id': 'account'},
        'followed_metric': {'profile_id': 'patient_profile', 'temp_metric_id': 'temp_metric', 'metric_code': 'metric_definition'},
        'temp_metric': {'profile_id': 'patient_profile'},
        'metric_alias': {'metric_definition_id': 'metric_definition'},
    }
    expected_fks = {(t, c, parent, 'code' if c == 'metric_code' else 'id')
                    for t, columns in expected.items() for c, parent in columns.items()}
    require({tuple(fk) for fk in fks} == expected_fks, 'schema_fk_shape_mismatch')
    require(all(re.fullmatch(r'[a-z_]+', x) for fk in fks for x in fk), 'unexpected_fk_identifier')
    require(all(fk[3] in {'id', 'code'} for fk in fks), 'unsupported_fk_shape')
    rows = {}
    for table in TABLES:
        cols = {'visit_id', 'report_id'} if table == 'visit_report' else {'id'}
        cols.update(fk[1] for fk in fks if fk[0] == table)
        if table == 'account':
            cols.add('role')
        if table == 'photo':
            cols.update(('object_key', 'preview_object_key'))
        if table == 'temp_metric':
            cols.add('origin_observation_id')  # intentional logical reference, no FK in V13
        fields = ','.join("'%s',`%s`" % (col, col) for col in sorted(cols))
        rows[table] = json_query(db, 'SELECT JSON_OBJECT(' + fields + ') FROM `' + table + '`' +
                                 (' FOR UPDATE' if apply else ''))
    return rows, fks


def plan(rows, fks, targets, keep):
    protected = {13, 20, 21} | set(keep) | {r['id'] for r in rows['account'] if r['role'] == 'ADMIN'}
    require(not targets & protected, 'protected_account_target_refused')
    selected = {table: set() for table in TABLES}
    selected['account'] = {r['id'] for r in rows['account'] if r['id'] in targets}
    # Only expand explicit ownership axes, never follow arbitrary FKs or widen targets.
    selected['patient_profile'] = {r['profile_id'] for r in rows['profile_access'] if r['account_id'] in targets}
    for table in ('report', 'visit', 'temp_metric'):
        selected[table] = {r['id'] for r in rows[table] if r['profile_id'] in selected['patient_profile']}
    for table in TABLES:
        if table in {'account', 'patient_profile', 'report', 'visit', 'temp_metric', 'visit_report'}:
            continue
        for row in rows[table]:
            hit = (row.get('account_id') in targets or
                   row.get('profile_id') in selected['patient_profile'] or
                   row.get('report_id') in selected['report'])
            if table == 'invitation':
                hit = row['issuer_account_id'] in targets or row['used_by'] in targets
            if hit:
                selected[table].add(row['id'])
    selected['visit_report'] = {(r['visit_id'], r['report_id']) for r in rows['visit_report']
                                if r['visit_id'] in selected['visit'] or r['report_id'] in selected['report']}
    # Any retained -> deleted OR deleted -> retained domain reference is an unsafe boundary.
    # Dictionary references are shared immutable lookup data, not ownership.
    for child, col, parent, parent_col in fks:
        if child not in rows:
            require(parent not in selected or not selected[parent], 'unmanaged_fk_boundary_refused')
            continue
        if parent not in selected:
            require(parent in {'metric_definition'}, 'unknown_reference_refused')
            continue
        require(parent_col == 'id', 'unsupported_domain_reference')
        for row in rows[child]:
            key = (row['visit_id'], row['report_id']) if child == 'visit_report' else row['id']
            if row.get(col) is not None:
                require((key in selected[child]) == (row[col] in selected[parent]),
                        'cross_set_reference_refused')
    for row in rows['temp_metric']:
        if row.get('origin_observation_id') is not None:
            require((row['id'] in selected['temp_metric']) ==
                    (row['origin_observation_id'] in selected['observation']), 'cross_set_logical_reference_refused')
    keys = set()
    for row in rows['photo']:
        if row['id'] in selected['photo']:
            for field in ('object_key', 'preview_object_key'):
                key = row[field]
                if key is not None:
                    require(isinstance(key, str) and key and not any(ord(c) < 32 for c in key),
                            'object_key_collection_failed')
                    keys.add(key)
    # Candidate only: exclude keys still referenced by retained original/preview rows.
    retained = {r[f] for r in rows['photo'] if r['id'] not in selected['photo']
                for f in ('object_key', 'preview_object_key') if r[f] is not None}
    return selected, sorted(keys - retained)


def delete_sql(selected):
    statements = []
    ids = selected['observation']
    if ids:
        # The only cycle is observation.supersedes_id. Keep status/retirement audit fields intact.
        statements.append('UPDATE observation SET supersedes_id=NULL WHERE supersedes_id IS NOT NULL AND id IN (' +
                          ','.join(map(str, sorted(ids))) + ')')
    for table in ORDER:
        keys = selected[table]
        if not keys:
            continue
        if table == 'visit_report':
            predicate = ' OR '.join('(visit_id=%d AND report_id=%d)' % key for key in sorted(keys))
        else:
            predicate = 'id IN (' + ','.join(map(str, sorted(keys))) + ')'
        statements.append('DELETE FROM `' + table + '` WHERE ' + predicate)
    return statements


def backup(args):
    path = external_path(args.backup)
    require(path.parent.is_dir() and not path.exists(), 'backup_path_must_be_new_with_existing_parent')
    with path.open('xb') as output:
        result = subprocess.run(command(args, dump=True), stdout=output, stderr=subprocess.DEVNULL)
        output.flush()
        os.fsync(output.fileno())
    require(result.returncode == 0 and path.stat().st_size > 100, 'backup_failed_no_apply')


def execute(args):
    config(args)
    targets = set(args.accounts or [])
    require(targets and all(x > 0 for x in targets), 'explicit_positive_account_set_required')
    artifact = external_path(args.output)
    require(artifact.parent.is_dir() and not artifact.exists(), 'output_path_must_be_new_with_existing_parent')
    require(not args.apply or (args.synthetic_run and args.backup), 'apply_requires_synthetic_run_and_backup')
    if args.apply:
        require(external_path(args.backup) != artifact, 'backup_and_output_paths_must_differ')
    db = Mysql(args)
    committed = False
    commit_attempted = False
    try:
        # Marker is created only by the separate empty-database synthetic fixture installer.
        if args.apply:
            require(re.fullmatch(r'[a-f0-9]{32}', args.synthetic_run), 'invalid_synthetic_run')
            require(db.query('SELECT run_id FROM dev_reset_fixture') == [args.synthetic_run], 'synthetic_marker_mismatch')
            backup(args)
        db.query('SET SESSION TRANSACTION ISOLATION LEVEL SERIALIZABLE')
        db.query('START TRANSACTION' + ('' if args.apply else ' READ ONLY'))
        rows, fks = load(db, args.apply)
        selected, keys = plan(rows, fks, targets, set(args.keep or []))
        payload = {'database': DATABASE, 'state': 'dryrun',
                   'counts': {t: len(v) for t, v in selected.items()},
                   'candidate_orphan_object_keys': keys, 'files_deleted': False}
        # Reserve output and prove object-key output works BEFORE any DML.
        with artifact.open('x', encoding='utf-8') as out:
            json.dump(payload, out, ensure_ascii=True, indent=2)
            out.flush()
            os.fsync(out.fileno())
        if args.apply:
            for sql in delete_sql(selected):
                db.query(sql)
            commit_attempted = True
            db.query('COMMIT')
            committed = True
            payload['state'] = 'committed'
            with artifact.open('w', encoding='utf-8') as out:
                json.dump(payload, out, ensure_ascii=True, indent=2)
                out.flush()
                os.fsync(out.fileno())
        else:
            db.query('ROLLBACK')
        print(json.dumps({'state': payload['state'], 'counts': payload['counts'], 'files_deleted': False}))
    except Exception:
        if committed:
            print('COMMITTED: post-commit output failed; database changes are NOT rolled back.', file=sys.stderr)
        elif commit_attempted:
            print('COMMIT OUTCOME UNKNOWN: inspect database; do not assume rollback.', file=sys.stderr)
        else:
            try:
                db.query('ROLLBACK')
            except Exception:
                pass
            print('NOT COMMITTED: reset refused/failed; open transaction disconnected.', file=sys.stderr)
        raise
    finally:
        db.close()


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('-Apply', '--apply', action='store_true', help='explicit write opt-in')
    p.add_argument('--accounts', nargs='+', type=int, required=True)
    p.add_argument('--keep', nargs='*', type=int, default=[])
    p.add_argument('--output', required=True, help='new JSON path outside repository, not C:')
    p.add_argument('--backup', help='new full mysqldump path outside repository, mandatory for apply')
    p.add_argument('--synthetic-run', help='fixture run id; mandatory for apply')
    p.add_argument('--mysql', default='mysql', help='existing mysql executable (absolute path allowed)')
    p.add_argument('--mysqldump', default='mysqldump')
    p.add_argument('--docker-container', help='existing isolated local test container; never starts Docker')
    return p


if __name__ == '__main__':
    try:
        execute(parser().parse_args())
    except Exception as error:
        # Do not include exception values, SQL, rows, paths or server stderr in console output.
        print('RESET_FAILED:' + (str(error) if isinstance(error, Refused) else type(error).__name__), file=sys.stderr)
        sys.exit(2)
