"""Generic tap-series rendering and FFE/DFE visualization."""

import numpy as np


def plot_tap_series(series, *, ax=None):
    """Draw (label, index, values) series exactly as supplied; return Axes."""
    if ax is None:
        import matplotlib.pyplot as plt
        _, ax = plt.subplots()
    styles = (("C0-", "C0o"), ("C1-", "C1s"), ("C2-", "C2^"))
    for i, (label, index, values) in enumerate(series):
        index = np.asarray(index)
        values = np.asarray(values, dtype=float)
        if index.ndim != 1 or values.ndim != 1 or len(index) != len(values):
            raise ValueError("tap indices and values must be one-dimensional and equal in length")
        linefmt, markerfmt = styles[i % len(styles)]
        ax.stem(index, values, linefmt=linefmt, markerfmt=markerfmt, basefmt=" ", label=label)
    return ax


def plot_equalizer_taps(ffe, dfe, *, main_cursor, ax=None, ffe_label="FFE", dfe_label="DFE (-input)"):
    """Plot FFE and negative DFE vectors; first DFE tap is at +1 UI.

    ``main_cursor`` is the zero-based index of the FFE main tap. DFE is
    always negated for display, without modifying either input. Figures are
    never shown, saved, or closed by this function.
    """
    ffe_values = np.asarray(ffe, dtype=float)
    dfe_values = np.asarray(dfe, dtype=float)
    if ffe_values.ndim != 1 or not ffe_values.size or dfe_values.ndim != 1:
        raise ValueError("ffe must be a nonempty vector and dfe must be a vector")
    if isinstance(main_cursor, (bool, np.bool_)) or not isinstance(main_cursor, (int, np.integer)) or not 0 <= main_cursor < ffe_values.size:
        raise ValueError("main_cursor must be a valid FFE array index")
    series = [(ffe_label, np.arange(ffe_values.size) - main_cursor, ffe_values)]
    if dfe_values.size:
        series.append((dfe_label, np.arange(1, dfe_values.size + 1), -dfe_values))
    ax = plot_tap_series(series, ax=ax)
    ax.axvline(0.0, color="tab:green", linestyle="--", linewidth=0.8, label="main cursor")
    ax.set_xlabel("Tap index relative to main cursor")
    ax.set_ylabel("Coefficient")
    ax.grid(True)
    ax.legend()
    return ax
