# Change history

## Unreleased

## 3.2.2 (2026-12-21)

### Upgrade notes
- Run the migrations. Existing REST API tokens keep working: they are converted to SHA-256 digests and removed from the
  old table. Back up the database first; this conversion cannot be reversed.
- Basic authentication is refused for accounts with two-factor sign-in. Use an API token for those.

### Added
- Campaigns and Config Snapshots have their own pages in the panel, outside Django admin.
- Page search, to jump to a panel page.

### Changed
- Redesigned sidebar, top bar, dashboard, Send SMS and pagination, with better keyboard and screen reader support.
- The dashboard timeline shows every period in the range, including empty ones, and counts other statuses.
- The Send SMS message field starts empty.
- `make up` builds the image from the checkout and starts the whole gateway.

### Security
- API tokens are stored as SHA-256 digests and shown only when created or rotated. Creating one asks for your password
  and, if enabled, a two-factor code.

### Fixed
- A campaign that is no longer in the sending state is not sent by the worker.

## 3.2.1 (2026-12-13)

### Upgrade notes
- Run the migrations (two-factor key, API tokens, Viewer group, campaigns, config snapshots).
- With `config.settings.pro`, the panel refuses to start while `SECRET_KEY` is a value published in this
  repository (`change-me` from `sample.env` or the code default). Set a long random key in `.env`.
- The Celery worker now also runs the scheduler (`--beat`) in the Docker image, the systemd unit and `make run_celery`.
  If you start the worker yourself, add `--beat -s /tmp/celerybeat-schedule`, on one worker only.
- With `HTTPS_ONLY=True`, HSTS is now sent for one hour by default (`SECURE_HSTS_SECONDS`).

### Added
- Route simulator on the MT Router page: which route and connector would carry a message.
- Config snapshots: save the gateway configuration as a Jasmin profile, compare snapshots with the live
  configuration, and restore one (the live configuration is saved first).
- Campaigns: one message to a list of numbers, now or at a set time, with progress and cancel.
- Alerts by email and/or webhook when a started SMPP connector loses its bind and when it is back.
- SMS pumping detection: alerts on traffic spikes per user and per destination prefix, optionally disabling the user.
- Prometheus endpoint `/api/metrics`, enabled by `METRICS_TOKEN`.

### Security
- Two-factor sign-in with authenticator apps (TOTP), set up from the Settings page.
- Sign-in is locked for 15 minutes after 5 failed attempts from the same IP for the same username
  (`LOGIN_MAX_ATTEMPTS`, `LOGIN_LOCKOUT_SECONDS`).
- Read-only **Viewer** role: staff in this group can see everything and change nothing, in the panel and the API.
- Personal REST API tokens (`Authorization: Token ...`), created and revoked from the Settings page.
- REST API changes are recorded in the activity log, like changes made in the panel.
- `Content-Security-Policy` header (`CONTENT_SECURITY_POLICY`).
- Startup warnings for Jasmin's default telnet, HTTP or SMPP passwords and for `ALLOWED_HOSTS=*`.
- User PINs (part of email verification and password reset tokens) come from a cryptographic random source.
- CI audits dependencies with `pip-audit` and checks the code with ruff's security rules.
- Pillow 13.0 (fixes 42 known vulnerabilities in Pillow 12.x).

### Removed
- `SWAGGER_SETTINGS`, left over from a Swagger package the panel no longer uses.

## 3.2.0 (2026-11-20)

Native `.deb` and `.rpm` packages (amd64 and arm64) are attached to the GitHub release, and
`scripts/install.sh` installs the panel with Docker or natively. Kubernetes manifests live in `deploy/kubernetes/`.

### Upgrade notes
- Run the migrations: email server passwords are now encrypted at rest, like Jasmin user passwords.
- The REST API and the panel pages (dashboard, gateway users, groups, filters, connectors, routers,
  Send SMS, submit logs) now require a staff/admin account. Give `is_staff` to accounts that need them.
