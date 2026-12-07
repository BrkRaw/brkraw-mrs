from __future__ import annotations

import hashlib
import inspect
import logging
import math
from datetime import datetime
from types import MethodType
from typing import Any, Callable, Dict, Optional, Tuple, cast
from importlib import resources

import numpy as np
import nibabel as nib
from nibabel.nifti1 import Nifti1Extension

from nifti_mrs.hdr_ext import Hdr_Ext
from nifti_mrs.create_nmrs import nifti_mrs_version

from brkraw.resolver import datatype as datatype_resolver

from .transforms.mrs import strip_bruker_string, first

logger = logging.getLogger("brkraw-mrs")


SOURCE_HASH_KEY = "SourceDataSHA256"
SOURCE_HASH_DESC = (
    "SHA-256 of the source samples before processing (complex128, little endian, "
    "stored order); equal values mean identical source data"
)


def _source_hash(real: np.ndarray, imag: np.ndarray) -> str:
    """SHA-256 of the samples as read, as C-contiguous little-endian complex128."""
    arr = np.empty(real.shape, dtype="<c16")
    arr.real = real
    arr.imag = imag
    return hashlib.sha256(np.ascontiguousarray(arr).tobytes()).hexdigest()


def _store_hash(scan: Any, reco_id: Optional[int], metadata: Dict[str, Any]) -> None:
    hashes = getattr(scan, "_mrs_source_hash", None)
    if not isinstance(hashes, dict):
        hashes = {}
    hashes[reco_id] = metadata.pop("_source_hash", None)
    scan._mrs_source_hash = hashes


def _select_raw_file(scan: Any):
    candidates = [
        ("fid", lambda: scan.file_fid),
        ("rawdata.job0", lambda: scan.file_rawdata_job0),
        ("fid", lambda: scan["fid"]),
        ("rawdata.job0", lambda: scan["rawdata.job0"]),
    ]
    for name, getter in candidates:
        try:
            obj = getter()
        except Exception:
            obj = None
        if obj is not None:
            return name, obj
    return None, None


def _read_bytes(fileobj: Any) -> bytes:
    if fileobj is None:
        return b""
    try:
        if hasattr(fileobj, "seek"):
            fileobj.seek(0)
    except Exception:
        pass
    try:
        return fileobj.read()
    except Exception:
        return bytes(fileobj)


def _resolve_dtype(scan: Any) -> np.dtype:
    dtype_info = datatype_resolver.resolve(scan)
    if dtype_info and "dtype" in dtype_info:
        return np.dtype(dtype_info["dtype"])

    acqp = getattr(scan, "acqp", None)
    byte_order = strip_bruker_string(acqp.get("BYTORDA") if acqp else None)
    go_format = acqp.get("GO_raw_data_format") if acqp else None
    word_size = acqp.get("ACQ_word_size") if acqp else None

    order = "<" if (byte_order or "").lower().startswith("little") else ">"
    go_mapping = {
        "GO_32BIT_SGN_INT": "i4",
        "GO_16BIT_SGN_INT": "i2",
        "GO_32BIT_FLOAT": "f4",
    }
    if go_format in go_mapping:
        return np.dtype(order + go_mapping[go_format])

    word_size_text = str(word_size or "")
    if "32" in word_size_text:
        return np.dtype(order + "i4")
    if "16" in word_size_text:
        return np.dtype(order + "i2")

    return np.dtype(order + "i4")


def _points_prior_to_echo(method: Any, acqp: Any) -> int:
    dig_shift = first(getattr(method, "PVM_DigShift", None) if method else None)
    if dig_shift is not None:
        try:
            return int(dig_shift)
        except Exception:
            pass
    rx_filter = getattr(acqp, "ACQ_RxFilterInfo", None) if acqp else None
    if rx_filter is None:
        return 0
    try:
        candidate = rx_filter[0][0]
    except Exception:
        try:
            candidate = rx_filter[0]
        except Exception:
            return 0
    try:
        return max(0, int(math.floor(float(candidate))))
    except Exception:
        return 0


