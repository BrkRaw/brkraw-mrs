# Release v0.3.0

Date: unreleased
Changes since 0.2.4, the last PyPI release

This release summarises 0.3.0rc1 to 0.3.0rc3 for users upgrading from 0.2.4. The rc sections below are unchanged.

- Requires: brkraw>=0.6.1,<0.7. brkraw 0.5.x is no longer supported; upgrade brkraw together with brkraw-mrs.
- Compatibility: the metadata wrapper works with brkraw 0.6 (which removed context_map) and keeps its behavior with the arguments the original get_metadata accepts.
- Fix: PV 360 rawdata.job0 is read with points as the fastest axis (then receivers, averages, repetitions), so each written FID holds the samples of one FID. The 0.3.0rc1 prerelease scrambled FIDs here; reconvert any MRS data made with it.
- Fix: pre-echo (group delay) points are removed also when PVM_DigShift is absent, as floor(ACQ_RxFilterInfo[0][0]) points from the start of every FID (PV-360.3.x included). PVM_DigShift still takes precedence when present.
- New: hook argument `reference` on the mrs hook. `brkraw convert ... -H mrs:reference=true` writes the water reference stored in the scan instead of the metabolite signal (default false); the NIfTI-MRS output has WaterSuppressed false. A scan with no stored reference raises an error naming the scan. brkraw writes the stored reference as is and does not check where or when it was acquired.
- New: every NIfTI-MRS output (metabolite and `reference=true`) carries the header-extension key `SourceDataSHA256`, the SHA-256 of the source samples before processing (complex128, little endian, stored order), for comparing files by hand. brkraw does not compare it.
- Change: dimension tags no longer repeat DIM_DYN; a second dimension that would get the same tag is tagged DIM_USER_<n>.
- Unchanged: metabolite conversion without the `reference` argument, data axes, conjugation, and header fields.

# Release v0.3.0rc3

Date: unreleased
Changes since 0.3.0rc2

- New: hook argument `reference` on the mrs hook. `brkraw convert ... -H mrs:reference=true` writes the water reference stored in the scan instead of the metabolite signal (default false). The NIfTI-MRS output has WaterSuppressed false.
- Sources: the method parameter PVM_RefScan (per receiver, with a coil dimension) is read first; when it is absent, pdata/<reco>/fid_refscan.64 (receiver-combined) is used.
- Error: a scan with no stored reference raises "No embedded water reference stored in <scan> (PVM_RefScanYN <value>)." naming the scan.
- brkraw writes the water reference stored in the scan as is; it does not check where or when it was acquired.
- Requires brkraw with the JCAMP repeat-token fix (0.6.1rc5).
- New: every NIfTI-MRS output (metabolite and `reference=true`) carries the header-extension key `SourceDataSHA256`, the SHA-256 of the source samples before processing (complex128, little endian, stored order), for comparing files by hand. brkraw does not compare it.
- Unchanged: metabolite conversion without the `reference` argument.

# Release v0.3.0rc2

Date: 2026-12-06
Changes since 0.3.0rc1

- Fix: PV 360 rawdata.job0 is now read with points as the fastest axis (then receivers, averages, repetitions). 0.3.0rc1 read points as the slowest axis, so each written FID interleaved samples of several FIDs (scrambled FIDs).
- Fix: pre-echo (group delay) points are now removed when PVM_DigShift is absent, as floor(ACQ_RxFilterInfo[0][0]) points from the start of every FID. 0.3.0rc1 applied this fallback only for one PV 360 version, so on PV-360.3.x the pre-echo points were kept. PVM_DigShift still takes precedence when present.
- Action: reconvert any MRS data made with 0.3.0rc1; its FIDs and point counts are wrong for PV 360 rawdata.job0.
- Change: dimension tags no longer repeat DIM_DYN. When a second dimension would get the same tag, it is now tagged DIM_USER_<n>.
- Unchanged: data axes, conjugation, and header fields.

# Release v0.3.0rc1

Date: 2026-12-05
Changes since 0.2.4

- brkraw 0.6 compatibility: the metadata wrapper now forwards only the arguments the original get_metadata accepts; brkraw 0.6.0 removed context_map, and behavior with brkraw 0.5.x is unchanged (1ca7e73, tests first in 5adb7e4)
- Dependency: brkraw>=0.6.1rc2,<0.7; brkraw 0.5.x is no longer supported (c0d1da5)
- Release process: main keeps only final releases; prereleases are tagged on release/X.Y.Z, with release ref and main version guards in CI (32f6e5a, a0bd096)
- chore: ignore local agent guidance files (9f8ce8e)

# Release v0.2.4

Date: 2026-02-02
Changes since 0.2.3

- chore: prepare release v0.2.4 (7b75344)
- Improve publish workflow trigger (3712398)
- Add tox config and nifti-mrs header test (57c4357)
- fix: correct ppm axis calculation and resolve UI scan misread (4edd875)
