from __future__ import annotations

import hashlib
import io
import logging
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.build_release import (  # noqa: E402
    APP_MODULES,
    CRITICAL_FILES,
    ReleaseValidationError,
    build_release,
    build_zip_archive,
    collect_install_kit_files,
    collect_source_complete_files,
    read_version,
)


def _stage_project_with_sensitive_decoys(destination: Path) -> Path:
    staged = destination / 'staged_project'
    staged.mkdir(parents=True, exist_ok=True)
    for rel_posix in collect_source_complete_files(PROJECT_ROOT):
        src = PROJECT_ROOT / Path(rel_posix)
        dst = staged / Path(rel_posix)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    # Plant dummy private/sensitive artifacts that must NEVER leak into any .zip.
    (staged / 'data' / 'web_profile' / 'storage').mkdir(parents=True, exist_ok=True)
    (staged / 'data' / 'config.json').write_text('{"secret": "PRIVATE_CONFIG"}', encoding='utf-8')
    (staged / 'data' / 'web_profile' / 'storage' / 'Cookies').write_bytes(b'DISCORD_SESSION_COOKIE')
    (staged / 'data' / 'app.log').write_text('2026-11-30 INFO DENYED starting\n', encoding='utf-8')
    (staged / '.venv' / 'Scripts').mkdir(parents=True, exist_ok=True)
    (staged / '.venv' / 'pyvenv.cfg').write_text('home = fake\n', encoding='utf-8')
    (staged / '__pycache__').mkdir(parents=True, exist_ok=True)
    (staged / '__pycache__' / 'main.cpython-313.pyc').write_bytes(b'\x00\x01\x02\x03')
    (staged / 'residual.log').write_text('private log', encoding='utf-8')
    (staged / 'config.json.bak').write_text('backup', encoding='utf-8')
    (staged / 'PROMPT_TRAYCER_SECRET.md').write_text('internal prompt', encoding='utf-8')
    (staged / '_backups_local').mkdir(parents=True, exist_ok=True)
    (staged / '_backups_local' / 'snap.txt').write_text('local backup', encoding='utf-8')
    return staged


