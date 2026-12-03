# Changelog

## 0.3.1

- Add one-command installation for macOS, Linux, Raspberry Pi, and Windows via WSL2.

## 0.3.0

- Provide a Python wheel, a Docker deployment archive, and SHA-256 checksums.
- Display the complete message before dashboard approval, validate the request origin, and disable caching of sensitive dashboard responses.
- Fix Docker installer paths containing spaces, preserve existing keys, and reset the dashboard host when returning to loopback.
- Require Pillow 13 and audit dependencies on a weekly CI schedule.

## 0.2.0

First public-ready version.

- Complete data streams: courses, documents (files, links, videos, replaced and removed versions kept), grades, assignments, class calendar, news, What's new, schedule and all MIO folders with attachments.
- Per-course completeness check against the totals Omnivox prints.
- Cross-stream search with provenance, related items and per-consumer change cursors; course-grade tool that handles dropped results.
- Local drafts and human-approved sending of MIO messages (guarded); assignment files saved locally only.
- Local dashboard with validated settings and a read-only study list.
- In-chat study bundles with provenance, confidence, searchable text, graded breakdowns and version history.
- GitHub OAuth for claude.ai web and phone connectors, restricted to one GitHub login, with encrypted OAuth state retained across restarts.
- Platforms: macOS (Keychain), Linux (encrypted file), Docker (amd64/arm64), Raspberry Pi/CasaOS, systemd units.
- Reliability: retries, screenshots of failures, broken-scraper pause, one automatic re-login, disk guard, 14-day trial tracking in `doctor`.
- Fewer sign-in notices: the login ticks "trusted device" and keeps long-lived cookies, refreshed cookies are saved, the browser no longer calls itself headless, and refresh times are randomized (`jitter_minutes`).
- Guides for every platform, generated tool and configuration references, and docs checks in CI.
