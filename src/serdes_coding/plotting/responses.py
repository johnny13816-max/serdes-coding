"""Plots of oversampled responses and their discrete samples."""

import numpy as np


def plot_response_and_samples(
    response, phase, per_ui, *, samples=None, reference_index=None, ax=None,
    response_label="Response", samples_label="Samples", shade_phase_interval=False,
    cursor_label=None,
):
    """Plot an oversampled response and UI-spaced samples on an axis.

    ``phase`` and ``reference_index`` are indices into the original response;
    ``phase`` is an offset in [0, per_ui). If samples are supplied they are
    plotted at phase + n*per_ui without recomputing their amplitudes. By default
    the largest absolute sampled value is the time origin. No figure is shown,
    saved or closed; the caller controls presentation via the returned Axes.
    """
    values = np.asarray(response, dtype=float)
    if values.ndim != 1 or not values.size:
        raise ValueError("response must be a nonempty one-dimensional array")
    if isinstance(per_ui, (bool, np.bool_)) or not isinstance(per_ui, (int, np.integer)) or per_ui <= 0:
        raise ValueError("per_ui must be a positive integer")
    if isinstance(phase, (bool, np.bool_)) or not isinstance(phase, (int, np.integer)) or not 0 <= phase < per_ui:
        raise ValueError("phase must be an integer in [0, per_ui)")
    discrete = values[phase::per_ui] if samples is None else np.asarray(samples, dtype=float)
    if discrete.ndim != 1 or not discrete.size:
        raise ValueError("samples must be a nonempty one-dimensional array")
    positions = phase + np.arange(discrete.size) * per_ui
    if reference_index is None:
        reference_index = int(positions[np.argmax(np.abs(discrete))])
    if isinstance(reference_index, (bool, np.bool_)) or not isinstance(reference_index, (int, np.integer)):
        raise ValueError("reference_index must be an integer sample index")
    if ax is None:
        import matplotlib.pyplot as plt
        _, ax = plt.subplots()
    ax.plot((np.arange(values.size) - reference_index) / per_ui, values,
            color="0.35", linewidth=1.0, label=response_label)
    ax.stem((positions - reference_index) / per_ui, discrete, linefmt="C0-",
            markerfmt="C0o", basefmt=" ", label=samples_label)
    if shade_phase_interval:
        offsets = (np.arange(per_ui, dtype=float) - phase) / per_ui
        ax.axvspan(float(np.min(offsets)), float(np.max(offsets)), color="tab:orange",
                   alpha=0.12, label="candidate pos main-cursor interval")
    ax.axvline(0.0, color="tab:green", linestyle="--", linewidth=1.0, label=cursor_label)
    ax.set_xlabel("Time (UI, reference index = 0)")
    ax.set_ylabel("Amplitude")
    ax.grid(True)
    ax.legend()
    return ax