- Creating an `EvalPyFilter` is refused unless `ALLOW_EVALPY_FILTER=True`; it runs arbitrary Python inside Jasmin.
- New passwords must be at least 8 characters and pass Django's password validators.
- Sign-out is a POST request.

### Fixed
- `sms_logger.py`: messages are requeued instead of dropped when the database is unreachable, failed
  transactions are rolled back, and delivery receipts update the submit log by message id.
- The submit log `status` column holds up to 50 characters.
- SMTP connections time out after 30 seconds.

### Security
- Sign-in only redirects to same-site `next` URLs.
- Password reset gives the same answer for unknown accounts, so it cannot be used to find valid ones.
- Submit log exports escape cells starting with `=`, `+`, `-` or `@` (spreadsheet formula injection).
- `DB_TABLE` in `sms_logger.py` must be a plain SQL identifier.

## 3.1.0 (2026-10-15)

Docker images now follow the application version: `tarekaec/jasmin_web_panel:3.1.0` (also `3.1`, `3` and
`latest`), built for amd64 and arm64. `edge` follows the master branch.

### Upgrade notes
- Run the migrations (the Docker image does it on start): stored Jasmin user passwords are encrypted.
  They are encrypted with `SECRET_KEY`; set `FIELD_ENCRYPTION_KEY` before rotating `SECRET_KEY`.
- With Docker Compose, Jasmin's configuration now lives in the `jasmin_config` volume; see
  "Upgrading" in the Docker guide if you kept one in `./jasmin_config`.
- API clients: gateway connection problems are now HTTP 503.

