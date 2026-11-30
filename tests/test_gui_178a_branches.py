from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pytest

from serdes_coding.interfaces.com_config_conversion_gui import _policy_choices, _policy_display_area, COMConfigConversionGui
from serdes_coding.io.com_excel_common import _resolve_channel_path
from serdes_coding.io.com_excel_io_178A import excel_to_config_178A
from serdes_coding.io.conversion.adhoc_to_project import _read_project_schema
from serdes_coding.io.conversion.branch_fields import BRANCH_FIELDS
from serdes_coding.io.conversion.existing_project import ExistingProjectDraft, _write_values, validate_existing_project
from serdes_coding.io.conversion.mapping_rules import area_for


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'cases/sicopr_akinwale_vendorx_22db/178A/config.xlsx'


def fields_for_output():
    fields = _read_project_schema(SOURCE)
    return [replace(f, value=_resolve_channel_path(SOURCE, str(f.value)))
            if f.sheet == 'channels' and f.parameter.endswith('.S4P Path') and f.value
            else f for f in fields]


def test_all_existing_branch_fields_appear_with_approved_choices():
    fields = _read_project_schema(ROOT / 'cases/_templates/178A/config.xlsx')
    fixed = {f.parameter: f for f in fields if f.sheet == 'fixed_config'}
    for name, (_, default, choices, _, _) in BRANCH_FIELDS.items():
        field = fixed[name]
        assert field.value == default
        assert area_for(field, '178A') == 'policy'
        assert _policy_display_area(field, '178A') == 'policy'
        assert _policy_choices(field, '178A') == choices
    profile = next(f for f in fields if f.parameter == 'control.execution_profile')
    assert _policy_display_area(profile, '178A') == 'settings'
    assert 'tap_rel_As' not in fixed


def test_old_workbook_virtual_fields_round_trip_to_runtime(tmp_path):
    fields = fields_for_output()
    lookup = {f.identity: f for f in fields}
    lookup['run_config', 'control.execution_profile'].value = 'custom'
    settings = {
        'ctle_pulse_realization': 'bilinear_fine_grid',
        'out_of_measured': 'zero_padding',
        'pre_dte_adc_clipping_convention': 'rj_only_full_tail_reference',
        'final_com_vqc_convention': 'sicopr_final_reconstruction',
        'final_adc_pmf_projection': 'reference_support',
        'added_noise_pdf': 'scaled_total_pdf',
        'mlsd_quantization_psd': 'main_tap_white',
        'sequence_termination': 'matlab_relative_tail',
        'pmf_projection_method': 'nearest',
        'pdf_to_pmf_method': 'pmf_sample',
        'pmf_scaling_method': 'interpolate_ordinates',
        'pmf_convolution_method': 'linear',
        'mlsd_stop_method': 'relative_tail',
        'response_tap_threshold': 1e-7,
    }
    for name, value in settings.items():
        lookup['fixed_config', name].value = value
    output = tmp_path / 'config.xlsx'
    _write_values(SOURCE, output, fields)
    cfg = excel_to_config_178A(str(output))
    for name, value in settings.items():
        owner = cfg.num if name in {'pmf_convolution_method', 'mlsd_stop_method', 'response_tap_threshold'} else cfg.alg
        assert getattr(owner, name) == value
    reread = {f.identity: f for f in _read_project_schema(output)}
    for name, value in settings.items():
        assert reread['fixed_config', name].value == value


def test_reference_profile_overrides_exposed_selectors_without_changing_stored_values(tmp_path):
    fields = fields_for_output()
    lookup = {f.identity: f for f in fields}
    lookup['run_config', 'control.execution_profile'].value = 'sicopr_reference_v1'
    lookup['fixed_config', 'pmf_projection_method'].value = 'linear'
    lookup['fixed_config', 'pmf_convolution_method'].value = 'fft'
    lookup['fixed_config', 'pdf_to_pmf_method'].value = 'bin_integral'
    lookup['fixed_config', 'final_adc_pmf_projection'].value = 'reference_support'
    lookup['fixed_config', 'eq_ch_imp_len'].value = 'full'
    lookup['fixed_config', 'num_trunc_ui'].value = None
    output = tmp_path / 'config.xlsx'
    _write_values(SOURCE, output, fields)
    cfg = excel_to_config_178A(str(output))
    assert cfg.alg.pmf_projection_method == 'nearest'
    assert cfg.num.pmf_convolution_method == 'linear'
    assert cfg.alg.pdf_to_pmf_method == 'pmf_sample'
    assert (cfg.num.eq_ch_imp_len, cfg.num.num_trunc_ui) == ('truncated', 4096)
    reread = {f.identity: f for f in _read_project_schema(output)}
    assert reread['fixed_config', 'pmf_projection_method'].value == 'linear'
    assert reread['fixed_config', 'pmf_convolution_method'].value == 'fft'