def _infer_points(method: Any, acqp: Any) -> Tuple[int, list]:
    candidates = []
    spec_matrix = first(getattr(method, "PVM_SpecMatrix", None) if method else None)
    if spec_matrix:
        try:
            candidates.append(int(spec_matrix))
        except Exception:
            pass
    acq_size = first(getattr(acqp, "ACQ_size", None) if acqp else None)
    if acq_size:
        try:
            acq_size = int(acq_size)
            candidates.append(acq_size * 2)
            candidates.append(acq_size)
        except Exception:
            pass
    if not candidates:
        candidates.append(0)
    return candidates[0], candidates


def _infer_dims(total_complex: int, points_candidates: list, averages: Optional[int], dynamics: Optional[int], coils: Optional[int]) -> Dict[str, int]:
    def _as_int(value: Any) -> Optional[int]:
        if value is None:
            return None
        try:
            return int(value)
        except Exception:
            return None

    averages = _as_int(averages)
    dynamics = _as_int(dynamics)
    coils = _as_int(coils)

    for points in points_candidates:
        if points is None or points <= 0:
            continue
        if total_complex % points != 0:
            continue
        rest = total_complex // points
        dims = {"points": points, "averages": averages, "dynamics": dynamics, "coils": coils}
        known_product = 1
        missing = []
        for key in ["averages", "dynamics", "coils"]:
            val = dims[key]
            if val is None:
                missing.append(key)
            else:
                known_product *= max(1, val)
        if rest % known_product != 0:
            continue
        remaining = rest // known_product
        if not missing:
            if known_product == rest:
                return {"points": points, "averages": averages or 1, "dynamics": dynamics or 1, "coils": coils or 1}
            continue
        if len(missing) == 1:
            dims[missing[0]] = remaining
        else:
            # Heuristic: put remaining into averages, keep others as 1
            if "averages" in missing:
                dims["averages"] = remaining
                if "dynamics" in missing:
                    dims["dynamics"] = 1
                if "coils" in missing:
                    dims["coils"] = 1
            elif "dynamics" in missing:
                dims["dynamics"] = remaining
                if "coils" in missing:
                    dims["coils"] = 1
            elif "coils" in missing:
                dims["coils"] = remaining
        return {
            "points": int(points),
            "averages": int(dims["averages"] or 1),
            "dynamics": int(dims["dynamics"] or 1),
            "coils": int(dims["coils"] or 1),
        }

    fallback_points = points_candidates[0] if points_candidates else 0
    return {
        "points": int(fallback_points),
        "averages": int(averages or 1),
        "dynamics": int(dynamics or 1),
        "coils": int(coils or 1),
    }


def _reshape_with_hypotheses(data: np.ndarray, dims: Dict[str, int]) -> Tuple[np.ndarray, Tuple[str, ...]]:
    """Reshape raw samples stored points-fastest (points, coils, averages, repetitions).

    The result keeps the axes (points, averages, dynamics, coils).
    """
    file_order = ("points", "coils", "averages", "dynamics")
    out_order = ("points", "averages", "dynamics", "coils")
    shape = tuple(int(dims[name]) for name in file_order)
    if int(np.prod(shape)) != data.size:
        raise ValueError("Unable to reshape data to expected dimensions.")
    arr = data.reshape(shape, order="F")
    perm = tuple(file_order.index(name) for name in out_order)
    return np.ascontiguousarray(arr.transpose(perm)), out_order


def _metadata_from_scan(scan: Any) -> Dict[str, Any]:
    metadata = {}
    try:
        spec_path = resources.files("brkraw_mrs.specs").joinpath("metadata_spec.yaml")
        with resources.as_file(spec_path) as spec_file:
            metadata = scan.get_metadata(spec=spec_file) or {}
    except Exception as exc:
        logger.warning("Failed to resolve metadata spec: %s", exc)
        metadata = {}

    if "ConversionTime" not in metadata:
        metadata["ConversionTime"] = datetime.now().isoformat(sep="T", timespec="milliseconds")

    return metadata


def _call_supported(func: Callable[..., Any], **kwargs: Any) -> Any:
    """Call ``func`` with only the keyword arguments it accepts.

    brkraw 0.6.0 removed ``context_map`` from ``get_metadata``; 0.5.x still
    has it. A keyword ``func`` does not take is dropped when it is ``None``
    and is an error otherwise (like a direct call would be).
    """
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return func(**kwargs)
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return func(**kwargs)
    kept = {}
    rejected = []
    for key, value in kwargs.items():
        if key in params:
            kept[key] = value
        elif value is not None:
            rejected.append(key)
    if rejected:
        raise TypeError("unsupported keyword argument(s): " + ", ".join(sorted(rejected)))
    return func(**kept)


