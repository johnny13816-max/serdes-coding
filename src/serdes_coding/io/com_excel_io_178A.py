from __future__ import annotations

from dataclasses import replace
from math import isfinite
from pathlib import Path
from types import SimpleNamespace
from typing import Literal

from ..utilities.link import LinkConfig
from ..models.com_178a import (
    COMAlgorithmPolicyConfig,
    COMChannelConfig,
    COMDevicePackageConfig,
    COMDeviceTermConfig,
    COMConfig as COMConfig_178A,
    COMDTEConfig,
    COMExecutionConfig,
    COMFilterConfig as COMFilterConfig_178A,
    COMImpairmentConfig as COMImpairmentConfig_178A,
    COMMLSDConfig,
    COMNumericalControlConfig,
    COMPMFGridControl,
    COMPartialHostConfig,
    COMPkgConfig as COMPkgConfig_178A,
    COMRunConfig,
    COMSourceConfig,
)
from ..models.com_178a.config import COMRunProfiles
from ..search.com_search_178A import COMSearchConfig as COMSearchConfig_178A
from .com_excel_common import (
    _coerce_bool,
    _excel_sheet_names,
    _fixed_bool,
    _fixed_float,
    _fixed_optional_float,
    _fixed_sequence,
    _fixed_str,
    _first_setting,
    _is_blank,
    _matrix_setting,
    _read_excel_parameter_table,
    _read_project_channels,
    _read_project_fixed_config,
    _read_project_search_config,
    _validate_channel_package_R0,
    _run_str,
    _run_value,
    _scalar_setting,
    _sequence_setting,
    _vector_setting,
)

SICOPR_ALIGNED_ALGORITHM = {
    "missing_dc_policy": "mag_phase_trend_to_dc",
    "out_of_measured": "zero_padding",
    "pre_dte_adc_clipping_convention": "rj_only_full_tail_reference",
    "final_com_vqc_convention": "sicopr_final_reconstruction",
    "ctle_pulse_realization": "bilinear_iir",
    "pmf_projection_method": "nearest",
    "pdf_to_pmf_method": "pmf_sample",
    "pmf_scaling_method": "interpolate_ordinates",
    "final_adc_pmf_projection": "reference_support",
    "added_noise_pdf": "scaled_total_pdf",
    "mlsd_quantization_psd": "main_tap_white",
    "sequence_termination": "matlab_relative_tail",
}
SICOPR_ALIGNED_NUMERICAL = {
    "eq_ch_imp_len": "truncated", "num_trunc_ui": 4096,
    "pmf_convolution_method": "linear", "mlsd_stop_method": "relative_tail",
    "response_tap_threshold": None,
    "adc_input_pmf_grid.rule": "relative_As_with_cap",
    "adc_input_pmf_grid.dy_override": 10e-6,
    "final_pmf_grid.rule": "relative_As", "final_pmf_grid.dy_override": None,
}
SICOPR_ALIGNED_PMF_KEEP_MASS = 1.0
PROJECT_STANDARD_ADC_RULES = {
    "single_run": "relative_As_with_cap",
    "search_sweep": "relative_As",
    "search_final": "relative_As_with_cap",
}


def aligned_project_field_value(sheet: str, parameter: str) -> tuple[bool, object]:
    """Return the preset-owned value, leaving all other project inputs unchanged."""
    if sheet == "fixed_config":
        if parameter in SICOPR_ALIGNED_ALGORITHM:
            return True, SICOPR_ALIGNED_ALGORITHM[parameter]
        if parameter in SICOPR_ALIGNED_NUMERICAL:
            return True, SICOPR_ALIGNED_NUMERICAL[parameter]
    if sheet == "run_config" and parameter.endswith(".pmf_keep_mass"):
        return True, SICOPR_ALIGNED_PMF_KEEP_MASS
    return False, None


