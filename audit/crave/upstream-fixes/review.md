# Review: fix/logical-operators-on-integers (#20), fix/inside-systemc-types (#25), fix/systemc-tests-not-built, fix/macos-shared-systemc 8ff2d43 (2026-11-16)
Reviewer: independent reviewer; second independent review pending. No defects in the code fixes (19 logic cases agree on Z3 and CUDD; sc_int/sc_uint inside cases pass).
F1 medium: tests still skipped when SystemC found without its CMake package -> fixed (if(TARGET SystemC::systemc)), now 0143801. F2: systemc-tests-not-built needs the sc_main stub branch with a shared SystemC (said in the message). Note: endif() change conflicts once with development's crave/tests/CMakeLists.txt; resolve in bin/sync (keep both blocks, endif()).
Proof: dev + four branches 288/288 tests, 25/25 examples on the Mac and Linux. PR #23 (test only for #20) overlaps.
Skipped: #26 (constraint override needs a design decision).
