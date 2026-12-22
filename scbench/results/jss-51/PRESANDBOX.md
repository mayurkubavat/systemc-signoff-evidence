# Pre-sandbox Access runs (excluded from the paper)

results/jss-51/presandbox-model-a (104 graded) and results/jss-51/presandbox-model-b (60 graded) were made on
2026-11-16 17:16-21:00 PT before agents ran under the filesystem sandbox. The leak audit found model A
runs reading the CRAVE replay repository (gold commits), other runs' worktrees and the dev-head source
trees, and B runs reading the dev-head CRAVE source tree. All 164 runs are kept for disclosure and
excluded from every reported number. The grid restarts from zero under the sandbox (harness de43fa4).
Audit details: analysis/leak-reaudit-2026-11-16.md and the leak-audit.json in each directory.
