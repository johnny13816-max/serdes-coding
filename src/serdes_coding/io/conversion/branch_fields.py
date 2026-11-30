"""Existing 178A branch selectors exposed by the project workbook.

Options and ownership are defined by the 178A branch registry and runtime
config; these rows expose existing choices, not additional algorithms.
"""

# name: (domain, default, options, registry id, description)
BRANCH_FIELDS = {
    'out_of_measured': ('algorithm_policy', 'cosine_decay', ('cosine_decay', 'zero_padding'), 'ALG-006', 'Measured-grid scalar-transfer extension.'),
    'ctle_pulse_realization': ('algorithm_policy', 'continuous_tf', ('continuous_tf', 'bilinear_iir', 'bilinear_fine_grid'), 'ALG-007', 'CTLE pulse realization.'),
    'pre_dte_adc_clipping_convention': ('algorithm_policy', 'full_jitter_half_tail', ('full_jitter_half_tail', 'rj_only_full_tail_reference'), 'ALG-008', 'Pre-DTE ADC clipping convention.'),
    'final_com_vqc_convention': ('algorithm_policy', 'selected_phase_adc_input', ('selected_phase_adc_input', 'sicopr_final_reconstruction'), 'ALG-012', 'Final ADC clipping convention.'),
    'final_adc_pmf_projection': ('algorithm_policy', 'annex_d3', ('annex_d3', 'reference_support'), 'ALG-013', 'Final ADC PMF support/projection.'),
    'added_noise_pdf': ('algorithm_policy', 'gaussian_addition', ('gaussian_addition', 'scaled_total_pdf'), 'ALG-014', 'MLSD added-noise PDF construction.'),
    'mlsd_quantization_psd': ('algorithm_policy', 'pre_dte_filtered', ('pre_dte_filtered', 'main_tap_white'), 'ALG-015', 'MLSD quantization-noise PSD.'),
    'sequence_termination': ('algorithm_policy', 'fixed_length_sum', ('fixed_length_sum', 'matlab_relative_tail'), 'ALG-016', 'MLSD DER recurrence convention.'),
    'pmf_projection_method': ('algorithm_policy', 'linear', ('linear', 'nearest'), 'ALG-002', 'PMF projection to target grid.'),
    'pdf_to_pmf_method': ('algorithm_policy', 'bin_integral', ('bin_integral', 'pmf_sample'), 'ALG-003', 'PDF to discrete PMF conversion.'),
    'pmf_scaling_method': ('algorithm_policy', 'mass_deposit', ('mass_deposit', 'interpolate_ordinates'), 'ALG-004', 'Fixed-grid scalar PMF scaling.'),
    'pmf_convolution_method': ('numerical_control', 'fft', ('fft', 'linear'), 'NUM-007', 'PMF convolution implementation.'),
    'mlsd_stop_method': ('numerical_control', 'fixed_length', ('fixed_length', 'relative_tail'), 'NUM-008', 'MLSD DER summation stopping method.'),
    'response_tap_threshold': ('numerical_control', None, (), 'NUM-009', 'Response PMF tap threshold in V; blank uses grid spacing.'),
}
