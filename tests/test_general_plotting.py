from unittest.mock import patch
from types import SimpleNamespace

import numpy as np
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from serdes_coding.plotting import (
    plot_equalizer_taps, plot_response_and_samples, plot_time_response,
    plot_sampled_response, plot_frequency_response, plot_sparameter,
    plot_pmf, plot_cdf, plot_psd, plot_eye, plot_matrix,
)
from serdes_coding.reporting.com_report_178A import COMReport178A


def axis():
    fig = Figure()
    FigureCanvasAgg(fig)
    return fig.subplots()


def test_response_samples_default_cursor_and_no_mutation():
    response = np.array([0., 1., 0., 0., 0., -3., 0., 0., 0., 2.])
    original = response.copy()
    ax = axis()
    with patch('matplotlib.pyplot.show') as show, patch('matplotlib.pyplot.close') as close:
        assert plot_response_and_samples(response, 1, 4, ax=ax) is ax
        show.assert_not_called()
        close.assert_not_called()
    np.testing.assert_allclose(ax.lines[0].get_xdata(), (np.arange(10) - 5) / 4)
    np.testing.assert_array_equal(ax.containers[0].markerline.get_xdata(), [-1, 0, 1])
    np.testing.assert_array_equal(ax.containers[0].markerline.get_ydata(), [1, -3, 2])
    np.testing.assert_array_equal(response, original)


def test_response_accepts_supplied_samples_and_explicit_reference():
    ax = axis()
    plot_response_and_samples(np.arange(12), 1, 4, samples=[10, 20], reference_index=5, ax=ax)
    np.testing.assert_array_equal(ax.containers[0].markerline.get_xdata(), [-1, 0])
    np.testing.assert_array_equal(ax.containers[0].markerline.get_ydata(), [10, 20])
    assert len(ax.lines[0].get_xdata()) == 12


@pytest.mark.parametrize('phase,per_ui', [(-1, 4), (4, 4), (0, 0), (True, 4), (1, 2.5)])
def test_response_rejects_invalid_phase_or_per_ui(phase, per_ui):
    with pytest.raises(ValueError):
        plot_response_and_samples([1, 2, 3], phase, per_ui, ax=axis())


def test_equalizer_plots_raw_ffe_and_negative_dfe_without_mutation():
    ffe = np.array([.1, 1., -.2])
    dfe = np.array([.2, -.1])
    ax = axis()
    with patch('matplotlib.pyplot.show') as show, patch('matplotlib.pyplot.close') as close:
        assert plot_equalizer_taps(ffe, dfe, main_cursor=1, ax=ax) is ax
        show.assert_not_called()
        close.assert_not_called()
    np.testing.assert_array_equal(ax.containers[0].markerline.get_xdata(), [-1, 0, 1])
    np.testing.assert_array_equal(ax.containers[0].markerline.get_ydata(), ffe)
    np.testing.assert_array_equal(ax.containers[1].markerline.get_xdata(), [1, 2])
    np.testing.assert_array_equal(ax.containers[1].markerline.get_ydata(), [-.2, .1])
    np.testing.assert_array_equal(dfe, [.2, -.1])


@pytest.mark.parametrize('cursor', [-1, 3, 1.5, True])
def test_equalizer_rejects_invalid_main_cursor(cursor):
    with pytest.raises(ValueError, match='main_cursor'):
        plot_equalizer_taps([1, 2, 3], [], main_cursor=cursor, ax=axis())


def test_equalizer_allows_empty_dfe():
    ax = plot_equalizer_taps([1], [], main_cursor=0, ax=axis())
    assert len(ax.containers) == 1


