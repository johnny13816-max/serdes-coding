from types import SimpleNamespace
from unittest.mock import Mock, patch

import matplotlib.pyplot as plt
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import numpy as np
import pytest

from serdes_coding.reporting.com_report_common import (
    plot_ct_pulse_and_samples, plot_discrete_sequence, plot_equalizer_coefficients,
)
from serdes_coding.utilities.link import LinkConfig, LinkSegment, SampledResponse
from serdes_coding.utilities.sparam import SparamModel
from serdes_coding.utilities.pmf import Pmf1D
from serdes_coding.utilities.psd import ContinuousPSD, SampledPSD


def test_sampled_response_on_caller_axes_does_not_show_or_close():
    fig = Figure()
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    sample = SimpleNamespace(ir=np.array([0.1, 0.8, 0.2]))
    try:
        with patch('matplotlib.pyplot.show') as show, patch('matplotlib.pyplot.close') as close:
            result = SampledResponse.plot_ir(sample, ax=ax, reference_index=1, style='stem')
            show.assert_not_called()
            close.assert_not_called()
        assert result is ax
        np.testing.assert_array_equal(ax.containers[0].markerline.get_xdata(), [-1, 0, 1])
        np.testing.assert_array_equal(sample.ir, [0.1, 0.8, 0.2])
    finally:
        plt.close(fig)


def test_overlay_accepts_existing_axes_and_preserves_sample_alignment():
    cfg = SimpleNamespace(link=SimpleNamespace(per_ui=4, fb=100e9, df=1e6))
    pulse = np.arange(20, dtype=float)
    samples = pulse[1::4]
    fig = Figure(figsize=(12, 5))
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    try:
        with patch('matplotlib.pyplot.show') as show:
            returned, path = plot_ct_pulse_and_samples(
                cfg, pulse, samples, selected_pos=1, selected_ts=9,
                root='', ax=ax, xlim_ui=(-2, 3),
            )
            show.assert_not_called()
        assert returned is ax and path == ''
        assert tuple(fig.get_size_inches()) == (12, 5)
        assert ax.get_xlim() == (-2, 3)
        np.testing.assert_allclose(ax.containers[0].markerline.get_xdata(), [-2, -1, 0, 1, 2])
        np.testing.assert_array_equal(ax.containers[0].markerline.get_ydata(), samples)
    finally:
        plt.close(fig)


@pytest.mark.parametrize('unit,scale', [('ui', 0.25), ('ns', 0.25)])
def test_sbr_reference_index_aligns_requested_sample_without_changing_response(unit, scale):
    cfg = LinkConfig.from_Nfft(fb=1e9, per_ui=4, Nfft=16)
    segment = LinkSegment(cfg)
    segment._sbr = np.arange(16, dtype=float)
    fig = Figure()
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    result = segment.plot_sbr(ax=ax, x_unit=unit, x_origin='index', reference_index=5)
    assert result is ax
    np.testing.assert_allclose(ax.lines[0].get_xdata(), (np.arange(16)-5)*scale)
    np.testing.assert_array_equal(segment.sbr, np.arange(16))
    assert ax.get_xlim() == (-5, 20)


@pytest.mark.parametrize('index', [None, -1, 16, 2.5, True])
def test_sbr_reference_index_rejects_missing_or_invalid_values(index):
    cfg = LinkConfig.from_Nfft(fb=1e9, per_ui=4, Nfft=16)
    segment = LinkSegment(cfg)
    segment._sbr = np.arange(16, dtype=float)
    fig = Figure()
    FigureCanvasAgg(fig)
    with pytest.raises(ValueError, match='reference_index'):
        segment.plot_sbr(ax=fig.subplots(), x_origin='index', reference_index=index)


@pytest.mark.parametrize('origin', ['start', 'max'])
def test_sbr_existing_origins_remain_unchanged(origin):
    cfg = LinkConfig.from_Nfft(fb=1e9, per_ui=4, Nfft=16)
    segment = LinkSegment(cfg)
    segment._sbr = np.arange(16, dtype=float)
    fig = Figure()
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    segment.plot_sbr(ax=ax, x_origin=origin)
    offset = 0 if origin == 'start' else 15
    np.testing.assert_allclose(ax.lines[0].get_xdata(), (np.arange(16)-offset)/4)


