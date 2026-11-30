"""Tk GUI for reviewing a labelled COM Ad Hoc to project-config mapping."""

from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import replace
from datetime import datetime
from hashlib import sha256
import os
from pathlib import Path
from dataclasses import is_dataclass, fields as dataclass_fields
from queue import Empty, Queue
import subprocess
import sys
import tempfile
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any, Optional
from uuid import uuid4
import numpy as np

from ..io.adhoc import list_adhoc_formats
from ..io.conversion import (
    ConversionDraft,
    build_project_config_draft,
    case_config_path,
    validate_case_id,
    write_conversion_audit,
    write_project_config,
)
from ..io.conversion.existing_project import (
    ExistingProjectDraft,
    canonical_destination,
    load_existing_project,
    save_existing_project,
    validate_existing_project,
)
from .channel_editor import ChannelEditor
from ..io.conversion.mapping_rules import area_for, outcome, array
from ..io.conversion.branch_fields import BRANCH_FIELDS
from ..io.com_excel_io_178A import PROJECT_STANDARD_ADC_RULES, aligned_project_field_value


AUTO_FORMAT = "Auto-detect exact format"
PROJECT_ROOT = Path(__file__).resolve().parents[3]
PROJECT_TEMPLATE_PATHS = {
    version: PROJECT_ROOT / "cases" / "_templates" / version / "config.xlsx"
    for version in ("93A", "178A")
}
COM_ADHOC_ROOT = PROJECT_ROOT / "reference_data" / "COM_adhoc_config"


def _aligned_field_value(field: Any) -> tuple[bool, Any]:
    return aligned_project_field_value(field.sheet, field.parameter)


def _policy_choices(field: Any, version: str) -> tuple[str, ...]:
    """Return supported choices for editable policy fields, not raw Excel lists."""
    if area_for(field, version) != 'policy':
        return ()
    name = field.parameter
    if name.endswith('.enabled') or name in {'keep_all_rows', 'continue_on_error'}:
        return ('True', 'False')
    if version != '178A':
        return ('error', 'hold', 'skrf') if name == 'missing_dc_policy' else ()
    if name in BRANCH_FIELDS:
        return BRANCH_FIELDS[name][2]
    fixed = {
        'control.execution_profile': ('project_standard', 'sicopr_reference_v1', 'custom'),
        'missing_dc_policy': ('error', 'hold', 'skrf', 'mag_phase_trend_to_dc'),
        'eq_ch_imp_len': ('full', 'truncated'),
        'path_grid_mode': ('fixed', 'adaptive'),
        'adc_input_pmf_grid.rule': ('relative_As', 'relative_As_with_cap'),
        'final_pmf_grid.rule': ('relative_As', 'relative_As_with_cap'),
        'single_run.target': ('mse', 'dfe', 'mlsd', 'all_enabled'),
        'search_sweep.target': ('mse',),
        'search_final.target': ('dfe', 'all_enabled'),
    }
    if name.endswith('.floating_mode'):
        return ('heuristic', 'simplified', 'spec-defined')
    if name.endswith('.pos_sweep_method'):
        return ('each_phase', 'coarse_fine')
    return fixed.get(name, ())


def _policy_display_area(field: Any, version: str) -> str:
    """Separate reviewed selectors from ordinary parameters and run controls."""
    if version != '178A':
        return 'policy'
    name = field.parameter
    selectors = set(BRANCH_FIELDS) | {
        'path_grid_mode', 'missing_dc_policy', 'eq_ch_imp_len',
        'adc_input_pmf_grid.rule', 'final_pmf_grid.rule',
    }
    if name in selectors or name.endswith(('.floating_mode', '.pos_sweep_method', '.pmf_keep_mass')):
        return 'policy'
    return 'settings'


def _runtime_path(field: Any, version: str) -> str:
    """Describe verified runtime ownership without treating workbook presets as runtime objects."""
    if version != '178A':
        return ''
    name, sheet = field.parameter, field.sheet
    if sheet == 'channels':
        return 'cfg.src.channel'
    if sheet == 'run_config':
        if name == 'control.execution_profile':
            return 'adapter preset（非 runtime 欄位）'
        if name in {'search.group_size', 'search.top_k'}:
            return 'cfg.srch.group_size' if name.endswith('group_size') else 'cfg.srch.final_top_k'
        part = name.rsplit('.', 1)[-1]
        domain = {'floating_mode': 'alg', 'pmf_keep_mass': 'num',
                  'pos_sweep_method': 'srch', 'pos_coarse_stride': 'srch',
                  'target': 'exe'}.get(part)
        return f'cfg.{domain}.{part}' if domain else 'adapter / 相容性設定'
    if sheet == 'search_config':
        part = name.removesuffix('.enabled')
        aliases = {'g_1': 'g_DC', 'g_2': 'g_DC2', 'g_DC': 'g_DC', 'g_DC2': 'g_DC2'}
        if part in {'c_m2', 'c_m1', 'c_1', 'g_1', 'g_2', 'g_DC', 'g_DC2'}:
            suffix = '（決定是否啟用）' if name.endswith('.enabled') else ''
            return f'cfg.srch.{aliases.get(part, part)}_values{suffix}'
        return f'cfg.srch.{name}'
    if sheet != 'fixed_config':
        return ''
    if name in BRANCH_FIELDS:
        return f"cfg.{'alg' if BRANCH_FIELDS[name][0] == 'algorithm_policy' else 'num'}.{name}"
    if name in {'path_grid_mode', 'missing_dc_policy'}:
        return f'cfg.alg.{name}'
    if name in {'eq_ch_imp_len', 'num_trunc_ui', 'fine_grid_df', 'relative_threshold', 'absolute_threshold'} or name.startswith(('adc_input_pmf_grid.', 'final_pmf_grid.')):
        return f'cfg.num.{name}'
    if name in {'case_id', 'source_config', 'source_note', 'case_source'}:
        return 'case metadata（非 runtime 欄位）'
    if name in {'L', 'DER_0'}:
        return f'cfg.{name}'
    if name in {'fb', 'per_ui', 'target_df'}:
        return f'cfg.link.{name}'
    if name in {'c_m3', 'c_m2', 'c_m1', 'c_1', 'c_0_min', 'num_pre', 'Tr', 'fr', 'g_1', 'g_2', 'f_z1', 'f_z2', 'f_p1', 'f_p2', 'f_p3', 'A_v', 'A_fe', 'A_ne'}:
        return f'cfg.filter.{name}'
    if name in {'w_pre1_max', 'w_post1_max', 'w_fixed_rest_max', 'w_float_max', 'w_float_min', 'b_first_max', 'b_first_min', 'b_rest_max', 'b_rest_min', 'd_w', 'N_fix', 'N_wg', 'N_wf', 'N_max', 'N_b'}:
        return f'cfg.dte.{name}'
    if name in {'R_LM', 'SNR_TX', 'sigma_RJ', 'A_DD', 'eta_0', 'N_qb', 'P_qc'}:
        return f'cfg.imp.{name}'
    if name in {'mlsd_enable', 'mlsd_trunc_len', 'delta_com_an', 'minimum_com_limit'}:
        renamed = {'mlsd_enable': 'enable', 'mlsd_trunc_len': 'trunc_len'}.get(name, name)
        return f'cfg.mlsd.{renamed}'
    if name in {'R_0', 'R_d_tx', 'R_d_rx', 'sparam_frequency_limit_GHz'}:
        renamed = {'R_0': 'R0', 'sparam_frequency_limit_GHz': 'sparam_frequency_limit_Hz'}.get(name, name)
        return f'cfg.channel.{renamed}'
    if name.startswith(('txpkg_victim.', 'txpkg_fext.', 'txpkg_next.', 'rxpkg.')):
        return f'cfg.{name}'
    return 'adapter / 相容性設定'