def excel_to_config_178A(
    excel_path: str,
    *,
    run_mode: Literal["single_run", "search_sweep", "search_final"] = "single_run",
) -> COMConfig:
    """Build one mode-resolved 178A COMConfig from a project workbook."""
    if run_mode not in {"single_run", "search_sweep", "search_final"}:
        raise ValueError(
            "run_mode must be 'single_run', 'search_sweep', or 'search_final'."
        )
    path = Path(excel_path)
    sheets = _excel_sheet_names(path)
    if {"fixed_config", "run_config", "channels"}.issubset(sheets):
        return _project_excel_to_config_178A(path, run_mode=run_mode)
    raise ValueError(
        "excel_to_config_178A supports only project-owned workbooks with "
        "fixed_config/run_config/channels sheets."
    )


def excel_to_search_config_178A(excel_path: str) -> COMSearchConfig:
    """Compatibility reader for the workbook's canonical 178A SRCH domain."""
    path = Path(excel_path)
    if "search_config" not in _excel_sheet_names(path):
        raise ValueError("178A workbook must contain a search_config sheet.")
    return _project_excel_to_search_config_178A(path)

def _project_excel_to_config_178A(
    excel_path: Path,
    *,
    run_mode: Literal["single_run", "search_sweep", "search_final"],
) -> COMConfig_178A:
    fixed = _read_project_fixed_config(excel_path)
    if "channel_renormalization_order" in fixed:
        raise ValueError(
            "fixed_config.channel_renormalization_order was retired. 178A now "
            "uses D3.2 single-ended renormalization for S4P and automatically "
            "dispatches native differential S2P input. Remove the legacy field."
        )
    channel_input = _read_project_channels(
        excel_path,
        channel_config_type=SimpleNamespace,
        allow_individual_port_order=True,
    )
    channel = COMChannelConfig(
        R0=channel_input.R0,
        R_d_tx=channel_input.R_d_tx,
        R_d_rx=channel_input.R_d_rx,
        sparam_frequency_limit_Hz=channel_input.sparam_frequency_limit_Hz,
    )
    def source_binding(path: str, port_order: tuple[int, int, int, int]) -> COMSourceConfig.ChannelBinding:
        return COMSourceConfig.ChannelBinding(
            path=path,
            representation="auto",
            port_order=port_order,
        )
    source = COMSourceConfig(
        channel=COMSourceConfig.Channel(
            victim=next(source_binding(path, order) for kind, path, order in channel_input.source_rows if kind == "victim"),
            next=tuple(source_binding(path, order) for kind, path, order in channel_input.source_rows if kind == "next"),
            fext=tuple(source_binding(path, order) for kind, path, order in channel_input.source_rows if kind == "fext"),
        )
    )
    der_0 = _fixed_float(fixed, "DER_0")
    execution_profile = _read_project_execution_profile(excel_path, fixed)
    aligned = execution_profile == "sicopr_reference_v1"
    raw_profiles = _read_project_run_config_profiles(excel_path)
    execution = _read_project_execution_config(excel_path, aligned=aligned)
    effective_fixed = dict(fixed)
    if aligned:
        for name, value in SICOPR_ALIGNED_NUMERICAL.items():
            if name in effective_fixed:
                effective_fixed[name] = value
    elif execution_profile == "project_standard":
        # The rule is profile-owned in every mode; validate a valid effective
        # rule instead of the inactive workbook value before expanding modes.
        if "adc_input_pmf_grid.rule" in effective_fixed:
            effective_fixed["adc_input_pmf_grid.rule"] = PROJECT_STANDARD_ADC_RULES["single_run"]
    numerical_control = _read_project_numerical_control_178A(effective_fixed)
    methods, execution, numerical_control, applied_profile, profile_overrides = _resolve_project_profile_178A(
        fixed,
        execution,
        numerical_control,
        der_0,
        execution_profile,
        raw_profiles=raw_profiles,
    )
    selected_execution = getattr(execution, run_mode)
    link_cfg = LinkConfig(
        fb=_fixed_float(fixed, "fb"),
        per_ui=_fixed_integer_178a(fixed, "per_ui"),
        target_df=_fixed_float(fixed, "target_df"),
    )

    cfg = COMConfig_178A(
        L=_fixed_integer_178a(fixed, "L"),
        link=link_cfg,
        filter=COMFilterConfig_178A(
            c_m3=_fixed_float(fixed, "c_m3"),
            c_m2=_fixed_float(fixed, "c_m2"),
            c_m1=_fixed_float(fixed, "c_m1"),
            c_1=_fixed_float(fixed, "c_1"),
            c_0_min=_fixed_float(fixed, "c_0_min"),
            num_pre=_fixed_integer_178a(fixed, "num_pre"),
            Tr=_fixed_optional_float(fixed, "Tr"),
            fr=_fixed_optional_float(fixed, "fr"),
            g_1=_fixed_float(fixed, "g_1"),
            g_2=_fixed_float(fixed, "g_2"),
            f_z1=_fixed_float(fixed, "f_z1"),
            f_z2=_fixed_float(fixed, "f_z2"),
            f_p1=_fixed_float(fixed, "f_p1"),
            f_p2=_fixed_float(fixed, "f_p2"),
            f_p3=_fixed_float(fixed, "f_p3"),
            A_v=_fixed_float(fixed, "A_v"),
            A_fe=_fixed_float(fixed, "A_fe"),
            A_ne=_fixed_float(fixed, "A_ne"),
        ),
        channel=channel,
        src=source,
        txpkg_victim=_fixed_pkg_config_178A(fixed, "txpkg_victim"),
        txpkg_fext=_fixed_pkg_config_178A(fixed, "txpkg_fext"),
        txpkg_next=_fixed_pkg_config_178A(fixed, "txpkg_next"),
        rxpkg=_fixed_pkg_config_178A(fixed, "rxpkg"),
        dte=COMDTEConfig(
            w_pre1_max=_fixed_float(fixed, "w_pre1_max"),
            w_post1_max=_fixed_float(fixed, "w_post1_max"),
            w_fixed_rest_max=_fixed_float(fixed, "w_fixed_rest_max"),
            w_float_max=_fixed_float(fixed, "w_float_max"),
            w_float_min=_fixed_float(fixed, "w_float_min"),
            b_first_max=_fixed_float(fixed, "b_first_max"),
            b_first_min=_fixed_float(fixed, "b_first_min"),
            b_rest_max=_fixed_float(fixed, "b_rest_max"),
            b_rest_min=_fixed_float(fixed, "b_rest_min"),
            d_w=_fixed_integer_178a(fixed, "d_w"),
            N_fix=_fixed_integer_178a(fixed, "N_fix"),
            N_wg=_fixed_integer_178a(fixed, "N_wg"),
            N_wf=_fixed_integer_178a(fixed, "N_wf"),
            N_max=_fixed_integer_178a(fixed, "N_max"),
            N_b=_fixed_integer_178a(fixed, "N_b"),
        ),
        imp=COMImpairmentConfig_178A(
            R_LM=_fixed_float(fixed, "R_LM"),
            SNR_TX=_fixed_float(fixed, "SNR_TX"),
            sigma_RJ=_fixed_float(fixed, "sigma_RJ"),
            A_DD=_fixed_float(fixed, "A_DD"),
            eta_0=_fixed_float(fixed, "eta_0"),
            N_qb=_fixed_integer_178a(fixed, "N_qb"),
            P_qc=_fixed_float(fixed, "P_qc"),
        ),
        DER_0=der_0,
        mlsd=COMMLSDConfig(
            enable=_coerce_bool(fixed.get("mlsd_enable", False)),
            trunc_len=_fixed_integer_178a(fixed, "mlsd_trunc_len", optional=True) or 0,
            delta_com_an=_fixed_optional_float(fixed, "delta_com_an"),
            minimum_com_limit=_fixed_optional_float(fixed, "minimum_com_limit"),
        ),
        alg=replace(
            methods,
            floating_mode=selected_execution.floating_mode,
        ),
        num=replace(
            numerical_control,
            adc_input_pmf_grid=(
                selected_execution.adc_input_pmf_grid
                or numerical_control.adc_input_pmf_grid
            ),
            final_pmf_grid=(
                selected_execution.final_pmf_grid
                or numerical_control.final_pmf_grid
            ),
            pmf_keep_mass=selected_execution.pmf_keep_mass,
        ),
        srch=_project_excel_to_search_config_178A(
            excel_path,
            pos_sweep_method=selected_execution.pos_sweep_method,
            pos_coarse_stride=selected_execution.pos_coarse_stride,
        ),
        exe=COMExecutionConfig(
            target=selected_execution.target,
        ),
    )
    if run_mode == "single_run":
        cfg = replace(cfg, srch=cfg.srch.with_filter_defaults(cfg.filter))
    _validate_channel_package_R0(
        cfg.channel, cfg.txpkg_victim, cfg.txpkg_fext, cfg.txpkg_next, cfg.rxpkg
    )
    cfg._set_adapter_resolution(
        applied_profile=applied_profile,
        profile_overrides=profile_overrides,
    )
    return cfg


