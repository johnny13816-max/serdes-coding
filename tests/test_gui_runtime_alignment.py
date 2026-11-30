from pathlib import Path
from dataclasses import fields

import numpy as np
import pytest

from serdes_coding.interfaces.com_config_conversion_gui import (
    _profile_runtime_note, _resolve_effective_settings, _runtime_display_area, _runtime_path,
)
from serdes_coding.io.com_excel_io_178A import excel_to_config_178A, _resolve_project_profile_178A
from serdes_coding.models.com_178a.config import COMAlgorithmPolicyConfig, COMNumericalControlConfig, COMRunProfiles
from serdes_coding.search.com_search_178A import COMSearchConfig
from serdes_coding.io.conversion.adhoc_to_project import _read_project_schema
from serdes_coding.io.conversion.existing_project import load_existing_project


ROOT = Path(__file__).resolve().parents[1]


def test_workbook_fields_show_actual_runtime_owner():
    fields = _read_project_schema(ROOT / 'cases/_templates/178A/config.xlsx')
    lookup = {f.identity: f for f in fields}
    cases = {
        ('fixed_config', 'ctle_pulse_realization'): ('alg', 'cfg.alg.ctle_pulse_realization'),
        ('fixed_config', 'eq_ch_imp_len'): ('num', 'cfg.num.eq_ch_imp_len'),
        ('fixed_config', 'response_tap_threshold'): ('num', 'cfg.num.response_tap_threshold'),
        ('run_config', 'search_sweep.floating_mode'): ('alg', 'cfg.alg.floating_mode'),
        ('run_config', 'single_run.pmf_keep_mass'): ('num', 'cfg.num.pmf_keep_mass'),
        ('run_config', 'search_final.target'): ('exe', 'cfg.exe.target'),
        ('run_config', 'search_sweep.pos_sweep_method'): ('srch', 'cfg.srch.pos_sweep_method'),
        ('search_config', 'g_1'): ('srch', 'cfg.srch.g_DC_values'),
        ('fixed_config', 'mlsd_trunc_len'): (None, 'cfg.mlsd.trunc_len'),
        ('fixed_config', 'sparam_frequency_limit_GHz'): (None, 'cfg.channel.sparam_frequency_limit_Hz'),
    }
    for identity, (area, path) in cases.items():
        field = lookup[identity]
        assert _runtime_path(field, '178A') == path
        if area:
            assert _runtime_display_area(field, '178A') == area
    assert _runtime_display_area(lookup['run_config', 'control.execution_profile'], '178A') == 'metadata'


def test_effective_summary_distinguishes_shared_and_mode_specific_values():
    source = ROOT / 'cases/sicopr_akinwale_vendorx_22db/178A/config.xlsx'
    draft = load_existing_project(source, ROOT)
    summary = _resolve_effective_settings(draft)
    common, modes = summary.split('=== 各模式不同的實際設定 ===')
    assert "'cfg.alg.ctle_pulse_realization': 'bilinear_iir'" in common
    assert "'cfg.num.eq_ch_imp_len': 'truncated'" in common
    assert '=== single_run ===' in modes and '=== search_sweep ===' in modes and '=== search_final ===' in modes
    assert "'cfg.alg.floating_mode':" in modes
    assert 'cfg.srch.pos_sweep_method' in modes
    assert 'Profile 覆蓋（原始值 → 實際值）' in modes
    assert 'cfg.src.channel' in common
    assert 'GUI single run 使用 fixed config 固定值' in summary


def test_effective_summary_keeps_single_run_fixed_when_search_candidate_differs():
    draft = load_existing_project(
        ROOT / 'cases/sicopr_akinwale_vendorx_22db/178A/config.xlsx', ROOT,
    )
    for name in ('c_m2', 'c_m1', 'c_1', 'g_1', 'g_2'):
        draft.get('search_config', name + '.enabled').value = False
    draft.get('search_config', 'c_m2.enabled').value = True
    draft.get('search_config', 'c_m2').value = '0.12'
    summary = _resolve_effective_settings(draft)
    assert 'search 範圍共有 1 組候選值' in summary
    assert "'cfg.filter.c_m2': 0.0" in summary
    assert "'cfg.srch.c_m2_values': 0.0" in summary


