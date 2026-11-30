# 178A configuration tree

> 178A runtime 已移除 `cfg.pmf` 舊入口。舊 workbook 不保證符合現行 schema；
> GUI 的完整使用者手動操作仍待驗證。

Ad Hoc source interpretation, conditional requiredness, and GUI review follow
[the mapping contract](../../architecture/adhoc_mapping_contract.md) and its
[field table](../../architecture/adhoc_mapping_fields.md). Source-derived values
and project policy defaults are separate review areas. Package submodule enable
extensions are deferred to the separate core contract described there.

> This is the 178A-specific inventory of project fields and typed runtime ownership. It does not define model equations. Project-wide rules are in [configuration architecture](../../architecture/configuration_architecture.md).

## Configuration layers after CFG-178A-F

```text
CASE_CONFIG
└── case identity and provenance
FIXED_CONFIG
├── intrinsic                         physical inputs; class may be intrinsic/derived
├── algorithm_policy                  ALG selector rows
└── numerical_control                 NUM rows
CHANNELS
└── block_source                      path / representation metadata
SEARCH_CONFIG
└── search                            candidate values and retention
RUN_CONFIG
├── algorithm_policy                  facade selector / floating method
├── numerical_control                 per-run PMF convergence input
├── search                            phase coverage and outer orchestration
└── execution                         target only
```

`search_sweep` is the first step of `search_run`; `search_final` evaluates
retained candidates.  These workbook rows are adapter inputs that resolve
algorithm, numerical, search, and execution values before a `COMConfig` is
constructed.  They are not one runtime `execution` object. Search ranges stay
in `search_config`.

178A GUI 依 runtime ownership 顯示 `cfg.alg`、`cfg.num`、`cfg.srch`、`cfg.exe`；
channel 輸入標示為 `cfg.src.channel`，Ad Hoc mapping 顯示可確認的 runtime
path。相同欄位可在來源稽核及 runtime view 中查看，仍是同一份 draft 資料。
`execution_profile` 是 adapter preset，不顯示為 runtime 分支。Effective settings
由 adapter 分別解析三種模式，分列共用值、模式差異及 profile 的 raw/effective
覆蓋；single-run 的 scalar search axes 與 search 範圍不視為同一值。
既有 workbook sheet／欄位與 runtime constructor 不因介面分組改名。

### Runtime 使用位置速查

以下是設定從 adapter 進入 production 的入口；細分支的 owner 與驗證範圍以
`branch_behavior_registry.md` 為準，未走到的 stage 不會使用其相關設定。

| Runtime 設定 | 主要使用位置／條件 |
| --- | --- |
| `alg.path_grid_mode`、`num.fine_grid_df`／thresholds | `COM.build_all_paths()` 與 path-stage adaptive grid；threshold 僅 adaptive 有效。 |
| `alg.missing_dc_policy`、`out_of_measured`、`ctle_pulse_realization` | path-stage 的 channel／CTLE 建立。 |
| `alg.floating_mode`、`srch.pos_sweep_method`／stride | `COM.calculate_MMSE_DTE()` 注入 floating 策略；`COM._run_once()` 決定 phase 搜尋。 |
| `num.eq_ch_imp_len`／`num_trunc_ui` | Pre-DTE PSD 與 MLSD noise 的 impairment record；僅 truncated 使用長度。 |
| PMF grid、`pmf_keep_mass`、`response_tap_threshold`、`pmf_convolution_method` 與 PMF projection／discretization | ADC-input／final PMF resolver 注入對應計算；keep mass 的適用邊界見 NUM-006。 |
| final ADC convention／projection | `COM._build_final_adc_quantization()`；執行 DFE／MLSD 結果時計算。 |
| MLSD added-noise、quantization、sequence 與 stopping | MLSD noise／added-noise／DER 計算；只有啟用並執行 MLSD 時有作用。 |
| `srch` candidates、group／top-k／retention／error handling | outer search dispatcher、`create_search_plan()`、`run_partial_group()`、`finalize_search()`；single-run 固定為單一候選。 |
| `exe.target` | `COM._run_once()` 控制在 MSE、DFE 或 MLSD 階段結束。 |

