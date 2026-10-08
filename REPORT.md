# Fix report: legal TOutputProgressWizardPage lifecycle

**Branch:** `fix/iss-progress-index-2026-10-08`
**Commit:** `fix(installer): legal TOutputProgressWizardPage lifecycle (TList range crash)`
**Date:** 2026-10-08

## Summary

The Inno Setup custom progress page was being driven from the per-tick
`CurInstallProgressChanged` hook (`SetText` + `SetProgress` on every tick) and
again from `ssPostInstall` after the install list had finalized. `SetText`
rebuilds the page's internal `TList`, so those writes indexed past the list
range and produced `List index out of bounds (16)` / `TList range is 0..15`.

The page is now driven exactly once, from `CurStepChanged(ssInstall)`, guarded
on `OutputProgressPage <> nil`. The `CurInstallProgressChanged` handler is
removed entirely. The `ssPostInstall` branch no longer touches the page. The
`ssDone` `Hide` is guarded.

## Changed files + line refs

### `packaging/rdo-lobby-manager.iss`

- **Lines 205-217** (`CurStepChanged`, `ssInstall`): wrapped the single
  `Show` / `SetText('Preparing...')` / `SetProgress(0, 100)` in
  `if OutputProgressPage <> nil then begin ... end;`. This is now the only
  place the page is written to.
- **Lines 239-247** (`ssPostInstall`): removed
  `OutputProgressPage.SetText('Finishing up...', '')` and
  `OutputProgressPage.SetProgress(100, 100)`. The branch now only calls
  `WriteVersionInfoFile;`.
- **Lines 248-252** (`ssDone`): guarded the `Hide` with
  `if OutputProgressPage <> nil then`.
- **Lines 255-... (removed)**: deleted the entire
  `procedure CurInstallProgressChanged(CurProgress, MaxProgress: Integer)`
  handler (previously lines 246-266), including its `SetText`/`SetProgress`
  calls and the `Stage` ladder.

### `tests/test_installer.py`

- **Lines 84-91** (`test_iss_license_and_progress`): kept the
  `CreateOutputProgressPage` / `SetText` / `Show` / `Hide` assertions and the
  `Preparing` stage assertion. Removed the four per-tick stage strings
  (`Installing application files`, `Creating shortcuts`,
  `Registering uninstaller`, `Finishing up`) because those stages no longer
  exist in the code (see Deviation below).
- **Lines 94-131** (new `test_iss_progress_page_lifecycle_is_legal`): the
  requested guard test. It strips Pascal brace comments, then asserts:
  - `CurInstallProgressChanged` does not call `SetText` (or is absent);
  - the `ssPostInstall` branch contains no `SetText` and no `SetProgress`;
  - the file still contains `OutputProgressPage.Show` and at least one
    `OutputProgressPage.SetProgress`.

## Verification

### `python3 -m pytest tests/test_installer.py -q -o addopts=''`

```
....................                                                     [100%]
20 passed in 0.08s
```

(Note: this host has no `python` on `PATH`, only `python3`; the brief's
`python -m ...` was run as `python3 -m ...`.)

### `python3 -m ruff check packaging/ tests/`

```
All checks passed!
```

### Guard test is meaningful (fails on the broken build)

Ran the guard logic against `git show HEAD:packaging/rdo-lobby-manager.iss`
(the pre-fix file):

```
handler found: True
handler has SetText: True
post has SetText: True
post has SetProgress: True
```

All three guard conditions trip on the broken lifecycle, so the test is a real
regression gate, not a tautology.

### ASCII-only

Both changed files verified byte-wise ASCII-only (repo rule).

### `git diff --stat`

```
 packaging/rdo-lobby-manager.iss | 43 ++++++++++++---------------------
 tests/test_installer.py         | 53 ++++++++++++++++++++++++++++++++++-------
 2 files changed, 59 insertions(+), 37 deletions(-)
```

## Deviations from the brief

1. **Per-tick staged text removed, not just guarded.** The brief allowed
   keeping `CurInstallProgressChanged` with a single guarded `SetProgress`, but
   the explicit dispatch instruction was to remove the `SetText`/`SetProgress`
   calls from that handler. I removed the handler entirely (the brief's
   "simplest correct lifecycle" option). Consequence: the progress bar is set
   to 0 at `ssInstall` and no longer advances during extraction, and the four
   later stage strings are gone. This is a UX reduction, but it is the
   lifecycle the brief calls legal and it eliminates the crash window.
2. **Existing stage assertion narrowed.** Because of (1), the four later stage
   strings no longer exist, so `test_iss_license_and_progress` now asserts only
   the `Preparing` stage. No security assertions were touched
   (`PrivilegesRequired=lowest`, no-download-primitive checks, etc. all intact).
3. **`python` -> `python3`.** No `python` binary on this host.

## UNVERIFIED

- **Inno Setup compilation and the actual Windows install are UNVERIFIED.**
  `iscc` is not available on this Linux host, so the `.iss` was not compiled
  and the installer was not run in a VM. The Linux-side test suite is the only
  evidence gate exercised here. The `TList` crash fix must still be confirmed
  by building `RDO-Lobby-Manager-Setup-*.exe` on Windows and running it through
  a full install.
