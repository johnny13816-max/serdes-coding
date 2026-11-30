"""General-purpose plots independent of COM configuration and status."""

from .responses import plot_response_and_samples
from .taps import plot_equalizer_taps, plot_tap_series
from .general import (
    plot_time_response, plot_sampled_response, plot_frequency_response,
    plot_sparameter, plot_pmf, plot_cdf, plot_psd, plot_eye, plot_matrix,
)

__all__ = ["plot_response_and_samples", "plot_equalizer_taps", "plot_tap_series",
           "plot_time_response", "plot_sampled_response", "plot_frequency_response",
           "plot_sparameter", "plot_pmf", "plot_cdf", "plot_psd", "plot_eye", "plot_matrix"]