### Fixed: UI and gateway
- MT/MO routes with several connectors or filters (RandomRoundrobin, Failover) can be created from the panel: only the last selected value used to reach Jasmin (#107).
- Unchecking a user authorization (HTTP send, SMPP send, …) now revokes it; it used to be saved as allowed.
- Editing a user no longer copies the password typed for the previously edited user, no longer resends unchanged values (a stale balance or SMS count overwrote what was consumed meanwhile), and saves the `ND` / empty quota as unlimited.
- Errors returned by jcli are shown with Jasmin's message instead of being ignored, reported as success, or ending in a 10 second timeout and an HTML error page. A rejected line aborts the jcli session, so the next command is not misread.
- jcli output containing `> ` (route type descriptions, filters such as `<U (uid=u1)>`) no longer desynchronises the connection.
- Adding a group, user, filter or connector with an existing id is refused: jcli silently replaced the object, resetting a user's quotas and authorizations.
- The MO router offers Jasmin users (delivered as `smpps(username)`) instead of SMPP client connectors, and both routers only offer filters that Jasmin accepts for that direction.
- Filter, route, HTTP connector and SMPP connector listings are parsed correctly (routes/description columns, regex filters containing commas, empty values).
- The `/api/users/` and `/api/groups/` endpoints work (they relied on a middleware that was never enabled); every API error now has the `{"error": ...}` shape and its proper status code.
- Values containing line breaks are rejected instead of being sent to jcli as extra commands.
- The submit log date filter only accepts its two date columns.
- An expired session during an AJAX action sends the user to the sign-in page instead of failing silently.
- Accounts created with `manage.py createsuperuser` can sign in (they were refused as "email not verified").
- `DEBUG=False` (and `DEBUG: 0` in docker-compose) actually disables debug mode; `bool("False")` used to enable it. Same for `SUBMIT_LOG`.

### Fixed: deployment
- Static files are served by the panel (WhiteNoise), so the Docker image keeps its styling with `DEBUG=False`.
- `docker compose up` with the shipped `sample.env` works: database credentials match, Jasmin starts (its configuration now lives in the `jasmin_config` named volume instead of an empty bind mount), and Send SMS reaches the `jasmin` service.
- The Docker image builds on arm64 without editing the Dockerfile; Gunicorn no longer runs with `--reload`.
- Sign-in, sign-up and reset pages no longer request a missing `auth/global.js`.

### Security
- Jasmin user passwords kept for Send SMS are encrypted at rest (Fernet) instead of stored in plain text.
- jQuery 3.4.1 → 3.7.1 (CVE-2020-11022, CVE-2020-11023), jquery-validation 1.19.1 → 1.19.5
  (CVE-2021-21252, CVE-2022-31147), Bootstrap JS 4.3.1 → 4.6.2.

### Changed
- Gateway connection problems are reported as HTTP 503 (were 500, or 403 for a wrong jcli password).
- The users page loads with one jcli command instead of one per user; details load when editing.
- `sample.env` defaults to `DEBUG=False` and a placeholder `SECRET_KEY`; production warns when a published sample key is used.
- New `HTTPS_ONLY` setting for secure cookies and HTTPS redirects behind TLS.
- The user "service" menu can unbind or ban a user from the SMPP server; the edit form offers the `schedule_delivery_time` and `hex_content` authorizations.
- Clearer forms: validation matches Jasmin's id rules, uid/username are read-only when editing, loading and error states in every table, labelled status badges and accessible action buttons.

### Added
- Search box on every list page.
- Interface messages built by JavaScript are translatable; form validation messages in Turkish.
- Release workflow: Docker images published to Docker Hub on every master push (`edge`) and release tag,
  and GitHub releases created from this changelog.
- Integration tests against a live Jasmin gateway (`make test_integration`), parser and view tests, CI jobs for them and for the documentation build, Dependabot.
- `LICENSE` file (MIT, as stated in the README).
- Documentation: REST API reference, gateway management guide, troubleshooting, complete configuration reference.

### Removed
- Travis CI configuration (replaced by GitHub Actions).

### Fixed: documentation site
- The documentation site was not updated by the publishing workflow (it pushed a `gh-pages` branch while
  GitHub Pages deploys from Actions artifacts); it now deploys on every master push.

### Also in this release

1. **Open Source Enhancements**
   - Added `CONTRIBUTING.md` with detailed contributor guide
   - Added `SECURITY.md` with security policy and responsible disclosure process
   - Added `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1)
   - Added GitHub issue templates (bug report, feature request, question)
   - Added GitHub pull request template
   - Added GitHub Actions CI workflow alongside existing Travis CI configuration
2. **Testing Infrastructure**
   - Added `pytest` and `pytest-django` as dev dependencies
   - Added initial test suite covering core utilities, models, web views, and REST API
   - Tests run without requiring Redis or a live Jasmin gateway (use LocMemCache in tests)
3. **API Security**
   - Added configurable rate limiting to the REST API (`API_THROTTLE_ANON`, `API_THROTTLE_USER`)
   - Rate limits configurable via environment variables
4. **Bug Fixes**
   - Fixed `UserAgentMiddleware` crash when `HTTP_USER_AGENT` header is absent
   - Fixed `user_agent.py` module-level cache initialization to use lazy evaluation, respecting runtime settings overrides (benefits testing and deployments that reconfigure the cache)

## 3.0.1
Changes
1. JavaScript fixes
2. Adding Send Message to test Jasmin Gateway

## 3.0.0
Changes
1. Adding live health checker for jasmin sms gateway
2. bug fixes, code improvements

## 2.0.2
Changes

1. Adding FailOverRouter supports to MT / MO Router

## 2.0.1
Changes

1. Adding **[Submit Log](https://github.com/101t/jasmin-submit-logs)** report (DLR report)

## 2.0.0
Changes

1. UI Improved, jQuery Fixed, jQuery Validation added.
2. Backend fixing, upgrade to python3 and fresh Django version.
3. Telnet connector fixing.
4. Deployment made easier.
5. Fixing common connection issues.
6. Simple dashboard initialized.
7. User Profile, Change Password, Add Avatar.
8. Activity Log, to log your usage.

## 1.0.0
Changes

1. first standard release of jasmin web panel
2. the idea of project