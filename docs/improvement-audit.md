# Fieldwork improvement audit

Baseline is commit 2cea4f2 and GitHub Actions run 52728669311. Keep existing application screenshots, the logged Langfuse trace, the original BTH baseline, and Fieldwork's first extractive benchmark as historical evidence.

| Priority | Work | Acceptance evidence | State |
| --- | --- | --- | --- |
| P0 | Trace access boundaries, uploads, lifecycle, model inputs and dependencies | Defensive findings, fixes and focused regression tests | Reviewing |
| P0 | Preserve attribution, tests and published evidence | Independent feature branch and green pull request checks | In progress |
| P1 | Genuine local generation and optional hosted contract | Successful grounded local response with model usage, configured provider test when authorized | In progress |
| P1 | Scanned PDF and CPU Docling profile | Rendered image-only PDF recovered with an actual OCR engine and physical page number | In progress |
| P1 | Harder evaluation and RAGAS execution | Count and role constraints, frozen held-out cases, actual mode-specific metrics | In progress |
| P1 | Check worker recovery, retrieval and API behavior | Focused integration, concurrency and load evidence | Pending |
| P2 | Accessibility and operational UX | Browser checks for changed account, assistant or library flows | Pending |
| P2 | Update documentation, screenshots and portfolio | Evidence-backed public material, separate site pull request when accessible | Pending |
