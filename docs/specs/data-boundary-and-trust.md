# Data Boundary and Trust

How real data is kept out of the repository, and what each part of the system
is trusted to do. Serves invariants 12 and 13 in `docs/design-invariants.md`.

## The rule

Real personal data never enters the repository, a branch, a commit or tag
message, a fixture, a log, a review, a PR, or a chat. That covers values,
documents, dispositions and refusal reasons from a real run, workspace
locations, credentials, and anything generated from or describing real data.
The only statement about a real run that may cross is the non-descriptive
attestation: *the owner ran it, looked at the result inside the quarantine, and
nothing crossed.*

Uncertainty is a refusal. If nobody can say whether an artifact may cross, it
does not.

## Where real data lives

- **The live workspace** is a directory the owner chooses at bootstrap,
  outside every repository worktree. `packages/derivation/live_workspace.py`
  (`_assert_topology`) refuses a location inside the repository, a symlink, a
  directory containing `.git`, or one sharing the repository's inode, and
  refuses a capability that grants repository write, publication, or network
  access.
- **The locator is never committed.** No path, path fragment, or hash of a
  path to the live workspace appears in tracked content or in an ignored
  pointer file. The run receives it as runtime capability state.
- **Ad hoc local work** stays under the ignored paths `local-data/`, `temp/`,
  `private-archive/`, `uploads/`, `generated/user/` (`.gitignore`).
- **Everything committed is synthetic**: constructed, never derived from a
  real record, using `demo.*` / `demo-*` labels and obviously synthetic ids.
  Sensitivity inherits by description: a derivation record or presentation
  model from a real workspace is as private as the workspace.

## What is enforced, and what is discipline

Enforced mechanically:

- `tools/envelope_scan.py` scans the added lines and staged paths of a commit
  or push range for path-shaped residency markers (home-directory and private
  temp paths, the ignored data directories followed by a path segment) and
  SSN-shaped numbers. A line may carry the visible pragma
  `envelope-scan: allow` for a deliberate synthetic occurrence. It runs as the
  `pre-commit` and `pre-push` hooks (`tools/install_envelope_hooks.py`) and in
  CI over the PR range.
- `tests/test_envelope_hooks.py` fails a clone whose hooks are missing or whose
  hook bytes differ.
- The live bootstrap topology check above, and closed boundary schemas
  (`packages/schemas/boundary/classification.v1`) that classify an artifact as
  `MAY_CROSS` or `NEVER_CROSSES` with no third outcome, a
  `fixture-provenance-manifest.v1` that accompanies a fixture to record its
  synthetic construction, and `reserved-illustration-domain.v1`, a fixed
  non-resolvable set of example values that documentation may use.
- Diagnostics from the live and viewing paths (`live_viewing.py`) use closed
  reason codes and never include the capability location. Bootstrap errors in
  `live_workspace.py` (`_assert_topology`) may name the location; they are
  local-only and must never be pasted into a commit, review, or chat.

Discipline, not mechanism:

- The marker scan catches path-shaped leaks and SSN-shaped numbers. It cannot
  recognize a real dollar amount, name, or employer. Agents and reviewers must
  not paste real values anywhere.
- `git push --no-verify` bypasses the pre-push hook. CI repeats the scan as an
  audit, but by then the bytes have left; CI is a backstop, never the wall.
- The developer and the live run share one OS user today, so code running as
  the developer could read the live workspace. Separation of those authorities
  is a named future step, not a current guarantee.

## Trust domains

| Domain | Holds | May do |
| --- | --- | --- |
| Developer / supply | Repository, tools, synthetic fixtures, publication credentials | Edit, test, package, and offer material that may cross. No standing access to the live workspace or its locator. |
| Publication | The remote repository and published package and release bytes | Distribute only material that may cross. Treated as public. |
| Live run | The live workspace, its records and outputs, the runtime capability | Read and change live state only through the owner's acts. Consumes only an owner-adopted, byte-verified package. |
| Owner | Residency choice, contributions, adoptions, run starts | Authorizes each crossing or operation. |

Permitted crossings: developer → publication (only material that may cross);
publication → live run (only the adopted, verified package and its release
chain; see `schemas-and-packages.md`); owner → live run (acts). Nothing
descriptive crosses from the live run back out. A developer checkout is not
the live run's supply.

Named residuals: owner-authorized elevation; administrator or root control of
the machine; compromise of the live-run authority itself; an owner-adopted
malicious release (byte verification proves identity, not benevolence).

## Entry and viewing surfaces

An entry surface (today the loopback W-2 slice in
`packages/derivation/entry_loop.py`) admits only `contribution` acts,
validates them and fails closed, reports a rejection with a closed code
without echoing the rejected value, never accepts or returns a workspace
locator, and makes no claim to isolate typed data from the owner's browser,
OS, extensions, or local processes. The viewing path refuses
residency backup and content indexing rather than warning about them.

## Tradeoffs & Rationale

- **Rule, not path.** The residency rule constrains the live workspace's
  *relation* to the repository rather than naming a directory, because an
  ignored directory inside a worktree is one `git add -f` from publication
  (archived ADR 0031).
- **Honest enforcement claims.** The archived ADRs described a total
  classification over every crossing byte; the shipped gate is a marker scan.
  This spec states the gap rather than the aspiration, because overstating a
  privacy wall is itself a defect (invariant 10).
- **No browser isolation claim.** Typed entry in a browser cannot be isolated
  from the owner's own machine by this product; saying so is cheaper and truer
  than a channel-by-channel taxonomy (archived ADRs 0047, 0051).
- **Synthetic by default** keeps the wall livable: if a bug reproduces only on
  real data, the synthetic tooling is what needs fixing.