def _runtime_display_area(field: Any, version: str) -> str:
    if version != '178A':
        return _policy_display_area(field, version)
    path = _runtime_path(field, version)
    for domain in ('alg', 'num', 'srch', 'exe'):
        if path.startswith(f'cfg.{domain}.'):
            return domain
    return 'metadata'


def _profile_runtime_note(field: Any, profile: Any) -> str:
    if (profile == 'project_standard' and field.sheet == 'fixed_config'
            and field.parameter == 'adc_input_pmf_grid.rule'):
        return ('project_standard: ' + '; '.join(
            f'{mode}={rule}' for mode, rule in PROJECT_STANDARD_ADC_RULES.items()
        ) + '（effective rule）')
    return ''


class COMConfigConversionGui:
    def __init__(self, root: tk.Tk, source: Optional[str] = None):
        self.root = root
        self.root.title("COM Project Config: Create / Inspect / Edit")
        self.root.minsize(1200, 800)
        self.draft: Optional[ConversionDraft] = None
        self.existing_draft: Optional[ExistingProjectDraft] = None
        self.row_fields: dict[str, Any] = {}
        self.dirty = False
        self._single_run_active = False
        self._single_run_events = Queue()
        self._single_run_output = None
        self._active_version = '178A'
        self.source_note = tk.StringVar()
        self.output_preview = tk.StringVar()
        self.tx_profile = tk.StringVar()
        self.rx_profile = tk.StringVar()
        self.package_selection = tk.StringVar()

        self.workflow = tk.StringVar(value="新增 config")
        self._active_workflow = self.workflow.get()
        self.source_path = tk.StringVar(value=source or "")
        self.template_display = tk.StringVar(value="")
        self.version = tk.StringVar(value="178A")
        self.case_id = tk.StringVar(value="")
        self.format_id = tk.StringVar(value=AUTO_FORMAT)
        self.status_filter = tk.StringVar(value="全部")
        self.selected_value = tk.StringVar(value="")
        self.detected_text = tk.StringVar(value="No workbook loaded.")
        self.summary_text = tk.StringVar(value="")
        self.aligned_to_sicopr = tk.BooleanVar(value=False)
        self._unaligned_profile = 'custom'
        self.project_profile = tk.StringVar(value='project_standard')

        self._build()
        self.case_id.trace_add('write', self._case_changed)
        self.source_note.trace_add('write', self._case_changed)
        self.root.protocol('WM_DELETE_WINDOW', self._close)

    def _build(self) -> None:
        self.root.rowconfigure(0, weight=1)
        self.root.columnconfigure(0, weight=1)
        viewport = ttk.Frame(self.root)
        viewport.grid(sticky='nsew')
        viewport.rowconfigure(0, weight=1)
        viewport.columnconfigure(0, weight=1)
        self.page_canvas = tk.Canvas(viewport, highlightthickness=0)
        self.page_canvas.grid(row=0, column=0, sticky='nsew')
        page_scroll = ttk.Scrollbar(viewport, orient='vertical', command=self.page_canvas.yview)
        page_scroll.grid(row=0, column=1, sticky='ns')
        self.page_canvas.configure(yscrollcommand=page_scroll.set)
        outer = ttk.Frame(self.page_canvas, padding=10)
        self._page_window = self.page_canvas.create_window((0, 0), window=outer, anchor='nw')
        self._page_outer = outer
        outer.bind('<Configure>', self._resize_page)
        self.page_canvas.bind('<Configure>', self._resize_page)
        self.root.bind_all('<MouseWheel>', self._scroll_page, add='+')
        outer.columnconfigure(1, weight=1)
        outer.rowconfigure(7, weight=1, minsize=300)

        workflow = ttk.LabelFrame(outer, text='1. Input / workflow', padding=6)
        workflow.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 8))
        ttk.Label(workflow, text="Workflow").pack(side="left")
        workflow_box = ttk.Combobox(
            workflow, textvariable=self.workflow,
            values=("新增 config", "開啟既有 config"), state="readonly", width=15,
        )
        workflow_box.pack(side="left", padx=(4, 10))
        workflow_box.bind("<<ComboboxSelected>>", lambda _event: self._workflow_changed())

        self.path_label = ttk.Label(outer, text="Ad Hoc workbook (reference_data)")
        self.path_label.grid(row=2, column=0, sticky="w")
        ttk.Entry(outer, textvariable=self.source_path,state='readonly').grid(row=2, column=1, sticky="ew", padx=6)
        self.browse_button = ttk.Button(outer, text="Browse", command=self._browse_input)
        self.browse_button.grid(row=2, column=2)

        ttk.Label(outer, text="Case config / Case ID").grid(row=1, column=0, sticky="w")
        case = ttk.Frame(outer)
        case.grid(row=1,column=1,columnspan=2,sticky='ew')
        ttk.Entry(case,textvariable=self.case_id,width=28).pack(side='left')
        ttk.Label(case,text='Source note').pack(side='left',padx=6)
        ttk.Entry(case,textvariable=self.source_note,width=65).pack(side='left',fill='x',expand=True)

        self.template_label = ttk.Label(outer, text="Project template (automatic)")
        self.template_label.grid(row=3, column=0, sticky="w")
        ttk.Entry(outer, textvariable=self.template_display, state="readonly").grid(row=3, column=1, columnspan=2, sticky="ew", padx=6)

        controls = ttk.Frame(outer)
        controls.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(8, 4))
        ttk.Label(controls, text="Version").pack(side="left")
        self.version_box = ttk.Combobox(controls, textvariable=self.version, values=("93A", "178A"), state="readonly", width=8)
        self.version_box.pack(side="left", padx=(4, 12))
        self.version_box.bind("<<ComboboxSelected>>", lambda _event: self._version_changed())
        ttk.Label(controls, text="Parser format").pack(side="left")
        self.format_box = ttk.Combobox(
            controls, textvariable=self.format_id,
            values=(AUTO_FORMAT,) + list_adhoc_formats(), state="readonly", width=54,
        )
        self.format_box.pack(side="left", padx=4)
        self.load_button = ttk.Button(controls, text="Load Mapping", command=self._load_action)
        self.load_button.pack(side="left", padx=8)
        reference=ttk.LabelFrame(outer, text='2. Source profiles and channels', padding=6)
        reference.grid(row=5,column=0,columnspan=3,sticky='ew',pady=(8, 4))
        ttk.Label(reference,textvariable=self.detected_text).pack(anchor='w')
        ttk.Label(reference,textvariable=self.output_preview).pack(anchor='w')
        package=ttk.Frame(reference);package.pack(fill='x')
        self.package_boxes=[]
        for label,var in [('TX profile',self.tx_profile),('RX profile',self.rx_profile),('Testcase',self.package_selection)]:
            ttk.Label(package,text=label).pack(side='left',padx=4)
            box=ttk.Combobox(package,textvariable=var,state='readonly',width=24)
            box.pack(side='left');box.bind('<<ComboboxSelected>>',self._package_changed)
            self.package_boxes.append(box)
        self.channel_editor=ChannelEditor(reference,PROJECT_ROOT,self._mark_dirty)
        self.channel_editor.pack(fill='x')
        filter_frame = ttk.LabelFrame(outer, text='3. Review and edit settings', padding=6)
        filter_frame.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(8, 4))
        ttk.Label(filter_frame, text="欄位狀態").pack(side="left")
        status_values = ('全部','success','fail','empty')
        box = ttk.Combobox(filter_frame, textvariable=self.status_filter, values=status_values, state="readonly", width=16)
        box.pack(side="left", padx=4)
        box.bind("<<ComboboxSelected>>", lambda _event: self._refresh())
        self.aligned_checkbox = ttk.Checkbutton(filter_frame, text='Aligned to SiCoPR',
                                                variable=self.aligned_to_sicopr,
                                                command=self._toggle_alignment)
        self.aligned_checkbox.pack(side='left', padx=12)
        ttk.Label(filter_frame, text='Project mode').pack(side='left')
        self.profile_box = ttk.Combobox(filter_frame, textvariable=self.project_profile,
                                        values=('project_standard', 'custom'),
                                        state='readonly', width=17)
        self.profile_box.pack(side='left', padx=4)
        self.profile_box.bind('<<ComboboxSelected>>', self._profile_changed)
        ttk.Label(filter_frame, textvariable=self.summary_text).pack(side="right")

        self.tabs=ttk.Notebook(outer)
        self.tabs.grid(row=7,column=0,columnspan=3,sticky='nsew')
        self.trees={}
        columns=('domain','parameter','source','source_value','source_unit','converted','value','unit','status','method','edited','runtime')
        self.tab_frames = {}
        for area,title in [('mapping','Ad Hoc → Project mapping'),('alg','cfg.alg 方法'),
                           ('num','cfg.num 數值'),('srch','cfg.srch 搜尋'),('exe','cfg.exe 執行範圍'),
                           ('metadata','Preset / 相容性'),('policy','93A policy'),
                           ('baseline','cfg.filter Single-run'),
                           ('srch_exe','SRCH & EXE'),('alg_num','ALG Branch')]:
            frame=ttk.Frame(self.tabs);self.tabs.add(frame,text=title)
            self.tab_frames[area] = frame
            frame.rowconfigure(0,weight=1);frame.columnconfigure(0,weight=1)
            tree=ttk.Treeview(frame,columns=columns,show='headings',selectmode='browse')
            for name in columns:
                tree.heading(name,text=name)
                tree.column(name,width=220 if name in {'parameter','source'} else 145 if name == 'domain' else 110)
            tree.grid(row=0,column=0,sticky='nsew')
            y=ttk.Scrollbar(frame,orient='vertical',command=tree.yview);y.grid(row=0,column=1,sticky='ns')
            x=ttk.Scrollbar(frame,orient='horizontal',command=tree.xview);x.grid(row=1,column=0,sticky='ew')
            tree.configure(yscrollcommand=y.set,xscrollcommand=x.set)
            tree.bind('<<TreeviewSelect>>',lambda e,t=tree:self._select_tree(t))
            for status,color in [('success','#e7f4e4'),('fail','#f8d7da'),('empty','#e8eef7')]:tree.tag_configure(status,background=color)
            self.trees[area]=tree
        self.tree=self.trees['mapping']

        editor = ttk.Frame(outer)
        editor.grid(row=8, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        editor.columnconfigure(1, weight=1)
        ttk.Label(editor, text="Selected project value").grid(row=0, column=0, sticky="w")
        self.value_editor = ttk.Combobox(editor, textvariable=self.selected_value)
        self.value_editor.grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(editor, text="Apply edit", command=self._apply_override).grid(row=0, column=3)

        self.details = tk.Text(outer, height=5, wrap="word", state="disabled")
        self.details.grid(row=9, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        actions = ttk.LabelFrame(outer, text='4. Review effective settings and save', padding=6)
        actions.grid(row=10, column=0, columnspan=3, sticky='ew', pady=(8, 0))
        ttk.Button(actions, text='Effective settings', command=self._show_effective_settings).pack(side='left', padx=(0, 8))
        self.export_button = ttk.Button(actions, text='Export Project Config', command=self._export)
        self.export_button.pack(side='left')
        self.save_as_button = ttk.Button(actions, text='Save As', command=self._save_existing_as)
        self.save_as_button.pack(side='right', padx=6)
        run_frame = ttk.LabelFrame(outer, text='178A single run (saved config)', padding=6)
        run_frame.grid(row=11, column=0, columnspan=3, sticky='ew', pady=(8, 0))
        run_frame.columnconfigure(0, weight=1)
        run_controls = ttk.Frame(run_frame)
        run_controls.grid(row=0, column=0, sticky='ew')
        self.single_run_button = ttk.Button(run_controls, text='Run 178A single run', command=self._start_single_run)
        self.single_run_button.pack(side='left')
        self.open_results_button = ttk.Button(run_controls, text='Open results folder', command=self._open_single_run_results, state='disabled')
        self.open_results_button.pack(side='left', padx=8)
        self.single_run_status = tk.StringVar(value='Save the 178A project config before running.')
        ttk.Label(run_controls, textvariable=self.single_run_status).pack(side='left', padx=6)
        self.single_run_log = tk.Text(run_frame, height=8, wrap='word', state='disabled')
        self.single_run_log.grid(row=1, column=0, sticky='ew', pady=(6, 0))
        run_scroll = ttk.Scrollbar(run_frame, orient='vertical', command=self.single_run_log.yview)
        run_scroll.grid(row=1, column=1, sticky='ns', pady=(6, 0))
        self.single_run_log.configure(yscrollcommand=run_scroll.set)
        self._version_changed()
        self._workflow_changed()

    def _resize_page(self, _event: Any = None) -> None:
        canvas = self.page_canvas
        canvas.itemconfigure(self._page_window, width=canvas.winfo_width(),
                             height=max(self._page_outer.winfo_reqheight(), canvas.winfo_height()))
        canvas.configure(scrollregion=canvas.bbox('all'))

    def _scroll_page(self, event: Any) -> Optional[str]:
        widget = event.widget
        while widget is not None and widget != self.root:
            if widget.winfo_class() in {'Treeview', 'Text', 'TCombobox', 'Listbox'}:
                return None
            widget = widget.master
        self.page_canvas.yview_scroll(-int(event.delta / 120), 'units')
        return 'break'

    def _workflow_changed(self) -> None:
        if self.workflow.get()!=self._active_workflow and not self._discard():
            self.workflow.set(self._active_workflow)
            return
        editing = self.workflow.get() == "開啟既有 config"
        if self.workflow.get() != self._active_workflow:
            self.source_path.set("")
            self.status_filter.set("全部")
        self._active_workflow = self.workflow.get()
        self.path_label.configure(text="Project config (cases/<case_id>/<version>)" if editing else "Ad Hoc workbook (reference_data)")
        self.template_label.configure(text="Detected config version" if editing else "Project template (automatic)")
        self.version_box.configure(state="disabled" if editing else "readonly")
        self.format_box.configure(state="disabled" if editing else "readonly")
        self.load_button.configure(text="Open Project Config" if editing else "Load Mapping")
        self.export_button.configure(text="Save Project Config" if editing else "Export Project Config")
        if editing:
            if not self.save_as_button.winfo_manager():
                self.save_as_button.pack(side="right", padx=6)
        else:
            self.save_as_button.pack_forget()
        self.draft = None
        self.existing_draft = None
        self.dirty=False
        self.channel_editor.tree.delete(*self.channel_editor.tree.get_children())
        self._refresh()
        if not editing:
            self._version_changed()
        else:
            self.detected_text.set("Choose an existing project config to open.")

    def _configure_runtime_tabs(self, version: str) -> None:
        self.channel_editor.configure(text='Channels → cfg.src.channel' if version == '178A' else 'Reference channels')
        self.channel_editor.set_version(version)
        for name in ('alg', 'num', 'srch', 'exe', 'metadata'):
            self.tabs.hide(self.tab_frames[name])
        for name in ('srch_exe', 'alg_num'):
            if version == '178A':
                self.tabs.add(self.tab_frames[name])
            else:
                self.tabs.hide(self.tab_frames[name])
        if version == '178A':
            self.aligned_checkbox.configure(state='normal')
            self.profile_box.configure(state='readonly')
            self.tabs.hide(self.tab_frames['policy'])
            self.tabs.hide(self.tab_frames['baseline'])
        else:
            self.aligned_checkbox.configure(state='disabled')
            self.profile_box.configure(state='disabled')
            self.tabs.add(self.tab_frames['policy'])
            self.tabs.add(self.tab_frames['baseline'])

    def _browse_input(self) -> None:
        if self.workflow.get() == "開啟既有 config":
            case_root = PROJECT_ROOT / "cases"
            options = {"filetypes": (("Project config", "config.xlsx"), ("Excel workbook", "*.xlsx"))}
            if case_root.is_dir():
                options["initialdir"] = str(case_root)
            value = filedialog.askopenfilename(**options)
            if value:
                self.source_path.set(value)
                self._open_existing()
            return
        self._browse_source()

    def _load_action(self) -> None:
        if self.workflow.get() == "開啟既有 config":
            self._open_existing()
        else:
            self._load()

    def _open_existing(self) -> None:
        try:
            if not self._discard():return
            draft = load_existing_project(self.source_path.get(), PROJECT_ROOT)
            self.existing_draft = draft
            self.draft = None
            self.case_id.set(draft.case_id)
            self.version.set(draft.target_version)
            self._configure_runtime_tabs(draft.target_version)
            self._active_version=draft.target_version
            self.channel_editor.load(draft)
            try:self.source_note.set(str(draft.get('fixed_config','source_note').value or ''))
            except KeyError:self.source_note.set('')
            for box in self.package_boxes:box.configure(state='disabled')
            self.dirty=False
            self.template_display.set(f"{draft.target_version} | {draft.source_path.relative_to(PROJECT_ROOT)}")
            self.status_filter.set("全部")
            audit_path = draft.source_path.with_suffix(".mapping.csv")
            audit_text = "mapping audit loaded" if audit_path.is_file() else "no mapping audit; source status is unrecorded"
            self._refresh()
            errors = validate_existing_project(draft, draft.source_path)
            validation_text = "runtime parser: valid" if not errors else f"runtime parser: {len(errors)} issue(s)"
            self.detected_text.set(
                f"Existing {draft.target_version} project config | {audit_text} | "
                f"{validation_text} | open warnings: {len(draft.open_warnings)}"
            )
            if errors or draft.open_warnings:
                messagebox.showwarning(
                    "Config opened with validation issues",
                    "\n".join((*draft.open_warnings, *errors)),
                )
        except Exception as error:
            if self.existing_draft is not None:
                self._refresh()
            messagebox.showerror("Open project config failed", f"{type(error).__name__}: {error}")

    def _version_changed(self) -> None:
        if self.version.get()!=self._active_version and not self._discard():
            self.version.set(self._active_version)
            return
        self._active_version=self.version.get()
        version = self.version.get()
        self._configure_runtime_tabs(version)
        template = PROJECT_TEMPLATE_PATHS[version]
        self.template_display.set(str(template.relative_to(PROJECT_ROOT)))
        self.draft = None
        self.existing_draft = None
        self._refresh()
        self.load_button.configure(state="normal")
        self.export_button.configure(state="normal")
        self.detected_text.set("No workbook loaded.")
        self.dirty=False
        self._case_changed(mark=False)

    def _browse_source(self) -> None:
        if not self._discard():return
        source_dir = COM_ADHOC_ROOT
        options = {"filetypes": (("Excel workbook", "*.xlsx"), ("All files", "*.*"))}
        if source_dir.is_dir():
            options["initialdir"] = str(source_dir)
        value = filedialog.askopenfilename(**options)
        if value:
            self.source_path.set(value)
            self.tx_profile.set('');self.rx_profile.set('');self.package_selection.set('')
            self._load(confirm=False)

    def _browse_s4p(self) -> None:
        channel_dir = PROJECT_ROOT / "reference_data" / "COM_channel_data"
        options = {"filetypes": (("Touchstone S4P", "*.s4p"), ("All files", "*.*"))}
        if channel_dir.is_dir():
            options["initialdir"] = str(channel_dir)
        value = filedialog.askopenfilename(**options)
        if value:
            self.selected_value.set(value)

    def _load(self,confirm=True) -> None:
        try:
            if confirm and not self._discard():return
            selected_format = None if self.format_id.get() == AUTO_FORMAT else self.format_id.get()
            source_path = _validated_source_path(self.source_path.get())
            version = self.version.get()
            self.draft = build_project_config_draft(
                source_path, target_version=version,
                base_project_path=PROJECT_TEMPLATE_PATHS[version], format_id=selected_format,
                package_selection=int(self.package_selection.get()) if self.package_selection.get() else None,
                tx_profile=self.tx_profile.get() or None,rx_profile=self.rx_profile.get() or None,
            )
            self.existing_draft=None
            self._populate_packages()
            self.source_path.set(str(source_path))
            if self.case_id.get().strip():
                safe_case_id = validate_case_id(self.case_id.get().strip())
                self.case_id.set(safe_case_id)
                self.draft.set_override("fixed_config", "case_id", safe_case_id)
            descriptor = self.draft.source.descriptor
            self.detected_text.set(
                f"{descriptor.display_name} | {descriptor.format_id} | parser revision {descriptor.parser_revision} | "
                f"{self.draft.detection_status}/{self.draft.parser_selection} | "
                f"SHA-256 {self.draft.source.source_sha256[:16]}…"
            )
            self._refresh()
            self.dirty=False
            reference=[]
            for setting in self.draft.source.settings:
                if setting.key in {'Port Order','R_d'}:
                    reference.append(f'{setting.block or "source"} {setting.key}={setting.value}')
            self._show_details(('\n'.join(self.draft.source_issues) or 'Mapping loaded. Review fail / empty rows before export.')
                +'\nChannel interpretation reference (confirm for the selected S4P): '+ '; '.join(reference))
        except Exception as error:
            messagebox.showerror("Load mapping failed", f"{type(error).__name__}: {error}")

    def _refresh(self) -> None:
        for tree in self.trees.values():tree.delete(*tree.get_children())
        self.row_fields.clear()
        self.summary_text.set('')
        active = self.existing_draft or self.draft
        if active is None:
            self.aligned_to_sicopr.set(False)
            return
        profile = next((field for field in active.fields if field.sheet == 'run_config'
                        and field.parameter == 'control.execution_profile'), None)
        aligned = active.target_version == '178A' and profile is not None and profile.value == 'sicopr_reference_v1'
        self.aligned_to_sicopr.set(aligned)
        if hasattr(self, 'profile_box'):
            if profile is not None and not aligned and profile.value in {'project_standard', 'custom'}:
                self.project_profile.set(profile.value)
                self._unaligned_profile = profile.value
            self.profile_box.configure(state='disabled' if aligned or active.target_version != '178A' else 'readonly')
        selected_status = self.status_filter.get()
        counts={'success':0,'fail':0,'empty':0}
        for field in sorted(active.fields, key=_domain_sort_key):
            area=area_for(field,active.target_version)
            display_status = self._display_status(field)
            if area=='mapping' and display_status in counts:counts[display_status]+=1
            destinations=[]
            if area=='mapping' and (selected_status == '全部' or display_status == selected_status):
                destinations.append('mapping')
            if active.target_version == '178A' and (area == 'policy' or field.sheet == 'search_config'):
                runtime_area = _runtime_display_area(field, active.target_version)
                if runtime_area in {'alg', 'num'}:
                    destinations.append('alg_num')
                elif runtime_area in {'srch', 'exe'}:
                    destinations.append('srch_exe')
            elif active.target_version == '178A' and area == 'baseline' and selected_status == '全部':
                destinations.append('mapping')
            elif area in {'policy', 'baseline'}:
                destinations.append(area)
            for destination in dict.fromkeys(destinations):
                if destination not in self.trees:continue
                tree=self.trees[destination]
                locked, effective = _aligned_field_value(field) if aligned else (False, None)
                runtime_note = _profile_runtime_note(field, profile.value if profile else None)
                item = tree.insert("", "end", values=(
                    field.domain, field.parameter, field.source_key or "", _display(field.source_value),_display(field.source_unit),
                    _display(field.converted_value),_display(effective if locked else field.value),_display(field.unit),
                    display_status if destination=='mapping' else '',field.method,
                    'yes' if field.status.value=='override' else '',
                    _runtime_path(field,active.target_version) + (f' | {runtime_note}' if runtime_note else ''),
                ), tags=(display_status,))
                self.row_fields[(tree,item)] = field
            if active.target_version != '178A' and field.sheet == 'fixed_config' and field.parameter == 'c_m3':
                baseline = self.trees['baseline']
                baseline_item = baseline.insert('', 'end', values=(
                    field.domain, field.parameter, field.source_key or '',
                    _display(field.source_value), _display(field.source_unit),
                    _display(field.converted_value), _display(field.value),
                    _display(field.unit), '', field.method,
                    'yes' if field.status.value == 'override' else '', _runtime_path(field,active.target_version),
                ))
                self.row_fields[(baseline, baseline_item)] = field
        self.summary_text.set(" | ".join(f"{name}: {count}" for name, count in sorted(counts.items())))

    def _toggle_alignment(self) -> None:
        active = self.existing_draft or self.draft
        if active is None:
            self.aligned_to_sicopr.set(False)
            return
        profile = next((field for field in active.fields if field.sheet == 'run_config'
                        and field.parameter == 'control.execution_profile'), None)
        if profile is None:
            self.aligned_to_sicopr.set(False)
            messagebox.showerror('Aligned to SiCoPR', 'Project config is missing the profile control.')
            return
        if self.aligned_to_sicopr.get():
            if profile.value != 'sicopr_reference_v1':
                self._unaligned_profile = profile.value
            value = 'sicopr_reference_v1'
        else:
            value = self._unaligned_profile
        active.set_override(profile.sheet, profile.parameter, value)
        self.dirty = True
        self._refresh()

    def _profile_changed(self, _event: Any = None) -> None:
        active = self.existing_draft or self.draft
        if active is None or self.aligned_to_sicopr.get():
            return
        value = self.project_profile.get()
        if value not in {'project_standard', 'custom'}:
            return
        active.set_override('run_config', 'control.execution_profile', value)
        self._unaligned_profile = value
        self.dirty = True
        self._refresh()

    def _display_status(self, field: Any) -> str:
        if self.existing_draft is not None:
            if field.identity not in self.existing_draft.audit_rows or self.existing_draft.audit_rows[field.identity].get('original_status')=='existing_untracked':
                return "來源未記錄"
        active=self.existing_draft or self.draft
        return outcome(field,active.target_version,{f.identity:f.value for f in active.fields})

    def _select_tree(self,tree):
        self.tree=tree
        self._select()

    def _select(self, _event: Any = None) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        field = self.row_fields[(self.tree,selection[0])]
        choices = _policy_choices(field, (self.existing_draft or self.draft).target_version)
        locked, effective = _aligned_field_value(field) if self.aligned_to_sicopr.get() else (False, None)
        profile = next((item.value for item in getattr(self.existing_draft or self.draft, 'fields', ())
                        if item.sheet == 'run_config' and item.parameter == 'control.execution_profile'), None)
        if _profile_runtime_note(field, profile):
            locked, effective = True, field.value
        self.value_editor.configure(values=choices, state='disabled' if locked else 'readonly' if choices else 'normal')
        self.selected_value.set(_display(effective if locked else field.value))
        source_mapping = field.original_status or field.status
        if self.existing_draft is not None and field.identity not in self.existing_draft.audit_rows:
            mapping_detail = "來源／轉換稽核未記錄"
        else:
            mapping_detail = source_mapping.value
        detail = (
            f"Domain: {field.domain}; Parameter class: {field.parameter_class}; "
            f"Runtime: {_runtime_path(field, (self.existing_draft or self.draft).target_version) or '請參考版本 adapter'}\n"
            f"Source: {field.source_cell or '-'}  key={field.source_key or '-'}  block={field.source_block or '-'}\n"
            f"Condition: {field.condition_cell or '-'}  key={field.condition_key or '-'}  value={_display(field.condition_value) or '-'}\n"
            f"Display status: {self._display_status(field)}; mapping detail: {mapping_detail}\n"
            f"Template value: {_display(field.base_value)}\n"
            f"Mapping: {field.note}\nDescription: {field.description or ''}"
        )
        runtime_note = _profile_runtime_note(field, profile)
        if runtime_note:
            detail += f'\n{runtime_note}\nValue 欄為 project 原始值；請確認各模式 effective rule。'
        if profile == 'sicopr_reference_v1' and (
            field.parameter in BRANCH_FIELDS or field.parameter.endswith('.pmf_keep_mass') or field.parameter in {
                'missing_dc_policy', 'adc_input_pmf_grid.rule', 'final_pmf_grid.rule',
            }
        ):
            detail += ('\nReference profile overrides this raw value; '
                       'use Effective settings to inspect the applied value.')
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", detail)
        self.details.configure(state="disabled")

    def _apply_override(self) -> None:
        selection = self.tree.selection()
        active = self.existing_draft or self.draft
        if not selection or active is None:
            return
        field = self.row_fields[(self.tree,selection[0])]
        if self.aligned_to_sicopr.get() and _aligned_field_value(field)[0]:
            return
        profile = next((item.value for item in active.fields if item.sheet == 'run_config'
                        and item.parameter == 'control.execution_profile'), None)
        if _profile_runtime_note(field, profile):
            return
        try:
            value = _coerce_editor_value(self.selected_value.get(), field.value,
                                         sheet=field.sheet, parameter=field.parameter)
            active.set_override(field.sheet, field.parameter, value)
            self.dirty=True
            self._refresh()
        except Exception as error:
            messagebox.showerror("Invalid override", str(error))

    def _show_effective_settings(self) -> None:
        active = self.existing_draft or self.draft
        if active is None:
            messagebox.showerror('Effective settings', 'Load a project config or mapping first.')
            return
        if active.target_version != '178A':
            messagebox.showerror('Effective settings', 'Effective profile preview currently supports 178A only.')
            return
        try:
            # Preview the unsaved editor state without mutating the active draft.
            preview = deepcopy(active)
            self.channel_editor.apply(preview)
            settings = _resolve_effective_settings(preview)
        except Exception as error:
            messagebox.showerror('Effective settings', f'{type(error).__name__}: {error}')
            return
        window = tk.Toplevel(self.root)
        window.title('178A effective settings (draft)')
        window.geometry('1000x650')
        window.rowconfigure(0, weight=1)
        window.columnconfigure(0, weight=1)
        text = tk.Text(window, wrap='none')
        text.grid(row=0, column=0, sticky='nsew')
        scrollbar = ttk.Scrollbar(window, orient='vertical', command=text.yview)
        scrollbar.grid(row=0, column=1, sticky='ns')
        horizontal = ttk.Scrollbar(window, orient='horizontal', command=text.xview)
        horizontal.grid(row=1, column=0, sticky='ew')
        text.configure(yscrollcommand=scrollbar.set, xscrollcommand=horizontal.set)
        text.insert('1.0', settings)
        text.configure(state='disabled')

    def _export(self) -> None:
        if self.existing_draft is not None:
            self._save_existing()
            return
        if self.draft is None:
            messagebox.showerror("Export failed", "Load a mapping first.")
            return
        try:
            case_id_text = self.case_id.get().strip()
            if not case_id_text:
                raise ValueError("Enter a case ID; it will also be the case-folder name.")
            case_id = validate_case_id(case_id_text)
            self.draft.set_override("fixed_config", "case_id", case_id)
            self.channel_editor.apply(self.draft)
            try:self.draft.set_override('fixed_config','source_note',self.source_note.get())
            except KeyError:pass
            self._refresh()
            destination = case_config_path(PROJECT_ROOT, case_id, self.draft.target_version)
        except (KeyError, ValueError) as error:
            messagebox.showerror("Export failed", str(error))
            return
        errors = self.draft.validation_errors()
        if errors:
            messagebox.showerror("Validation failed", "\n".join(f"• {error}" for error in errors))
            return
        if destination.exists() and not messagebox.askyesno(
            "Replace existing project config?",
            f"This case config already exists:\n{destination}\n\nReplace it?",
        ):
            return
        try:
            output = write_project_config(self.draft, destination)
            audit_json, audit_csv = write_conversion_audit(self.draft, output)
            self.dirty=False
            messagebox.showinfo("Export complete", f"{output}\n{audit_json}\n{audit_csv}")
        except Exception as error:
            messagebox.showerror("Export failed", f"{type(error).__name__}: {error}")

    def _save_existing_as(self) -> None:
        self._save_existing(save_as=True)

    def _save_existing(self, *, save_as: bool = False) -> None:
        draft = self.existing_draft
        if draft is None:
            messagebox.showerror("Save failed", "Open a project config first.")
            return
        try:
            case_id = validate_case_id(self.case_id.get().strip())
            if case_id != draft.case_id and not save_as:
                raise ValueError("Changing the case ID requires Save As so folder name and workbook stay aligned.")
            destination = canonical_destination(PROJECT_ROOT, case_id, draft.target_version) if save_as else draft.source_path
            self.channel_editor.apply(draft)
            try:draft.set_override('fixed_config','source_note',self.source_note.get())
            except KeyError:pass
            if destination.exists() and not messagebox.askyesno(
                "Replace existing project config?", f"This config already exists:\n{destination}\n\nReplace it?"
            ):
                return
            draft.set_override("fixed_config", "case_id", case_id)
            old_case_id=draft.case_id
            draft.case_id = case_id
            try:output = save_existing_project(draft, destination, PROJECT_ROOT)
            except Exception:
                draft.case_id=old_case_id
                raise
            self.source_path.set(str(output))
            self.case_id.set(case_id)
            self.detected_text.set(f"Saved {draft.target_version} project config | {output.relative_to(PROJECT_ROOT)}")
            self._refresh()
            self.dirty=False
            messagebox.showinfo("Save complete", str(output))
        except Exception as error:
            messagebox.showerror("Save failed", f"{type(error).__name__}: {error}")


    def _show_details(self,text):
        self.details.configure(state='normal');self.details.delete('1.0','end');self.details.insert('1.0',text);self.details.configure(state='disabled')

    def _mark_dirty(self):self.dirty=True

    def _case_changed(self,*_,mark=True):
        if mark and (self.draft or self.existing_draft):self.dirty=True
        try:self.output_preview.set(str(case_config_path(PROJECT_ROOT,self.case_id.get(),self.version.get())))
        except ValueError:self.output_preview.set('Output: cases/<case_id>/<version>/config.xlsx')

    def _discard(self):
        return not self.dirty or messagebox.askyesno('Unsaved edits','Discard unsaved edits and reload?')

    def _close(self):
        if self._single_run_active:
            messagebox.showwarning('Single run active', 'Wait for the single run to finish before closing this window.')
            return
        if self._discard():self.root.destroy()

    def _start_single_run(self) -> None:
        if self._single_run_active:
            return
        active = self.existing_draft or self.draft
        if active is None or active.target_version != '178A':
            messagebox.showerror('Single run', 'Open or export a 178A project config first.')
            return
        if self.dirty:
            messagebox.showerror('Single run', 'Save the project config before running.')
            return
        try:
            case_id = validate_case_id(self.case_id.get().strip())
            config = case_config_path(PROJECT_ROOT, case_id, '178A')
            if not config.is_file():
                raise FileNotFoundError(f'Save the project config first: {config}')
        except (ValueError, OSError) as error:
            messagebox.showerror('Single run', str(error))
            return
        if not messagebox.askyesno(
            'Run 178A single run',
            f'Run the saved config?\n{config}\n\n'
            'Single run uses fixed filter values, not search ranges. Apply and save any pending edits first.',
        ):
            return
        try:
            config_hash = sha256(config.read_bytes()).hexdigest()
        except OSError as error:
            messagebox.showerror('Single run', str(error))
            return
        name = datetime.now().strftime('single_run_%Y%m%d_%H%M%S_') + uuid4().hex[:8]
        output = config.parent / 'results' / name
        self._single_run_output = output
        self._single_run_active = True
        self.single_run_button.configure(state='disabled')
        self.open_results_button.configure(state='disabled')
        self.single_run_status.set('Running…')
        self.single_run_log.configure(state='normal')
        self.single_run_log.delete('1.0', 'end')
        self.single_run_log.configure(state='disabled')

        def worker() -> None:
            try:
                env = os.environ.copy()
                env['PYTHONIOENCODING'] = 'utf-8'
                process = subprocess.Popen(
                    [sys.executable, '-u', '-m', 'serdes_coding.interfaces.com_single_run_178a',
                     '--config', str(config), '--output', str(output), '--expected-sha256', config_hash],
                    cwd=str(PROJECT_ROOT), env=env, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                    text=True, encoding='utf-8', errors='replace',
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                )
                assert process.stdout is not None
                for line in process.stdout:
                    self._single_run_events.put(('log', line))
                code = process.wait()
                self._single_run_events.put(('done', code))
            except Exception as error:
                self._single_run_events.put(('error', f'{type(error).__name__}: {error}'))

        Thread(target=worker, daemon=True).start()
        self.root.after(100, self._poll_single_run)

    def _poll_single_run(self) -> None:
        try:
            while True:
                kind, value = self._single_run_events.get_nowait()
                if kind == 'log':
                    self.single_run_log.configure(state='normal')
                    self.single_run_log.insert('end', value)
                    self.single_run_log.see('end')
                    self.single_run_log.configure(state='disabled')
                    continue
                self._single_run_active = False
                self.single_run_button.configure(state='normal')
                if self._single_run_output and self._single_run_output.is_dir():
                    self.open_results_button.configure(state='normal')
                if kind == 'done' and value == 0:
                    self.single_run_status.set(f'Complete: {self._single_run_output}')
                else:
                    self.single_run_status.set('Failed; see log and any partial output.')
                    detail = (f'Process exited with code {value}. See the run log for details.'
                              if kind == 'done' else str(value))
                    messagebox.showerror('Single run failed', detail)
        except Empty:
            pass
        if self._single_run_active:
            self.root.after(100, self._poll_single_run)

    def _open_single_run_results(self) -> None:
        if self._single_run_output and self._single_run_output.is_dir():
            try:
                os.startfile(str(self._single_run_output))
            except OSError as error:
                messagebox.showerror('Open results failed', str(error))

    def _populate_packages(self):
        if not self.draft:return
        draft=self.draft
        for box in self.package_boxes:box.configure(state='readonly')
        for box in self.package_boxes[:2]:box.configure(values=draft.source.descriptor.signature_blocks)
        try:
            names=str(draft.source.require_one('PKG_NAME').value).split()
            self.tx_profile.set(draft.tx_profile or names[0]);self.rx_profile.set(draft.rx_profile or names[1])
            choices=tuple(str(int(v)) for v in array(draft.source.require_one('z_p select').value).ravel())
            self.package_boxes[2].configure(values=choices)
            self.package_selection.set(str(draft.package_selection) if draft.package_selection else choices[0] if len(choices)==1 else '')
        except (KeyError,ValueError,IndexError):pass

    def _package_changed(self,*_):
        if not self._discard():self._populate_packages();return
        self._load(confirm=False)


def _display(value: Any) -> str:
    return "" if value is None else str(value)


def _resolve_effective_settings(draft: Any) -> str:
    """Resolve the unsaved 178A draft using the production workbook adapter."""
    from ..io.com_excel_common import _resolve_channel_path
    from ..io.com_excel_io_178A import excel_to_config_178A
    from ..io.conversion.existing_project import _write_values, runtime_mode_errors_178a

    source = draft.source_path if isinstance(draft, ExistingProjectDraft) else draft.base_project_path
    fields = []
    for item in draft.fields:
        if item.sheet == 'channels' and item.parameter.endswith('.S4P Path') and item.value:
            fields.append(replace(item, value=_resolve_channel_path(source, str(item.value))))
        else:
            fields.append(item)
    with tempfile.TemporaryDirectory(prefix='serdes-effective-') as directory:
        path = Path(directory) / 'config.xlsx'
        _write_values(source, path, fields)
        configs = {mode: excel_to_config_178A(str(path), run_mode=mode)
                   for mode in ('single_run', 'search_sweep', 'search_final')}
    modes = ('single_run', 'search_sweep', 'search_final')
    errors = runtime_mode_errors_178a(configs, modes=modes)
    summary = _format_effective_settings(configs)
    return summary + '\n\n=== 模式執行條件檢查 ===\n' + '\n'.join(errors or ('（未發現已檢查的模式限制）',))


def _effective_value(value: Any) -> str:
    if isinstance(value, np.ndarray):
        return f'{np.array2string(value, threshold=12)} (count={value.size})'
    return repr(value)


def _flatten_runtime(value: Any, prefix: str) -> dict[str, Any]:
    if is_dataclass(value):
        result = {}
        for item in dataclass_fields(value):
            if not item.name.startswith('_'):
                result.update(_flatten_runtime(getattr(value, item.name), f'{prefix}.{item.name}'))
        return result
    return {prefix: value}


def _effective_equal(left: Any, right: Any) -> bool:
    if isinstance(left, np.ndarray) or isinstance(right, np.ndarray):
        return np.array_equal(np.asarray(left), np.asarray(right))
    return left == right


def _format_effective_settings(configs: dict[str, Any]) -> str:
    """Summarize actual adapter results as shared values and mode differences."""
    sweep = configs['search_sweep']
    axis_names = ('c_m2_values', 'c_m1_values', 'c_1_values', 'g_DC_values', 'g_DC2_values')
    count = 1
    for name in axis_names:
        value = getattr(sweep.srch, name)
        count *= 1 if value is None else np.asarray(value).size
    dispatch_note = (f'GUI single run 使用 fixed config 固定值，不使用 search 範圍；'
                     f'search 範圍共有 {count} 組候選值。')
    modes = ('single_run', 'search_sweep', 'search_final')
    resolution = configs[modes[0]]._adapter_resolution
    rows = {}
    for mode in modes:
        cfg = configs[mode]
        rows[mode] = {}
        for domain in ('alg', 'num', 'srch', 'exe'):
            rows[mode].update(_flatten_runtime(getattr(cfg, domain), f'cfg.{domain}'))
    common, differences = [], {mode: [] for mode in modes}
    for key in rows[modes[0]]:
        values = [rows[mode][key] for mode in modes]
        if all(_effective_equal(values[0], v) for v in values[1:]):
            common.append(f"{key!r}: {_effective_value(values[0])}")
        else:
            for mode, value in zip(modes, values):
                differences[mode].append(f"{key!r}: {_effective_value(value)}")
    changed = []
    for key, entry in resolution.get('config_profile_overrides', {}).items():
        if not _effective_equal(entry.get('raw'), entry.get('effective')):
            changed.append(f"{key}: {_effective_value(entry.get('raw'))} → {_effective_value(entry.get('effective'))}")
    base = configs[modes[0]]
    source = base.src.channel
    lines = [
        'Effective settings：目前 draft 的設定解析與執行路徑預覽；不儲存、不執行。',
        dispatch_note,
        f"Profile: {{'applied_config_profile': {resolution.get('applied_config_profile')!r}}}",
        f'cfg.src.channel：victim={source.victim.path}; port_order={source.victim.port_order}; FEXT={len(source.fext)}; NEXT={len(source.next)}',
        '其餘 channel 路徑與來源 mapping 請見主畫面。',
        '', '=== 共用實際設定（cfg.alg / cfg.num / cfg.srch / cfg.exe） ===', *common,
        '', '=== 各模式不同的實際設定 ===',
    ]
    for mode in modes:
        lines += [f'=== {mode} ===', *(differences[mode] or ['（無差異）'])]
    physical = {'cfg.L': base.L, 'cfg.DER_0': base.DER_0,
                'cfg.link.fb': base.link.fb, 'cfg.link.per_ui': base.link.per_ui,
                'cfg.link.target_df': base.link.target_df}
    for name in ('filter', 'channel', 'txpkg_victim', 'txpkg_fext', 'txpkg_next',
                 'rxpkg', 'dte', 'imp', 'mlsd'):
        physical.update(_flatten_runtime(getattr(base, name), f'cfg.{name}'))
    lines += ['', '=== 物理／模型設定（single_run） ===']
    lines += [f"{key!r}: {_effective_value(value)}" for key, value in physical.items()]
    lines += ['', '=== Profile 覆蓋（原始值 → 實際值） ===', *(changed or ['（無差異）'])]
    lines += ['', '註：single_run 的 cfg.srch 候選軸為固定值；search 範圍以 search_sweep / search_final 為準。']
    return '\n'.join(lines)


_DOMAIN_ORDER = {
    "case": 0,
    "intrinsic": 1,
    "block_source": 2,
    "algorithm_policy": 3,
    "numerical_control": 4,
    "search": 5,
    "execution": 6,
}


def _domain_sort_key(field: Any) -> tuple[int, str, str]:
    """Keep the GUI's source-treatment tabs ordered by canonical domain."""
    return (_DOMAIN_ORDER.get(field.domain, 99), field.domain, field.parameter)


def _validated_source_path(value: str) -> Path:
    if not value.strip():
        raise ValueError("Choose an Ad Hoc workbook from the project reference_data/COM_adhoc_config folder.")
    path = Path(value).expanduser().resolve(strict=True)
    source_root = COM_ADHOC_ROOT.resolve(strict=True)
    try:
        path.relative_to(source_root)
    except ValueError as error:
        raise ValueError(
            f"Ad Hoc workbooks must be stored under the project folder {source_root}."
        ) from error
    if not path.is_file() or path.suffix.lower() != ".xlsx":
        raise ValueError("The selected source must be an .xlsx workbook file.")
    return path


def _coerce_editor_value(text: str, previous: Any, *, sheet: str = '', parameter: str = '') -> Any:
    stripped = text.strip()
    if stripped.lower() in {"none", "null", ""}:
        return None
    if sheet == 'fixed_config' and parameter in {'c_m3', 'c_m2', 'c_m1', 'c_1', 'g_1', 'g_2', 'g_DC', 'g_DC2'}:
        return float(stripped)
    if isinstance(previous, bool):
        if stripped.lower() in {"true", "1", "yes"}:
            return True
        if stripped.lower() in {"false", "0", "no"}:
            return False
        raise ValueError("Boolean override must be true or false.")
    if isinstance(previous, int) and not isinstance(previous, bool):
        return int(stripped)
    if isinstance(previous, float):
        return float(stripped)
    return text


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="Review COM Ad Hoc to project-config conversion")
    parser.add_argument("--source", default=None)
    args = parser.parse_args(argv)
    root = tk.Tk()
    missing_templates = [
        f"{version}: {path}" for version, path in PROJECT_TEMPLATE_PATHS.items()
        if not path.is_file()
    ]
    if missing_templates:
        messagebox.showerror(
            "Project template missing",
            "Required fixed project-config templates were not found:\n" + "\n".join(missing_templates),
        )
        root.destroy()
        return
    COMConfigConversionGui(root, source=args.source)
    root.mainloop()


if __name__ == "__main__":
    main(sys.argv[1:])


__all__ = ["COMConfigConversionGui", "main"]