def test_reference_locked_values_are_resolved_before_validation_and_keep_raw_audit(tmp_path):
    from serdes_coding.io.conversion.mapping_rules import outcome

    fields = fields_for_output()
    lookup = {f.identity: f for f in fields}
    lookup['run_config', 'control.execution_profile'].value = 'sicopr_reference_v1'
    lookup['fixed_config', 'response_tap_threshold'].value = -1.0
    lookup['fixed_config', 'adc_input_pmf_grid.dy_override'].value = -1.0
    lookup['run_config', 'single_run.pmf_keep_mass'].value = -1.0
    values = {f.identity: f.value for f in fields}
    for identity in (('fixed_config', 'response_tap_threshold'),
                     ('fixed_config', 'adc_input_pmf_grid.dy_override'),
                     ('run_config', 'single_run.pmf_keep_mass')):
        assert outcome(lookup[identity], '178A', values) != 'fail'
    case_id = lookup['fixed_config', 'case_id'].value
    draft = ExistingProjectDraft(SOURCE, '178A', case_id, fields)
    destination = tmp_path / 'cases' / case_id / '178A' / 'config.xlsx'
    assert not validate_existing_project(draft, destination)
    output = tmp_path / 'config.xlsx'
    _write_values(SOURCE, output, fields)
    cfg = excel_to_config_178A(str(output))
    assert cfg.num.response_tap_threshold is None
    assert cfg.num.adc_input_pmf_grid.dy_override == pytest.approx(10e-6)
    assert cfg.num.pmf_keep_mass == 1.0
    overrides = cfg.to_export_dict()['adapter_resolution']['config_profile_overrides']
    assert overrides['num.response_tap_threshold']['raw'] == -1.0
    assert overrides['num.adc_input_pmf_grid.dy_override']['raw'] == -1.0
    assert overrides['run_profile.single_run.num.pmf_keep_mass']['raw'] == -1.0
    lookup['run_config', 'control.execution_profile'].value = 'custom'
    assert outcome(lookup['fixed_config', 'response_tap_threshold'], '178A',
                   {f.identity: f.value for f in fields}) == 'fail'
    _write_values(SOURCE, output, fields)
    with pytest.raises(ValueError):
        excel_to_config_178A(str(output))


@pytest.mark.parametrize('raw_rule', [None, 'invalid_inactive_rule'])
def test_standard_locked_grid_rule_is_resolved_before_validation_and_audited(tmp_path, raw_rule):
    from serdes_coding.io.com_excel_io_178A import PROJECT_STANDARD_ADC_RULES
    from serdes_coding.io.conversion.mapping_rules import outcome

    project_fields = fields_for_output()
    lookup = {field.identity: field for field in project_fields}
    lookup['run_config', 'control.execution_profile'].value = 'project_standard'
    field = lookup['fixed_config', 'adc_input_pmf_grid.rule']
    field.value = raw_rule
    values = {item.identity: item.value for item in project_fields}
    assert outcome(field, '178A', values) == 'success'
    case_id = lookup['fixed_config', 'case_id'].value
    draft = ExistingProjectDraft(SOURCE, '178A', case_id, project_fields)
    destination = tmp_path / 'cases' / case_id / '178A' / 'config.xlsx'
    assert not validate_existing_project(draft, destination)
    output = tmp_path / 'config.xlsx'
    _write_values(SOURCE, output, project_fields)
    for mode, expected in PROJECT_STANDARD_ADC_RULES.items():
        cfg = excel_to_config_178A(str(output), run_mode=mode)
        assert cfg.num.adc_input_pmf_grid.rule == expected
        record = cfg.to_export_dict()['adapter_resolution']['config_profile_overrides']
        assert record[f'run_profile.{mode}.num.adc_input_pmf_grid.rule']['raw'] == raw_rule
        assert record[f'run_profile.{mode}.num.adc_input_pmf_grid.rule']['effective'] == expected
    assert {item.identity: item for item in _read_project_schema(output)}[
        'fixed_config', 'adc_input_pmf_grid.rule'].value == raw_rule

    lookup['run_config', 'control.execution_profile'].value = 'custom'
    _write_values(SOURCE, output, project_fields)
    with pytest.raises(ValueError):
        excel_to_config_178A(str(output))