def test_effective_summary_reports_single_run_error_even_when_search_has_many_candidates():
    draft = load_existing_project(
        ROOT / 'cases/sicopr_akinwale_vendorx_22db/178A/config.xlsx', ROOT,
    )
    draft.get('fixed_config', 'mlsd_enable').value = False
    draft.get('run_config', 'single_run.target').value = 'mlsd'
    summary = _resolve_effective_settings(draft)
    assert "single_run: target='mlsd' requires cfg.mlsd.enable=True" in summary
    assert '=== search_sweep ===' in summary


def test_every_template_runtime_path_exists_in_resolved_config():
    cfg = excel_to_config_178A(str(ROOT / 'cases/sicopr_akinwale_vendorx_22db/178A/config.xlsx'))
    for field in _read_project_schema(ROOT / 'cases/_templates/178A/config.xlsx'):
        path = _runtime_path(field, '178A').split('（')[0]
        if field.domain in {'intrinsic', 'algorithm_policy', 'numerical_control', 'search', 'execution'}:
            if field.identity != ('run_config', 'control.execution_profile'):
                assert path.startswith('cfg.'), (field.identity, path)
        if not path.startswith('cfg.'):
            continue
        obj = cfg
        for name in path.split('.')[1:]:
            assert hasattr(obj, name), (field.identity, path, name)
            obj = getattr(obj, name)


def test_standard_grid_note_matches_mode_resolver():
    fields = _read_project_schema(ROOT / 'cases/_templates/178A/config.xlsx')
    field = next(f for f in fields if f.identity == ('fixed_config', 'adc_input_pmf_grid.rule'))
    note = _profile_runtime_note(field, 'project_standard')
    _, profiles, _, _, _ = _resolve_project_profile_178A(
        {}, COMRunProfiles(), COMNumericalControlConfig(), 1e-4, 'project_standard',
    )
    for mode in ('single_run', 'search_sweep', 'search_final'):
        rule = getattr(profiles, mode).adc_input_pmf_grid.rule
        assert f'{mode}={rule}' in note
    assert _profile_runtime_note(field, 'custom') == ''


def test_each_configurable_runtime_domain_field_has_a_project_gui_path():
    fields_in_project = _read_project_schema(ROOT / 'cases/_templates/178A/config.xlsx')
    paths = {_runtime_path(field, '178A').split('（')[0] for field in fields_in_project}
    for domain, config_type in (('alg', COMAlgorithmPolicyConfig),
                                ('num', COMNumericalControlConfig),
                                ('srch', COMSearchConfig)):
        for item in fields(config_type):
            path = f'cfg.{domain}.{item.name}'
            assert path in paths or any(p.startswith(path + '.') for p in paths), path


def test_gui_profile_mode_locks_only_the_profile_controlled_grid_rule():
    import tkinter as tk
    from serdes_coding.interfaces.com_config_conversion_gui import COMConfigConversionGui

    root = tk.Tk()
    root.withdraw()
    try:
        gui = COMConfigConversionGui(root)
        assert gui.channel_editor.values['Port Order'].get() == '0,1,2,3'
        assert 'S2P/S4P' in str(gui.channel_editor.path_label.cget('text'))
        gui.existing_draft = load_existing_project(
            ROOT / 'cases/sicopr_akinwale_vendorx_22db/178A/config.xlsx', ROOT,
        )
        gui.aligned_to_sicopr.set(False)
        gui._toggle_alignment()
        gui.project_profile.set('project_standard')
        gui._profile_changed()
        tree = gui.trees['alg_num']
        item = next(item for (owner, item), field in gui.row_fields.items()
                    if owner is tree and field.parameter == 'adc_input_pmf_grid.rule')
        tree.selection_set(item)
        gui._select_tree(tree)
        assert str(gui.value_editor.cget('state')) == 'disabled'
        assert 'search_sweep=relative_As' in tree.item(item, 'values')[-1]
        gui.project_profile.set('custom')
        gui._profile_changed()
        item = next(item for (owner, item), field in gui.row_fields.items()
                    if owner is tree and field.parameter == 'adc_input_pmf_grid.rule')
        tree.selection_set(item)
        gui._select_tree(tree)
        assert str(gui.value_editor.cget('state')) == 'readonly'
    finally:
        root.destroy()


