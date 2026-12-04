"""Offline unit tests: python -B -m unittest discover -s scripts -p test_dev_reset.py -v"""
import copy
import unittest
from unittest.mock import patch
import dev_reset as reset


FKS = [('profile_access', 'account_id', 'account', 'id'),
       ('profile_access', 'profile_id', 'patient_profile', 'id'),
       ('report', 'profile_id', 'patient_profile', 'id'),
       ('report', 'created_by', 'account', 'id'),
       ('photo', 'report_id', 'report', 'id'),
       ('photo', 'profile_id', 'patient_profile', 'id'),
       ('observation', 'report_id', 'report', 'id'),
       ('observation', 'supersedes_id', 'observation', 'id'),
       ('invitation', 'issuer_account_id', 'account', 'id'),
       ('invitation', 'used_by', 'account', 'id')]


def fixture():
    rows = {t: [] for t in reset.TABLES}
    rows['account'] = [{'id': i, 'role': 'ADMIN' if i == 40 else 'USER'} for i in (13, 20, 21, 30, 31, 40)]
    rows['patient_profile'] = [{'id': 300}]
    rows['profile_access'] = [{'id': 1, 'account_id': 30, 'profile_id': 300}]
    rows['report'] = [{'id': 1, 'profile_id': 300, 'created_by': 30}]
    rows['photo'] = [{'id': 1, 'report_id': 1, 'profile_id': 300, 'object_key': 'synthetic/a.enc', 'preview_object_key': None}]
    rows['observation'] = [{'id': 1, 'report_id': 1, 'supersedes_id': None}, {'id': 2, 'report_id': 1, 'supersedes_id': 1}]
    return rows


class SafetyTests(unittest.TestCase):
    def test_default_is_dryrun(self):
        self.assertFalse(reset.parser().parse_args(['--accounts', '30', '--output', 'D:/outside.json']).apply)

    def test_protected_and_keep(self):
        for target in (13, 20, 21, 40, 30):
            with self.subTest(target=target), self.assertRaises(reset.Refused):
                reset.plan(fixture(), FKS, {target}, {30})

    def test_shared_profile_refused_without_expansion(self):
        rows = fixture()
        rows['profile_access'].append({'id': 2, 'account_id': 31, 'profile_id': 300})
        with self.assertRaises(reset.Refused):
            reset.plan(rows, FKS, {30}, set())

    def test_cross_invitation_refused(self):
        rows = fixture()
        rows['invitation'] = [{'id': 1, 'issuer_account_id': 30, 'used_by': 13}]
        with self.assertRaises(reset.Refused):
            reset.plan(rows, FKS, {30}, set())

    def test_retained_observation_reference_refused(self):
        rows = fixture()
        rows['observation'].append({'id': 3, 'report_id': 999, 'supersedes_id': 2})
        with self.assertRaises(reset.Refused):
            reset.plan(rows, FKS, {30}, set())

    def test_key_collection_failure(self):
        rows = fixture()
        rows['photo'][0]['object_key'] = ''
        with self.assertRaises(reset.Refused):
            reset.plan(rows, FKS, {30}, set())

    def test_minimal_cycle_break_and_no_filesystem_delete(self):
        rows = fixture()
        before = copy.deepcopy(rows)
        selected, keys = reset.plan(rows, FKS, {30}, set())
        sql = reset.delete_sql(selected)
        self.assertEqual(before, rows)
        self.assertEqual(['synthetic/a.enc'], keys)
        self.assertTrue(sql[0].startswith('UPDATE observation SET supersedes_id=NULL'))
        text = '\n'.join(sql).lower()
        for forbidden in ('truncate', 'auto_increment', 'foreign_key_checks', 'audit_event', 'deletion_ledger', 'storage_purge_task', 'status='):
            self.assertNotIn(forbidden, text)
        self.assertLess(text.index('delete from `observation`'), text.index('delete from `report_revision`') if 'delete from `report_revision`' in text else len(text))

    def test_repeated_empty_target_is_noop(self):
        rows = {t: [] for t in reset.TABLES}
        selected, keys = reset.plan(rows, FKS, {30}, set())
        self.assertEqual([], reset.delete_sql(selected))
        self.assertEqual([], keys)

    def test_missing_target_rejected_by_parser(self):
        from contextlib import redirect_stderr
        from io import StringIO
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            reset.parser().parse_args(['--output', 'D:/outside.json'])

    def test_artifacts_relative_repository_and_C_rejected(self):
        for path in ('relative.json', str(reset.REPO / 'output.json'), 'C:/forbidden.json'):
            with self.subTest(path=path), self.assertRaises(reset.Refused):
                reset.external_path(path)

    def test_environment_fail_closed(self):
        args = reset.parser().parse_args(['--accounts', '30', '--output', 'D:/outside.json'])
        for env in ({}, {'HT_DEV_RESET_DATABASE': 'healthtrace'}, {'HT_DEV_RESET_DATABASE': reset.DATABASE, 'HT_DEV_RESET_HOST': 'remote'}):
            with patch.dict(reset.os.environ, env, clear=True), self.assertRaises(reset.Refused):
                reset.config(args)


if __name__ == '__main__':
    unittest.main()