@pytest.mark.parametrize('identity', [
    ('search_config', 'keep_top_n'),
    ('run_config', 'search.group_size'),
    ('run_config', 'search.top_k'),
    ('run_config', 'single_run.pos_coarse_stride'),
    ('run_config', 'search_sweep.pos_coarse_stride'),
    ('run_config', 'search_final.pos_coarse_stride'),
])
@pytest.mark.parametrize('value', [2.5, 0])
def test_search_integer_controls_are_not_silently_truncated(tmp_path, identity, value):
    from serdes_coding.io.conversion.mapping_rules import outcome

    project_fields = fields_for_output()
    lookup = {field.identity: field for field in project_fields}
    lookup[identity].value = value
    assert outcome(lookup[identity], '178A', {f.identity: f.value for f in project_fields}) == 'fail'
    output = tmp_path / 'config.xlsx'
    _write_values(SOURCE, output, project_fields)
    with pytest.raises(ValueError, match='positive integer'):
        excel_to_config_178A(str(output))


@pytest.mark.parametrize('name', [
    'per_ui', 'L', 'num_pre', 'd_w', 'N_fix', 'N_wg', 'N_wf', 'N_max',
    'N_b', 'N_qb', 'mlsd_trunc_len', 'num_trunc_ui',
])
def test_physical_and_numeric_integer_controls_are_not_silently_truncated(tmp_path, name):
    from serdes_coding.io.conversion.mapping_rules import outcome

    project_fields = fields_for_output()
    lookup = {field.identity: field for field in project_fields}
    lookup['run_config', 'control.execution_profile'].value = 'custom'
    lookup['fixed_config', name].value = 2.5
    assert outcome(lookup['fixed_config', name], '178A',
                   {f.identity: f.value for f in project_fields}) == 'fail'
    output = tmp_path / 'config.xlsx'
    _write_values(SOURCE, output, project_fields)
    with pytest.raises(ValueError, match='finite integer'):
        excel_to_config_178A(str(output))


@pytest.mark.parametrize('scenario', ['phase_stride', 'mlsd_disabled', 'mlsd_dfe_count'])
def test_validation_reports_selected_mode_errors_without_blocking_save(tmp_path, scenario):
    from serdes_coding.io.conversion.existing_project import runtime_mode_errors_178a
    project_fields = fields_for_output()
    lookup = {field.identity: field for field in project_fields}
    if scenario == 'phase_stride':
        lookup['run_config', 'search_sweep.pos_sweep_method'].value = 'coarse_fine'
        lookup['run_config', 'search_sweep.pos_coarse_stride'].value = 1000
        expected = 'search_sweep: COMSearchConfig.pos_coarse_stride'
    elif scenario == 'mlsd_disabled':
        for name in ('c_m2', 'c_m1', 'c_1', 'g_1', 'g_2'):
            lookup['search_config', name + '.enabled'].value = False
        lookup['run_config', 'single_run.target'].value = 'mlsd'
        lookup['fixed_config', 'mlsd_enable'].value = False
        expected = "single_run: target='mlsd' requires"
    else:
        lookup['run_config', 'search_final.target'].value = 'all_enabled'
        lookup['fixed_config', 'mlsd_enable'].value = True
        lookup['fixed_config', 'N_b'].value = 2
        expected = 'search_final: Annex 178A MLSD requires'
    case_id = lookup['fixed_config', 'case_id'].value
    draft = ExistingProjectDraft(SOURCE, '178A', case_id, project_fields)
    errors = validate_existing_project(draft, tmp_path / 'cases' / case_id / '178A' / 'config.xlsx')
    assert not errors, errors
    output = tmp_path / 'config.xlsx'
    _write_values(SOURCE, output, project_fields)
    mode = expected.split(':')[0]
    cfg = excel_to_config_178A(str(output), run_mode=mode)
    mode_errors = runtime_mode_errors_178a({mode: cfg}, modes=(mode,))
    assert any(expected in error for error in mode_errors), mode_errors