@pytest.mark.parametrize('profile', ['custom', 'project_standard', 'sicopr_reference_v1'])
def test_project_gui_runtime_values_follow_profile_and_mode(profile, tmp_path):
    """Compare every fixed ALG/NUM and per-mode row, not just path existence."""
    from serdes_coding.io.com_excel_common import _resolve_channel_path
    from serdes_coding.io.com_excel_io_178A import PROJECT_STANDARD_ADC_RULES
    from serdes_coding.interfaces.com_config_conversion_gui import _aligned_field_value
    from serdes_coding.io.conversion.existing_project import _write_values

    source = ROOT / 'cases/sicopr_akinwale_vendorx_22db/178A/config.xlsx'
    project_fields = _read_project_schema(source)
    for field in project_fields:
        if field.sheet == 'channels' and field.parameter.endswith('.S4P Path') and field.value:
            field.value = _resolve_channel_path(source, str(field.value))
        if field.identity == ('run_config', 'control.execution_profile'):
            field.value = profile
    output = tmp_path / 'config.xlsx'
    _write_values(source, output, project_fields)

    for mode in ('single_run', 'search_sweep', 'search_final'):
        cfg = excel_to_config_178A(str(output), run_mode=mode)
        for field in project_fields:
            path = _runtime_path(field, '178A').split('（')[0]
            if field.sheet == 'fixed_config' and path.startswith(('cfg.alg.', 'cfg.num.')):
                expected = field.value
                if profile == 'sicopr_reference_v1':
                    locked, forced = _aligned_field_value(field)
                    if locked:
                        expected = forced
                if profile == 'project_standard' and field.parameter == 'adc_input_pmf_grid.rule':
                    expected = PROJECT_STANDARD_ADC_RULES[mode]
                actual = cfg
                for name in path.split('.')[1:]:
                    actual = getattr(actual, name)
                assert actual == expected, (profile, mode, field.identity, actual, expected)
            elif field.sheet == 'run_config' and field.parameter.startswith(mode + '.'):
                actual = cfg
                for name in path.split('.')[1:]:
                    actual = getattr(actual, name)
                locked, forced = _aligned_field_value(field)
                expected = forced if profile == 'sicopr_reference_v1' and locked else field.value
                assert actual == expected, (profile, mode, field.identity, actual, expected)


def test_physical_project_values_resolve_to_runtime_with_documented_conversions():
    source = ROOT / 'cases/sicopr_akinwale_vendorx_22db/178A/config.xlsx'
    cfg = excel_to_config_178A(str(source))
    for field in _read_project_schema(source):
        path = _runtime_path(field, '178A')
        if field.sheet != 'fixed_config' or not path.startswith('cfg.'):
            continue
        if path.startswith(('cfg.alg.', 'cfg.num.')):
            continue
        actual = cfg
        for name in path.split('.')[1:]:
            actual = getattr(actual, name)
        expected = field.value
        if field.parameter == 'sparam_frequency_limit_GHz' and expected is not None:
            expected *= 1e9
        if isinstance(actual, np.ndarray):
            if isinstance(expected, str):
                expected = [float(item) for item in expected.split(',')]
            np.testing.assert_allclose(actual, expected, err_msg=field.parameter)
        else:
            assert actual == expected, (field.identity, path, actual, expected)


