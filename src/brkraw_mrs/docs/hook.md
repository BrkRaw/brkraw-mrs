# brkraw-mrs Hook

BrkRaw converter hook for Bruker single-voxel MRS datasets (PRESS/STEAM/SLASER).
This hook ports the spec2nii Bruker MRS workflow into the BrkRaw hook system.

## Install

```bash
pip install brkraw-mrs
brkraw hook install brkraw-mrs
```

## Use

Convert a ParaVision dataset and write NIfTI-MRS + JSON sidecar:

```bash
brkraw convert \
  /path/to/bruker/PV_dataset \
  --output /path/to/output \
  --sidecar
```

The hook automatically detects single-voxel MRS scans based on the method name
(PRESS/STEAM/SLASER) and uses BrkRaw metadata specs to populate NIfTI-MRS header
extensions.

## Notes

- Specs/rules/transforms are provided under the `brkraw-mrs` namespace.
- Metadata is sourced from `specs/metadata_spec.yaml` and `specs/info_spec.yaml`.
- Outputs include NIfTI-MRS with header extensions plus a JSON sidecar when `--sidecar` is used.
- The conversion metadata and dimension logic follow spec2nii behavior.

## Embedded water reference

Pass the hook argument `reference=true` (CLI: `brkraw convert ... -H mrs:reference=true`) to write the water
reference stored in the scan instead of the metabolite signal. The source is the method parameter `PVM_RefScan`
(per receiver, with a coil dimension) or, when absent, `pdata/<reco>/fid_refscan.64` (receiver-combined). The output
has `WaterSuppressed` false. A scan with no stored reference raises an error naming the scan.

brkraw writes the water reference stored in the scan as is; it does not check where or when it was acquired.

## Source data hash

Every NIfTI-MRS file carries the user-defined header-extension key `SourceDataSHA256`: the lowercase hex SHA-256 of
the source samples as read, before reshaping, pre-echo removal or conjugation, as a C-contiguous little-endian
complex128 array in the stored order. Equal values mean identical source data; it depends only on the samples.