def _resolve_project_profile_178A(
    fixed: dict[str, object],
    execution: COMRunProfiles,
    numerical_control: COMNumericalControlConfig,
    der_0: float,
    execution_profile: str,
    *, raw_profiles: dict | None = None,
) -> tuple[
    COMAlgorithmPolicyConfig,
    COMRunProfiles,
    COMNumericalControlConfig,
    str | None,
    dict[str, object],
]:
    """Expand a named workbook execution profile into typed runtime settings."""
    configured_eq_ch_imp_len = str(fixed.get("eq_ch_imp_len", "full")).strip()
    configured_num_trunc_ui = (fixed.get("num_trunc_ui")
                               if execution_profile == "sicopr_reference_v1"
                               else _fixed_integer_178a(fixed, "num_trunc_ui", optional=True))
    raw_methods = dict(
        path_grid_mode=str(fixed.get("path_grid_mode", "fixed")).strip(),
        missing_dc_policy=str(fixed.get("missing_dc_policy", "error")).strip().lower(),
        out_of_measured=str(fixed.get("out_of_measured", "cosine_decay")).strip(),
        pre_dte_adc_clipping_convention=str(
            fixed.get("pre_dte_adc_clipping_convention", "full_jitter_half_tail")
        ).strip(),
        final_com_vqc_convention=str(
            fixed.get("final_com_vqc_convention", "selected_phase_adc_input")
        ).strip(),
        ctle_pulse_realization=str(fixed.get("ctle_pulse_realization", "continuous_tf")).strip(),
        pmf_projection_method=str(fixed.get("pmf_projection_method", "linear")).strip(),
        pdf_to_pmf_method=str(fixed.get("pdf_to_pmf_method", "bin_integral")).strip(),
        pmf_scaling_method=str(fixed.get("pmf_scaling_method", "mass_deposit")).strip(),
        final_adc_pmf_projection=str(fixed.get("final_adc_pmf_projection", "annex_d3")).strip(),
        added_noise_pdf=str(fixed.get("added_noise_pdf", "gaussian_addition")).strip(),
        mlsd_quantization_psd=str(fixed.get("mlsd_quantization_psd", "pre_dte_filtered")).strip(),
        sequence_termination=str(fixed.get("sequence_termination", "fixed_length_sum")).strip(),
    )
    general_methods = COMAlgorithmPolicyConfig(**(
        {**raw_methods, **SICOPR_ALIGNED_ALGORITHM}
        if execution_profile == "sicopr_reference_v1" else raw_methods
    ))
    effective_numerical = replace(
        numerical_control,
        eq_ch_imp_len=(SICOPR_ALIGNED_NUMERICAL["eq_ch_imp_len"]
                       if execution_profile == "sicopr_reference_v1" else configured_eq_ch_imp_len),
        num_trunc_ui=(SICOPR_ALIGNED_NUMERICAL["num_trunc_ui"]
                      if execution_profile == "sicopr_reference_v1" else configured_num_trunc_ui),
    )
    if execution_profile == "project_standard":
        accurate_adc = replace(
            numerical_control.adc_input_pmf_grid,
            rule=PROJECT_STANDARD_ADC_RULES["single_run"],
        )
        fast_adc = replace(
            numerical_control.adc_input_pmf_grid,
            rule=PROJECT_STANDARD_ADC_RULES["search_sweep"],
        )
        final_adc = replace(
            numerical_control.adc_input_pmf_grid,
            rule=PROJECT_STANDARD_ADC_RULES["search_final"],
        )
        effective_execution = replace(
            execution,
            single_run=replace(
                execution.single_run,
                adc_input_pmf_grid=accurate_adc,
                final_pmf_grid=numerical_control.final_pmf_grid,
            ),
            search_sweep=replace(
                execution.search_sweep,
                adc_input_pmf_grid=fast_adc,
                final_pmf_grid=numerical_control.final_pmf_grid,
            ),
            search_final=replace(
                execution.search_final,
                adc_input_pmf_grid=final_adc,
                final_pmf_grid=numerical_control.final_pmf_grid,
            ),
        )
        raw_rule = fixed.get("adc_input_pmf_grid.rule")
        overrides = {
            f"run_profile.{mode}.num.adc_input_pmf_grid.rule": {
                "raw": None if _is_blank(raw_rule) else raw_rule,
                "effective": rule,
                "overridden_by_profile": execution_profile,
            }
            for mode, rule in PROJECT_STANDARD_ADC_RULES.items()
        }
        return general_methods, effective_execution, effective_numerical, execution_profile, overrides
    if execution_profile == "custom":
        effective_execution = replace(
            execution,
            single_run=replace(
                execution.single_run,
                adc_input_pmf_grid=numerical_control.adc_input_pmf_grid,
                final_pmf_grid=numerical_control.final_pmf_grid,
            ),
            search_sweep=replace(
                execution.search_sweep,
                adc_input_pmf_grid=numerical_control.adc_input_pmf_grid,
                final_pmf_grid=numerical_control.final_pmf_grid,
            ),
            search_final=replace(
                execution.search_final,
                adc_input_pmf_grid=numerical_control.adc_input_pmf_grid,
                final_pmf_grid=numerical_control.final_pmf_grid,
            ),
        )
        return general_methods, effective_execution, effective_numerical, execution_profile, {}
    if execution_profile != "sicopr_reference_v1":
        raise ValueError(f"Unsupported 178A execution_profile: {execution_profile!r}.")

    profile_name = execution_profile

    def override_record(raw: object, effective: object) -> dict[str, object]:
        return {
            "raw": None if _is_blank(raw) else raw,
            "effective": effective,
            "overridden_by_profile": profile_name,
        }

    methods = COMAlgorithmPolicyConfig(
        path_grid_mode=str(fixed.get("path_grid_mode", "fixed")).strip(),
        **SICOPR_ALIGNED_ALGORITHM,
    )
    overrides: dict[str, object] = {
        f"alg.{field_name}": override_record(
            raw_methods[field_name], value
        )
        for field_name, value in vars(methods).items()
        if field_name in raw_methods and value != raw_methods[field_name]
    }
    overrides["num.pmf_convolution_method"] = override_record(
        fixed.get("pmf_convolution_method", numerical_control.pmf_convolution_method), SICOPR_ALIGNED_NUMERICAL["pmf_convolution_method"]
    )
    overrides["num.mlsd_stop_method"] = override_record(
        fixed.get("mlsd_stop_method", numerical_control.mlsd_stop_method), SICOPR_ALIGNED_NUMERICAL["mlsd_stop_method"]
    )
    overrides["num.response_tap_threshold"] = override_record(
        fixed.get("response_tap_threshold", numerical_control.response_tap_threshold), SICOPR_ALIGNED_NUMERICAL["response_tap_threshold"]
    )
    overrides["num.eq_ch_imp_len"] = override_record(configured_eq_ch_imp_len, SICOPR_ALIGNED_NUMERICAL["eq_ch_imp_len"])
    overrides["num.num_trunc_ui"] = override_record(configured_num_trunc_ui, SICOPR_ALIGNED_NUMERICAL["num_trunc_ui"])

    reference_adc_grid = replace(
        numerical_control.adc_input_pmf_grid,
        rule=SICOPR_ALIGNED_NUMERICAL["adc_input_pmf_grid.rule"],
        dy_override=SICOPR_ALIGNED_NUMERICAL["adc_input_pmf_grid.dy_override"],
    )
    reference_final_grid = replace(
        numerical_control.final_pmf_grid,
        rule=SICOPR_ALIGNED_NUMERICAL["final_pmf_grid.rule"],
        dy_override=SICOPR_ALIGNED_NUMERICAL["final_pmf_grid.dy_override"],
    )
    for family_name, raw_grid, effective_grid in (
        (
            "adc_input_pmf_grid",
            numerical_control.adc_input_pmf_grid,
            reference_adc_grid,
        ),
        (
            "final_pmf_grid",
            numerical_control.final_pmf_grid,
            reference_final_grid,
        ),
    ):
        for field_name in ("rule", "dy_rel_As", "dy_abs_max", "dy_override"):
            raw = fixed.get(f"{family_name}.{field_name}", getattr(raw_grid, field_name))
            value = getattr(effective_grid, field_name)
            overrides[
                f"num.{family_name}.{field_name}"
            ] = override_record(raw, value)

    def aligned_run(name: str, run_cfg: COMRunConfig) -> COMRunConfig:
        effective = replace(
            run_cfg,
            pmf_keep_mass=SICOPR_ALIGNED_PMF_KEEP_MASS,
            adc_input_pmf_grid=reference_adc_grid,
            final_pmf_grid=reference_final_grid,
        )
        for field_name in (
            "pmf_keep_mass",
        ):
            raw = (raw_profiles or {}).get(name, {}).get(field_name, getattr(run_cfg, field_name))
            value = getattr(effective, field_name)
            overrides[f"run_profile.{name}.num.{field_name}"] = override_record(raw, value)
        return effective

    effective_execution = replace(
        execution,
        single_run=aligned_run("single_run", execution.single_run),
        search_sweep=aligned_run("search_sweep", execution.search_sweep),
        search_final=aligned_run("search_final", execution.search_final),
    )
    return (
        methods,
        effective_execution,
        replace(
            effective_numerical,
            eq_ch_imp_len=SICOPR_ALIGNED_NUMERICAL["eq_ch_imp_len"],
            num_trunc_ui=SICOPR_ALIGNED_NUMERICAL["num_trunc_ui"],
            pmf_convolution_method=SICOPR_ALIGNED_NUMERICAL["pmf_convolution_method"],
            mlsd_stop_method=SICOPR_ALIGNED_NUMERICAL["mlsd_stop_method"],
            response_tap_threshold=SICOPR_ALIGNED_NUMERICAL["response_tap_threshold"],
            adc_input_pmf_grid=reference_adc_grid,
            final_pmf_grid=reference_final_grid,
        ),
        profile_name,
        overrides,
    )