@pytest.mark.parametrize('enabled', [True, False])
def test_search_axes_resolve_from_project_and_single_run_uses_physical_values(enabled, tmp_path):
    from serdes_coding.io.com_excel_common import _resolve_channel_path
    from serdes_coding.io.conversion.existing_project import _write_values

    source = ROOT / 'cases/sicopr_akinwale_vendorx_22db/178A/config.xlsx'
    project_fields = _read_project_schema(source)
    lookup = {field.identity: field for field in project_fields}
    axes = {'c_m2': 'c_m2', 'c_m1': 'c_m1', 'c_1': 'c_1',
            'g_1': 'g_DC', 'g_2': 'g_DC2'}
    for name in axes:
        lookup['search_config', name + '.enabled'].value = enabled
    for field in project_fields:
        if field.sheet == 'channels' and field.parameter.endswith('.S4P Path') and field.value:
            field.value = _resolve_channel_path(source, str(field.value))
    output = tmp_path / 'config.xlsx'
    _write_values(source, output, project_fields)
    for mode in ('single_run', 'search_sweep', 'search_final'):
        cfg = excel_to_config_178A(str(output), run_mode=mode)
        for project_name, runtime_name in axes.items():
            actual = getattr(cfg.srch, runtime_name + '_values')
            if mode == 'single_run':
                assert actual == getattr(cfg.filter, project_name)
            elif enabled:
                raw = lookup['search_config', project_name].value
                expected = [float(item) for item in str(raw).split(',')]
                np.testing.assert_allclose(actual, expected, err_msg=(mode, project_name))
            else:
                assert actual is None, (mode, project_name)
        for project_name, runtime_name in [('keep_top_n', 'keep_top_n'),
                                           ('keep_all_rows', 'keep_all_rows'),
                                           ('continue_on_error', 'continue_on_error')]:
            assert getattr(cfg.srch, runtime_name) == lookup['search_config', project_name].value
        assert cfg.srch.group_size == lookup['run_config', 'search.group_size'].value
        assert cfg.srch.final_top_k == lookup['run_config', 'search.top_k'].value


@pytest.mark.parametrize('profile', ['custom', 'project_standard', 'sicopr_reference_v1'])
def test_gui_displays_all_branch_and_mode_rows(profile):
    from unittest.mock import Mock
    from serdes_coding.interfaces.com_config_conversion_gui import (
        COMConfigConversionGui, _aligned_field_value, _display, _profile_runtime_note,
    )

    class Tree:
        def __init__(self):
            self.rows = {}

        def get_children(self):
            return ()

        def delete(self, *items):
            self.rows.clear()

        def insert(self, *args, values, **kwargs):
            item = str(len(self.rows))
            self.rows[item] = values
            return item

    gui = object.__new__(COMConfigConversionGui)
    gui.trees = {name: Tree() for name in ('mapping', 'alg_num', 'srch_exe')}
    gui.row_fields = {}
    gui.summary_text = Mock()
    gui.aligned_to_sicopr = Mock()
    gui.status_filter = Mock()
    gui.status_filter.get.return_value = '全部'
    gui.draft = None
    gui.existing_draft = load_existing_project(
        ROOT / 'cases/sicopr_akinwale_vendorx_22db/178A/config.xlsx', ROOT,
    )
    gui.existing_draft.get('run_config', 'control.execution_profile').value = profile
    gui._refresh()
    for field in gui.existing_draft.fields:
        path = _runtime_path(field, '178A')
        if not path.startswith(('cfg.alg.', 'cfg.num.', 'cfg.srch.', 'cfg.exe.')):
            continue
        destination = 'alg_num' if path.startswith(('cfg.alg.', 'cfg.num.')) else 'srch_exe'
        tree = gui.trees[destination]
        matches = [item for (owner, item), row_field in gui.row_fields.items()
                   if owner is tree and row_field is field]
        assert len(matches) == 1, (profile, field.identity, destination)
        values = tree.rows[matches[0]]
        locked, forced = _aligned_field_value(field)
        expected = forced if profile == 'sicopr_reference_v1' and locked else field.value
        assert values[6] == _display(expected), (profile, field.identity)
        note = _profile_runtime_note(field, profile)
        if note:
            assert note in values[-1]
