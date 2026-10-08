# Brief: Fix Inno Setup "List index out of bounds (16)" crash in RDO Lobdy Manager installer

**From:** Goblin (PM)
**To:** Lars (opencode agent `lars`) — deploy on best FREE model, two-tier retry doctrine
**Date:** 2026-10-08
**Repo:** github.com/R0U5/RDO-Lobby-Manager (local clone at /tmp/rdo-inspect, branch `main`)
**Severity:** BLOCKER — Billy cannot install the app at all.

## Symptom (reported by Billy)
Running `RDO-Lobby-Manager-Setup-*.exe` dies mid-install with a Windows dialog:

```
List index out of bounds (16)
TList range is 0..15
```

This is an Inno Setup Pascal-script runtime error (TList index 16, length 16).

## Root cause (PM diagnosis — verified by reading the files)

`packaging/rdo-lobby-manager.iss` mishandles Inno's `TOutputProgressWizardPage`.

1. `CreateOutputProgressPage(...)` is called in `InitializeWizard()` and the page is
   `Show`n early (line ~207) *before* file extraction.
2. `CurInstallProgressChanged` (installed via Inno's implicit
   `CurInstallProgressChanged` hook) calls `OutputProgressPage.SetText(...)` and
   `OutputProgressPage.SetProgress(...)` on **every install progress tick** —
   hundreds of calls, including refires during finalization.
3. `TOutputProgressWizardPage.SetText` (aliased internally as `SetItem`) rebuilds the
   page's internal item `TList`. Under the early-`Show` lifecycle, the refresh path
   indexes the list with the expected item count while the list has already been
   trimmed to the max range. The out-of-range index (16 with range 0..15) surfaces as
   the exact dialog above.
4. `ssPostInstall` also calls `SetText('Finishing up...')` and `SetProgress(100,100)`
   after the install list has been reset — a second, later crash window.

The previous fix attempt (PR #1, `fix/innosetup-settext`) added a guard for the method
*name* but did not fix the lifecycle. The crash remains.

## Required fix (packaging/rdo-lobby-manager.iss only)

Make the custom progress page lifecycle legal:

- Call `OutputProgressPage.Show` / `SetText` / `SetProgress` **only from `CurStepChanged`
  within the `ssInstall` step**, and **only while the install pass is genuinely active**.
  Never call `SetText`/`SetProgress` from `CurInstallProgressChanged` after the list is
  finalized.
- In `CurInstallProgressChanged`, if you keep it, restrict it to a **single** `SetProgress`
  call guarded on the page being visible AND `OutputProgressPage <> nil`, and do NOT call
  `SetText` there. If that cannot be shown safe, **remove the `CurInstallProgressChanged`
  handler entirely** and drive the page from `CurStepChanged` only.
- Remove the `SetText('Finishing up...')` + `SetProgress(100,100)` call in `ssPostInstall`.
  Either drop the post-install page update, or move the 100% set inside a branch already
  guarded by the same active-install condition. Do not touch the list after it finalizes.
- The `Hide` in `ssDone` may stay, but guard it (`if OutputProgressPage <> nil`) and leave
  it as the only post-redraw call.

Prefer the simplest correct lifecycle: one `Show` at `ssInstall`, stage `SetText` calls
only while installing, no writes in post steps. Fewer moving parts = fewer index bugs.

## Guard test (tests/test_installer.py — ADD, don't weaken)

The current `test_iss_license_and_progress` only greps for the presence of
`SetText`/`SetProgress`/`Show`/`Hide` method names. It passed the broken build.
Add a test that fails on the broken lifecycle and passes on the fix:

- Assert `CurInstallProgressChanged` does **not** call `SetText` (or is absent).
- Assert there is **no** `SetText`/`SetProgress` call inside the `ssPostInstall` branch.
- Assert the file still contains a legal `Show` + at least one `SetProgress`.

Keep all existing assertions that still hold; do not delete coverage to make it pass.

## Constraints
- Files to change: `packaging/rdo-lobby-manager.iss`, `tests/test_installer.py`. Nothing else.
- ASCII only in any `.ps1`/`.iss` — repo rule. No non-ASCII bytes.
- Do NOT weaken or delete the security assertions (no download primitives, PrivilegesRequired=lowest).
- `ruff check packaging/ tests/` must stay clean.
- `python -m pytest tests/test_installer.py -q -o addopts=""` must pass on this Linux host.
- Do not "fix" this by removing the progress page entirely unless the simpler lifecycle
  above also fails — Billy wants the staged UX, just correctly.

## Verification you must run and report
1. `python -m pytest tests/test_installer.py -q -o addopts=""` → all green
2. `python -m ruff check packaging/ tests/` → clean
3. `git diff` stat — list the exact changed lines

## Delivery
- Work in /tmp/rdo-inspect, branch `fix/iss-progress-index-2026-10-08`.
- Commit with a clear message; do NOT push (PM reviews then pushes).
- Report to `REPORT.md`:
  changed files + line refs, exact test output, ruff output, any deviation from brief.
- If you cannot compile/run Inno on Linux: say so explicitly — the Linux-side test
  suite is the evidence gate; VM install remains UNVERIFIED and must be stated.