def _cache_metadata(scan: Any, metadata: Dict[str, Any], reco_id: Optional[int]) -> None:
    cache = getattr(scan, "_mrs_metadata_cache", None)
    if not isinstance(cache, dict):
        cache = {}
    cache_key = reco_id if reco_id is not None else "_default"
    cache[cache_key] = metadata
    scan._mrs_metadata_cache = cache

    if getattr(scan, "_mrs_metadata_wrapped", False):
        return

    original_get_metadata = scan.get_metadata
    scan._mrs_metadata_original = original_get_metadata

    def _get_metadata_cached(
        self,
        reco_id: Optional[int] = None,
        spec: Optional[Any] = None,
        context_map: Optional[Any] = None,
        return_spec: bool = False,
    ):
        cache = getattr(self, "_mrs_metadata_cache", None)
        cache_key = reco_id if reco_id is not None else "_default"
        if (
            spec is None
            and context_map is None
            and not return_spec
            and isinstance(cache, dict)
            and cache_key in cache
        ):
            return cache[cache_key]
        # brkraw 0.6.0's get_metadata has no context_map (0.5.x has one)
        return _call_supported(
            original_get_metadata,
            reco_id=reco_id,
            spec=spec,
            context_map=context_map,
            return_spec=return_spec,
        )

    scan.get_metadata = MethodType(_get_metadata_cached, scan)
    scan._mrs_metadata_wrapped = True


def _build_hdr_ext(metadata: Dict[str, Any]) -> Tuple[Hdr_Ext, float]:
    nucleus = metadata.get("ResonantNucleus")
    if isinstance(nucleus, str):
        nucleus = [nucleus]
    if not nucleus:
        raise ValueError("ResonantNucleus missing in metadata (metadata_spec required).")

    freq = metadata.get("SpectrometerFrequency")
    if isinstance(freq, (int, float)):
        freq = [float(freq)]
    if not freq:
        raise ValueError("SpectrometerFrequency missing in metadata (metadata_spec required).")

    hdr_ext = Hdr_Ext(freq, nucleus)

    echo = metadata.get("EchoTime")
    if echo is not None:
        hdr_ext.set_standard_def("EchoTime", float(echo))
    tr = metadata.get("RepetitionTime")
    if tr is not None:
        hdr_ext.set_standard_def("RepetitionTime", float(tr))
    sw = metadata.get("SpectralWidth")
    if sw is not None:
        hdr_ext.set_standard_def("SpectralWidth", float(sw))

    if metadata.get("ConversionMethod") is not None:
        hdr_ext.set_standard_def("ConversionMethod", metadata["ConversionMethod"])
    if metadata.get("ConversionTime") is not None:
        hdr_ext.set_standard_def("ConversionTime", metadata["ConversionTime"])
    else:
        hdr_ext.set_standard_def(
            "ConversionTime",
            datetime.now().isoformat(sep="T", timespec="milliseconds"),
        )
    if metadata.get("Manufacturer") is not None:
        hdr_ext.set_standard_def("Manufacturer", metadata["Manufacturer"])
    if metadata.get("SoftwareVersions") is not None:
        hdr_ext.set_standard_def("SoftwareVersions", metadata["SoftwareVersions"])
    if metadata.get("SequenceName") is not None:
        hdr_ext.set_standard_def("SequenceName", metadata["SequenceName"])
    if metadata.get("PatientName") is not None:
        hdr_ext.set_standard_def("PatientName", metadata["PatientName"])
    if metadata.get("TxOffset") is not None:
        hdr_ext.set_standard_def("TxOffset", float(metadata["TxOffset"]))
    if metadata.get("OriginalFile") is not None:
        hdr_ext.set_standard_def("OriginalFile", metadata["OriginalFile"])
    if metadata.get("kSpace") is not None:
        hdr_ext.set_standard_def("kSpace", metadata["kSpace"])
    if metadata.get("WaterSuppressed") is not None:
        try:
            hdr_ext.set_standard_def("WaterSuppressed", bool(metadata["WaterSuppressed"]))
        except Exception:
            hdr_ext.set_user_def("WaterSuppressed", bool(metadata["WaterSuppressed"]), "Water suppression applied")

    conversion_software = metadata.get("ConversionSoftware")
    if conversion_software is not None:
        hdr_ext.set_user_def("ConversionSoftware", conversion_software, "Conversion software name")
    conversion_version = metadata.get("ConversionSoftwareVersion")
    if conversion_version is not None:
        hdr_ext.set_user_def(
            "ConversionSoftwareVersion",
            conversion_version,
            "Conversion software version",
        )
    if "SourceDataset" in metadata:
        hdr_ext.set_user_def(
            "SourceDataset",
            metadata["SourceDataset"],
            "Original dataset path",
        )
    if "ScanIdentifier" in metadata:
        hdr_ext.set_user_def(
            "ScanIdentifier",
            metadata["ScanIdentifier"],
            "BrkRaw scan identifier",
        )

    dwell = metadata.get("DwellTime")
    if dwell is None:
        raise ValueError("DwellTime missing in metadata (metadata_spec required).")
    return hdr_ext, float(dwell)


