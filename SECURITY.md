# Security policy

## Supported versions

Until a later release exists, security fixes target the latest `0.1.x` release and
the `main` branch. Alpha software may receive compatibility changes alongside a
security fix.

## Reporting a vulnerability

Do not open a public issue containing exploit details, credentials, private source
code, or captured `.receipt/` evidence.

Use the repository's private GitHub Security Advisory reporting interface. Include:

- affected version and platform;
- a minimal reproduction with synthetic data;
- security impact and required preconditions; and
- whether evidence files or approved check output may contain secrets.

If private advisories are unavailable, contact the repository owner through
GitHub without disclosing the vulnerability publicly and request a private
channel. No response-time guarantee is made for this volunteer alpha project.

## Security boundary

Receipt is not a sandbox. An approved check runs with the user's permissions and
may modify files, access the network, or reveal secrets in output. Receipt detects
and binds persistent Git state; it does not monitor all filesystem or process
activity.

Receipt itself is local-only: no account, telemetry, upload, cloud service, LLM,
or agent orchestration. See [`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md) for
the full threat model and residual risks.

## Release security

GitHub Actions are pinned to immutable commits. Tag events build verified
artefacts but never publish. PyPI publication requires a manual workflow dispatch
from an exact version tag, an explicit boolean confirmation, protected environment
approval, and OpenID Connect trusted publishing. The repository stores no PyPI
API token.

Receipt 0.1 does not add package signing or provenance signing.