def _read_project_numerical_control_178A(
    fixed: dict[str, object],
) -> COMNumericalControlConfig:
    """Read the required ADC-input and final-domain PMF grid controls."""
    relative = fixed.get("relative_threshold", 1e-3)
    absolute = fixed.get("absolute_threshold")
    grid_controls = {
        "response_tap_threshold": _fixed_optional_float(fixed, "response_tap_threshold"),
        "pmf_convolution_method": str(fixed.get("pmf_convolution_method", "fft")).strip(),
        "mlsd_stop_method": str(fixed.get("mlsd_stop_method", "fixed_length")).strip(),
        "fine_grid_df": float(fixed.get("fine_grid_df", 1e6)),
        "relative_threshold": None if _is_blank(relative) else float(relative),
        "absolute_threshold": None if _is_blank(absolute) else float(absolute),
    }
    prefixes = ("adc_input_pmf_grid", "final_pmf_grid")
    fields = ("rule", "dy_rel_As", "dy_abs_max", "dy_override")
    canonical_keys = {f"{prefix}.{name}" for prefix in prefixes for name in fields}
    present = canonical_keys.intersection(fixed)
    if present != canonical_keys:
        missing = sorted(canonical_keys - present)
        raise ValueError(
            "fixed_config canonical PMF grid controls are incomplete; missing "
            f"{missing}."
        )

    def canonical_grid(prefix: str) -> COMPMFGridControl:
        override = fixed[f"{prefix}.dy_override"]
        return COMPMFGridControl(
            rule=str(fixed[f"{prefix}.rule"]).strip(),
            dy_rel_As=float(fixed[f"{prefix}.dy_rel_As"]),
            dy_abs_max=float(fixed[f"{prefix}.dy_abs_max"]),
            dy_override=None if _is_blank(override) else float(override),
        )

    return COMNumericalControlConfig(
        adc_input_pmf_grid=canonical_grid("adc_input_pmf_grid"),
        final_pmf_grid=canonical_grid("final_pmf_grid"),
        **grid_controls,
    )


