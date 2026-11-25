# Changelog

## 0.2.0 (unreleased)

First public-ready version.

- Complete data streams: courses, documents (files, links, videos, replaced and removed versions kept), grades, assignments, class calendar, news, What's new, schedule and all MIO folders with attachments.
- Per-course completeness check against the totals Omnivox prints.
- Cross-stream search with provenance, related items and per-consumer change cursors; course-grade tool that handles dropped results.
- Local drafts and human-approved sending of MIO messages (guarded); assignment files saved locally only.
- Local dashboard with validated settings.
- Platforms: macOS (Keychain), Linux (encrypted file), Docker (amd64/arm64), Raspberry Pi/CasaOS, systemd units.
- Reliability: retries, screenshots of failures, broken-scraper pause, one automatic re-login, disk guard, 14-day trial tracking in `doctor`.
- Guides for every platform, generated tool and configuration references, and docs checks in CI.