def _apply_dim_tags(hdr_ext: Hdr_Ext, dim_names: Tuple[str, ...]) -> None:
    tag_map = {
        "averages": "DIM_DYN",
        "dynamics": "DIM_DYN",
        "coils": "DIM_COIL",
    }
    used = set()
    for idx, name in enumerate(dim_names[1:], start=0):
        tag = tag_map.get(name, f"DIM_USER_{idx}")
        if tag in used:
            tag = f"DIM_USER_{idx}"
        used.add(tag)
        hdr_ext.set_dim_info(idx, tag)


def _cache_dim_order(scan: Any, dim_order: Tuple[str, ...], reco_id: Optional[int]) -> None:
    cache = getattr(scan, "_mrs_dim_order_cache", None)
    if not isinstance(cache, dict):
        cache = {}
    cache_key = reco_id if reco_id is not None else "_default"
    cache[cache_key] = dim_order
    scan._mrs_dim_order_cache = cache


def _resolve_cached_dim_order(scan: Any, reco_id: Optional[int]) -> Optional[Tuple[str, ...]]:
    cache = getattr(scan, "_mrs_dim_order_cache", None)
    if not isinstance(cache, dict):
        return None
    cache_key = reco_id if reco_id is not None else "_default"
    dim_order = cache.get(cache_key)
    return dim_order if isinstance(dim_order, tuple) else None


def _unwrap_single(value: Any, label: str) -> Any:
    if isinstance(value, tuple):
        if not value or len(value) == 0:
            raise ValueError(f"Missing {label} for MRS convert.")
        if len(value) > 1:
            logger.warning("MRS convert received multiple %s entries; using the first.", label)
        return cast(Any, value[0])
    return value


def get_dataobj(self, reco_id: Optional[int] = None, reference: bool = False):
    if reference:
        data, dim_order, metadata = _load_reference_data(self, reco_id)
    else:
        data, dim_order, metadata = _load_mrs_data(self)
    _store_hash(self, reco_id, metadata)
    _cache_metadata(self, metadata, reco_id)
    _cache_dim_order(self, dim_order, reco_id)
    self._mrs_last_reco_id = reco_id
    return data


def get_affine(self, 
               reco_id: Optional[int] = None, 
               *, 
               space: Optional[str] = None, 
               override_subject_type: Optional[str] = None,
               override_subject_pose: Optional[str] = None,
               decimals: Optional[int] = None):
    _ = reco_id
    _ = decimals
    return np.eye(4, dtype=float)


def convert(self, dataobj, affine, **kwargs):
    _ = kwargs
    reco_id = getattr(self, "_mrs_last_reco_id", None)
    dim_order = _resolve_cached_dim_order(self, reco_id)
    if dim_order is None:
        logger.warning("MRS dim order cache missing; reloading MRS data.")
        _, dim_order, metadata = _load_mrs_data(self)
        _store_hash(self, reco_id, metadata)
        _cache_metadata(self, metadata, reco_id)
        _cache_dim_order(self, dim_order, reco_id)
    else:
        metadata = self.get_metadata(reco_id=reco_id)
        if metadata is None:
            metadata = _metadata_from_scan(self)
            _cache_metadata(self, metadata, reco_id)

    data = _unwrap_single(dataobj, "dataobj")
    affine = _unwrap_single(affine, "affine")

    hdr_ext, dwell = _build_hdr_ext(metadata)
    _apply_dim_tags(hdr_ext, dim_order)
    hashes = getattr(self, "_mrs_source_hash", None)
    digest = hashes.get(reco_id) if isinstance(hashes, dict) else None
    if digest is not None:
        hdr_ext.set_user_def(SOURCE_HASH_KEY, digest, SOURCE_HASH_DESC)

    img = nib.nifti2.Nifti2Image(data, affine)
    header = img.header

    header.set_qform(affine, code=0)
    header.set_sform(affine, code=0)

    header["pixdim"][4] = float(dwell)
    v_major, v_minor = nifti_mrs_version
    header["intent_name"] = f"mrs_v{v_major}_{v_minor}".encode()
    header.set_xyzt_units(xyz=2, t=8)

    json_s = hdr_ext.to_json()
    header.extensions.append(Nifti1Extension(44, json_s.encode("utf-8")))

    return img


