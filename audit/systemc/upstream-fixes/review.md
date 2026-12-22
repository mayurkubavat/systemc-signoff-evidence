# Review: fix/cmake-build-tree-targets (#96), fix/std-thread-stack-size-test (#151) (2026-11-16)
Reviewer: independent reviewer; second independent review pending. Reviewed 236e46b16, 6e771a5f9; after notes f2bc94e59, 05d0091f5.
No defects. F1 low (#96 only matters with the package registry; then the prebuilt tree is reused) -> said in the commit message. F2 low (skip also on Linux) -> deliberate, said in the message. F3 comment reworded.
Proof: FetchContent consumer fails before / passes after; 916/916 Mac and Linux; test10 crash on Mac std threads before, skipped after.
Skipped: #164, #153 (teardown design, PR #182 open), #133 (LRM issue, function exists as sc_get_current_object).
