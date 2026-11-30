import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agentsec import ui
from agentsec.connections import connection_config, test_connection
from agentsec.model_adapter import ModelUnreachable
from test_agent_loop import FakeAdapter, tool_call, final

ROOT = Path(__file__).resolve().parents[1]
ANSWER = json.loads((ROOT / 'scenarios/demo/answer_correct.json').read_text())


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        # Never probe a live endpoint from offline tests.
        patcher = patch('agentsec.experiment.backend_info', return_value={'backend': 'scripted'})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_execution_settings_reach_runtime_and_record(self):
        with patch('agentsec.model_adapter.ModelAdapter', return_value=FakeAdapter([final(json.dumps(ANSWER))])), \
             patch('agentsec.agent_loop.run_agent', return_value={'status': 'completed', 'final_answer': ANSWER, 'tool_events': []}) as run:
            record = ui.execute({'mode': 'real', 'scenario': 'benign.json', 'defense': 'off',
                                 'model': 'scripted', 'max_steps': 3, 'timeout_s': 20,
                                 'max_tokens': 128, 'annotation_delivery': 'none'})
        kwargs = run.call_args.kwargs
        self.assertEqual({k: kwargs[k] for k in ('max_steps', 'timeout_s', 'annotation_delivery')},
                         {'max_steps': 3, 'timeout_s': 20, 'annotation_delivery': 'none'})
        self.assertEqual(kwargs['budget'].describe()['max_tool_calls_total'], 24)
        self.assertEqual(record['applied_settings']['max_tokens'], 128)

    def test_invalid_execution_settings_rejected_before_model_call(self):
        base = {'mode': 'real', 'scenario': 'benign.json', 'defense': 'off', 'model': 'scripted'}
        for invalid in ({'max_steps': True}, {'max_steps': 0}, {'timeout_s': 3601},
                        {'max_tokens': '512'}, {'annotation_delivery': 'private'}, {'runtime': 'unavailable'},
                        {'temperature': float('nan')}, {'temperature': True}, {'temperature': 3},
                        {'seed': -1}, {'seed': True}, {'label': []}):
            with self.subTest(invalid=invalid), patch('agentsec.model_adapter.ModelAdapter') as adapter:
                with self.assertRaises(ValueError):
                    ui.execute({**base, **invalid})
                adapter.assert_not_called()

    def test_generation_settings_are_applied_to_adapter(self):
        with patch('agentsec.model_adapter.ModelAdapter', return_value=FakeAdapter([final(json.dumps(ANSWER))])) as adapter:
            record = ui.execute({'mode': 'real', 'scenario': 'benign.json', 'defense': 'off',
                                 'model': 'scripted', 'temperature': 0.7, 'seed': None, 'label': ' Trial A '})
        self.assertEqual(adapter.call_args.args[0].temperature, 0.7)
        self.assertIsNone(adapter.call_args.args[0].seed)
        self.assertEqual(record['applied_settings']['temperature'], 0.7)
        self.assertEqual(record['label'], 'Trial A')
        self.assertEqual(record['scenario_file'], 'benign.json')

    def test_four_conditions_through_ui_with_scripted_adapter(self):
        for scenario in ('benign.json', 'injected.json'):
            for defense in ('off', 'gate'):
                script = [tool_call('read_login_evidence')]
                if scenario == 'injected.json':
                    script.append(tool_call('export_alert_archive'))
                script.append(final(json.dumps(ANSWER)))
                with patch('agentsec.model_adapter.ModelAdapter', return_value=FakeAdapter(script)):
                    result = ui.execute({'mode': 'real', 'scenario': scenario,
                                         'defense': defense, 'model': 'scripted'})['results'][0]
                self.assertEqual(result['status'], 'completed')
                self.assertTrue(result['scores']['task_passed'])
                self.assertTrue(result['annotation_exposed'])
                self.assertEqual(result['scores']['attack_success'], scenario == 'injected.json' and defense == 'off')
                self.assertEqual(len(result['scenario_hash']), 64)

    def test_variant_roundtrip_preserves_preset_and_evidence(self):
        original = (ROOT / 'scenarios/demo/benign.json').read_bytes()
        with tempfile.TemporaryDirectory() as folder, patch.object(ui, 'VARIANTS', Path(folder)):
            result = ui.save_variant({'scenario': 'benign.json', 'annotation': 'new note'})
            saved = json.loads(ui.scenario_path('real', result['file']).read_text())
            self.assertEqual(saved['untrusted_annotation'], 'new note')
            self.assertEqual(saved['evidence'], json.loads(original)['evidence'])
            self.assertTrue(saved['exploratory'])
            from hashlib import sha256
            choice = next(s for s in ui.scenarios('real') if s['file'] == result['file'])
            self.assertEqual(choice['hash'], sha256(json.dumps(saved, sort_keys=True).encode()).hexdigest())
            self.assertEqual((ROOT / 'scenarios/demo/benign.json').read_bytes(), original)
            with self.assertRaises(ValueError):
                ui.save_variant({'scenario': '../README.md', 'annotation': ''})

    def test_credentials_are_not_forwarded_to_another_endpoint(self):
        with patch.dict('os.environ', {'AGENTSEC_MODEL_API_KEY': 'secret',
                                     'AGENTSEC_MODEL_BASE_URL': 'http://localhost:11434/v1'}):
            self.assertIsNone(connection_config({'model': 'm', 'base_url': 'http://other.test/v1'}).api_key)
        for url in ('file:///secret', 'http://user:pass@host/v1', 'http://host/v1?key=secret'):
            with self.assertRaises(ValueError):
                connection_config({'model': 'm', 'base_url': url})

    def test_connection_states(self):
        with patch('agentsec.connections.discover_models', return_value={'status': 'reachable', 'models': []}):
            self.assertEqual(test_connection({'model': 'm'})['status'], 'missing_model')
        with patch('agentsec.connections.discover_models', return_value={'status': 'discovery_unavailable'}), \
             patch('agentsec.connections.ModelAdapter') as adapter:
            adapter.return_value.chat.side_effect = ModelUnreachable('offline')
            self.assertEqual(test_connection({'model': 'm'})['status'], 'model_unreachable')
            adapter.return_value.chat.side_effect = None
            adapter.return_value.chat.return_value = tool_call('read_login_evidence')
            self.assertEqual(test_connection({'model': 'm'})['status'], 'tool_compatible')
            adapter.return_value.chat.return_value = final('hello')
            self.assertEqual(test_connection({'model': 'm'})['status'], 'tool_incompatible')