def _load_mrs_data(scan: Any) -> Tuple[np.ndarray, Tuple[str, ...], Dict[str, Any]]:
    method = getattr(scan, "method", None)
    acqp = getattr(scan, "acqp", None)

    method_name = getattr(method, "Method", None) if method else None
    method_text = strip_bruker_string(method_name) or ""
    upper_method = method_text.upper()
    if not any(name in upper_method for name in ("PRESS", "STEAM", "SLASER")):
        logger.warning(
            "Skipping scan %s: method does not look like MRS (PRESS/STEAM/SLASER) (%s)",
            getattr(scan, "scan_id", "?"),
            method_text,
        )
        raise ValueError("Not a supported single-voxel MRS scan.")

    file_name, file_obj = _select_raw_file(scan)
    if file_obj is None:
        logger.warning("Skipping scan %s: no fid/rawdata file found.", getattr(scan, "scan_id", "?"))
        raise FileNotFoundError("No fid/rawdata file found.")

    raw = _read_bytes(file_obj)
    logger.debug("Using raw file: %s", file_name)
    logger.debug("Raw file size (bytes): %s", len(raw))

    dtype = _resolve_dtype(scan)
    logger.debug("Resolved dtype: %s", dtype)

    data = np.frombuffer(raw, dtype=dtype)
    if data.size % 2 != 0:
        raise ValueError("FID data length is not even; cannot form complex pairs.")

    real = data[0::2]
    imag = data[1::2]
    source_hash = _source_hash(real.astype(np.float64), imag.astype(np.float64))
    complex_data = real.astype(np.float32, copy=False) + 1j * imag.astype(np.float32, copy=False)

    points_default, points_candidates = _infer_points(method, acqp)
    averages = first(getattr(method, "PVM_NAverages", None) if method else None)
    dynamics = first(getattr(method, "PVM_NRepetitions", None) if method else None)
    coils = first(getattr(method, "PVM_EncNReceivers", None) if method else None)

    dims = _infer_dims(
        total_complex=complex_data.size,
        points_candidates=points_candidates,
        averages=averages,
        dynamics=dynamics,
        coils=coils,
    )

    expected = dims["points"] * dims["averages"] * dims["dynamics"] * dims["coils"]
    logger.debug(
        "Derived dims points=%s averages=%s dynamics=%s coils=%s (expected samples=%s)",
        dims["points"],
        dims["averages"],
        dims["dynamics"],
        dims["coils"],
        expected,
    )
    logger.debug("Actual complex sample count=%s", complex_data.size)
    expected_bytes = complex_data.size * 2 * dtype.itemsize
    logger.debug("Expected raw byte size=%s (dtype=%s)", expected_bytes, dtype)

    reshaped, order = _reshape_with_hypotheses(complex_data, dims)
    logger.debug("Reshape order: %s", order)

    points_shift = _points_prior_to_echo(method, acqp)
    if points_shift:
        if points_shift >= reshaped.shape[0]:
            raise ValueError("points_prior_to_echo exceeds available points.")
        reshaped = reshaped[points_shift:, ...]
        logger.debug("Removed points prior to echo: %s", points_shift)

    reshaped = reshaped.conj()

    data = np.expand_dims(reshaped, axis=0)
    data = np.expand_dims(data, axis=0)
    data = np.expand_dims(data, axis=0)

    metadata = _metadata_from_scan(scan)
    metadata["_source_hash"] = source_hash
    for key in ["ResonantNucleus", "SpectrometerFrequency", "SpectralWidth", "DwellTime", "EchoTime", "RepetitionTime"]:
        if key not in metadata or metadata[key] in (None, ""):
            logger.warning("Missing metadata key: %s", key)

    return data.astype(np.complex64, copy=False), order, metadata