預覽分別提示各模式的 phase stride、MLSD enable／`N_b`；儲存不推斷執行模式，
GUI single-run 啟動時只檢查 single-run 條件。這些檢查不執行模型，也不取代
數值驗證。Project 整數輸入不允許以小數靜默截斷。

## Runtime dataclass tree

Every 178A-owned config dataclass defines a semantic `to_string()`/`print()`
view with explicit engineering units and bounded array summaries. The common
formatter owns layout only; each class owns its field selection, order, labels,
stored/display units, and conversions. See
[COM dataclass 文字介面契約](../../architecture/dataclass_text_contract.md).

### Current implementation after CFG-178A-F

```text
COMConfig
├── physical root fields and leaf dataclasses
├── channel: COMChannelConfig
│   ├── R0 / R_d_tx / R_d_rx
│   ├── gamma_src / gamma_load              construction-derived
│   └── sparam_frequency_limit_Hz            measured-data boundary
├── src: COMSourceConfig
│   └── channel
│       ├── victim: ChannelBinding
│       ├── next: tuple[ChannelBinding, ...]
│       └── fext: tuple[ChannelBinding, ...]
│           └── each binding: path / representation / port_order
├── alg: COMAlgorithmPolicyConfig
│   └── missing_dc_policy                    ALG-001
├── num: COMNumericalControlConfig
├── srch: COMSearchConfig
│   ├── TX FFE / CTLE scalar-or-vector candidate axes
│   ├── pos_sweep_method / pos_coarse_stride
│   ├── result-retention controls
│   └── group_size / final_top_k
├── exe: COMExecutionConfig
│   └── target
└── mlsd: COMMLSDConfig
```

178A project channel rows each supply their own zero-based `port_order` to the
corresponding runtime binding; enabled victim, FEXT, and NEXT rows need not
share an order. The adapter currently chooses `representation="auto"`. The
GUI accepts S2P/S4P; the existing workbook column remains named `S4P Path`,
which is a schema naming limitation, not a format restriction in 178A.

ALG/NUM/SRCH/EXE/SRC runtime boundaries are implemented. `COMRunConfig` and
`COMRunProfiles` are adapter-only per-mode resolution objects and never
enter `COMConfig` or Stage 1--7. Profile resolution metadata is not a runtime
config field; `to_export_dict()` emits the adapter's private resolution record
separately from `config` and `derived`.

### Approved target after CFG-178A-B through F

Project Config uses the full classification names. Runtime grouped-field names
use the registered lower-case prefixes:

```text
COMConfig
├── L
├── DER_0
├── link: LinkConfig
├── filter: COMFilterConfig
├── channel: COMChannelConfig           physical conditions / input boundary
├── txpkg_victim: COMPkgConfig
├── txpkg_fext: COMPkgConfig
├── txpkg_next: COMPkgConfig
├── rxpkg: COMPkgConfig
├── dte: COMDTEConfig
├── imp: COMImpairmentConfig
├── mlsd: COMMLSDConfig
├── src: COMSourceConfig                SRC / block_source
│   ├── channel.victim
│   ├── channel.next
│   └── channel.fext
├── alg: COMAlgorithmPolicyConfig       ALG / algorithm_policy
├── num: COMNumericalControlConfig      NUM / numerical_control
├── srch: COMSearchConfig               SRCH / search
└── exe: COMExecutionConfig             EXE / execution
    └── target
```

There is no `cfg.intrinsic`, `cfg.phy`, `cfg.provenance`, or `cfg.derived`.
Intrinsic physical inputs keep their direct paths. Construction-derived values
stay in the owning dataclass; runtime-derived values stay with their owner or
status; profile/source history stays in adapter/report metadata.

