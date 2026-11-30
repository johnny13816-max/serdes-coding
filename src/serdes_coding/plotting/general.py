"""Array-based plotting primitives, independent of models and reports.

These functions draw on an Axes and never display, save, or close a figure.
Input axes are in the units specified by the caller; limits do not filter data.
"""

import numpy as np


def _axes(ax):
    if ax is None:
        import matplotlib.pyplot as plt
        _, ax = plt.subplots()
    return ax


def _xy(x, y):
    x, y = np.asarray(x), np.asarray(y)
    if x.ndim != 1 or y.ndim != 1 or x.size != y.size:
        raise ValueError("x and y must be one-dimensional arrays of equal length")
    return x, y


def plot_time_response(time, response, *, ax=None, label=None, **style):
    """Draw a time response at the supplied time coordinates, without resampling."""
    time, response = _xy(time, response)
    if np.iscomplexobj(time) or np.iscomplexobj(response):
        raise ValueError("coordinates and plotted values must be real")
    ax = _axes(ax)
    ax.plot(time, response, label=label, **style)
    return ax


def plot_sampled_response(samples, *, x=None, ax=None, style="stem", label=None):
    """Draw discrete samples; x defaults to integer sample indices."""
    samples = np.asarray(samples)
    if samples.ndim != 1:
        raise ValueError("samples must be one-dimensional")
    x, samples = _xy(np.arange(samples.size) if x is None else x, samples)
    if np.iscomplexobj(x) or np.iscomplexobj(samples):
        raise ValueError("sample coordinates and values must be real")
    if style not in {"line", "stem"}:
        raise ValueError("style must be 'line' or 'stem'")
    ax = _axes(ax)
    if style == "stem":
        ax.stem(x, samples, linefmt="C0-", markerfmt="C0o", basefmt=" ", label=label)
    else:
        ax.plot(x, samples, label=label)
    return ax


def plot_frequency_response(frequency, response, *, representation="db", unwrap=False,
                            ax=None, label=None, **style):
    """Draw frequency data as value, magnitude, dB magnitude, or phase in degrees.

    Frequency is used as supplied (e.g. Hz, GHz, or rad/sample); no conversion
    or frequency filtering is performed. 'value' requires real-valued input.
    """
    frequency, response = _xy(frequency, response)
    if representation == "value":
        if np.iscomplexobj(response):
            raise ValueError("representation='value' requires real response")
        y = response
    elif representation == "magnitude":
        y = np.abs(response)
    elif representation == "db":
        y = 20 * np.log10(np.maximum(np.abs(response), np.finfo(float).tiny))
    elif representation == "phase":
        phase = np.angle(response)
        y = np.rad2deg(np.unwrap(phase) if unwrap else phase)
    else:
        raise ValueError("representation must be 'value', 'magnitude', 'db', or 'phase'")
    return plot_time_response(frequency, y, ax=ax, label=label, **style)


def plot_sparameter(frequency, values, *, representation="db", unwrap=False,
                    ax=None, label=None, **style):
    """Plot the selected S-parameter; do not infer port, IL, RL, or impedance."""
    return plot_frequency_response(frequency, values, representation=representation,
                                   unwrap=unwrap, ax=ax, label=label, **style)


def plot_pmf(x, probability, *, ax=None, label=None, **style):
    """Plot supplied probability masses; do not normalize or calculate a CDF."""
    return plot_time_response(x, probability, ax=ax, label=label, **style)


def plot_cdf(x, cumulative_probability, *, ax=None, label=None, **style):
    """Plot supplied cumulative probabilities without reconstructing them."""
    return plot_time_response(x, cumulative_probability, ax=ax, label=label, **style)


def plot_psd(frequency, psd, *, ax=None, label=None, **style):
    """Plot supplied PSD in caller-selected frequency and PSD units."""
    return plot_time_response(frequency, psd, ax=ax, label=label, **style)


def plot_eye(time, traces, *, ax=None, **style):
    """Plot prepared eye traces, one row per trace; no waveform reconstruction."""
    time, traces = np.asarray(time), np.asarray(traces)
    if time.ndim != 1 or traces.ndim != 2 or traces.shape[1] != time.size:
        raise ValueError("traces must have shape (number of traces, len(time))")
    ax = _axes(ax)
    ax.plot(time, traces.T, **style)
    return ax


def plot_matrix(values, *, ax=None, colorbar=True, **style):
    """Plot a two-dimensional matrix; return Axes and optionally add a colorbar."""
    values = np.asarray(values)
    if values.ndim != 2:
        raise ValueError("values must be a two-dimensional matrix")
    ax = _axes(ax)
    image = ax.imshow(values, **style)
    if colorbar:
        ax.figure.colorbar(image, ax=ax)
    return ax