def _read_project_execution_profile(
    excel_path: Path,
    fixed: dict[str, object],
) -> str:
    """Read the required project-to-runtime profile selector."""
    import pandas as pd

    df = pd.read_excel(excel_path, sheet_name="run_config", header=2)
    required_cols = {"Profile", "Parameter", "Value"}
    if not required_cols.issubset(df.columns):
        raise ValueError("run_config must contain Profile, Parameter, and Value columns.")

    profile_value: object | None = None
    for _, row in df.iterrows():
        if (
            str(row.get("Profile", "")).strip() == "control"
            and str(row.get("Parameter", "")).strip() == "execution_profile"
        ):
            profile_value = row.get("Value")
            break

    if "align_to_ref" in fixed:
        raise ValueError("fixed_config.align_to_ref was removed; use run_config.control.execution_profile.")
    if not _is_blank(profile_value):
        profile_name = str(profile_value).strip()
        allowed = {"project_standard", "sicopr_reference_v1", "custom"}
        if profile_name not in allowed:
            raise ValueError(
                "run_config.control.execution_profile must be one of "
                f"{sorted(allowed)}."
            )
        return profile_name
    raise ValueError("run_config.control.execution_profile is required.")


def _fixed_integer_178a(fixed: dict[str, object], name: str, *, optional: bool = False) -> int | None:
    number = _fixed_optional_float(fixed, name) if optional else _fixed_float(fixed, name)
    if number is None:
        return None
    if not isfinite(number) or not number.is_integer():
        raise ValueError(f"fixed_config.{name} must be a finite integer.")
    return int(number)


