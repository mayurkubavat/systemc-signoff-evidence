# Review: feature/merge-instances, feature/wildcard-bins, feature/transition-bins (2026-11-16)
Reviewer: independent reviewer; second independent review pending. Base fork/feature/cmake-ci.
Round 1: HIGH crash (transition bin before value bin), double count with ignore bins, trans<bool>, quadratic expansion, linear matching, wildcard literal rules -> all fixed.
Round 2: matching cost by distinct lengths, illegal values in transitions, signed literal on unsigned type -> fixed (round-2 fixes verified by rerunning every probe, not re-reviewed).
Proof: dev + three branches 93/93 (incl. example), XML valid against UCIS.xsd, ASan/UBSan clean, c++11 compiles.
