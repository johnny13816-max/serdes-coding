"""S-parameter utility types and preprocessing operations."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Optional, Union, cast

import numpy as np
import skrf as rf
from ..plotting import plot_sparameter

from .link import (
    LinkConfig,
    LinkSegment,
    SdefT,
    _differential_z0_from_s4p_z0,
    _s4p_to_sdd,
    _validate_s4p_port_order,
)

if TYPE_CHECKING:
    from matplotlib.axes import Axes


def _inverse_s4p_reader_order(
    reader_port_order: tuple[int, int, int, int],
) -> tuple[int, int, int, int]:
    """Return the writer permutation inverted from a validated reader order."""
    reader = np.asarray(_validate_s4p_port_order(reader_port_order), dtype=int)
    writer = np.empty_like(reader)
    writer[reader] = np.arange(reader.size)
    return (int(writer[0]), int(writer[1]), int(writer[2]), int(writer[3]))


@dataclass(frozen=True)
class SparamOperation:
    """One explicit, copy-returning S-parameter representation operation."""

    name: str
    parameters: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class SparamSource:
    """Provenance for the unconverted S-parameter input network."""

    source_type: Literal["s2p", "s4p", "synthetic_s4p"]
    network: 'rf.Network'
    path: str | None = None


@dataclass
class SparamProcessor:
    """
    S-parameter to SBR preprocessing and conversion flow.

    This class collects the practical issues called out by sparam_to_sbr.pdf:
    - missing DC value
    - causality check/fix
    - passivity check/fix
    - frequency grid / time-step alignment
    - frequency-domain interpolation / extrapolation
    - frequency-domain response to impulse response
    - impulse/step response to SBR

    First-version policy:
    - DC fix is implemented through SparamModel.extrapolated_to_dc().
    - Causality and passivity checks are implemented.
    - Causality and passivity fixes are intentionally explicit
      NotImplementedError methods because robust fixes require model fitting or
      minimum-phase reconstruction, not simple pointwise edits.
    """
    cfg: LinkConfig
    gamma_src: complex | np.ndarray = 0.0
    gamma_load: complex | np.ndarray = 0.0

    def check_dc(self, channel: SparamModel) -> dict[str, bool | float]:
        """
        Check whether the S-parameter model contains a DC point.

        Academic rationale:
        the DC value anchors low-frequency magnitude and phase. Missing or
        inconsistent DC can create baseline shift and non-causal-looking time
        responses after IFFT.
        """
        f0 = float(channel.freqs[0])
        return {
            "has_dc": bool(np.isclose(f0, 0.0)),
            "first_frequency": f0,
        }

    def fix_dc(self, channel: SparamModel) -> SparamModel:
        """
        Add a DC point using scikit-rf DC extrapolation.

        Academic rationale:
        DC extrapolation is a low-frequency boundary condition. It is more
        defensible than forcing zero because S-parameter phase and magnitude at
        DC determine the long-time step/SBR baseline.
        """
        return channel.extrapolated_to_dc()

    def check_passivity(self, channel: SparamModel, tol: float = 1e-6) -> dict[str, bool | float]:
        """
        Check passivity by the largest singular value of S(f).

        Academic rationale:
        for a passive network with consistent real reference impedance, the
        scattering matrix should not increase incident power. This is checked by
        max singular value <= 1.
        """
        singular_values = np.linalg.svd(channel.sdd, compute_uv=False)
        max_sigma = float(np.max(singular_values))
        return {
            "is_passive": bool(max_sigma <= 1.0 + tol),
            "max_singular_value": max_sigma,
            "tol": float(tol),
        }

    def fix_passivity(self, channel: SparamModel) -> SparamModel:
        """
        Placeholder for passivity enforcement.

        Academic rationale:
        passivity fixing should preserve a physically realizable network, which
        normally requires rational/vector fitting plus passivity enforcement.
        Pointwise clipping of S-parameters is not used here because it can break
        causality and reciprocity.
        """
        raise NotImplementedError("Passivity fixing requires a fitting-based enforcement method.")

    def check_reciprocity(self, channel: SparamModel, tol: float = 1e-6) -> dict[str, bool | float]:
        """
        Check two-port reciprocity by comparing Sdd21 and Sdd12.

        Academic rationale:
        many passive interconnect channels are reciprocal. A large mismatch
        between S21 and S12 usually indicates measurement, port-order, or data
        processing issues.
        """
        max_error = float(np.max(np.abs(channel.sdd21 - channel.sdd12)))
        return {
            "is_reciprocal": bool(max_error <= tol),
            "max_s12_s21_error": max_error,
            "tol": float(tol),
        }

    def check_frequency_grid(self, channel: SparamModel) -> dict[str, bool | float | int]:
        """
        Report frequency-grid coverage relative to cfg.

        Academic rationale:
        SBR time resolution and time-window length are set by df and fmax after
        resampling. The raw S-parameter grid must cover enough of cfg.freqs to
        build a stable in-band H(f) before scalar high-frequency extension.
        """
        f_inband = self.cfg.freqs[self.cfg.freqs <= channel.freqs[-1]]
        return {
            "channel_f_start": float(channel.freqs[0]),
            "channel_f_stop": float(channel.freqs[-1]),
            "cfg_f_nyq": float(self.cfg.f_nyq),
            "inband_points_on_cfg": int(len(f_inband)),
            "covers_cfg_nyq": bool(channel.freqs[-1] >= self.cfg.f_nyq),
        }

    def resample_for_sbr(self, channel: SparamModel) -> SparamModel:
        """
        Resample S-parameters onto the cfg frequency grid inside channel f_stop.

        Academic rationale:
        interpolation is acceptable inside measured bandwidth. High-frequency
        extrapolation is left to the scalar LinkSegment transfer-function stage,
        because extrapolating a full S-matrix while preserving passivity and
        causality is a harder physical-modeling problem.
        """
        return channel.resampled(self.cfg.freqs)

    def to_voltage_transfer(self, channel: SparamModel) -> np.ndarray:
        """
        Convert the Sdd two-port to terminated voltage transfer H21(f).

        Academic rationale:
        S-parameters describe traveling-wave ratios. SBR generation needs the
        scalar voltage transfer function seen by the source/load terminations.
        """
        return channel.voltage_transfer_function(
            gamma_src=self.gamma_src,
            gamma_load=self.gamma_load,
        )

    def frequency_to_segment(self, channel: SparamModel, dc_fix: bool = True) -> LinkSegment:
        """
        Convert S-parameters to a scalar LinkSegment.

        Flow:
        1. optionally add DC
        2. resample S-parameters inside measured bandwidth
        3. compute H21(f)
        4. use LinkSegment.from_tf() for scalar extension and IFFT-ready data
        """
        working = self.fix_dc(channel) if dc_fix and not self.check_dc(channel)["has_dc"] else channel
        working = self.resample_for_sbr(working)
        H21 = self.to_voltage_transfer(working)
        return LinkSegment.from_tf(working.freqs, H21, self.cfg)

    def check_causality(self, channel: SparamModel, dc_fix: bool = True) -> dict[str, bool | float | int]:
        """
        Check time-domain warning metrics after S-parameter to H21 conversion.

        Academic rationale:
        causality violations often appear as impulse-response energy wrapped to
        the end of the FFT time window or as delay inconsistent with phase
        slope. This method reports LinkSegment's time-axis diagnostics.
        """
        segment = self.frequency_to_segment(channel, dc_fix=dc_fix)
        return segment.debug_time_axis()

    def fix_causality(self, channel: SparamModel) -> SparamModel:
        """
        Placeholder for causality repair.

        Academic rationale:
        causality repair should modify phase/magnitude consistently. Common
        approaches include rational fitting or minimum-phase reconstruction from
        a physically meaningful magnitude response.
        """
        raise NotImplementedError("Causality fixing requires a model- or phase-reconstruction method.")

    def to_sbr(self, channel: SparamModel, dc_fix: bool = True) -> np.ndarray:
        """
        Convert an S-parameter channel to SBR.

        Academic rationale:
        SBR is the one-UI difference of the step response after the scalar
        H21(f) has been converted to the project's continuous-time FFT grid.
        """
        return self.frequency_to_segment(channel, dc_fix=dc_fix).sbr

class SparamModel:
    """
    Generic scikit-rf Network wrapper for two-port differential or four-port
    single-ended S-parameter data.

    Class boundary
    --------------
    SparamModel preserves the current representation until an explicit
    conversion method is called. It owns:
    - array / Touchstone / rf.Network ingestion
    - input validation contract for frequency axes, Sdd, S4P, and port order
    - explicit single-ended S4P to differential-mode Sdd conversion
    - generic Sdd two-port cascade operations through scikit-rf
    - conversion from Sdd to terminated voltage transfer H21(f), then LinkSegment

    Domain wrapper contract
    -----------------------
    This class is intentionally more constrained than a raw skrf.Network. A
    raw Network is a flexible numerical container; SparamModel is the project's
    standardized S-parameter preprocessing boundary.

    The object guarantees:
    - self.network stores either an Sdd two-port or a single-ended S4P, named by
      ``representation``.
    - S4P port ordering is metadata until ``port_reordered()`` or
      ``s4p_to_s2p()`` is called.
    - After S4P-to-Sdd conversion, z0 means differential reference impedance.
      A single-ended R0=50 ohm input should therefore become z0=100 ohm.
    - Public transformation methods do not mutate the original object, so raw
      measurement data and intermediate processing stages can be compared.
    - Resampling is S-matrix-domain interpolation within the measured frequency
      span. High-frequency extrapolation is intentionally handled later by the
      scalar LinkSegment transfer-function path, not here.

    The raw skrf.Network is still exposed as self.network for advanced
    inspection, but normal project code should prefer the SparamModel methods so
    the above contract remains visible and consistent.

    Public mutation policy
    ----------------------
    Public transformation methods return a modified copy and leave self
    unchanged:
    - cascade()
    - renormalized()
    - resampled()
    - extrapolated_to_dc()
    - limited_to_frequency()

    There is no public in-place transformation API. Methods that wrap in-place
    scikit-rf operations apply them to copied Networks before returning a new
    SparamModel.

    It should not own IEEE COM primitive model construction such as shunt
    capacitance, package transmission line, Tx package, Rx package builders, or
    IEEE COM-specific cascade formulas and primitive model builders belong in
    com_model_93A.py or com_model_178A.py, not in this generic container.

    Internal storage
    ----------------
    S-parameters are stored as an rf.Network with either shape (N, 2, 2) for
    differential Sdd or shape (N, 4, 4) for single-ended S4P.

    The stored Sdd matrix uses the COM-style two-port order:
        [[Sdd11, Sdd12],
         [Sdd21, Sdd22]]

    For S4P conversion, the default port order is:
        (tx_p, tx_n, rx_p, rx_n) = (0, 1, 2, 3)
    using Python zero-based indices.

    Public port-order convention
    ----------------------------
    SparamModel intentionally exposes only the 4-port single-ended S4P order:
        port_order = (tx_p, tx_n, rx_p, rx_n)

    The internal Sdd port order is fixed. Four-port models retain the declared
    physical-port mapping until explicitly converted.
    """

    def __init__(
        self,
        network: 'rf.Network',
        source_type: Literal["s2p", "s4p", "synthetic_s4p"],
        port_order: tuple[int, int, int, int] | None = None,
        *,
        representation: Literal["s2p", "s4p"] | None = None,
        source: SparamSource | None = None,
        history: tuple[SparamOperation, ...] = (),
    ):
        if representation is None:
            representation = self._representation_from_network(network)
        self.network: rf.Network = self.validate_network(network, representation)
        self.representation = representation
        self.source_type = source_type
        self.port_order = (
            _validate_s4p_port_order(port_order)
            if port_order is not None else None
        )
        self.source = source or SparamSource(source_type, network.copy())
        self.history = tuple(history)

    @staticmethod
    def _representation_from_network(network: 'rf.Network') -> Literal["s2p", "s4p"]:
        shape = np.asarray(network.s).shape[1:]
        if shape == (2, 2):
            return "s2p"
        if shape == (4, 4):
            return "s4p"
        raise ValueError("Only differential two-port and single-ended four-port networks are supported.")

    def _spawn(
        self,
        network: 'rf.Network',
        *,
        representation: Literal["s2p", "s4p"] | None = None,
        operation: SparamOperation,
        port_order: tuple[int, int, int, int] | None = None,
        source_type: Literal["s2p", "s4p", "synthetic_s4p"] | None = None,
    ) -> 'SparamModel':
        """Build a same-class derived view while preserving input provenance."""
        resolved_representation = representation or self._representation_from_network(network)
        resolved_port_order = self.port_order if port_order is None else port_order
        if resolved_representation == "s2p":
            resolved_port_order = None
        return type(self)(
            network,
            source_type=source_type or self.source_type,
            port_order=resolved_port_order,
            representation=resolved_representation,
            source=self.source,
            history=(*self.history, operation),
        )

    # -------------------
    # constructors
    # -------------------
    @staticmethod
    def _network_from_smatrix(
        freqs: np.ndarray,
        smatrix: np.ndarray,
        z0: Union[float, np.ndarray] = 100.0,
    ) -> 'rf.Network':
        frequency = rf.Frequency.from_f(freqs, unit="Hz")
        return rf.Network(frequency=frequency, s=smatrix, z0=z0)

    @classmethod
    def from_sdd_array(
        cls,
        freqs: np.ndarray,
        sdd: np.ndarray,
        z0: Union[float, np.ndarray] = 100.0,
    ) -> 'SparamModel':
        """
        Build from a differential-mode 2-port Sdd array.

        Input contract:
        - freqs: 1D, finite, strictly increasing frequency axis in Hz
        - sdd: complex array with shape (len(freqs), 2, 2)
        - z0: reference impedance assigned to the internal rf.Network
        """
        freqs = LinkConfig.validate_freqs(freqs)
        sdd = cls.validate_sdd(sdd, freqs)
        network = cls._network_from_smatrix(freqs, sdd, z0=z0)
        return cls(network, source_type="s2p", representation="s2p")

    @classmethod
    def from_s4p_array(
        cls,
        freqs: np.ndarray,
        s4p: np.ndarray,
        port_order: tuple[int, int, int, int] = (0, 1, 2, 3),
        z0: Union[float, np.ndarray] = 50.0,
    ) -> 'SparamModel':
        """
        Build from a single-ended 4-port S-parameter array.

        Input contract:
        - freqs: 1D, finite, strictly increasing frequency axis in Hz
        - s4p: complex array with shape (len(freqs), 4, 4)
        - port_order: old zero-based S4P ports in desired order
          (tx_p, tx_n, rx_p, rx_n)
        - z0: single-ended reference impedance of the four physical ports
        """
        freqs = LinkConfig.validate_freqs(freqs)
        port_order = _validate_s4p_port_order(port_order)
        s4p = np.asarray(s4p, dtype=complex)
        if s4p.shape != (len(freqs), 4, 4) or not np.all(np.isfinite(s4p)):
            raise ValueError("s4p must be finite with shape (len(freqs), 4, 4).")
        network = cls._network_from_smatrix(freqs, s4p, z0=z0)
        return cls(
            network,
            source_type="s4p",
            representation="s4p",
            port_order=port_order,
        )

    @classmethod
    def from_network(
        cls,
        network: 'rf.Network',
        representation: Literal["auto", "s2p", "s4p"] = "auto",
        port_order: tuple[int, int, int, int] | None = None,
    ) -> 'SparamModel':
        """Preserve an existing two- or four-port Network as its own representation."""
        if not isinstance(network, rf.Network):
            raise TypeError("network must be an skrf.Network.")
        inferred = cls._representation_from_network(network)
        if representation == "auto":
            representation = inferred
        if representation not in {"s2p", "s4p"} or representation != inferred:
            raise ValueError(
                f"representation={representation!r} does not match network shape {network.s.shape[1:]}."
            )
        if representation == "s4p":
            port_order = _validate_s4p_port_order(port_order or (0, 1, 2, 3))
        elif port_order is not None:
            raise ValueError("port_order applies only to a four-port representation.")
        source_type: Literal["s2p", "s4p"] = representation
        return cls(
            network.copy(),
            source_type=source_type,
            representation=representation,
            port_order=port_order,
        )

    @classmethod
    def from_touchstone(
        cls,
        path: str | Path,
        representation: Literal["auto", "s2p", "s4p"] = "auto",
        port_order: tuple[int, int, int, int] | None = None,
    ) -> 'SparamModel':
        """Read Touchstone without implicit conversion, limiting, or renormalization."""
        resolved = str(Path(path).expanduser().resolve())
        model = cls.from_network(
            rf.Network(resolved),
            representation=representation,
            port_order=port_order,
        )
        model.source = SparamSource(model.source_type, model.network.copy(), resolved)
        return model

    # --------------------
    # validation methods
    # --------------------
    @staticmethod
    def _limited_network(network: 'rf.Network', frequency_limit_Hz: float) -> 'rf.Network':
        """Return a network limited with COM reference ``flim`` endpoint semantics."""
        limit = float(frequency_limit_Hz)
        if not np.isfinite(limit) or limit <= 0.0:
            raise ValueError("frequency_limit_Hz must be finite and positive.")
        freqs = np.asarray(network.f, dtype=float)
        indices = np.flatnonzero(freqs >= limit)
        end = len(freqs) if len(indices) == 0 else int(indices[0]) + 1
        if end < 2:
            raise ValueError(
                "frequency_limit_Hz must retain at least two measured frequency points."
            )
        return rf.Network(
            frequency=rf.Frequency.from_f(freqs[:end], unit="Hz"),
            s=np.asarray(network.s)[:end],
            z0=np.asarray(network.z0)[:end],
        )

    @staticmethod
    def validate_sdd(sdd: np.ndarray, freqs: np.ndarray) -> np.ndarray:
        sdd = np.asarray(sdd, dtype=complex)

        if sdd.shape != (len(freqs), 2, 2):
            raise ValueError("sdd must have shape (len(freqs), 2, 2).")

        if not np.all(np.isfinite(sdd)):
            raise ValueError("sdd contains non-finite values.")

        return sdd

    @staticmethod
    def validate_network(
        network: 'rf.Network',
        representation: Literal["s2p", "s4p"] | None = None,
    ) -> 'rf.Network':

        if not isinstance(network, rf.Network):
            raise TypeError("network must be an skrf.Network.")

        smatrix = np.asarray(network.s, dtype=complex)
        expected = (2, 2) if representation == "s2p" else (4, 4) if representation == "s4p" else None
        if smatrix.ndim != 3 or smatrix.shape[1:] not in {(2, 2), (4, 4)}:
            raise ValueError("SparamModel.network must store an (N,2,2) or (N,4,4) S-matrix.")
        if expected is not None and smatrix.shape[1:] != expected:
            raise ValueError(f"{representation} representation requires S-matrix shape (N,{expected[0]},{expected[1]}).")
        if not np.all(np.isfinite(smatrix)):
            raise ValueError("S-parameter matrix contains non-finite values.")

        freqs = np.asarray(network.f, dtype=float)
        LinkConfig.validate_freqs(freqs)
        if smatrix.shape[1:] == (2, 2):
            SparamModel.validate_sdd(smatrix, freqs)

        return network

    def validate_compatible_sparam(self, other: 'SparamModel') -> None:
        if not isinstance(other, SparamModel):
            raise TypeError("other must be an SparamModel.")

        if self.representation != "s2p" or other.representation != "s2p":
            raise ValueError("Both SparamModel objects must contain 2-port Sdd networks.")

        if self.sdd.shape[0] != other.sdd.shape[0]:
            raise ValueError("Cannot cascade SparamModel objects with different frequency counts.")

        if not np.allclose(self.freqs, other.freqs):
            raise ValueError("Cannot cascade SparamModel objects with different frequency grids.")

        if not np.allclose(self.network.z0, other.network.z0):
            raise ValueError("Cannot cascade SparamModel objects with different z0.")

    def validate_resample_freqs(self, freqs: np.ndarray) -> np.ndarray:
        freqs = LinkConfig.validate_freqs(freqs)

        if freqs[-1] < self.freqs[0]:
            raise ValueError("resample() target grid is entirely below the measured frequency span.")

        return freqs

    # -------------------
    # proxy
    # -------------------
    @property
    def freqs(self) -> np.ndarray:
        return self.network.f

    @property
    def nports(self) -> int:
        return int(self.network.nports)

    @property
    def s(self) -> np.ndarray:
        return self.network.s

    @property
    def z0(self) -> np.ndarray:
        return self.network.z0

    @property
    def sdd(self) -> np.ndarray:
        if self.representation != "s2p":
            raise ValueError("sdd is available only for an s2p representation; call s4p_to_s2p() first.")
        return self.network.s

    @property
    def sdd11(self) -> np.ndarray:
        return self.sdd[:, 0, 0]

    @property
    def sdd12(self) -> np.ndarray:
        return self.sdd[:, 0, 1]

    @property
    def sdd21(self) -> np.ndarray:
        return self.sdd[:, 1, 0]

    @property
    def sdd22(self) -> np.ndarray:
        return self.sdd[:, 1, 1]

    # -------------------
    # public methods
    # -------------------
    # ---- SerDes-oriented plot helpers ----
    @staticmethod
    def _plt() -> Any:
        import matplotlib.pyplot as plt
        return plt

    @staticmethod
    def _magnitude_db(response: np.ndarray) -> np.ndarray:
        return 20 * np.log10(np.maximum(np.abs(response), np.finfo(float).tiny))

    def _finish_frequency_plot(self, ax: Any, save_path: str, show: bool = True, *, created_ax: bool = True) -> Any:
        plt = self._plt()
        fig = ax.figure
        if created_ax or save_path:
            fig.tight_layout()
        if save_path:
            fig.savefig(save_path, bbox_inches="tight")
            if created_ax:
                plt.close(fig)
        elif show:
            fig.canvas.draw_idle()
            plt.show()
        return ax

    def _apply_frequency_plot_style(
        self,
        ax: Any,
        xlim: Optional[tuple[float, float]] = None,
        x_scale: Optional[float] = None,
        y_values: Optional[np.ndarray] = None,
        y_mask: Optional[np.ndarray] = None,
        auto_ylim: bool = True,
        ylim_pad_ratio: float = 0.05,
        auto_ylim_floor: Optional[float] = -300.0,
    ) -> Any:
        """
        Apply SparamModel's default frequency-plot convention.

        Parameters
        ----------
        ax:
            Matplotlib Axes to update.
        xlim:
            Optional frequency limits in Hz.
        x_scale:
            Multiplier from Hz to the plot x-axis unit. If None, infer the
            scale from the scikit-rf Network frequency object.
        y_values:
            Optional plotted y-values in dB or degrees used for automatic y-limit.
            Shape can be (N,) or (K, N).
        y_mask:
            Frequency mask corresponding to the displayed x-range.
        auto_ylim:
            If True, set y-limits from y_values inside y_mask.
        ylim_pad_ratio:
            Fractional y-span padding used when auto_ylim is True.
        auto_ylim_floor:
            Optional lower display floor for automatic y-limit calculation.
            Values below this floor are treated as numerical floor artifacts
            such as ideal zeros, but the plotted data itself is not clipped.
        """
        if ax is None:
            ax = self._plt().gca()

        ax.grid(True)
        if xlim is None:
            lo_hz = float(self.freqs[0])
            hi_hz = float(self.freqs[-1])
        else:
            if len(xlim) != 2:
                raise ValueError("xlim must contain two values: (start_hz, stop_hz).")
            lo_hz = float(xlim[0])
            hi_hz = float(xlim[1])
            if not np.isfinite(lo_hz) or not np.isfinite(hi_hz) or lo_hz >= hi_hz:
                raise ValueError("xlim must be finite and strictly increasing.")

        if x_scale is None:
            f_scaled = np.asarray(self.network.frequency.f_scaled, dtype=float)
            valid = np.abs(self.freqs) > 0.0
            x_scale = float(np.median(f_scaled[valid] / self.freqs[valid])) if np.any(valid) else 1.0

        if xlim is not None:
            ax.set_xlim(lo_hz * x_scale, hi_hz * x_scale)

        if y_mask is None:
            y_mask = (self.freqs >= lo_hz) & (self.freqs <= hi_hz)
        if auto_ylim and y_values is not None:
            y_arr = np.asarray(y_values, dtype=float)
            if y_arr.ndim == 1:
                visible = y_arr[y_mask]
            elif y_arr.ndim == 2:
                visible = y_arr[:, y_mask].ravel()
            else:
                raise ValueError("y_values must be 1D or 2D.")

            visible = visible[np.isfinite(visible)]
            if auto_ylim_floor is not None:
                above_floor = visible[visible > float(auto_ylim_floor)]
                if above_floor.size > 0:
                    visible = above_floor
            if visible.size > 0:
                y_min = float(np.min(visible))
                y_max = float(np.max(visible))
                if np.isclose(y_min, y_max):
                    pad = max(1.0, abs(y_min) * ylim_pad_ratio)
                else:
                    pad = (y_max - y_min) * float(ylim_pad_ratio)
                ax.set_ylim(y_min - pad, y_max + pad)

        return ax

    def plot_IL(
        self,
        ax: Any = None,
        logx: bool = False,
        xlim: Optional[tuple[float, float]] = None,
        save_path: str = "",
        label: str | None = None,
        auto_ylim: bool = True,
        annotate_f: Optional[float] = None,
        annotate_label: str = "IL",
        **kwargs: Any,
    ) -> Any:
        """
        Plot differential insertion loss IL = Sdd21 in dB.

        SparamModel stores a two-port Sdd network, so the SerDes through path is
        fixed as port[0] -> port[1]. This method intentionally does not expose
        arbitrary S-parameter indices.

        Parameters
        ----------
        ax:
            Optional matplotlib axes.
        logx:
            Whether to use a logarithmic frequency axis.
        xlim:
            Optional frequency limits in Hz.
        save_path:
            Optional output path. Save the figure; close it only if created here.
        label:
            Optional curve label. Useful when overlaying multiple channels.
        auto_ylim:
            If True, set y-limits from the plotted frequency range.
        annotate_f:
            Optional frequency in Hz to annotate, e.g. fb for IL at baud rate.
        annotate_label:
            Label prefix for the annotation text.
        **kwargs:
            Additional keyword arguments passed to matplotlib ``plot``.
        """
        created_ax = ax is None
        if created_ax:
            _, ax = self._plt().subplots()
        il_db = self._magnitude_db(self.sdd21)
        plot_sparameter(self.freqs / 1e9, il_db, representation="value", ax=ax, label=label or "Sdd21", **kwargs)
        if logx:
            ax.set_xscale("log")
        ax.set_xlabel("Frequency (GHz)")
        ax.set_ylabel("IL, Sdd21 (dB)")
        ax.set_title("Insertion Loss")
        ax.legend()
        self._apply_frequency_plot_style(ax, xlim=xlim, x_scale=1e-9, y_values=il_db, auto_ylim=auto_ylim)
        if annotate_f is not None:
            self.annotate_IL(ax, annotate_f, label=annotate_label)
        return self._finish_frequency_plot(ax, save_path, show=created_ax, created_ax=created_ax)

    def annotate_IL(self, ax: Any, f: float, label: str = "IL") -> Any:
        """Annotate insertion loss Sdd21 at a specific frequency."""
        f_hz = float(f)
        if not np.isfinite(f_hz):
            raise ValueError("f must be finite.")
        if f_hz < self.freqs[0] or f_hz > self.freqs[-1]:
            raise ValueError("f must be within self.freqs.")

        il_db = self._magnitude_db(self.sdd21)
        il_at_f = float(np.interp(f_hz, self.freqs, il_db))
        f_ghz = f_hz / 1e9
        ax.axvline(f_ghz, linestyle="--", color="tab:red", linewidth=1.0)
        y_min, y_max = ax.get_ylim()
        y_text = min(max(il_at_f, y_min), y_max)
        x_min, x_max = ax.get_xlim()
        x_mid = np.sqrt(x_min * x_max) if ax.get_xscale() == "log" and x_min > 0.0 else 0.5 * (x_min + x_max)
        place_left = f_ghz >= x_mid
        ax.annotate(
            f"{label}@{f_ghz:.3f} GHz = {il_at_f:.2f} dB",
            xy=(f_ghz, y_text),
            xytext=(-8, 8) if place_left else (8, 8),
            textcoords="offset points",
            ha="right" if place_left else "left",
            fontsize=8,
            color="tab:red",
            bbox={"boxstyle": "round,pad=0.2", "fc": "white", "ec": "tab:red", "alpha": 0.9},
            arrowprops={"arrowstyle": "->", "color": "tab:red", "linewidth": 0.8},
        )
        return ax

    def annotate_f(self, ax: Any, f: float, label: str = "Sdd21") -> Any:
        """
        Annotate through-path Sdd21 relative gain at a specific frequency.

        Parameters
        ----------
        ax:
            Matplotlib Axes containing a SparamModel frequency plot.
        f:
            Frequency in Hz to annotate.
        label:
            Label prefix for the annotation text.
        """
        f_hz = float(f)
        if not np.isfinite(f_hz):
            raise ValueError("f must be finite.")
        if f_hz < self.freqs[0] or f_hz > self.freqs[-1]:
            raise ValueError("f must be within self.freqs.")

        mag_db = self._magnitude_db(self.sdd21)
        rel_db = mag_db - mag_db[0]
        mag_at_f = float(np.interp(f_hz, self.freqs, mag_db))
        rel_at_f = float(np.interp(f_hz, self.freqs, rel_db))
        f_ghz = f_hz / 1e9

        y_min, y_max = ax.get_ylim()
        ax.axvline(f_ghz, linestyle="--", color="tab:red", linewidth=1.0)
        ax.plot(f_ghz, mag_at_f, marker="o", color="tab:red", markersize=4)
        ax.annotate(
            f"{label}@{f_ghz:.3f} GHz = {rel_at_f:.1f} dB",
            xy=(f_ghz, mag_at_f),
            xytext=(6, 8),
            textcoords="offset points",
            fontsize=8,
            color="tab:red",
            bbox={"boxstyle": "round,pad=0.2", "fc": "white", "ec": "tab:red", "alpha": 0.85},
        )
        ax.set_ylim(y_min, y_max)
        return ax

    def frequency_at_sdd21_gain(self, gain_db: float = -3.0) -> Optional[float]:
        """
        Return first frequency where Sdd21 drops to a relative gain target.

        Parameters
        ----------
        gain_db:
            Relative gain in dB with respect to Sdd21 at DC.
        """
        rel_db = self._magnitude_db(self.sdd21) - self._magnitude_db(self.sdd21)[0]
        target = float(gain_db)
        crossing = np.where(rel_db <= target)[0]
        if len(crossing) == 0:
            return None
        idx = int(crossing[0])
        if idx == 0:
            return float(self.freqs[0])
        x0, x1 = float(self.freqs[idx - 1]), float(self.freqs[idx])
        y0, y1 = float(rel_db[idx - 1]), float(rel_db[idx])
        if np.isclose(y0, y1):
            return x1
        return float(x0 + (target - y0) * (x1 - x0) / (y1 - y0))

    def plot_RL(
        self,
        port: Literal["input", "output", "both"] = "both",
        ax: Any = None,
        logx: bool = False,
        xlim: Optional[tuple[float, float]] = None,
        save_path: str = "",
        label: str | None = None,
        auto_ylim: bool = True,
        **kwargs: Any,
    ) -> Any:
        """
        Plot differential return loss RL in dB.

        RL is interpreted from the Sdd two-port reference planes:
        - port="input": Sdd11
        - port="output": Sdd22
        - port="both": Sdd11 and Sdd22

        Parameters
        ----------
        port:
            Which differential port reflection to plot.
        ax:
            Optional matplotlib axes.
        logx:
            Whether to use a logarithmic frequency axis.
        xlim:
            Optional frequency limits in Hz.
        save_path:
            Optional output path. Save the figure; close it only if created here.
        label:
            Optional label prefix. Useful when overlaying multiple channels.
        auto_ylim:
            If True, set y-limits from the plotted frequency range.
        **kwargs:
            Additional keyword arguments passed to matplotlib ``plot``.
        """
        created_ax = ax is None
        if created_ax:
            _, ax = self._plt().subplots()
        prefix = "" if label is None else f"{label} "
        plotted: list[np.ndarray] = []
        if port == "input":
            y = self._magnitude_db(self.sdd11)
            plotted.append(y)
            plot_sparameter(self.freqs / 1e9, y, representation="value", ax=ax, label=f"{prefix}Sdd11", **kwargs)
        elif port == "output":
            y = self._magnitude_db(self.sdd22)
            plotted.append(y)
            plot_sparameter(self.freqs / 1e9, y, representation="value", ax=ax, label=f"{prefix}Sdd22", **kwargs)
        elif port == "both":
            y11 = self._magnitude_db(self.sdd11)
            y22 = self._magnitude_db(self.sdd22)
            plotted.extend([y11, y22])
            plot_sparameter(self.freqs / 1e9, y11, representation="value", ax=ax, label=f"{prefix}Sdd11", **kwargs)
            plot_sparameter(self.freqs / 1e9, y22, representation="value", ax=ax, label=f"{prefix}Sdd22", **kwargs)
        else:
            raise ValueError('port must be "input", "output", or "both".')
        if logx:
            ax.set_xscale("log")
        ax.set_xlabel("Frequency (GHz)")
        ax.set_ylabel("RL (dB)")
        ax.set_title("Return Loss")
        ax.legend()
        y_values = np.vstack(plotted) if plotted else None
        self._apply_frequency_plot_style(ax, xlim=xlim, x_scale=1e-9, y_values=y_values, auto_ylim=auto_ylim)
        return self._finish_frequency_plot(ax, save_path, show=created_ax, created_ax=created_ax)

    def plot_phase(
        self,
        ax: Any = None,
        logx: bool = False,
        unwrap: bool = True,
        xlim: Optional[tuple[float, float]] = None,
        save_path: str = "",
        label: str | None = None,
        auto_ylim: bool = True,
        **kwargs: Any,
    ) -> Any:
        """
        Plot through-path phase of Sdd21 in degrees.

        Parameters
        ----------
        ax:
            Optional matplotlib axes.
        logx:
            Whether to use a logarithmic frequency axis.
        unwrap:
            If True, unwrap phase before plotting. This is the SerDes default
            because through-channel phase continuity is usually the useful view.
        xlim:
            Optional frequency limits in Hz.
        save_path:
            Optional output path. Save the figure; close it only if created here.
        label:
            Optional curve label. Useful when overlaying multiple channels.
        auto_ylim:
            If True, set y-limits from the plotted frequency range.
        **kwargs:
            Additional keyword arguments passed to matplotlib ``plot``.
        """
        created_ax = ax is None
        if created_ax:
            _, ax = self._plt().subplots()
        phase = np.angle(self.sdd21)
        if unwrap:
            phase = np.unwrap(phase)
        phase_deg = np.rad2deg(phase)
        plot_sparameter(self.freqs / 1e9, phase_deg, representation="value", ax=ax, label=label or "Sdd21 phase", **kwargs)
        if logx:
            ax.set_xscale("log")
        ax.set_xlabel("Frequency (GHz)")
        ax.set_ylabel("Phase (deg)")
        ax.set_title("Sdd21 Phase")
        ax.legend()
        self._apply_frequency_plot_style(ax, xlim=xlim, x_scale=1e-9, y_values=phase_deg, auto_ylim=auto_ylim)
        return self._finish_frequency_plot(ax, save_path, show=created_ax, created_ax=created_ax)

    def plot_sdd(
        self,
        ax: Any = None,
        logx: bool = False,
        xlim: Optional[tuple[float, float]] = None,
        save_path: str = "",
        auto_ylim: bool = True,
    ) -> Any:
        """
        Plot Sdd11, Sdd12, Sdd21, and Sdd22 magnitude in dB on one figure.

        Parameters
        ----------
        ax:
            Optional matplotlib axes. If provided, draw on this axes and leave
            display and close behavior to the caller.
        logx:
            Whether to use a logarithmic frequency axis.
        xlim:
            Optional frequency limits in Hz.
        save_path:
            Optional output path. Save the figure; close it only if created here.
            Without a path, show only when this method created the figure.
        auto_ylim:
            If True, set y-limits from the plotted frequency range.
        """
        created_ax = ax is None
        if created_ax:
            _, ax = self._plt().subplots()
        y_values = np.vstack([
            self._magnitude_db(self.sdd11),
            self._magnitude_db(self.sdd12),
            self._magnitude_db(self.sdd21),
            self._magnitude_db(self.sdd22),
        ])
        for y, label in zip(y_values, ("Sdd11", "Sdd12", "Sdd21", "Sdd22")):
            plot_sparameter(self.freqs / 1e9, y, representation="value", ax=ax, label=label)
        if logx:
            ax.set_xscale("log")
        ax.set_xlabel("Frequency (GHz)")
        ax.set_ylabel("Magnitude (dB)")
        ax.set_title("Sdd Parameters")
        ax.legend()
        self._apply_frequency_plot_style(ax, xlim=xlim, x_scale=1e-9, y_values=y_values, auto_ylim=auto_ylim)
        return self._finish_frequency_plot(ax, save_path, show=created_ax, created_ax=created_ax)

    def plot_smith(
        self,
        port: Literal["input", "output"] = "input",
        ax: Any = None,
        chart_type: str = "z",
        draw_labels: bool = False,
        label_axes: bool = False,
        **kwargs: Any,
    ) -> Any:
        """
        Plot input or output differential return term on a Smith chart.

        Parameters
        ----------
        port:
            "input" plots Sdd11; "output" plots Sdd22.
        ax:
            Optional matplotlib axes.
        chart_type:
            Smith chart type passed to scikit-rf, usually "z" or "y".
        draw_labels:
            Whether to draw Smith chart labels.
        label_axes:
            Whether to label axes.
        **kwargs:
            Additional keyword arguments passed to scikit-rf.
        """
        if port == "input":
            m, n = 0, 0
        elif port == "output":
            m, n = 1, 1
        else:
            raise ValueError('port must be "input" or "output".')

        plot_ax = self.network.plot_s_smith(
            m=m,
            n=n,
            ax=ax,
            show_legend=True,
            chart_type=chart_type,
            draw_labels=draw_labels,
            label_axes=label_axes,
            **kwargs,
        )
        plot_ax.grid(True)
        return plot_ax

    def plot_all(self, *args: Any, **kwargs: Any) -> Any:
        """
        Plot scikit-rf's default S-parameter summary view.

        This delegates to Network.plot_it_all(), which draws dB, phase, Smith,
        and complex plots in subplots.
        """
        result = self.network.plot_it_all(*args, **kwargs)
        for ax in self._plt().gcf().axes:
            ax.grid(True)
        return result

    def _debug_scalar_tf(
        self,
        response: Literal["sdd11", "sdd12", "sdd21", "sdd22", "h21"] = "sdd21",
        gamma_src: Union[float, complex, np.ndarray] = 0.0,
        gamma_load: Union[float, complex, np.ndarray] = 0.0,
    ) -> np.ndarray:
        """
        Select a scalar frequency response from the Sdd model for debug plots.

        Parameters
        ----------
        response:
            Which scalar response to inspect. "h21" uses the terminated voltage
            transfer formula; with matched terminations it is equal to Sdd21.
        gamma_src:
            Source reflection coefficient used only when response="h21".
        gamma_load:
            Load reflection coefficient used only when response="h21".
        """
        if response == "sdd11":
            return self.sdd11
        if response == "sdd12":
            return self.sdd12
        if response == "sdd21":
            return self.sdd21
        if response == "sdd22":
            return self.sdd22
        if response == "h21":
            return self.voltage_transfer_function(gamma_src=gamma_src, gamma_load=gamma_load)
        raise ValueError('response must be "sdd11", "sdd12", "sdd21", "sdd22", or "h21".')

    def _debug_LinkSegment(
        self,
        cfg: 'LinkConfig',
        response: Literal["sdd11", "sdd12", "sdd21", "sdd22", "h21"] = "sdd21",
        gamma_src: Union[float, complex, np.ndarray] = 0.0,
        gamma_load: Union[float, complex, np.ndarray] = 0.0,
        dc: Literal["hold", "skrf", "error"] = "hold",
    ) -> 'LinkSegment':
        """
        Convert a selected S-domain scalar response into a LinkSegment for debug.

        This is intentionally a quick diagnostic path, not the formal COM
        channel conversion. It helps inspect whether an Sdd block has suspicious
        time-domain behavior before it is used in a full COM path.

        Parameters
        ----------
        cfg:
            LinkConfig defining the debug FFT/time grid.
        response:
            Scalar response selected from this Sdd model.
        gamma_src:
            Source reflection coefficient used only when response="h21".
        gamma_load:
            Load reflection coefficient used only when response="h21".
        dc:
            Missing-DC debug assumption. "hold" prepends H(0)=H(f_min), "skrf"
            uses SparamModel.extrapolated_to_dc(), and "error" raises if DC is
            absent.
        """
        if np.isclose(self.freqs[0], 0.0):
            freqs = self.freqs
            H = self._debug_scalar_tf(response, gamma_src=gamma_src, gamma_load=gamma_load)
            linksegment_dc: Literal["error", "hold"] = "error"
        elif dc == "hold":
            freqs = self.freqs
            H = self._debug_scalar_tf(response, gamma_src=gamma_src, gamma_load=gamma_load)
            linksegment_dc = "hold"
        elif dc == "skrf":
            model = self.extrapolated_to_dc()
            freqs = model.freqs
            H = model._debug_scalar_tf(response, gamma_src=gamma_src, gamma_load=gamma_load)
            linksegment_dc = "error"
        elif dc == "error":
            raise ValueError("SparamModel debug time plot requires DC; use dc='hold' or dc='skrf'.")
        else:
            raise ValueError('dc must be "hold", "skrf", or "error".')

        return LinkSegment.from_tf(freqs, H, cfg, dc=linksegment_dc)

    def plot_ir(
        self,
        cfg: 'LinkConfig',
        response: Literal["sdd11", "sdd12", "sdd21", "sdd22", "h21"] = "sdd21",
        ax: Optional[Axes] = None,
        save_path: str = "",
        x_unit: Literal["ui", "ns"] = "ui",
        x_origin: Literal["start", "max"] = "max",
        xlim_ui: Optional[tuple[float, float]] = None,
        gamma_src: Union[float, complex, np.ndarray] = 0.0,
        gamma_load: Union[float, complex, np.ndarray] = 0.0,
        dc: Literal["hold", "skrf", "error"] = "hold",
        label: str | None = None,
        normalize_main_cursor: bool = False,
    ) -> Axes:
        """
        Debug-plot the time-domain IR of one S-domain scalar response.

        Parameters
        ----------
        cfg:
            LinkConfig defining the debug FFT/time grid.
        response:
            "sdd11", "sdd12", "sdd21", "sdd22", or "h21".
        ax:
            Optional matplotlib Axes.
        save_path:
            Optional output path.
        x_unit:
            "ui" or "ns".
        x_origin:
            "start" or "max".
        xlim_ui:
            Optional UI x-limits.
        gamma_src:
            Source reflection coefficient used only when response="h21".
        gamma_load:
            Load reflection coefficient used only when response="h21".
        dc:
            Missing-DC debug assumption: "hold", "skrf", or "error".
        label:
            Optional curve label. Useful when plotting multiple responses on
            the same Axes.
        normalize_main_cursor:
            If True, normalize the plotted IR by its largest absolute sample.
        """
        seg = self._debug_LinkSegment(
            cfg,
            response=response,
            gamma_src=gamma_src,
            gamma_load=gamma_load,
            dc=dc,
        )
        return seg.plot_ir(
            ax=ax,
            save_path=save_path,
            x_unit=x_unit,
            x_origin=x_origin,
            xlim_ui=xlim_ui,
            label=label,
            normalize_main_cursor=normalize_main_cursor,
        )

    def plot_sbr(
        self,
        cfg: 'LinkConfig',
        response: Literal["sdd11", "sdd12", "sdd21", "sdd22", "h21"] = "sdd21",
        ax: Optional[Axes] = None,
        save_path: str = "",
        x_unit: Literal["ui", "ns"] = "ui",
        x_origin: Literal["start", "max", "index"] = "max",
        xlim_ui: Optional[tuple[float, float]] = None,
        gamma_src: Union[float, complex, np.ndarray] = 0.0,
        gamma_load: Union[float, complex, np.ndarray] = 0.0,
        dc: Literal["hold", "skrf", "error"] = "hold",
        label: str | None = None,
        normalize_main_cursor: bool = False,
        *,
        reference_index: Optional[int] = None,
    ) -> Axes:
        """
        Debug-plot the SBR of one S-domain scalar response.

        Parameters are the same as plot_ir(), with normalize_main_cursor and
        reference_index passed through to LinkSegment.plot_sbr(). This is a diagnostic convenience and
        does not replace the formal COM pulse/SBR path.
        """
        seg = self._debug_LinkSegment(
            cfg,
            response=response,
            gamma_src=gamma_src,
            gamma_load=gamma_load,
            dc=dc,
        )
        return seg.plot_sbr(
            ax=ax,
            save_path=save_path,
            x_unit=x_unit,
            x_origin=x_origin,
            xlim_ui=xlim_ui,
            label=label,
            normalize_main_cursor=normalize_main_cursor,
            reference_index=reference_index,
        )

    # ---- immutable / copy-returning operations ----
    def port_reordered(
        self,
        port_order: tuple[int, int, int, int],
    ) -> 'SparamModel':
        """Return an S4P whose physical ports are reordered to canonical role order."""
        if self.representation != "s4p":
            raise ValueError("port_reordered() requires an s4p representation.")
        order = _validate_s4p_port_order(port_order)
        network = self._network_from_smatrix(
            self.freqs,
            self.s[:, order, :][:, :, order],
            z0=self.network.z0[:, order],
        )
        return self._spawn(
            network,
            representation="s4p",
            port_order=(0, 1, 2, 3),
            operation=SparamOperation("port_reordered", (("port_order", repr(order)),)),
        )

    def s4p_to_s2p(
        self,
        port_order: tuple[int, int, int, int] | None = None,
    ) -> 'SparamModel':
        """Explicitly extract differential Sdd from a single-ended four-port."""
        if self.representation != "s4p":
            raise ValueError("s4p_to_s2p() requires an s4p representation.")
        order = _validate_s4p_port_order(port_order or self.port_order or (0, 1, 2, 3))
        sdd = _s4p_to_sdd(self.s, order, self.freqs)
        z0_diff = _differential_z0_from_s4p_z0(self.network.z0, order)
        network = self._network_from_smatrix(self.freqs, sdd, z0=z0_diff)
        return self._spawn(
            network,
            representation="s2p",
            operation=SparamOperation("s4p_to_s2p", (("port_order", repr(order)),)),
        )

    def s2p_to_synthetic_s4p(
        self,
        *,
        target_z0_diff: float,
        reader_port_order: tuple[int, int, int, int],
    ) -> 'SparamModel':
        """Build a reader-oriented differential-only, matched-common-mode S4P.

        This does not reconstruct measured common-mode or mode-conversion data.
        It first renormalizes Sdd to ``target_z0_diff`` when needed, constructs
        Sdc=Scd=Scc=0, then applies the inverse of ``reader_port_order`` so a
        downstream reader using that order recovers the target Sdd.
        """
        if self.representation != "s2p":
            raise ValueError("s2p_to_synthetic_s4p() requires an s2p representation.")
        reader_order = _validate_s4p_port_order(reader_port_order)
        writer_order = _inverse_s4p_reader_order(reader_order)
        target = complex(target_z0_diff)
        if not np.isfinite(target) or target.imag != 0.0 or target.real <= 0.0:
            raise ValueError("target_z0_diff must be a finite positive real scalar.")
        differential = (
            self
            if np.allclose(self.network.z0, target.real, rtol=0.0, atol=1e-12)
            else self.renormalized(target.real)
        )

        # Mixed-mode order is [d_tx, d_rx, c_tx, c_rx].  The common-mode block
        # and both mode-conversion blocks are deliberately matched/zero.
        smm = np.zeros((len(self.freqs), 4, 4), dtype=complex)
        smm[:, :2, :2] = differential.sdd
        inv_sqrt2 = 1.0 / np.sqrt(2.0)
        transform = inv_sqrt2 * np.asarray([
            [1.0, -1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, -1.0],
            [1.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 1.0],
        ])
        canonical = np.einsum("ij,fjk,kl->fil", transform.T, smm, transform)
        physical = canonical[:, writer_order, :][:, :, writer_order]
        network = self._network_from_smatrix(
            self.freqs,
            physical,
            z0=target.real / 2.0,
        )
        source = SparamSource("synthetic_s4p", network.copy())
        return type(self)(
            network,
            source_type="synthetic_s4p",
            representation="s4p",
            port_order=reader_order,
            source=source,
            history=(*differential.history, SparamOperation(
                "s2p_to_synthetic_s4p",
                (
                    ("target_z0_diff", repr(target.real)),
                    ("reader_port_order", repr(reader_order)),
                    ("writer_port_order", repr(writer_order)),
                ),
            )),
        )

    def cascade(self, other: 'SparamModel') -> 'SparamModel':
        """
        Return a new model by cascading two Sdd two-port networks.

        The physical order is:
            self -> other

        Both models must already use the same frequency grid and reference
        impedance. Resample / renormalize explicitly before cascade.
        """
        self.validate_compatible_sparam(other)
        cascaded_network = self.network ** other.network
        return self._spawn(
            cascaded_network,
            representation="s2p",
            operation=SparamOperation("cascade"),
        )

    def reverse_ports(self) -> 'SparamModel':
        """Return a copy with differential ports 1 and 2 exchanged.

        For a two-port network this applies ``S' = P S P``: S11 and S22
        exchange places, as do S12 and S21.  Per-port reference impedances
        follow their physical ports.
        """
        if self.representation != "s2p":
            raise ValueError("reverse_ports() requires an s2p representation.")
        network = self._network_from_smatrix(
            self.freqs, self.sdd[:, ::-1, ::-1], z0=self.network.z0[:, ::-1],
        )
        return self._spawn(
            network,
            representation="s2p",
            operation=SparamOperation("reverse_ports"),
        )

    def limited_to_frequency(self, frequency_limit_Hz: float) -> 'SparamModel':
        """Return the measured record through the first point at or above a limit.

        This matches the COM reference ``flim`` boundary: when the measured
        record reaches the requested limit, retain the first frequency sample
        whose value is greater than or equal to the limit and discard later
        samples.  When the file ends below the requested limit, preserve the
        complete record.  No interpolation or high-frequency extrapolation is
        performed here.
        """
        limit = float(frequency_limit_Hz)
        if not np.isfinite(limit) or limit <= 0.0:
            raise ValueError("frequency_limit_Hz must be finite and positive.")

        indices = np.flatnonzero(self.freqs >= limit)
        if len(indices) == 0:
            end = len(self.freqs)
        else:
            end = int(indices[0]) + 1
        if end < 2:
            raise ValueError(
                "frequency_limit_Hz must retain at least two measured frequency points."
            )

        network = self._network_from_smatrix(
            self.freqs[:end], self.s[:end], z0=self.network.z0[:end],
        )
        return self._spawn(
            network,
            operation=SparamOperation(
                "limited_to_frequency", (("frequency_limit_Hz", repr(limit)),)
            ),
        )

    def write_touchstone_s2p(
        self,
        path: str | Path,
        *,
        form: Literal["ri", "ma", "db"] = "ri",
    ) -> Path:
        """Write the current differential two-port as a standard ``.s2p`` file.

        The two Touchstone ports represent differential input and differential
        output. The method preserves the internal differential reference
        impedance and writes Touchstone 1.0 through scikit-rf for broad tool
        compatibility. No single-ended 4-port response is synthesized.

        Parameters
        ----------
        path:
            Destination filename. It must end in ``.s2p``. Missing parent
            directories are created.
        form:
            Touchstone data format: real/imaginary (``"ri"``),
            magnitude/angle (``"ma"``), or dB/angle (``"db"``).

        Returns
        -------
        pathlib.Path
            The resolved path of the written Touchstone file.
        """
        if self.representation != "s2p":
            raise ValueError("write_touchstone_s2p() requires an s2p representation.")
        output_path = Path(path).expanduser()
        if output_path.suffix.lower() != ".s2p":
            raise ValueError("Differential SparamModel export path must end with '.s2p'.")

        network = self.network.copy()
        z0 = np.asarray(network.z0, dtype=complex)
        reference_z0 = z0[0, 0]
        if not np.allclose(z0, reference_z0) or not np.isclose(reference_z0.imag, 0.0):
            raise ValueError(
                "Touchstone .s2p export requires one real differential reference "
                "impedance shared by both ports and all frequency points."
            )

        network.frequency.unit = "Hz"
        export_comment = (
            "Differential 2-port S-parameter model\n"
            "Port 1: differential input\n"
            "Port 2: differential output\n"
            f"Reference impedance: {reference_z0.real:g} ohm differential"
        )
        network.comments = "\n".join(
            part for part in ((network.comments or '').strip(), export_comment) if part
        )

        output_path.parent.mkdir(parents=True, exist_ok=True)
        network.write_touchstone(
            filename=output_path,
            form=form,
            version="1.0",
            encoding="ISO-8859-1",
            format_spec_freq="{:.16e}",
            format_spec_A="{:.16e}",
            format_spec_B="{:.16e}",
        )
        return output_path.resolve()

    def write_touchstone_s4p(
        self,
        path: str | Path,
        *,
        form: Literal["ri", "ma", "db"] = "ri",
    ) -> Path:
        """Write the current single-ended four-port as Touchstone ``.s4p``."""
        if self.representation != "s4p":
            raise ValueError("write_touchstone_s4p() requires an s4p representation.")
        output_path = Path(path).expanduser()
        if output_path.suffix.lower() != ".s4p":
            raise ValueError("Four-port SparamModel export path must end with '.s4p'.")
        network = self.network.copy()
        z0 = np.asarray(network.z0, dtype=complex)
        reference_z0 = z0[0, 0]
        if not np.allclose(z0, reference_z0) or not np.isclose(reference_z0.imag, 0.0):
            raise ValueError(
                "Touchstone 1.0 .s4p export requires one real single-ended "
                "reference impedance shared by all ports and frequencies."
            )
        order = self.port_order or (0, 1, 2, 3)
        comments = [
            "Single-ended 4-port S-parameter model",
            f"Reader port order for (tx_p, tx_n, rx_p, rx_n): {order}",
            f"Reference impedance: {reference_z0.real:g} ohm single-ended",
        ]
        if self.source_type == "synthetic_s4p":
            comments.extend([
                "Synthetic differential-only S4P; not a reconstructed measured four-port",
                "Sdc=Scd=Scc=0 (matched common-mode embedding)",
            ])
        network.comments = "\n".join(
            part for part in ((network.comments or "").strip(), *comments) if part
        )
        network.frequency.unit = "Hz"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        network.write_touchstone(
            filename=output_path,
            form=form,
            version="1.0",
            encoding="ISO-8859-1",
            format_spec_freq="{:.16e}",
            format_spec_A="{:.16e}",
            format_spec_B="{:.16e}",
        )
        return output_path.resolve()

    def renormalized(self, z0_new: Union[float, np.ndarray], s_def: SdefT | None = None) -> 'SparamModel':
        """
        Return a copy with S-parameters renormalized to a new reference impedance.

        This changes the S-parameter values, not only the Network.z0 metadata.
        Internally this wraps skrf.Network.renormalize(), which is an in-place
        skrf API. SparamModel deliberately applies it to a copied Network and
        returns a new SparamModel so the original measurement object remains
        unchanged.

        Parameters
        ----------
        z0_new:
            New reference impedance for the current representation: per-port
            single-ended impedance for S4P, or differential impedance for S2P.
        s_def:
            scikit-rf wave definition: "power", "pseudo", "traveling", or None.
        """
        model = self._spawn(
            self.network.copy(),
            operation=SparamOperation("renormalized", (("z0_new", repr(z0_new)),)),
        )
        model.network.renormalize(cast(Any, z0_new), s_def=s_def)
        model.network = model.validate_network(model.network, model.representation)
        return model

    def resampled(
        self,
        freqs: np.ndarray,
        basis: str = "s",
        coords: str = "cart",
        kind: str | None = None,
        dc_method: str = "skrf",
        dc_sparam: np.ndarray | None = None,
        dc_kind: str = "linear",
        dc_coords: str = "cart",
    ) -> 'SparamModel':
        """
        Return a copy sampled on the requested grid within the measured span.

        If the requested grid starts below the measured low-frequency point,
        the copy first performs DC extrapolation. The returned model only keeps
        requested points up to the measured f_stop; high-frequency S-parameter
        extrapolation is intentionally not performed here.

        This method uses scikit-rf interpolation on a copied Network. The
        original object remains unchanged so the raw measurement grid and the
        COM processing grid can be compared during debugging.

        Parameters
        ----------
        freqs:
            Requested frequency grid in Hz. Returned points are limited to the
            available measured span after optional DC extrapolation.
        basis:
            scikit-rf interpolation basis.
        coords:
            scikit-rf interpolation coordinate system.
        kind:
            scikit-rf interpolation kind.
        dc_method:
            DC extrapolation method. Only "skrf" is currently implemented.
        dc_sparam:
            Optional DC S-parameter value passed to skrf.
        dc_kind:
            Interpolation kind used by skrf DC extrapolation.
        dc_coords:
            Coordinate system used by skrf DC extrapolation.
        """
        model = self._spawn(
            self.network.copy(),
            operation=SparamOperation("resampled"),
        )
        freqs = model.validate_resample_freqs(freqs)

        if freqs[0] < model.freqs[0]:
            if dc_method != "skrf":
                raise NotImplementedError('Only dc_method="skrf" is implemented for DC extrapolation.')
            model.network = model.network.extrapolate_to_dc(
                dc_sparam=dc_sparam,
                kind=dc_kind,
                coords=dc_coords,
            )
            model.network = model.validate_network(model.network, model.representation)

        f_stop = model.freqs[-1]
        freqs_inband = freqs[freqs <= f_stop]
        if len(freqs_inband) < 2:
            raise ValueError("resampled() target grid must contain at least two in-band frequency points.")

        if freqs_inband[0] < model.freqs[0]:
            raise ValueError("resampled() target grid starts below the available frequency span after DC handling.")

        model.network = model.network.interpolate(freqs_inband, basis=basis, coords=coords, kind=kind)
        model.network = model.validate_network(model.network, model.representation)
        return model

    def extrapolated_to_dc(
        self,
        method: str = "skrf",
        dc_sparam: np.ndarray | None = None,
        kind: str = "linear",
        coords: str = "cart",
    ) -> 'SparamModel':
        """
        Return a copy with a DC point added when the measurement lacks DC.

        This wraps skrf.Network.extrapolate_to_dc() on a copied Network. It is
        copy-returning for the same reason as renormalized(): DC handling is a
        modeling assumption, and preserving the original measured data is useful
        for validation and comparison.

        Parameters
        ----------
        method:
            DC extrapolation method. Only "skrf" is currently implemented.
        dc_sparam:
            Optional DC S-parameter value passed to skrf.
        kind:
            Interpolation kind used by skrf.
        coords:
            Coordinate system used by skrf.
        """
        model = self._spawn(
            self.network.copy(),
            operation=SparamOperation("extrapolated_to_dc"),
        )
        if np.isclose(model.freqs[0], 0.0):
            return model

        if method != "skrf":
            raise NotImplementedError('Only method="skrf" is implemented for DC extrapolation.')

        model.network = model.network.extrapolate_to_dc(
            dc_sparam=dc_sparam,
            kind=kind,
            coords=coords,
        )
        model.network = model.validate_network(model.network, model.representation)
        return model

    def voltage_transfer_function(
        self,
        gamma_src: Union[float, complex, np.ndarray] = 0.0,
        gamma_load: Union[float, complex, np.ndarray] = 0.0,
    ) -> np.ndarray:
        """
        Compute the terminated voltage transfer function H21(f).

        Reference:
        - IEEE 802.3 Annex 93A.1.3, Eq. 93A-18.

        gamma_src and gamma_load are the reflection coefficients seen at port 1
        and port 2. With matched terminations, both are zero and H21(f)=Sdd21(f).
        """
        gamma_src = np.asarray(gamma_src, dtype=complex)
        gamma_load = np.asarray(gamma_load, dtype=complex)

        delta_s = self.sdd11 * self.sdd22 - self.sdd12 * self.sdd21
        denom = (
            1
            - self.sdd11 * gamma_src
            - self.sdd22 * gamma_load
            + gamma_src * gamma_load * delta_s
        )
        if np.any(np.isclose(denom, 0.0)):
            raise ZeroDivisionError("H21 denominator is close to zero.")

        return self.sdd21 * (1 - gamma_src) * (1 + gamma_load) / denom

    @staticmethod
    def _mag_phase_trend_dc_value(freqs: np.ndarray, response: np.ndarray) -> complex:
        """Return the SiCoPR-style magnitude/phase trend evaluated at DC."""
        freqs = np.asarray(freqs, dtype=float)
        response = np.asarray(response, dtype=complex)
        if len(freqs) < 2:
            raise ValueError("mag_phase_trend_to_dc requires at least two frequency points.")

        magnitude = np.maximum(np.abs(response), np.finfo(float).eps)
        phase = np.unwrap(np.angle(response))

        magnitude_count = min(10, len(freqs))
        magnitude_fit = np.polyfit(
            freqs[:magnitude_count], magnitude[:magnitude_count], 1
        )
        magnitude_dc = float(np.polyval(magnitude_fit, 0.0))

        group_delay = -np.diff(phase) / np.diff(freqs)
        low_frequency_count = min(50, len(group_delay))
        low_frequency_group_delay = group_delay[:low_frequency_count]
        median = float(np.median(low_frequency_group_delay))
        if len(low_frequency_group_delay) > 1:
            sigma = float(np.std(low_frequency_group_delay, ddof=1))
            inliers = np.abs(low_frequency_group_delay - median) < sigma
        else:
            inliers = np.zeros(low_frequency_group_delay.shape, dtype=bool)
        phase_trend = (
            float(np.mean(low_frequency_group_delay[inliers]))
            if np.any(inliers)
            else median
        )

        corrected_phase = phase.copy()
        for index in range(min(9, len(freqs) - 2), -1, -1):
            corrected_phase[index] = (
                corrected_phase[index + 1]
                + phase_trend * (freqs[index + 1] - freqs[index])
            )
        phase_dc = corrected_phase[0] + (
            (corrected_phase[1] - corrected_phase[0])
            / (freqs[1] - freqs[0])
            * (0.0 - freqs[0])
        )
        return magnitude_dc * np.exp(1j * phase_dc)

    def completed_voltage_transfer_function(
        self,
        gamma_src: Union[float, complex, np.ndarray] = 0.0,
        gamma_load: Union[float, complex, np.ndarray] = 0.0,
        dc: Literal['error', 'hold', 'skrf', 'mag_phase_trend_to_dc'] = 'error',
    ) -> tuple[np.ndarray, np.ndarray]:
        """Return terminated H21 on a grid satisfying one missing-DC policy.

        ``skrf`` completes the S-parameter matrix before termination. ``hold``
        and ``mag_phase_trend_to_dc`` complete the terminated scalar response.
        Inputs that already contain DC pass through without modification.
        """
        if dc not in {'error', 'hold', 'skrf', 'mag_phase_trend_to_dc'}:
            raise ValueError(
                'dc must be error, hold, skrf, or mag_phase_trend_to_dc.'
            )
        if dc == 'skrf' and not np.isclose(self.freqs[0], 0.0):
            model = self.extrapolated_to_dc()
            return (
                model.freqs,
                model.voltage_transfer_function(
                    gamma_src=gamma_src, gamma_load=gamma_load
                ),
            )

        response = self.voltage_transfer_function(
            gamma_src=gamma_src, gamma_load=gamma_load
        )
        if np.isclose(self.freqs[0], 0.0):
            return self.freqs, response
        if dc == 'error':
            raise ValueError(
                'terminated H21 must include DC; select an explicit missing-DC policy.'
            )
        if dc == 'hold':
            dc_value = response[0]
        elif dc == 'mag_phase_trend_to_dc':
            dc_value = self._mag_phase_trend_dc_value(self.freqs, response)
        else:
            raise AssertionError('skrf missing-DC handling must complete the S-matrix first.')
        return np.r_[0.0, self.freqs], np.r_[dc_value, response]

    # ---- derived scalar conversion ----
    def to_LinkSegment(
        self,
        cfg: 'LinkConfig',
        gamma_src: Union[float, complex, np.ndarray] = 0.0,
        gamma_load: Union[float, complex, np.ndarray] = 0.0,
        dc: Literal['error', 'hold', 'skrf', 'mag_phase_trend_to_dc'] = 'error',
        *,
        out_of_measured: Literal['cosine_decay', 'zero_padding'] = 'cosine_decay',
    ) -> 'LinkSegment':
        """
        Build a scalar LinkSegment from the terminated voltage transfer H21(f).

        Contract:
        - self remains in its current S-parameter domain grid, normally the
          aligned measured-domain grid used by COM path construction.
        - H21(f) is computed on that S-parameter grid first.
        - LinkSegment.from_tf() owns scalar transfer-function resampling and
          the selected out-of-measured-band extension to cfg.f_nyq.

        Flow:
        1. compute H21(f) with impedance mismatch using Eq. 93A-18 on self.freqs
        2. build LinkSegment from scalar H21(f)
        3. let LinkSegment.from_tf() resample / extend the scalar transfer
           function to cfg.freqs / cfg.f_nyq using the project TF rule
        """
        freqs, H21 = self.completed_voltage_transfer_function(
            gamma_src=gamma_src,
            gamma_load=gamma_load,
            dc=dc,
        )
        return LinkSegment.from_tf(
            freqs,
            H21,
            cfg,
            dc='error',
            out_of_measured=out_of_measured,
        )

__all__ = ["SparamModel", "SparamProcessor"]
