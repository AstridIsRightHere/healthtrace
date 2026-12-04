#!/usr/bin/env python3
"""Mock-only cleanup fault injection; never starts Docker or MySQL."""
import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

import dev_reset_integration as integration


class CleanupTests(unittest.TestCase):
    owned = 'a1' * 32

    def test_cleanup_failure_matrix_preserves_failure_and_exact_identity(self):
        for body_fails in (False, True):
            for close_fails in (False, True):
                for remove_fails in (False, True):
                    with self.subTest(body=body_fails, close=close_fails, remove=remove_fails):
                        body_error = RuntimeError('synthetic main failure')
                        close_error = OSError('synthetic close failure')
                        db = Mock()
                        db.close.side_effect = close_error if close_fails else None
                        env = {'MYSQL_PWD': 'synthetic'}
                        completed = False
                        caught = None
                        with patch.object(integration.subprocess, 'run', return_value=
                                          subprocess.CompletedProcess([], int(remove_fails), b'')) as docker:
                            try:
                                try:
                                    if body_fails:
                                        raise body_error
                                finally:
                                    integration.cleanup(db, self.owned, env)
                                completed = True
                            except Exception as error:
                                caught = error
                        db.close.assert_called_once_with()
                        docker.assert_called_once_with(
                            ['docker', 'rm', '-f', self.owned], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                        self.assertEqual(completed, not (body_fails or close_fails or remove_fails))
                        if remove_fails:
                            self.assertIsInstance(caught, integration.reset.Refused)
                            self.assertEqual(str(caught), 'integration_command_failed')
                        elif close_fails:
                            self.assertIs(caught, close_error)
                        elif body_fails:
                            self.assertIs(caught, body_error)
                        else:
                            self.assertIsNone(caught)
                        # Nested finally retains earlier errors in the exception chain.
                        chain = []
                        while caught is not None:
                            chain.append(caught)
                            caught = caught.__context__
                        if body_fails:
                            self.assertIn(body_error, chain)
                        if close_fails:
                            self.assertIn(close_error, chain)

    def test_cleanup_without_owned_container_never_calls_docker(self):
        db = Mock()
        error = OSError('synthetic close failure')
        db.close.side_effect = error
        with patch.object(integration.subprocess, 'run') as docker:
            with self.assertRaises(OSError) as caught:
                integration.cleanup(db, None, {})
        self.assertIs(caught.exception, error)
        docker.assert_not_called()

    def test_cleanup_without_database_still_removes_owned_container(self):
        with patch.object(integration.subprocess, 'run', return_value=
                          subprocess.CompletedProcess([], 0, b'')) as docker:
            integration.cleanup(None, self.owned, {})
        self.assertEqual(docker.call_args.args[0], ['docker', 'rm', '-f', self.owned])

    def test_main_failure_attempts_exact_removal_despite_close_failure(self):
        for close_fails in (False, True):
            for remove_fails in (False, True):
                with self.subTest(close=close_fails, remove=remove_fails):
                    # Use a new external D: artifact directory, never repository/C: temp.
                    with tempfile.TemporaryDirectory(prefix='ht-cleanup-test-', dir='D:/') as temp:
                        artifacts = str(Path(temp) / 'artifacts')
                        db = Mock()
                        body_error = RuntimeError('synthetic main failure')
                        close_error = OSError('synthetic close failure')
                        db.query.side_effect = body_error
                        db.close.side_effect = close_error if close_fails else None
                        repo = MagicMock()
                        migration = Mock()
                        migration.read_text.return_value = '-- synthetic migration'
                        (repo / 'backend/src/main/resources/db/migration').glob.return_value = [migration]
                        output = io.StringIO()

                        def docker_result(cmd, **kwargs):
                            if cmd[:3] == ['docker', 'run', '-d']:
                                return subprocess.CompletedProcess(cmd, 0, (self.owned + '\n').encode())
                            if cmd[:3] == ['docker', 'rm', '-f']:
                                return subprocess.CompletedProcess(cmd, int(remove_fails), b'')
                            return subprocess.CompletedProcess(cmd, 0, b'')

                        with patch.dict(os.environ), \
                             patch.object(sys, 'argv', ['dev_reset_integration.py', '--artifacts', artifacts]), \
                             patch.object(integration.reset, 'REPO', repo), \
                             patch.object(integration.reset, 'Mysql', return_value=db), \
                             patch.object(integration.subprocess, 'run', side_effect=docker_result) as docker, \
                             contextlib.redirect_stdout(output):
                            with self.assertRaises(Exception) as caught:
                                integration.main()
                        removals = [call for call in docker.call_args_list
                                    if call.args[0][:3] == ['docker', 'rm', '-f']]
                        self.assertEqual(len(removals), 1)
                        self.assertEqual(removals[0].args[0], ['docker', 'rm', '-f', self.owned])
                        db.close.assert_called_once_with()
                        self.assertNotIn('passed', output.getvalue())
                        if remove_fails:
                            self.assertIsInstance(caught.exception, integration.reset.Refused)
                        elif close_fails:
                            self.assertIs(caught.exception, close_error)
                        else:
                            self.assertIs(caught.exception, body_error)


if __name__ == '__main__':
    unittest.main()