def _project_positive_integer(value: object, name: str) -> int:
    """Reject project inputs that would silently change when cast to int."""
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be a positive integer.") from error
    if not isfinite(number) or number <= 0 or not number.is_integer():
        raise ValueError(f"{name} must be a positive integer.")
    return int(number)


def _project_excel_to_search_config_178A(
    excel_path: Path,
    *,
    pos_sweep_method: str = "each_phase",
    pos_coarse_stride: int = 4,
) -> COMSearchConfig_178A:
    search_params, search_settings = _read_project_search_config(excel_path)
    run_profiles = _read_project_run_config_profiles(excel_path)
    orchestration = run_profiles.get("search", {})
    return COMSearchConfig_178A(
        c_m2_values=search_params.get("c_m2"),
        c_m1_values=search_params.get("c_m1"),
        c_1_values=search_params.get("c_1"),
        g_DC_values=search_params.get("g_1"),
        g_DC2_values=search_params.get("g_2"),
        keep_top_n=_project_positive_integer(search_settings.get("keep_top_n", 10), "search_config.keep_top_n"),
        keep_all_rows=_coerce_bool(search_settings.get("keep_all_rows", False)),
        continue_on_error=_coerce_bool(search_settings.get("continue_on_error", False)),
        group_size=_project_positive_integer(_run_value(orchestration, "search", "group_size"), "run_config.search.group_size"),
        final_top_k=_project_positive_integer(_run_value(orchestration, "search", "top_k"), "run_config.search.top_k"),
        pos_sweep_method=pos_sweep_method,
        pos_coarse_stride=pos_coarse_stride,
    )