def test_178a_report_uses_vector_plot_with_single_dfe_sign_change():
    axes = []

    def subplots(directory, filename, **kwargs):
        ax = axis()
        axes.append(ax)
        return ax.figure, ax, filename

    cfg = SimpleNamespace(dte=SimpleNamespace(
        N_max=3, d_w=1, w_lower=np.array([-1., -1., -1.]),
        w_upper=np.array([1., 1., 1.]), b_lower=np.array([-1., -1.]),
        b_upper=np.array([1., 1.]),
    ))
    report = SimpleNamespace(cfg=cfg, _subplots=subplots, _title=lambda *args: None,
                             _annotate_config=lambda ax: None, _finish=lambda *args: None)
    dte = SimpleNamespace(w_lim=np.array([.1, 1., -.2]), b_lim=np.array([.2, -.1]),
                          w=np.array([.1, 1., -.2]), b=np.array([.2, -.1]))
    outputs = COMReport178A._plot_dte_coefficients(report, dte, '')
    assert outputs['combined'] == 'equalizer_coefficients.png'
    np.testing.assert_array_equal(axes[0].containers[0].markerline.get_ydata(), dte.w_lim)
    np.testing.assert_array_equal(axes[0].containers[1].markerline.get_ydata(), [-.2, .1])
    np.testing.assert_array_equal(dte.b_lim, [.2, -.1])


@pytest.mark.parametrize('draw', [plot_time_response, plot_pmf, plot_cdf, plot_psd])
def test_general_xy_plots_preserve_full_input_and_external_figure(draw):
    ax = axis()
    x = np.array([0., 1., 2.])
    y = np.array([.1, .3, .6])
    with patch('matplotlib.pyplot.show') as show, patch('matplotlib.pyplot.close') as close:
        assert draw(x, y, ax=ax) is ax
        ax.set_xlim(.5, 1.5)
        show.assert_not_called()
        close.assert_not_called()
    np.testing.assert_array_equal(ax.lines[0].get_xdata(), x)
    np.testing.assert_array_equal(ax.lines[0].get_ydata(), y)


@pytest.mark.parametrize('draw', [plot_frequency_response, plot_sparameter])
@pytest.mark.parametrize('representation,expected', [
    ('magnitude', [1, .5]), ('db', [0, 20 * np.log10(.5)]),
    ('phase', [0, 90]),
])
def test_frequency_conversions_are_explicit(draw, representation, expected):
    ax = axis()
    f = np.array([1., 2.])
    values = np.array([1 + 0j, .5j])
    draw(f, values, representation=representation, ax=ax)
    np.testing.assert_array_equal(ax.lines[0].get_xdata(), f)
    np.testing.assert_allclose(ax.lines[0].get_ydata(), expected)
    np.testing.assert_array_equal(values, [1 + 0j, .5j])


def test_frequency_value_rejects_complex_and_invalid_mode():
    with pytest.raises(ValueError, match='real'):
        plot_frequency_response([1], [1j], representation='value', ax=axis())
    with pytest.raises(ValueError, match='representation'):
        plot_frequency_response([1], [1], representation='bad', ax=axis())


def test_general_sampled_response_line_and_stem():
    for style in ('line', 'stem'):
        ax = axis()
        plot_sampled_response([2, 3], x=[-1, 1], ax=ax, style=style)
        line = ax.lines[0] if style == 'line' else ax.containers[0].markerline
        np.testing.assert_array_equal(line.get_xdata(), [-1, 1])
        np.testing.assert_array_equal(line.get_ydata(), [2, 3])


def test_eye_and_matrix_use_supplied_data_without_reconstruction():
    ax = axis()
    traces = np.array([[0., 1., 0.], [1., 0., 1.]])
    plot_eye([-1, 0, 1], traces, ax=ax)
    assert len(ax.lines) == 2
    np.testing.assert_array_equal(ax.lines[1].get_ydata(), traces[1])
    matrix_ax = axis()
    values = np.array([[1., 2.], [3., 4.]])
    assert plot_matrix(values, ax=matrix_ax, colorbar=False) is matrix_ax
    np.testing.assert_array_equal(matrix_ax.images[0].get_array(), values)
    assert len(matrix_ax.figure.axes) == 1


@pytest.mark.parametrize('draw,args', [
    (plot_time_response, ([1, 2], [1])),
    (plot_sampled_response, ([[1, 2]],)),
    (plot_eye, ([1, 2], [[1]])),
    (plot_matrix, ([1, 2],)),
])
def test_general_plots_reject_incompatible_shapes(draw, args):
    with pytest.raises(ValueError):
        draw(*args, ax=axis())
