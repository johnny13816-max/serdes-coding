from pathlib import Path
from unittest.mock import Mock

import pytest

from serdes_coding.interfaces.com_config_conversion_gui import COMConfigConversionGui
from serdes_coding.io.conversion.existing_project import load_existing_project
from serdes_coding.io.conversion.mapping_rules import area_for


ROOT = Path(__file__).resolve().parents[1]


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


@pytest.mark.parametrize('filter_name', ['fail', 'empty', 'success'])
def test_filtered_mapping_contains_only_matching_mapping_rows(filter_name):
    gui = object.__new__(COMConfigConversionGui)
    gui.trees = {name: Tree() for name in ('mapping', 'alg_num', 'srch_exe', 'baseline')}
    gui.row_fields = {}
    gui.summary_text = Mock()
    gui.aligned_to_sicopr = Mock()
    gui.status_filter = Mock(get=lambda: filter_name)
    gui.draft = None
    gui.existing_draft = load_existing_project(
        ROOT / 'cases/sicopr_akinwale_vendorx_22db/178A/config.xlsx', ROOT,
    )
    gui._refresh()
    mapping = gui.trees['mapping']
    for (tree, _), field in gui.row_fields.items():
        if tree is mapping:
            assert area_for(field, '178A') == 'mapping'
            assert gui._display_status(field) == filter_name


def test_unfiltered_mapping_keeps_fixed_single_run_values():
    gui = object.__new__(COMConfigConversionGui)
    gui.trees = {name: Tree() for name in ('mapping', 'alg_num', 'srch_exe', 'baseline')}
    gui.row_fields = {}
    gui.summary_text = Mock()
    gui.aligned_to_sicopr = Mock()
    gui.status_filter = Mock(get=lambda: '全部')
    gui.draft = None
    gui.existing_draft = load_existing_project(
        ROOT / 'cases/sicopr_akinwale_vendorx_22db/178A/config.xlsx', ROOT,
    )
    gui._refresh()
    mapping = gui.trees['mapping']
    names = {field.parameter for (tree, _), field in gui.row_fields.items() if tree is mapping}
    assert {'c_m2', 'c_m1', 'c_1', 'g_1', 'g_2'} <= names