def _read_project_run_config_profiles(excel_path: Path) -> dict[str, dict[str, object]]:
    """Read raw named rows from the project-owned ``run_config`` sheet."""
    import pandas as pd

    df = pd.read_excel(excel_path, sheet_name="run_config", header=2)
    required_cols = {"Profile", "Parameter", "Value"}
    if not required_cols.issubset(df.columns):
        raise ValueError("run_config must contain Profile, Parameter, and Value columns.")

    profiles: dict[str, dict[str, object]] = {}
    for _, row in df.iterrows():
        profile = row.get("Profile")
        parameter = row.get("Parameter")
        if _is_blank(profile) or _is_blank(parameter):
            continue
        profiles.setdefault(str(profile).strip(), {})[str(parameter).strip()] = row.get("Value")
    return profiles


def _read_project_execution_config(excel_path: Path, *, aligned: bool = False) -> COMRunProfiles:
    """Read per-mode settings, applying a selected preset before validation."""
    profiles = _read_project_run_config_profiles(excel_path)

    def run_profile(name: str) -> COMRunConfig:
        values = profiles.get(name, {})
        retired = {"pmf_grid_quality", "pmf_dy_override", "pre_dte_pmf_method"}.intersection(values)
        if retired:
            raise ValueError(f"run_config.{name} contains removed settings: {sorted(retired)}")
        return COMRunConfig(
            target=_run_str(values, name, "target"),
            pmf_keep_mass=(SICOPR_ALIGNED_PMF_KEEP_MASS if aligned else
                           float(values.get("pmf_keep_mass", 1 - 1e-5))),
            floating_mode=_run_str(values, name, "floating_mode"),
            pos_sweep_method=_run_str(values, name, "pos_sweep_method"),
            pos_coarse_stride=_project_positive_integer(
                _run_value(values, name, "pos_coarse_stride"), f"run_config.{name}.pos_coarse_stride"
            ),
        )

    search_values = profiles.get("search", {})
    return COMRunProfiles(
        single_run=run_profile("single_run"),
        search_sweep=run_profile("search_sweep"),
        search_final=run_profile("search_final"),
        search_group_size=_project_positive_integer(_run_value(search_values, "search", "group_size"), "run_config.search.group_size"),
        search_top_k=_project_positive_integer(_run_value(search_values, "search", "top_k"), "run_config.search.top_k"),
    )


