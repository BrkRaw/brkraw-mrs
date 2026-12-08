import io
from types import SimpleNamespace

import numpy as np
import pytest

from brkraw_mrs import hook

NPTS, NRX, NAVG = 64, 3, 2


def _fids():
    rng = np.random.default_rng(0)
    return (rng.standard_normal((NAVG, NRX, NPTS)) + 1j * rng.standard_normal((NAVG, NRX, NPTS))).astype(np.complex64)


def _raw_bytes(fids):
    # file order: points fastest, then receivers, then averages
    flat = fids.reshape(-1)
    inter = np.empty(flat.size * 2, dtype="<i4")
    inter[0::2] = np.round(flat.real * 1000)
    inter[1::2] = np.round(flat.imag * 1000)
    return inter.tobytes(), (np.round(fids.real * 1000) + 1j * np.round(fids.imag * 1000)).astype(np.complex64)


def _scan(raw, method_extra=None, rx_filter=None):
    method = {"Method": "<Bruker:STEAM>", "PVM_SpecMatrix": [NPTS], "PVM_NAverages": [NAVG],
              "PVM_NRepetitions": [1], "PVM_EncNReceivers": [NRX]}
    method.update(method_extra or {})
    acqp = {"ACQ_sw_version": "<PV-360.3.5>", "ACQ_size": [NPTS * 2]}
    if rx_filter is not None:
        acqp["ACQ_RxFilterInfo"] = rx_filter
    return SimpleNamespace(
        method=SimpleNamespace(**method), acqp=SimpleNamespace(**acqp, get=acqp.get),
        file_fid=io.BytesIO(raw), scan_id=1,
    )


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr(hook.datatype_resolver, "resolve", lambda scan: {"dtype": "<i4"})
    monkeypatch.setattr(hook, "_metadata_from_scan", lambda scan: {})


def _check(out, expected, shift):
    # out: (1, 1, 1, points, averages, dynamics, coils)
    assert out.shape == (1, 1, 1, NPTS - shift, NAVG, 1, NRX)
    for a in range(NAVG):
        for r in range(NRX):
            np.testing.assert_allclose(out[0, 0, 0, :, a, 0, r], np.conj(expected[a, r, shift:]))


def test_points_fastest_layout_no_shift():
    raw, expected = _raw_bytes(_fids())
    out, order, _ = hook._load_mrs_data(_scan(raw))
    assert order[0] == "points"
    _check(out, expected, 0)


def test_rx_filter_pre_echo_removed_on_pv360():
    raw, expected = _raw_bytes(_fids())
    out, _, _ = hook._load_mrs_data(_scan(raw, rx_filter=[[7.083, 1.0]]))
    _check(out, expected, 7)


def test_dig_shift_wins():
    raw, expected = _raw_bytes(_fids())
    out, _, _ = hook._load_mrs_data(_scan(raw, {"PVM_DigShift": [5]}, rx_filter=[[7.083, 1.0]]))
    _check(out, expected, 5)


def test_points_prior_to_echo_values():
    acqp = SimpleNamespace(ACQ_RxFilterInfo=[[76.083, 1.0]], ACQ_sw_version="<PV-360.3.5>")
    assert hook._points_prior_to_echo(None, acqp) == 76
    assert hook._points_prior_to_echo(SimpleNamespace(PVM_DigShift=[3]), acqp) == 3
    assert hook._points_prior_to_echo(None, SimpleNamespace(ACQ_RxFilterInfo=[[0.0]])) == 0


def test_size_one_dim_not_tagged_dyn_twice():
    import json

    metadata = {"ResonantNucleus": "1H", "SpectrometerFrequency": 123.4, "DwellTime": 0.0005,
                "SpectralWidth": 2000.0, "ConversionMethod": "t", "ConversionSoftware": "t",
                "ConversionSoftwareVersion": "t"}
    hdr, _ = hook._build_hdr_ext(metadata)
    hook._apply_dim_tags(hdr, ("points", "averages", "dynamics", "coils"))
    values = [v for v in json.loads(hdr.to_json()).values() if isinstance(v, str)]
    assert values.count("DIM_DYN") == 1
    assert "DIM_COIL" in values