class ReleaseKitTests(unittest.TestCase):
    def test_build_release_generates_valid_archives_and_excludes_sensitive_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            staged = _stage_project_with_sensitive_decoys(tmp_path)
            out_dir = tmp_path / 'out_release'
            version = read_version(staged)

            artifacts = build_release(project_root=staged, output_dir=out_dir)
            for key in ('install_zip', 'source_zip', 'checksums', 'release_notes'):
                self.assertTrue(artifacts[key].is_file(), f'Missing artifact: {key}')

            for zip_key, root_prefix, expect_tests in (
                ('install_zip', f'DENYED-v{version}/', False),
                ('source_zip', f'DENYED-v{version}-source/', True),
            ):
                with zipfile.ZipFile(artifacts[zip_key], 'r') as zf:
                    self.assertIsNone(zf.testzip())
                    names = zf.namelist()
                    self.assertTrue(all(n.startswith(root_prefix) for n in names))
                    rel_names = {n[len(root_prefix):] for n in names}

                    for required in set(APP_MODULES) | set(CRITICAL_FILES):
                        self.assertIn(required, rel_names)

                    self.assertEqual('scripts/build_release.py' in rel_names, expect_tests)
                    self.assertEqual(any(r.startswith('tests/') for r in rel_names), expect_tests)

                    for member in names:
                        lower = member.lower()
                        for forbidden in (
                            '/data/', '/.venv/', '/__pycache__/', '/release/',
                            '_backups', '.log', '.bak', '.pyc', 'prompt_traycer',
                        ):
                            self.assertNotIn(forbidden, lower)

    def test_checksums_and_release_notes_match_archives_exactly(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            staged = _stage_project_with_sensitive_decoys(tmp_path)
            out_dir = tmp_path / 'out_release'
            artifacts = build_release(project_root=staged, output_dir=out_dir)

            expected = {}
            for key in ('install_zip', 'source_zip'):
                path = artifacts[key]
                expected[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()

            lines = artifacts['checksums'].read_text(encoding='utf-8').strip().splitlines()
            self.assertEqual(len(lines), 2)
            parsed = {}
            for line in lines:
                digest, filename = line.split('  ', 1)
                self.assertEqual(len(digest), 64)
                parsed[filename] = digest
            self.assertEqual(parsed, expected)

            notes = artifacts['release_notes'].read_text(encoding='utf-8')
            for filename, digest in expected.items():
                self.assertIn(filename, notes)
                self.assertIn(digest, notes)

    def test_build_release_is_byte_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            staged = _stage_project_with_sensitive_decoys(tmp_path)
            first = build_release(project_root=staged, output_dir=tmp_path / 'run1')
            second = build_release(project_root=staged, output_dir=tmp_path / 'run2')

            self.assertEqual(first['install_zip'].read_bytes(), second['install_zip'].read_bytes())
            self.assertEqual(first['source_zip'].read_bytes(), second['source_zip'].read_bytes())
            self.assertEqual(first['checksums'].read_text(encoding='utf-8'),
                             second['checksums'].read_text(encoding='utf-8'))

    def test_guardrail_blocks_forbidden_entries_and_removes_partial_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            staged = _stage_project_with_sensitive_decoys(tmp_path)
            base_files = collect_install_kit_files(staged)

            for bad_entry in ('data/config.json', '.venv/pyvenv.cfg', 'residual.log', 'PROMPT_TRAYCER_SECRET.md'):
                bad_zip = tmp_path / 'bad.zip'
                with self.assertRaises(ReleaseValidationError):
                    build_zip_archive(staged, bad_zip, 'DENYED-v1.0.0', base_files + [bad_entry])
                self.assertFalse(bad_zip.exists(), f'Incomplete zip left behind for {bad_entry}')

    def test_guardrail_blocks_local_user_paths_and_removes_partial_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            staged = _stage_project_with_sensitive_decoys(tmp_path)
            leaked_path = 'C:' + '\\Users\\' + 'AliceExample\\Desktop\\secret.txt'
            (staged / 'README.md').write_text(f'Leak: {leaked_path}\n', encoding='utf-8')

            bad_zip = tmp_path / 'leak.zip'
            with self.assertRaises(ReleaseValidationError):
                build_zip_archive(staged, bad_zip, 'DENYED-v1.0.0', collect_install_kit_files(staged))
            self.assertFalse(bad_zip.exists())

    def test_repository_gitignore_gitattributes_and_launchers(self):
        gitignore = (PROJECT_ROOT / '.gitignore').read_text(encoding='utf-8')
        for pattern in ('data/', '.venv/', 'release/', '__pycache__/', '*.log', '*.bak', 'PROMPT_TRAYCER*.md'):
            self.assertIn(pattern, gitignore)

        gitattributes = (PROJECT_ROOT / '.gitattributes').read_text(encoding='utf-8')
        for rule in ('*.bat text eol=crlf', '*.ps1 text eol=crlf'):
            self.assertIn(rule, gitattributes)

        launcher = (PROJECT_ROOT / 'lancer_denyed.bat').read_text(encoding='utf-8')
        self.assertIn('pythonw.exe', launcher)
        self.assertIn('main.py', launcher)

        uninstaller = (PROJECT_ROOT / 'scripts' / 'uninstall.ps1').read_text(encoding='utf-8')
        self.assertIn('SUPPRIMER', uninstaller)

    def test_pythonw_none_streams_are_handled_safely(self):
        from audio.wasapi_worker import run_guardian
        from main import build_log_handlers

        with tempfile.TemporaryDirectory() as tmp:
            log_file = Path(tmp) / 'app.log'
            handlers_windowless = build_log_handlers(log_file, stream=None)
            self.assertEqual(len(handlers_windowless), 1)
            logger = logging.Logger('denyed.pythonw.test')
            for h in handlers_windowless:
                logger.addHandler(h)
            try:
                logger.info('DENYED starting')
            finally:
                for h in handlers_windowless:
                    h.close()
            self.assertIn('DENYED starting', log_file.read_text(encoding='utf-8'))

            buf = io.StringIO()
            handlers_console = build_log_handlers(log_file, stream=buf)
            try:
                self.assertEqual(len(handlers_console), 2)
            finally:
                for h in handlers_console:
                    h.close()

        with patch('sys.stdin', None), patch('sys.stdout', None):
            self.assertEqual(run_guardian(), 1)


if __name__ == '__main__':
    unittest.main()
