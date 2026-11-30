from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from serdes_coding.interfaces.com_config_conversion_gui import _aligned_field_value, _policy_choices, COMConfigConversionGui
from serdes_coding.io.conversion.adhoc_to_project import _read_project_schema
from serdes_coding.io.conversion.mapping_rules import area_for


ROOT = Path(__file__).resolve().parents[1]


def test_all_template_enum_and_boolean_policy_fields_have_choices():
    for version in ('93A', '178A'):
        fields = _read_project_schema(ROOT / 'cases' / '_templates' / version / 'config.xlsx')
        for field in fields:
            if area_for(field, version) != 'policy':
                continue
            is_choice = (str(field.unit).lower() in {'enum', 'boolean'}
                         or field.parameter.endswith(('.enabled', '.target', '.floating_mode', '.pos_sweep_method')))
            if is_choice:
                assert _policy_choices(field, version), (version, field.identity)
                assert str(field.value) in _policy_choices(field, version)


def test_profile_and_targets_use_runtime_supported_options_not_stale_excel_full():
    fields = _read_project_schema(ROOT / 'cases/_templates/178A/config.xlsx')
    lookup = {field.identity: field for field in fields}
    profile = _policy_choices(lookup['run_config', 'control.execution_profile'], '178A')
    assert profile == ('project_standard', 'sicopr_reference_v1', 'custom')
    for name, expected in [('single_run.target', ('mse', 'dfe', 'mlsd', 'all_enabled')),
                           ('search_sweep.target', ('mse',)),
                           ('search_final.target', ('dfe', 'all_enabled'))]:
        assert _policy_choices(lookup['run_config', name], '178A') == expected


def test_numeric_policy_and_non_policy_fields_remain_free_input():
    fields = _read_project_schema(ROOT / 'cases/_templates/178A/config.xlsx')
    for field in fields:
        if field.parameter in ('num_trunc_ui', 'fine_grid_df', 'mlsd_trunc_len'):
            assert _policy_choices(field, '178A') == ()


def test_selecting_policy_switches_between_dropdown_and_free_entry():
    fields = _read_project_schema(ROOT / 'cases/_templates/178A/config.xlsx')
    lookup = {field.identity: field for field in fields}
    tree = Mock()
    tree.selection.return_value = ['selected']
    editor, selected, details = Mock(), Mock(), Mock()
    gui = SimpleNamespace(tree=tree, value_editor=editor, selected_value=selected,
                          details=details, existing_draft=None,
                          draft=SimpleNamespace(target_version='178A'),
                          aligned_to_sicopr=Mock(get=lambda: False),
                          _display_status=lambda field: 'success', row_fields={})
    gui.row_fields[(tree, 'selected')] = lookup['run_config', 'control.execution_profile']
    COMConfigConversionGui._select(gui)
    assert editor.configure.call_args.kwargs['state'] == 'readonly'
    assert 'sicopr_reference_v1' in editor.configure.call_args.kwargs['values']
    gui.row_fields[(tree, 'selected')] = lookup['fixed_config', 'num_trunc_ui']
    COMConfigConversionGui._select(gui)
    assert editor.configure.call_args.kwargs == {'values': (), 'state': 'normal'}


def test_aligned_fields_show_effective_value_and_cannot_be_edited():
    fields = _read_project_schema(ROOT / 'cases/_templates/178A/config.xlsx')
    lookup = {field.identity: field for field in fields}
    locked = lookup['fixed_config', 'eq_ch_imp_len']
    assert _aligned_field_value(locked) == (True, 'truncated')
    assert _aligned_field_value(lookup['run_config', 'single_run.target']) == (False, None)
    tree = Mock()
    tree.selection.return_value = ['selected']
    editor, selected, details = Mock(), Mock(), Mock()
    gui = SimpleNamespace(tree=tree, value_editor=editor, selected_value=selected,
                          details=details, existing_draft=None,
                          draft=SimpleNamespace(target_version='178A'),
                          aligned_to_sicopr=Mock(get=lambda: True),
                          _display_status=lambda field: 'success',
                          row_fields={(tree, 'selected'): locked})
    COMConfigConversionGui._select(gui)
    assert editor.configure.call_args.kwargs['state'] == 'disabled'
    selected.set.assert_called_with('truncated')


def test_alignment_toggle_restores_the_previous_unaligned_profile():
    profile = SimpleNamespace(sheet='run_config', parameter='control.execution_profile', value='custom')
    active = SimpleNamespace(fields=[profile], set_override=Mock())
    selected = Mock()
    selected.get.return_value = True
    gui = SimpleNamespace(existing_draft=None, draft=active, aligned_to_sicopr=selected,
                          _unaligned_profile='custom', _refresh=Mock(), dirty=False)
    COMConfigConversionGui._toggle_alignment(gui)
    active.set_override.assert_called_with('run_config', 'control.execution_profile', 'sicopr_reference_v1')
    selected.get.return_value = False
    COMConfigConversionGui._toggle_alignment(gui)
    active.set_override.assert_called_with('run_config', 'control.execution_profile', 'custom')