def _scan_label(scan: Any) -> str:
    return f"scan {getattr(scan, 'scan_id', '?')}"


def _flat_floats(value: Any) -> Optional[np.ndarray]:
    if value is None:
        return None
    try:
        arr = np.asarray(value, dtype=float).reshape(-1)
    except Exception:
        return None
    return arr if arr.size else None


def _decode_complex_pairs(flat: np.ndarray) -> np.ndarray:
    if flat.size % 2 != 0:
        raise ValueError("Reference data length is not even; cannot form complex pairs.")
    return (flat[0::2] + 1j * flat[1::2]).astype(np.complex64)


def _read_refscan_fid(scan: Any, reco_id: Optional[int]) -> Optional[np.ndarray]:
    reco = 1 if reco_id is None else int(reco_id)
    obj = None
    for rid in dict.fromkeys([reco, 1]):
        try:
            obj = scan[f"pdata/{rid}/fid_refscan.64"]
        except Exception:
            obj = None
        if obj is not None:
            break
    if obj is None:
        return None
    raw = _read_bytes(obj)
    if not raw:
        return None
    return np.frombuffer(raw, dtype="<f8")


def _load_reference_data(
    scan: Any, reco_id: Optional[int] = None
) -> Tuple[np.ndarray, Tuple[str, ...], Dict[str, Any]]:
    """Load the embedded water reference stored in the scan.

    Source order: method PVM_RefScan (per receiver raw), then
    pdata/<reco>/fid_refscan.64 (receiver-combined, float64).
    """
    method = getattr(scan, "method", None)
    acqp = getattr(scan, "acqp", None)
    label = _scan_label(scan)

    points, _ = _infer_points(method, acqp)
    points = int(points or 0)
    ref_yn = strip_bruker_string(first(getattr(method, "PVM_RefScanYN", None) if method else None)) or ""

    if ref_yn.lower().startswith("n"):
        raise ValueError(f"No embedded water reference stored in {label} (PVM_RefScanYN {ref_yn}).")

    ref_flat = _flat_floats(getattr(method, "PVM_RefScan", None) if method else None)
    if ref_flat is not None and points > 0:
        if ref_flat.size % (2 * points) != 0:
            raise ValueError(
                f"Embedded reference of {label} has {ref_flat.size} values, "
                f"not a multiple of 2 x {points} points."
            )
        n_rx = ref_flat.size // (2 * points)
        source_hash = _source_hash(ref_flat[0::2], ref_flat[1::2])
        cplx = _decode_complex_pairs(ref_flat).reshape((n_rx, points))
        arr = cplx.T  # (points, coils)
        order: Tuple[str, ...] = ("points", "coils")
        source = "PVM_RefScan"
    else:
        fid = _read_refscan_fid(scan, reco_id)
        if fid is None:
            state = f"PVM_RefScanYN {ref_yn}" if ref_yn else "PVM_RefScanYN missing"
            raise ValueError(f"No embedded water reference stored in {label} ({state}).")
        source_hash = _source_hash(fid[0::2], fid[1::2])
        arr = _decode_complex_pairs(fid)
        if points > 0 and arr.size != points:
            raise ValueError(
                f"Embedded reference of {label} has {arr.size} points, expected {points}."
            )
        order = ("points",)
        source = "fid_refscan.64"
    logger.debug("Embedded reference of %s read from %s, shape %s", label, source, arr.shape)

    points_shift = _points_prior_to_echo(method, acqp)
    if points_shift:
        if points_shift >= arr.shape[0]:
            raise ValueError("points_prior_to_echo exceeds available points.")
        arr = arr[points_shift:, ...]
    arr = arr.conj()

    data = arr.reshape((1, 1, 1) + arr.shape)
    metadata = _metadata_from_scan(scan)
    metadata["WaterSuppressed"] = False
    metadata["_source_hash"] = source_hash
    return data.astype(np.complex64, copy=False), order, metadata


HOOK = {
    "get_dataobj": get_dataobj,
    "get_affine": get_affine,
    "convert": convert,
}