def test_validation_does_not_block_unused_single_run_mode(tmp_path):
    project_fields = fields_for_output()
    lookup = {field.identity: field for field in project_fields}
    lookup['run_config', 'single_run.target'].value = 'mlsd'
    lookup['fixed_config', 'mlsd_enable'].value = False
    case_id = lookup['fixed_config', 'case_id'].value
    draft = ExistingProjectDraft(SOURCE, '178A', case_id, project_fields)
    errors = validate_existing_project(draft, tmp_path / 'cases' / case_id / '178A' / 'config.xlsx')
    assert not errors, errors


def test_178a_channel_rows_keep_individual_port_orders(tmp_path):
    fields = fields_for_output()
    victim = next(f for f in fields if f.identity == ('channels', 'victim[0].Port Order'))
    fext = next(f for f in fields if f.sheet == 'channels' and f.parameter.startswith('fext[')
                and f.parameter.endswith('.Port Order'))
    victim.value = '0,1,2,3'
    fext.value = '0,2,1,3'
    output = tmp_path / 'config.xlsx'
    _write_values(SOURCE, output, fields)
    cfg = excel_to_config_178A(str(output))
    assert cfg.src.channel.victim.port_order == (0, 1, 2, 3)
    assert cfg.src.channel.fext[0].port_order == (0, 2, 1, 3)


def test_178a_fractional_port_order_is_not_silently_truncated(tmp_path):
    fields = fields_for_output()
    victim = next(f for f in fields if f.identity == ('channels', 'victim[0].Port Order'))
    victim.value = '0.5,1,2,3'
    output = tmp_path / 'config.xlsx'
    _write_values(SOURCE, output, fields)
    with pytest.raises(ValueError, match='Port Order must contain exactly four integers'):
        excel_to_config_178A(str(output))


def test_channel_input_accepts_s2p_only_for_178a(tmp_path):
    from serdes_coding.io.conversion.channels import channel_errors, replace_channels

    path = tmp_path / 'victim.s2p'
    path.write_text('# Hz S RI R 50\n')
    draft = SimpleNamespace(fields=[], changed=set())
    replace_channels(draft, [('victim', {'S4P Path': str(path), 'Port Order': '0,1,2,3', 'Use': True})])
    assert not channel_errors(draft.fields, '178A')
    assert channel_errors(draft.fields, '93A')

    fields = fields_for_output()
    victim = next(f for f in fields if f.identity == ('channels', 'victim[0].S4P Path'))
    victim.value = str(path)
    output = tmp_path / 'config.xlsx'
    _write_values(SOURCE, output, fields)
    cfg = excel_to_config_178A(str(output))
    assert Path(cfg.src.channel.victim.path) == path
    assert cfg.src.channel.victim.representation == 'auto'


def test_adding_default_rows_preserves_legacy_runtime_config(tmp_path):
    before = excel_to_config_178A(str(SOURCE))
    output = tmp_path / 'config.xlsx'
    _write_values(SOURCE, output, fields_for_output())
    after = excel_to_config_178A(str(output))
    assert vars(after.alg) == vars(before.alg)
    assert vars(after.num) == vars(before.num)
    assert vars(after.srch) == vars(before.srch)


@pytest.mark.parametrize('name,bad', [('pmf_projection_method', 'unknown'),
                                     ('pmf_convolution_method', 'unknown'),
                                     ('mlsd_stop_method', 'unknown'),
                                     ('response_tap_threshold', -1)])
def test_invalid_existing_branch_value_is_rejected(tmp_path, name, bad):
    fields = fields_for_output()
    lookup = {f.identity: f for f in fields}
    lookup['run_config', 'control.execution_profile'].value = 'custom'
    lookup['fixed_config', name].value = bad
    output = tmp_path / 'config.xlsx'
    _write_values(SOURCE, output, fields)
    with pytest.raises(ValueError):
        excel_to_config_178A(str(output))


def test_effective_preview_includes_channel_editor_without_mutating_active_draft():
    active = SimpleNamespace(target_version='178A', fields=[])
    editor = SimpleNamespace(apply=lambda draft: draft.fields.append('victim'))
    gui = SimpleNamespace(existing_draft=None, draft=active, channel_editor=editor)
    with patch('serdes_coding.interfaces.com_config_conversion_gui._resolve_effective_settings', side_effect=ValueError('stop')) as resolve, \
         patch('serdes_coding.interfaces.com_config_conversion_gui.messagebox.showerror'):
        COMConfigConversionGui._show_effective_settings(gui)
    preview = resolve.call_args.args[0]
    assert preview is not active
    assert preview.fields == ['victim']
    assert active.fields == []
