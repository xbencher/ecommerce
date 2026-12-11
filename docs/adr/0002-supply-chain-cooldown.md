# 0002 — Supply-chain controls

**Decision.**

- Exact version pins everywhere (`saveExact`, `==` in pyproject).
- **7-day cooldown**: pnpm `minimumReleaseAge: 10080`, uv `exclude-newer = "7 days"`.
  Most malicious package releases are detected and yanked within days.
- pnpm `blockExoticSubdeps` (no git/tarball transitive deps), `trustPolicy: no-downgrade`,
  `onlyBuiltDependencies: []` (no install scripts run).
- Base images pinned by **digest**; GitHub Actions and pre-commit hooks pinned by **commit SHA**;
  scanner images pinned by digest.
- CI fails on `pnpm audit`, `pip-audit` (hash-verified lock export), Semgrep (incl. supply-chain
  rules), gitleaks and Trivy.

**Consequences.** A security fix released < 7 days ago must be pulled in deliberately: pin the
version explicitly and note it in the PR. Python runtime images apply Debian security updates at
build time (`apt-get upgrade`), trading strict layer reproducibility for a clean CVE gate between
digest bumps.
