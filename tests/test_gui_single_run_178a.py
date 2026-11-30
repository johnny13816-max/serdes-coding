from pathlib import Path
from queue import Queue
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from serdes_coding.interfaces import com_config_conversion_gui as gui_module
from serdes_coding.interfaces import com_single_run_178a as runner


def test_runner_uses_single_run_and_exports_without_replacing_existing(tmp_path, monkeypatch):
    from serdes_coding.io.conversion import existing_project
    source = tmp_path / 'case' / '178A' / 'config.xlsx'
    source.parent.mkdir(parents=True)
    source.write_bytes(b'workbook')
    output = source.parent / 'results' / 'new_run'
    cfg = Mock()
    status = SimpleNamespace(final_COM=2.5, export=Mock())
    load = Mock(return_value=cfg)
    model = Mock(return_value=SimpleNamespace(run=Mock(return_value=status)))
    report = Mock()
    monkeypatch.setattr(runner, 'excel_to_config_178A', load)
    monkeypatch.setattr(runner, 'COM', model)
    monkeypatch.setattr(runner, 'COMReport178A', report)
    monkeypatch.setattr(existing_project, 'runtime_mode_errors_178a', lambda *a, **k: ())

    runner.run_saved_single(source, output)
    load.assert_called_once_with(str(source), run_mode='single_run')
    model.return_value.run.assert_called_once_with(progress=True)
    assert (output / 'config_input.xlsx').read_bytes() == b'workbook'
    cfg.export.assert_called_once_with(str(output))
    status.export.assert_called_once_with(str(output))
    report.return_value.export_single_run.assert_called_once_with(output)
    with pytest.raises(FileExistsError):
        runner.run_saved_single(source, output)
    assert model.call_count == 1


def test_runner_rejects_changed_config_before_creating_output(tmp_path):
    source = tmp_path / 'case' / '178A' / 'config.xlsx'
    source.parent.mkdir(parents=True)
    source.write_bytes(b'changed')
    output = source.parent / 'results' / 'new_run'
    with pytest.raises(RuntimeError, match='changed after Run'):
        runner.run_saved_single(source, output, expected_sha256='old-hash')
    assert not output.exists()


def test_runner_checks_single_run_not_search_mode_before_creating_output(tmp_path, monkeypatch):
    source = tmp_path / 'case' / '178A' / 'config.xlsx'
    source.parent.mkdir(parents=True)
    source.write_bytes(b'workbook')
    output = source.parent / 'results' / 'new_run'
    cfg = SimpleNamespace(
        srch=SimpleNamespace(pos_sweep_method='each_phase', pos_coarse_stride=4),
        link=SimpleNamespace(per_ui=32), exe=SimpleNamespace(target='mlsd'),
        mlsd=SimpleNamespace(enable=False), dte=SimpleNamespace(N_b=1),
    )
    monkeypatch.setattr(runner, 'excel_to_config_178A', lambda *a, **k: cfg)
    with pytest.raises(ValueError, match="single_run: target='mlsd'"):
        runner.run_saved_single(source, output)
    assert not output.exists()


def test_gui_refuses_unsaved_changes(monkeypatch):
    gui = object.__new__(gui_module.COMConfigConversionGui)
    gui._single_run_active = False
    gui.existing_draft = SimpleNamespace(target_version='178A')
    gui.draft = None
    gui.dirty = True
    error = Mock()
    monkeypatch.setattr(gui_module.messagebox, 'showerror', error)
    gui._start_single_run()
    assert 'Save the project config' in error.call_args.args[1]


def test_gui_background_runs_saved_case_and_reports_success(tmp_path, monkeypatch):
    case = tmp_path / 'cases' / 'case1' / '178A'
    case.mkdir(parents=True)
    (case / 'config.xlsx').write_bytes(b'config')
    gui = object.__new__(gui_module.COMConfigConversionGui)
    gui._single_run_active = False
    gui._single_run_events = Queue()
    gui._single_run_output = None
    gui.existing_draft = SimpleNamespace(target_version='178A')
    gui.draft = None
    gui.dirty = False
    gui.case_id = Mock()
    gui.case_id.get.return_value = 'case1'
    gui.single_run_button = Mock()
    gui.open_results_button = Mock()
    gui.single_run_status = Mock()
    gui.single_run_log = Mock()
    gui.root = Mock()
    monkeypatch.setattr(gui_module, 'PROJECT_ROOT', tmp_path)
    monkeypatch.setattr(gui_module.messagebox, 'askyesno', lambda *a: True)
    process = SimpleNamespace(stdout=iter(['running\n', 'done\n']), wait=lambda: 0)
    popen = Mock(return_value=process)
    monkeypatch.setattr(gui_module.subprocess, 'Popen', popen)

    class ImmediateThread:
        def __init__(self, target, daemon):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(gui_module, 'Thread', ImmediateThread)
    gui._start_single_run()
    cmd = popen.call_args.args[0]
    assert cmd[cmd.index('--config') + 1] == str(case / 'config.xlsx')
    assert 'com_single_run_178a' in cmd[3]
    assert gui._single_run_active
    gui._poll_single_run()
    assert not gui._single_run_active
    assert gui.single_run_status.set.call_args.args[0].startswith('Complete:')


def test_gui_failure_exposes_log_and_partial_output(tmp_path, monkeypatch):
    gui = object.__new__(gui_module.COMConfigConversionGui)
    gui._single_run_active = True
    gui._single_run_events = Queue()
    gui._single_run_events.put(('log', 'configuration failed\n'))
    gui._single_run_events.put(('done', 1))
    gui._single_run_output = tmp_path
    gui.single_run_button = Mock()
    gui.open_results_button = Mock()
    gui.single_run_status = Mock()
    gui.single_run_log = Mock()
    gui.root = Mock()
    showerror = Mock()
    monkeypatch.setattr(gui_module.messagebox, 'showerror', showerror)
    gui._poll_single_run()
    assert not gui._single_run_active
    assert 'see log' in gui.single_run_status.set.call_args.args[0]
    assert 'code 1' in showerror.call_args.args[1]
    gui.open_results_button.configure.assert_called_with(state='normal')