def _fixed_pkg_config_178A(fixed: dict[str, object], prefix: str) -> COMPkgConfig_178A:
    return COMPkgConfig_178A(
        device_term=COMDeviceTermConfig(
            C_d_seq=_fixed_sequence(fixed, f"{prefix}.device_term.C_d_seq"),
            L_s_seq=_fixed_sequence(fixed, f"{prefix}.device_term.L_s_seq"),
            C_b=_fixed_float(fixed, f"{prefix}.device_term.C_b"),
        ),
        device_pkg=COMDevicePackageConfig(
            z_p_seq=_fixed_sequence(fixed, f"{prefix}.device_pkg.z_p_seq"),
            Z_c_seq=_fixed_sequence(fixed, f"{prefix}.device_pkg.Z_c_seq"),
            gamma_0=_fixed_float(fixed, f"{prefix}.device_pkg.gamma_0"),
            a1=_fixed_float(fixed, f"{prefix}.device_pkg.a1"),
            a2=_fixed_float(fixed, f"{prefix}.device_pkg.a2"),
            tau=_fixed_float(fixed, f"{prefix}.device_pkg.tau"),
            C_p=_fixed_float(fixed, f"{prefix}.device_pkg.C_p"),
        ),
        partial_host=COMPartialHostConfig(
            enable=_fixed_bool(fixed, f"{prefix}.partial_host.enable"),
            C_0=_fixed_float(fixed, f"{prefix}.partial_host.C_0"),
            C_1=_fixed_float(fixed, f"{prefix}.partial_host.C_1"),
            z_h=_fixed_float(fixed, f"{prefix}.partial_host.z_h"),
            Z_h=_fixed_float(fixed, f"{prefix}.partial_host.Z_h"),
            gamma_0=_fixed_float(fixed, f"{prefix}.partial_host.gamma_0"),
            a1=_fixed_float(fixed, f"{prefix}.partial_host.a1"),
            a2=_fixed_float(fixed, f"{prefix}.partial_host.a2"),
            tau=_fixed_float(fixed, f"{prefix}.partial_host.tau"),
        ),
        R0=_fixed_float(fixed, f"{prefix}.R0"),
    )

__all__ = ["excel_to_config_178A", "excel_to_search_config_178A"]