@pytest.mark.parametrize('finish', [LinkSegment._finish_plot, SparamModel._finish_frequency_plot])
def test_utility_finish_preserves_external_figure_when_saving(finish):
    fig = Mock()
    ax = SimpleNamespace(figure=fig)
    pyplot = Mock()
    owner = SimpleNamespace(_plt=lambda: pyplot)
    assert finish(owner, ax, 'result.png', show=False, created_ax=False) is ax
    fig.savefig.assert_called_once_with('result.png', bbox_inches='tight')
    pyplot.close.assert_not_called()
    pyplot.show.assert_not_called()


@pytest.mark.parametrize('finish', [LinkSegment._finish_plot, SparamModel._finish_frequency_plot])
def test_utility_finish_leaves_caller_layout_alone(finish):
    fig = Mock()
    ax = SimpleNamespace(figure=fig)
    pyplot = Mock()
    owner = SimpleNamespace(_plt=lambda: pyplot)
    finish(owner, ax, '', show=False, created_ax=False)
    fig.tight_layout.assert_not_called()
    pyplot.close.assert_not_called()
    pyplot.show.assert_not_called()


def test_eye_owned_figure_still_closes_when_show_disabled_and_saved():
    fig = Mock()
    ax = SimpleNamespace(figure=fig)
    pyplot = Mock()
    owner = SimpleNamespace(_plt=lambda: pyplot)
    LinkSegment._finish_plot(owner, ax, 'eye.png', show=False, created_ax=True)
    pyplot.close.assert_called_once_with(fig)


def test_sparam_sbr_forwards_reference_index_to_link_segment():
    segment = SimpleNamespace(plot_sbr=Mock(return_value='axes'))
    model = SimpleNamespace(_debug_LinkSegment=Mock(return_value=segment))
    assert SparamModel.plot_sbr(model, cfg=object(), x_origin='index', reference_index=7) == 'axes'
    assert segment.plot_sbr.call_args.kwargs['x_origin'] == 'index'
    assert segment.plot_sbr.call_args.kwargs['reference_index'] == 7


@pytest.mark.parametrize('kind', ['pmf', 'continuous_psd', 'sampled_psd', 'sampled_tf'])
def test_utility_plot_does_not_manage_external_figure(kind):
    fig = Figure()
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    if kind == 'pmf':
        plot = lambda: Pmf1D(1.0, 0, np.array([0.4, 0.6])).plot(ax=ax)
    elif kind == 'continuous_psd':
        plot = lambda: ContinuousPSD(np.array([0., 1., 2.]), np.ones(3)).plot(ax=ax)
    elif kind == 'sampled_psd':
        obj = SimpleNamespace(freqs=np.array([0., 1., 2.]), theta=np.array([0., 1., 2.]), psd=np.ones(3))
        plot = lambda: SampledPSD.plot(obj, ax=ax)
    else:
        obj = SimpleNamespace(theta=np.array([0., 1., 2.]), tf=np.ones(3))
        plot = lambda: SampledResponse.plot_tf(obj, ax=ax)
    with patch.object(fig, 'tight_layout') as layout, patch('matplotlib.pyplot.show') as show, patch('matplotlib.pyplot.close') as close:
        assert plot() is ax
        layout.assert_not_called()
        show.assert_not_called()
        close.assert_not_called()


@pytest.mark.parametrize('kind', ['discrete', 'coefficients'])
def test_report_sequences_can_compose_on_caller_axes(kind):
    cfg = SimpleNamespace(link=SimpleNamespace(per_ui=4, fb=100e9, df=1e6))
    fig = Figure(figsize=(11, 4))
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    with patch('matplotlib.pyplot.show') as show:
        if kind == 'discrete':
            result, path = plot_discrete_sequence(
                cfg, np.array([.2, .8, .1]), '', filename='unused.png',
                title='Samples', ylabel='V', reference_index=1, ax=ax,
            )
            np.testing.assert_array_equal(ax.containers[0].markerline.get_xdata(), [-1, 0, 1])
        else:
            result, path = plot_equalizer_coefficients(
                cfg, [('FFE', np.array([-1, 0, 1]), np.array([.1, .8, -.1]))],
                '', title='Taps', ax=ax,
            )
        show.assert_not_called()
    assert result is ax and path == ''
    assert tuple(fig.get_size_inches()) == (11, 4)