`COMSearchConfig` is the only SRCH dataclass. At the Project Config/job
boundary, candidate fields may be scalar or non-empty one-dimensional vectors.
The outer `run_configured()` dispatcher normalizes axes and expands their Cartesian
product. A product of one uses its single-run path with that candidate; a larger
product uses sweep/ranking/final orchestration. The explicit GUI/manual single-run
entry instead uses fixed filter values regardless of search axes. Every `COM` instance receives one resolved scalar
candidate. Only the Sampling-search control block in `_run_once()` reads its
sampling-phase search controls.

The grouped `COMRunProfiles` is adapter-internal: it reads the three workbook
profiles before `run_mode` selects one profile and flattens its ALG/NUM/EXE
values. It is never stored in `COMConfig` or passed through Stage 1--7.
Production search planning/finalization reads orchestration values from
`COMSearchConfig`.

`excel_to_config_178A(..., run_mode=...)` reads `fixed_config`, `run_config`, and
`channels`, then selects exactly one of `single_run`, `search_sweep`, or
`search_final` before constructing `COMConfig`. Each result includes the same
canonical `cfg.srch`; single-run mode scalarizes it to the physical filter,
while search modes retain the workbook axes for the outer runner.
`excel_to_search_config_178A()` remains a compatibility reader for the same
dataclass and is not a second production source.

## Case config

| Workbook field | Purpose | Runtime mapping |
|---|---|---|
| `case_id` | Case-folder identity | None |
| `source_config` | External workbook provenance | None |
| `source_note` | Human-readable conversion note | None |

The template leaves `Parameter Class` blank for these rows and identifies them by
the `case` domain. They belong to case metadata and do not enter `COMConfig`.

## Fixed config tree

For package groups, every listed package field is repeated under `txpkg_victim`, `txpkg_fext`, `txpkg_next`, and `rxpkg`.

### Intrinsic fields

| Runtime owner | Project workbook fields | Source / blank contract |
|---|---|---|
| `LinkConfig` | `fb`, `per_ui`, `target_df` | Ad Hoc `f_b`, `M`, `Delta_f`; required, with unit conversion |
| `COMFilterConfig` | `c_m3`, `c_m2`, `c_m1`, `c_1`, `c_0_min`, `Tr`, `fr`, `g_1`, `g_2`, `f_z1`, `f_z2`, `f_p1`, `f_p2`, `f_p3`, `A_v`, `A_fe`, `A_ne` | Version-specific Ad Hoc keys and units; `Tr`, `fr`, and `f_p3` are required mapping inputs; other blanks also fail |
| `COMDTEConfig` | `N_wg`, `N_wf`, `N_b`, `w_pre1_max`, `w_post1_max`, `w_fixed_rest_max`, `w_float_max`, `b_first_min`, `b_first_max`, `b_rest_min`, `b_rest_max` | Ad Hoc DTE/FFE/DFE inputs; required |
| `COMImpairmentConfig` | `R_LM`, `SNR_TX`, `sigma_RJ`, `A_DD`, `eta_0`, `N_qb`, `P_qc` | Ad Hoc model inputs; `N_qb` and `P_qc` configure ADC quantization noise and are both required |
| `COMMLSDConfig` | `mlsd_enable`, `mlsd_trunc_len`, `delta_com_an`, `minimum_com_limit` | Ad Hoc MLSD inputs. When enabled, required truncation input must be present. Optional `delta_com_an` stays distinct from `minimum_com_limit` |
| `COMConfig` | `L`, `DER_0` | Direct Ad Hoc mapping; required |
| four `COMPkgConfig` objects | `device_term.C_d_seq`, `device_term.L_s_seq`, `device_term.C_b`; `device_pkg.z_p_seq`, `device_pkg.Z_c_seq`, `device_pkg.gamma_0`, `device_pkg.a1`, `device_pkg.a2`, `device_pkg.tau`, `device_pkg.C_p`; `partial_host.enable`, `partial_host.C_0`, `partial_host.C_1`, `partial_host.z_h`, `partial_host.Z_h`, `partial_host.gamma_0`, `partial_host.a1`, `partial_host.a2`, `partial_host.tau`; `R0` | Ad Hoc package profile and unit conversion; required |
| `COMChannelConfig` | `R_0`, `R_d_tx`, `R_d_rx`, `sparam_frequency_limit_GHz` | Resistance values are required intrinsic mappings. Runtime derives `gamma_src` and `gamma_load`; Gamma is not a project input. Ad Hoc `flim` maps to the optional frequency limit; blank maps to `None` and preserves the complete measured record. |

