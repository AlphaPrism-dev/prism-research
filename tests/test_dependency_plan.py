"""Constructed dependency and cache identity checks; no original firmware needed."""
import contextlib
import hashlib
import io
import json
import os
import shlex
import unittest
from unittest import mock
import uuid

from project_paths import PROJECT_ROOT
from tools.research import dependency_plan, elf_inventory
from tools.research.dependency_plan import Planner, analyze_function, batch_command
from tools.research.rea_evidence_cache import EvidenceCache
from tools.research.toolchain import rea_profile
try:
    from tests.test_storage_trace import module_fixture
except ModuleNotFoundError as exc:
    if exc.name not in ("tests", "tests.test_storage_trace"):
        raise
    from test_storage_trace import module_fixture


class DependencyPlannerTests(unittest.TestCase):
    def setUp(self):
        self.root = PROJECT_ROOT / 'artifacts/tests/dependency-plan' / uuid.uuid4().hex
        self.target = 'firmware/fixture.ko'
        (self.root / 'firmware').mkdir(parents=True)
        self.raw = module_fixture()
        (self.root / self.target).write_bytes(self.raw)
        self.entries = [{'path': self.target, 'sha256': hashlib.sha256(self.raw).hexdigest()}]

    def planner(self):
        return Planner(self.root, self.entries, self.root / 'artifacts/cache')

    def test_isolated_inventory_feeds_a_native_plan_and_warm_cache(self):
        separate = "artifacts/analyst's first scan"
        inventory = self.root / separate / 'elf-inventory.json'
        with mock.patch.object(elf_inventory, 'PROJECT_ROOT', self.root), \
                mock.patch.object(dependency_plan, 'PROJECT_ROOT', self.root), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(elf_inventory.main(['--root', 'firmware', '--report-dir', separate]), 0)
            row, = json.loads(inventory.read_bytes())['entries']
            self.assertEqual((row['path'], row['sha256']), (self.target, self.entries[0]['sha256']))
            self.assertFalse((self.root / 'artifacts/inventory').exists())
            for attempt in range(2):
                folder = self.root / 'artifacts' / f'plan-{attempt}'
                dependency_plan.main(['--target', self.target, '--inventory', str(inventory),
                                      '--pc-offset', '0x0', '--report-dir', str(folder)])
                plan = json.loads((folder / 'plan.json').read_bytes())
                self.assertEqual(plan['seeds'], ['probe'])
                self.assertEqual(plan['cache']['static_hits'], attempt)
                self.assertEqual(len(plan['rea_queries']), 2)
                line, = plan['rea_commands']
                script = 'rea-commands.ps1' if os.name == 'nt' else 'rea-commands.sh'
                self.assertEqual((folder / script).read_text().strip(), line)
                self.assertIn(script, (folder / 'summary.md').read_text())
                if os.name == 'posix':
                    self.assertEqual(shlex.split(line)[:7],
                                     ['cd', self.root.as_posix(), '&&', 'python3', '-u', '-m',
                                      'tools.research.rea_wsl_batch'])
                    self.assertEqual(shlex.split(line)[7:11],
                                     ['--target', self.target, '--inventory', separate + '/elf-inventory.json'])

    def test_batch_quoting_keeps_root_and_symbol_as_single_arguments(self):
        root = "/mnt/c/engineer's dir"
        arguments = ['--procedure', "a'b $example"]
        posix = batch_command(root, arguments, windows=False)
        self.assertEqual(shlex.split(posix), ['cd', root, '&&', 'python3', '-u', '-m',
                                             'tools.research.rea_wsl_batch', *arguments])
        windows = batch_command(root, arguments, windows=True)
        self.assertEqual(windows, "wsl.exe --cd '/mnt/c/engineer''s dir' --exec python3 -u -m "
                         "tools.research.rea_wsl_batch '--procedure' 'a''b $example'")

    def test_original_call_relocation_and_data_literal_remain_distinct(self):
        result = analyze_function(self.raw, 'probe')
        self.assertEqual([(c['name'], c['local']) for c in result['calls']], [('external', False)])
        self.assertEqual(result['data_references'][0]['symbol_section'], '.rodata')
        self.assertEqual(result['data_references'][0]['string_candidate'], 'original-string')
        with self.assertRaisesRegex(ValueError, 'absent'):
            analyze_function(self.raw, 'missing')

    def test_cache_reuses_exact_input_and_rejects_corruption(self):
        first = self.planner()
        expected = first.node(self.target, 'probe')
        self.assertEqual(first.misses, 1)
        second = self.planner()
        self.assertEqual(second.node(self.target, 'probe'), expected)
        self.assertEqual(second.hits, 1)
        cache = next((self.root / 'artifacts/cache').rglob('*.json'))
        item = json.loads(cache.read_text())
        item['result']['calls'] = []
        cache.write_text(json.dumps(item))
        third = self.planner()
        self.assertEqual(third.node(self.target, 'probe'), expected)
        self.assertEqual((third.rejected, third.misses), (1, 1))

    def test_changed_input_is_not_hidden_by_cached_result(self):
        self.planner().node(self.target, 'probe')
        (self.root / self.target).write_bytes(self.raw + b'changed')
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
            self.planner().node(self.target, 'probe')

    def test_external_symbol_is_an_unresolved_provider_not_automatic_success(self):
        graph = self.planner().graph(self.target, ['probe'], cross_module=True)
        self.assertEqual(graph['nodes'][0]['calls'][0]['provider_candidates'], [])
        self.assertEqual(len(graph['nodes']), 1)
        with self.assertRaisesRegex(ValueError, 'limits'):
            self.planner().graph(self.target, ['probe'], depth=6)
        with self.assertRaisesRegex(ValueError, 'under artifacts'):
            Planner(self.root, self.entries, self.root / 'outside')


class RetainedEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.root = PROJECT_ROOT / 'artifacts/tests/rea-evidence' / uuid.uuid4().hex
        self.root.mkdir(parents=True)
        self.digest = 'a' * 64

    def batch(self, name='batch', profile='profile1', status='completed', subject=None,
              procedure='probe', provider_version=None):
        folder = self.root / name
        folder.mkdir()
        data = {'structuredContent': {'subject': {'digest': {'sha256': subject or self.digest}},
            'provider': {'id': 'ghidra', 'version': provider_version or rea_profile()['ghidra_version']},
            'analysis_profile': {'digest': profile},
            'operation': 'procedure_pseudo_code', 'parameters': {'procedure': procedure},
            'normalized_result': 'constructed'}}
        (folder / 'query.json').write_text(json.dumps(data))
        manifest = {'sha256': self.digest, 'source_sha256_after': self.digest,
            'source_unchanged': True, 'status': status,
            'queries': [{'file': 'query.json', 'procedure': 'probe', 'operation': 'procedure_pseudo_code'}]}
        (folder / 'manifest.json').write_text(json.dumps(manifest))
        return folder

    def lookup(self, cache):
        return cache.lookup(self.digest, 'procedure_pseudo_code', 'probe')

    def test_completed_exact_evidence_retains_original_provenance(self):
        folder = self.batch()
        hit = self.lookup(EvidenceCache(self.root))
        self.assertEqual(hit['source'], str(folder / 'query.json'))
        self.assertEqual(hit['analysis_profile'], 'profile1')

    def test_failed_wrong_subject_and_wrong_query_are_not_reused(self):
        self.batch('failed', status='failed')
        self.batch('other-subject', subject='b' * 64)
        self.batch('other-procedure', procedure='different')
        self.assertIsNone(self.lookup(EvidenceCache(self.root)))

    def test_incompatible_profiles_are_not_silently_interchanged(self):
        self.batch('first')
        self.batch('second', profile='profile2')
        self.assertIsNone(self.lookup(EvidenceCache(self.root)))

    def test_upgraded_and_legacy_providers_keep_separate_cache_entries(self):
        legacy = self.batch('legacy', provider_version='12.1.4')
        current = self.batch('current', provider_version='12.2')
        for version, folder in [('12.1.4', legacy), ('12.2', current)]:
            hit = self.lookup(EvidenceCache(self.root, provider_version=version))
            self.assertEqual(hit['source'], str(folder / 'query.json'))
        self.assertIsNone(self.lookup(EvidenceCache(self.root, provider_version='uninstalled')))

    def test_reference_escape_and_post_index_changes_are_rejected(self):
        folder = self.batch()
        cache = EvidenceCache(self.root)
        (folder / 'query.json').write_text('{}')
        self.assertIsNone(self.lookup(cache))
        manifest = json.loads((folder / 'manifest.json').read_text())
        manifest['queries'][0]['file'] = '../../outside.json'
        (folder / 'manifest.json').write_text(json.dumps(manifest))
        cache = EvidenceCache(self.root)
        self.assertIsNone(self.lookup(cache))
        self.assertEqual(len(cache.rejected), 1)


if __name__ == '__main__':
    unittest.main()
