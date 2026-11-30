import pytest
from types import SimpleNamespace
from unittest.mock import Mock

from serdes_coding.interfaces.com_config_conversion_gui import COMConfigConversionGui, _coerce_editor_value


@pytest.mark.parametrize('name', ['c_m3', 'c_m2', 'c_m1', 'c_1', 'g_1', 'g_2', 'g_DC', 'g_DC2'])
def test_fixed_filter_accepts_fractional_values_even_when_previous_is_integer(name):
    assert _coerce_editor_value('-0.02', 0, sheet='fixed_config', parameter=name) == -0.02


def test_integer_counts_remain_strict():
    with pytest.raises(ValueError):
        _coerce_editor_value('1.5', 1, sheet='fixed_config', parameter='N_b')


def test_other_editor_types_and_empty_are_unchanged():
    assert _coerce_editor_value('true', False, sheet='run_config', parameter='enabled') is True
    assert _coerce_editor_value('', 0, sheet='fixed_config', parameter='c_m1') is None
    assert _coerce_editor_value('custom', 'project_standard') == 'custom'


def test_apply_edit_saves_fractional_fixed_filter_value():
    field = SimpleNamespace(sheet='fixed_config', parameter='c_m1', value=0)
    tree = Mock()
    tree.selection.return_value = ['row']
    draft = SimpleNamespace(fields=[], set_override=Mock())
    gui = SimpleNamespace(tree=tree, existing_draft=None, draft=draft,
                          row_fields={(tree, 'row'): field},
                          aligned_to_sicopr=Mock(get=lambda: False),
                          selected_value=Mock(get=lambda: '-0.02'),
                          _refresh=Mock(), dirty=False)
    COMConfigConversionGui._apply_override(gui)
    draft.set_override.assert_called_once_with('fixed_config', 'c_m1', -0.02)
    assert gui.dirty is True
