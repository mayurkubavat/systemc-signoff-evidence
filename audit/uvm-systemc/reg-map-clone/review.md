# Review: fix/reg-map-clone (2026-11-16)
Reviewer: independent reviewer; second independent review pending. Reviewed e969e92.
No findings: no internal caller reaches uvm_reg_map::clone; matches UVM-SV uvm_reg_map.svh (UVM/REGMAP/NOCLONE).
Proof: 10clone fails without the fix, passes with it; dev + branches 118/118 on the Mac with CRAVE.
Skipped (design decisions): field do_copy/do_compare (UVM-SV also unimplemented), uvm_mem::get_vreg_by_offset (LRM ambiguous).
Verdict: ready for the fork.