### Derived fields

| Workbook field | Runtime owner | Derivation |
|---|---|---|
| `d_w` | `COMDTEConfig` | `ffe_pre_tap_len`: precursor tap count |
| `N_fix` | `COMDTEConfig` | `ffe_pre_tap_len + 1 + ffe_post_tap_len`: precursor, main cursor, fixed postcursors |
| `N_max` | `COMDTEConfig` | `N_fix` when `N_bg=0`; otherwise `ffe_pre_tap_len + N_f + 1` |
| `num_pre` | `COMFilterConfig` | Current project TX FFE main cursor index; value is 3 for `[c(-3), c(-2), c(-1), c(0), c(1)]` |
| `w_float_min` | `COMDTEConfig` | Current converter derives as `-bmaxg` |

These rows stay in the template by the approved decision and are labeled
`derived`.

### Policy fields

These fields are project-owned and are not Ad Hoc mapping targets. Current defaults are carried forward from the project template.

The `Runtime owner` column below records the current production path until its
own approved migration slice completes. The canonical target is `cfg.alg` for
ALG controls and `cfg.num` for NUM controls; the exact field-by-field slice is
listed in [the migration contract](../../planning/comconfig_domain_migration.md#field-migration-inventory).

| Field | Runtime owner | Default |
|---|---|---:|
| `adc_input_pmf_grid.rule` | `COMConfig.num.adc_input_pmf_grid` | `relative_As_with_cap` |
| `adc_input_pmf_grid.dy_rel_As` | same | 0.001 |
| `adc_input_pmf_grid.dy_abs_max` | same | 1e-5 V |
| `adc_input_pmf_grid.dy_override` | same | blank / `None` |
| `final_pmf_grid.rule` | `COMConfig.num.final_pmf_grid` | `relative_As_with_cap` |
| `final_pmf_grid.dy_rel_As` | same | 0.001 |
| `final_pmf_grid.dy_abs_max` | same | 1e-5 V |
| `final_pmf_grid.dy_override` | same | blank / `None` |
| `missing_dc_policy` | `COMConfig.alg` | runtime constructor `error`；project workbook `skrf`；reference profile `mag_phase_trend_to_dc` |
| `execution_profile` | `run_config.control`；adapter preset selector，不進入 `COMConfig` | `project_standard` |
| `out_of_measured` | `COMConfig.alg` | `cosine_decay` |
| `pre_dte_adc_clipping_convention` | `COMConfig.alg` | `full_jitter_half_tail` |
| `final_com_vqc_convention` | `COMConfig.alg` | `selected_phase_adc_input` |
| `ctle_pulse_realization` | `COMConfig.alg`（GUI draft／workbook） | `continuous_tf` |
| `eq_ch_imp_len` | `COMConfig.num`（workbook 獨立曝露） | `full` |
| `num_trunc_ui` | `COMConfig.num`（僅 `truncated` 適用） | blank / `None` |
| `path_grid_mode` | `COMConfig.alg`（Stage 1 path-grid method） | `fixed` |
| `fine_grid_df` | `COMConfig.num`（adaptive fine-grid target df，Hz） | `1e6` |
| `response_tap_threshold` | `COMConfig.num`（NUM-009；`None` 使用 PMF grid 間距，非負值為 response tap 絕對門檻，V） | `None` |
| `relative_threshold` | `COMConfig.num`（adaptive 相對 amplitude 門檻） | `1e-3` |
| `absolute_threshold` | `COMConfig.num`（adaptive 絕對 amplitude 門檻） | `None` |
| `pmf_projection_method` | `COMConfig.alg`（workbook 獨立曝露） | `linear` |
| `pdf_to_pmf_method` | `COMConfig.alg`（GUI draft／workbook／Python） | `bin_integral` |

NUM-009：`None` 保留現有 `|tap| > dy`；非負數使用 `|tap| >= threshold`，
其中 `0` 保留所有非零 tap。ADC／final PMF 各使用其 domain 的 dy；
reference clipping 換算至 ADC 尺度時，非 `None` 的 V 門檻也以 main gain
換算。`sicopr_reference_v1` 固定 `None`；ADC FFE tap 不使用此門檻。
固定 Akinwale case、reference profile／FFT golden：MSE 與 `0.006191300963670364`
差小於 `1e-14`、final COM 與 `2.895898684873246 dB` 差小於 `1e-12 dB`。
隔離 ADC our branch 的相同 case（其他設定維持 reference／FFT）中，FFE threshold
修改前後 phase 5、MSE `0.006191300963670364`、DFE COM `0.9829708222290694 dB`、
final COM `2.242127503919277 dB` 均相同；此結果不推廣為其他案例必然不變。

The eight grid fields have primary domain `numerical_control`, exposure
`advanced`, effect `accuracy/cost`, and workbook class `policy`. Their owners
are `_resolve_adc_input_pmf_config()` and `_resolve_final_com_pmf_config()`;
both delegate the common spacing formula to the non-domain-owning L5 kernel
`COMPMFGridControl.resolve_dy()`. Raw/effective/profile provenance is exported. An override must be finite and
positive and has priority over both derived rules. The ADC-input family covers
pre-DTE and selected-phase ADC-input PMFs only; the final family covers final
DFE component／combined PMFs and the Stage 7 added-noise PMF only. Stage 7's
Gaussian-replacement flow consumes the resolved final grid directly; its
`scaled_total_pdf` flow inherits the Stage 6 PMFs rather than performing a new
regrid. The shared `dy_rel_As` and `dy_abs_max` workbook fallback has been
removed; both domain-specific grid families are required. The obsolete
`pmf_grid_quality` and `pmf_dy_override` run-profile fields have been removed;
use each grid family's `rule` and `dy_override` instead.

All remaining PMF controls and `missing_dc_policy` are labeled `policy`. There is
no `quantization_vqc_method` or `pre_dte_pmf_method` row in the 178A project
template. Pre-DTE ADC-input clipping uses the fixed exact-PMF flow owned by
`_build_psd_adc_qn()`; the retired run-profile row is rejected.

`run_config.control.execution_profile` 是新版 178A 模板的 facade selector；
合法值為 `project_standard`、`sicopr_reference_v1`、`custom`。NUM-003 的
`eq_ch_imp_len`／`num_trunc_ui` 保留為 workbook 獨立控制，不從 Ad Hoc 映射；
其他已登錄 selector 可於 GUI draft／workbook 個別指定；reference profile 仍會
覆蓋其 reference methods。若既有 workbook 沒有這些欄位，adapter 保留原有預設，
GUI 建立暫存 draft rows，僅在使用者明確保存時寫回。此暴露不新增算法分支。

GUI 補齊的欄位依 branch registry 分類：`ALG-006/007/008/012/013/014/015/016/002/003/004`
屬 `algorithm_policy`；`NUM-007/008/009` 屬 `numerical_control`。範圍與實際 owner
以 [branch registry](branch_behavior_registry.md) 為準。raw 值供 project／custom
讀取，reference profile 的 effective 值和覆蓋紀錄仍由 adapter 解析；舊 workbook
缺欄時保留 project defaults，並不改變先前結果。
`project_standard` 使用專案預設，
`custom` 讀取 workbook 明示的 advanced/legacy method；`sicopr_reference_v1` 由
`com_excel_io_178A` 在建構 runtime config 前展開為 SiCoPR／MATLAB 4.17
具名方法：`mag_phase_trend_to_dc`、`zero_padding`、`bilinear_iir`、
固定 circular RX FFE、pre-DTE/final ADC reference 分支，
`truncated` eq-channel impairment record（本案 4096 UI）、
以及 `COMAlgorithmPolicyConfig` 中的離散 tap 最近格點、原子干擾卷積、逐路徑
XT、Gaussian grid sampling（支撐範圍固定為 ±8σ）、uniform 最近端點、
ordinate interpolation、reference support 與
relative-`As` final grid。`COMConfig` 不保留此 boolean；model 只讀上述
具名值。Reference profile 在 adapter 固定 exact PMF、`keep_mass=1`，將
ADC-input family 的 explicit `dy_override` 設為 `10e-6 V`，並將 final family
設為 `relative_As`、final override 留空。Final COM／MLSD 因此仍在專案未正規化
RX FFE 電壓座標使用 `dy_rel_As*As`，相當於 SiCoPR 主 tap 正規化後的 `dy`
乘回主 tap gain。
舊 `align_to_ref` 不再支援；project config 必須明列 `execution_profile`。
Reference profile 以 preset 覆蓋；adapter 的 export-only
`adapter_resolution` 記錄 profile 與 raw/effective 值，不進入 `cfg.alg`。
此模式只供 reference 比對，不宣稱為 178A 通用方法。

`ctle_pulse_realization="bilinear_iir"` 是完整且不可拆分的 pulse-realization
方法：measured composite pre-CTLE TF、reference frequency grid、raw IFFT、
停用 causality correction、固定 `1e-3` peak 截尾、兩級 bilinear IIR 與一 UI
unit pulse。這些步驟沒有額外 config 欄位。Stage 5 RX FFE 固定在每條輸入
response 的 grid 上做 circular shift-sum，不再有 realization selector。
新增 `bilinear_fine_grid` 使用 full-grid IFFT，不做 IIR 前 amplitude 截尾；
先對 pre-CTLE IR 選擇時間 shift，victim actual/preset 共用該 shift，再
各自以零 state 等長執行 IIR 和 unit pulse。此方法仍在驗證中，reference
profile 維持 `bilinear_iir`。
`num.eq_ch_imp_len`（NUM-003）由 Stage 2 pre-DTE 與 Stage 7 pre-MLSD 的
PSD-sum owners 各自解析 full／truncated record；Stage 5 reporting PSD
沿用 pre-DTE record，不改變 response grid。

`out_of_measured` 控制 terminated scalar `H_21` 從量測 S-parameter grid
轉到 analysis grid 時的頻帶外處理。`cosine_decay` 保留原本的 cosine
衰減；`zero_padding` 僅在輸入的最高量測頻點以上補零。victim、NEXT、
FEXT 與 victim TX-noise equivalent channel 使用同一政策。analysis-grid
`H_21` 經 `LinkSegment.from_tf()`，bilinear finite record 經
`_reference_fd_to_td_record()`；兩者都將數值操作委派給 `resample_tf()`，
不修改 `S_ch` 或 `S_all` 矩陣。有效量測上限由
`COMChannelConfig.sparam_frequency_limit_Hz` 決定；
`zero_padding` 從該有效上限之後生效。Akinwale case 的六個原始 S4P 都到
100 GHz，而 Ad Hoc `flim=67 GHz` 會映射為 case-level
`sparam_frequency_limit_GHz=67`。一般模板留白，execution profile 本身不強制
任何固定頻率。

`channel_renormalization_order` 已從 `COMAlgorithmPolicyConfig`、profile 與 workbook
mapping 移除。舊 workbook 若仍帶此欄位會收到明確 migration error。178A
由 `_build_channel_under_test()` 依 Touchstone port count dispatch：measured S4P
固定先對完整 single-ended 四埠 renormalize 至 `R_0`，再取 Sdd；native
differential S2P 才直接 renormalize 至 `2R_0`。這是 D3.2 固定流程與 input
format contract，不是 selectable policy，也不改變 93A。

`pre_dte_adc_clipping_convention` 只控制 MMSE 前 ADC clipping 的
Gaussian noise sigma 與 CDF 左尾門檻。`full_jitter_half_tail` 是 D3.2
確認的專案預設：clipping Gaussian 含完整 jitter，左尾 `P_qc/2`。
`rj_only_full_tail_reference` 供 SiCoPR／COM MATLAB 4.17 對照：clipping
Gaussian 僅含 random jitter，左尾 `P_qc`。兩者送入 MMSE 的 jitter
PSD 仍含 random jitter 與 DDJ；切換只經 `V_qc → S_qn` 改變 `R_n`。
後續 selected-phase final COM 會另外建立 ADC-input PMF，此欄位不
控制該階段。它仍可能透過 selected phase／DTE taps 間接影響後續 COM；
reference-only 分支不是 general method。詳見 [TC-017](../../planning/tc017_pre_dte_adc_clipping_reference.md)。

`final_com_vqc_convention` 獨立選擇 final DFE COM 的 clipping-voltage
來源，不改 pre-DTE `S_qn`、MMSE 或 post-FFE reporting PSD。
`selected_phase_adc_input` 沿用 Stage 5 exact selected-phase ADC-input
`V_qc`／`delta`。`sicopr_final_reconstruction` 以 pre-FFE victim signal
與除以 RX FFE 主 tap gain 的 post-FFE ISI／XT／DDJ／Gaussian PMF
重建 final clipping input，取左尾 `P_qc` 得
`V_qc`／`delta`。ALG-012 到此為止，不定義後續量化 PMF 的 RX FFE
main-tap accumulation；該實作問題已另列 deferred issue。此分支在
D3p2 evidence 到手前維持 pending；pre-DTE 與 final-COM clipping policy
仍可獨立設定。

`pdf_to_pmf_method` 是 ALG-003 的 shared policy；semantic owner 是 L5
`Pmf1D.gaussian()`／`uniform()` constructor set。值
`bin_integral` 以 distribution 的 bin probability/overlap 建立 PMF；
`pmf_sample` 則使用 SiCoPR 的 grid-center rule：Gaussian sample 後
正規化，uniform 選取 `±delta/2` 的最近 centers（含端點）並等權重。
`COM` orchestration 將此值明示傳入 pre-DTE、final COM、MLSD 的 L2
helpers；`Pmf1D` 只執行建構，不保存 policy。178A Gaussian support 固定為
internal ±8σ invariant；兩種 discretization 使用相同 support，
`pdf_to_pmf_method` 不能改變 support。

## Channels

The `channels` sheet provides one victim and indexed NEXT/FEXT rows, with the
legacy `S4P Path` column, port order, and enable/use state. The adapter maps each
enabled row to `cfg.src.channel` as a `ChannelBinding`; the existing column may
identify a supported S4P or native differential S2P artifact, and representation
is validated independently for each file. `R_0`, `R_d_tx`, `R_d_rx`, and the
measured frequency limit map to physical `cfg.channel`. `missing_dc_policy` maps
to `cfg.alg`. Every package `R0` remains required and the adapter rejects any
package/channel `R0` mismatch. CFG-D does not rename workbook columns.

## Search config

| Workbook parameter | Runtime field | Meaning |
|---|---|---|
| `c_m2`, `c_m1`, `c_1` | `c_m2_values`, `c_m1_values`, `c_1_values` | TX FFE candidate sequences |
| `g_1`, `g_2` | `g_DC_values`, `g_DC2_values` | 178A CTF gain candidate sequences |
| `keep_top_n` | `keep_top_n` | Retained successful result count |
| `keep_all_rows` | `keep_all_rows` | Result retention behavior |
| `continue_on_error` | `continue_on_error` | Candidate error handling |
| `run_config.search.group_size` | `group_size` | Candidates per partial-search group |
| `run_config.search.top_k` | `final_top_k` | Candidates receiving full final evaluation |

Fixed baselines and search candidates are separate. The current fixed baselines for `c_m2`, `c_m1`, `c_1`, `g_1`, and `g_2` are zero.

## Execution policy (`run_config`)

| Profile | Purpose |
|---|---|
| `control.execution_profile` | Workbook facade preset: `project_standard`, `sicopr_reference_v1`, or `custom` |
| `single_run` | Manual single execution |
| `search_sweep` | First step of `search_run`; candidate evaluation |
| `search_final` | Second step; final evaluation of retained candidates |
| `search` | Adapter input for outer `COMSearchConfig.group_size/final_top_k`; not a simulator-runtime owner |

Each canonical run profile supplies `target`, `pmf_keep_mass`, `floating_mode`, `pos_sweep_method`, and
`pos_coarse_stride`. Grid values come from the two fixed-config
`numerical_control` families rather than duplicated run rows. The existing
`execution_profile` expands effective controls: project standard uses accurate
ADC-input grids for single/final evaluation and relative-only grid for search
sweep; the reference preset uses explicit ADC-input `10 µV` and final
`relative_As`. Final COM still keeps all PMF mass (`keep_mass=1`) independently
of the selected grid family.

`pmf_keep_mass` 的合法範圍為 `0 < value <= 1`。它只控制 Stage 2／5
ADC-input FIR-PMF：每個 tap convolution 後保留對稱的目標機率質量並重新正規化；
`1.0` 表示不截斷。Project profile 使用 `1-1e-5`，reference profile 使用
`1.0`。L5 `Pmf1D.fir_filter()` 是 NUM-006 owner；profile adapter 與
`_resolve_adc_input_pmf_config()` 只解析／注入數值。

`num.pmf_convolution_method` 選擇 PMF 卷積的 `fft` 或 `linear`，project 預設為
`fft`，`sicopr_reference_v1` 使用 `linear`。實際影響 Stages 2／5／6／7；
兩個 L5 owner 為 `Pmf1D.fir_filter()` 和 `Pmf1D.combine()`。此選項不改 93A 預設。
固定案例已完成 FFT golden 與 linear 完整 run；不代表所有案例 reference 等價。

NUM-008 設定 inventory（核准實作）：`num.mlsd_stop_method` 屬 `numerical_control`、
`advanced`、effect 為 accuracy／cost，L3 owner 為 `calculate_der_mlsd()`；僅影響
178A Stage 7 DER 加總，不影響 penalty 選擇、CDF 取點、其他 stages 或 93A。Python API
raw value 可為 `fixed_length` 或 `relative_tail`；project effective 預設為
`fixed_length`，`sicopr_reference_v1` 覆寫為 `relative_tail`（門檻固定 `1e-4`）。
Project／custom 接受合法值，reference profile 鎖定並在 adapter provenance 匯出 raw、
effective 及 override source；Python `COMConfig.num` 與 export 保留 effective value。
既有 workbook 不新增必填欄位，未提供時採 project default，profile 再覆寫。
`cfg.mlsd.trunc_len` 仍提供最大長度，並非固定預設 128。

## Requiredness and runtime fallback

- A required Ad Hoc intrinsic absent from the source is a conversion failure; do not fill it from the template.
- An optional intrinsic may be blank only where its field contract permits omission; the runtime adapter then maps it to `None`.
- When MLSD is enabled, missing required `N_tc`/supported truncation data is a failure. The converter must not use 128.
- `delta_com_an` and `minimum_com_limit` remain independent. Any specification-defined fallback is applied at runtime and is not written into `delta_com_an` during conversion.
- A missing required workbook row is a schema error; a blank is valid only for a documented optional field.

## Presentation boundary

93A and 178A use the same workbook presentation columns, including Parameter
Class, while retaining their own runtime field inventories. A shared layout
does not authorize copying 178A-only parameters into 93A.
