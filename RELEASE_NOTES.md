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
