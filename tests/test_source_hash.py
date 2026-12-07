import hashlib
import io
from types import SimpleNamespace

import numpy as np
import pytest

from brkraw_mrs import hook

NPTS = 32
META = {
    "ResonantNucleus": "1H",
    "SpectrometerFrequency": 123.4,
    "DwellTime": 0.0005,
    "SpectralWidth": 2000.0,
    "EchoTime": 10.0,
    "RepetitionTime": 2000.0,
}


class _Scan(SimpleNamespace):
    def __getitem__(self, key):
        if key in self.files:
            return io.BytesIO(self.files[key])
        raise FileNotFoundError(key)

    def get_metadata(self, **kw):
        return None


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr(hook, "_metadata_from_scan", lambda scan: dict(META))
    monkeypatch.setattr(hook, "_resolve_dtype", lambda scan: np.dtype("<i4"))
    monkeypatch.setattr(hook, "_points_prior_to_echo", lambda m, a: 2)


def _scan(ints=None, refscan=None):
    method = SimpleNamespace(Method="<Bruker:STEAM>", PVM_SpecMatrix=[NPTS], PVM_RefScanYN=["Yes"])
    acqp = SimpleNamespace(ACQ_size=[NPTS * 2], get=lambda k, d=None: d)
    files = {}
    if ints is not None:
        files["fid"] = np.asarray(ints, dtype="<i4").tobytes()
    if refscan is not None:
        files["pdata/1/fid_refscan.64"] = np.asarray(refscan, dtype="<f8").tobytes()
    return _Scan(method=method, acqp=acqp, files=files, scan_id=3)


def _ints(seed=0):
    return np.random.default_rng(seed).integers(-1000, 1000, NPTS * 2)


def _expected(flat):
    flat = np.asarray(flat, dtype=np.float64)
    cplx = (flat[0::2] + 1j * flat[1::2]).astype("<c16")
    return hashlib.sha256(np.ascontiguousarray(cplx).tobytes()).hexdigest()


def _ext_value(img, key):
    import json

    ext = [e for e in img.header.extensions if e.get_code() == 44][0]
    entry = json.loads(ext.get_content())[key]
    assert entry["Description"] == hook.SOURCE_HASH_DESC
    return entry["Value"]


def _convert(scan, reference=False):
    data = hook.get_dataobj(scan, 1, reference=reference)
    return hook.convert(scan, data, np.eye(4))


def test_metabolite_hash_matches_documented_bytes():
    ints = _ints()
    img = _convert(_scan(ints))
    assert _ext_value(img, "SourceDataSHA256") == _expected(ints)


def test_reference_hash_matches_documented_bytes():
    ref = np.random.default_rng(5).standard_normal(NPTS * 2)
    img = _convert(_scan(refscan=ref), reference=True)
    assert _ext_value(img, "SourceDataSHA256") == _expected(ref)


def test_identical_samples_equal_and_one_change_differs():
    ints = _ints()
    a = _ext_value(_convert(_scan(ints)), "SourceDataSHA256")
    b = _ext_value(_convert(_scan(ints)), "SourceDataSHA256")
    changed = ints.copy()
    changed[7] += 1
    c = _ext_value(_convert(_scan(changed)), "SourceDataSHA256")
    assert a == b
    assert a != c


def test_hash_not_in_metadata():
    scan = _scan(_ints())
    hook.get_dataobj(scan, 1)
    assert "_source_hash" not in scan._mrs_metadata_cache[1]
