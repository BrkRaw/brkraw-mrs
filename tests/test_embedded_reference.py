import io
from types import SimpleNamespace

import numpy as np
import pytest

from brkraw_mrs import hook

NPTS, NRX, SHIFT = 32, 3, 4


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr(hook, "_metadata_from_scan", lambda scan: {})


class _Scan(SimpleNamespace):
    def __getitem__(self, key):
        if key in self.files:
            return io.BytesIO(self.files[key])
        raise FileNotFoundError(key)


def _scan(method_extra=None, files=None):
    method = {"Method": "<Bruker:STEAM>", "PVM_SpecMatrix": [NPTS], "PVM_DigShift": [SHIFT],
              "PVM_EncNReceivers": [NRX]}
    method.update(method_extra or {})
    acqp = {"ACQ_size": [NPTS * 2]}
    return _Scan(method=SimpleNamespace(**method), acqp=SimpleNamespace(**acqp, get=acqp.get),
                 files=files or {}, scan_id=7)


def _fids(n):
    rng = np.random.default_rng(1)
    return (rng.standard_normal((n, NPTS)) + 1j * rng.standard_normal((n, NPTS)))


def test_pvm_refscan_path():
    fids = _fids(NRX)
    flat = np.empty(NRX * NPTS * 2)
    flat[0::2] = fids.reshape(-1).real
    flat[1::2] = fids.reshape(-1).imag
    scan = _scan({"PVM_RefScan": flat.tolist(), "PVM_RefScanYN": ["Yes"], "PVM_RefScanNA": [1]})
    out, order, meta = hook._load_reference_data(scan)
    assert order == ("points", "coils")
    assert out.shape == (1, 1, 1, NPTS - SHIFT, NRX)
    for r in range(NRX):
        np.testing.assert_allclose(out[0, 0, 0, :, r], np.conj(fids[r, SHIFT:]), rtol=1e-5)
    assert meta["WaterSuppressed"] is False


def test_fid_refscan_path():
    fid = _fids(1)[0]
    flat = np.empty(NPTS * 2, dtype="<f8")
    flat[0::2] = fid.real
    flat[1::2] = fid.imag
    scan = _scan({"PVM_RefScanYN": ["Yes"]}, {"pdata/1/fid_refscan.64": flat.tobytes()})
    out, order, meta = hook._load_reference_data(scan)
    assert order == ("points",)
    assert out.shape == (1, 1, 1, NPTS - SHIFT)
    np.testing.assert_allclose(out[0, 0, 0], np.conj(fid[SHIFT:]), rtol=1e-5)
    assert meta["WaterSuppressed"] is False


def test_pvm_refscan_wins_over_file():
    fids = _fids(NRX)
    flat = np.empty(NRX * NPTS * 2)
    flat[0::2] = fids.reshape(-1).real
    flat[1::2] = fids.reshape(-1).imag
    scan = _scan({"PVM_RefScan": flat.tolist(), "PVM_RefScanYN": ["Yes"]},
                 {"pdata/1/fid_refscan.64": b"\0" * (NPTS * 16)})
    out, order, _ = hook._load_reference_data(scan)
    assert order == ("points", "coils")


@pytest.mark.parametrize("yn", ["No", "Yes"])
def test_no_reference_error(yn):
    scan = _scan({"PVM_RefScanYN": [yn]})
    with pytest.raises(ValueError, match="scan 7"):
        hook._load_reference_data(scan)


def test_get_dataobj_reference_flag():
    fid = _fids(1)[0]
    flat = np.empty(NPTS * 2, dtype="<f8")
    flat[0::2] = fid.real
    flat[1::2] = fid.imag
    scan = _scan({"PVM_RefScanYN": ["Yes"]}, {"pdata/1/fid_refscan.64": flat.tobytes()})
    scan.get_metadata = lambda **kw: None
    data = hook.get_dataobj(scan, 1, reference=True)
    assert data.shape == (1, 1, 1, NPTS - SHIFT)
