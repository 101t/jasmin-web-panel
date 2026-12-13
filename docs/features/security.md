# Security

The panel controls a gateway that can send paid traffic, so it ships with these protections. Most of them need
nothing from you; the ones you should turn on are marked.

## Two-factor sign-in (turn it on)

Each user can require a one-time code from an authenticator app (Google Authenticator, Aegis, 1Password, ...):

1. Open **Settings** (top-right menu) and choose **Set up two-factor sign-in**.
2. Add the key shown to your app (or tap the link on your phone), then enter the 6-digit code it shows.
3. From then on, the sign-in form needs that code in the **Two-factor code** field.

A code works once and for about a minute. To turn it off, enter a current code on the Settings page.

!!! tip "Lost phone"
    A superuser can turn two-factor sign-in off for a user from the Django admin: **Users** → select the user →
    action **Turn off two-factor sign-in**.

## Sign-in lockout

After `LOGIN_MAX_ATTEMPTS` (5) failed sign-ins for the same username from the same IP address, that username is
locked for `LOGIN_LOCKOUT_SECONDS` (15 minutes) from that address, even with the right password. Wrong two-factor
codes count as failures.

The lockout uses the address that connects to the panel. Behind a reverse proxy, that is the proxy, so the lock then
applies to the username for everyone until it expires.

## Roles

| Account | Can do |
|---------|--------|
| Superuser | Everything, including the Django admin |
| Staff | Manage the gateway in the panel and through the API |
| Staff in the **Viewer** group | Open every page and read everything, but change nothing (no add, edit, delete, start, stop or Send SMS) |
| Not staff | Only their own profile |

Add an account to the Viewer group in the Django admin (**Users** → user → **Groups**). The group is created by the
migrations.

## API tokens

Staff can create a personal REST API token on the **Settings** page and use it instead of their password:

```bash
curl -H "Authorization: Token 9944b09199c62bcf9418ad846dd0e4bbdfc6ee4b" http://localhost:8999/api/groups/
```

Regenerating the token disables the previous one; **Revoke** disables it immediately. Prefer tokens over Basic
authentication: they can be revoked without changing the password, and two-factor sign-in does not apply to the API.

## Audit trail

Every action on the panel's management pages and every change made through the REST API (`POST`, `PUT`, `PATCH`,
`DELETE`) is recorded with the user, IP address, path and parameters. Passwords, secrets and tokens are replaced by
`***REDACTED***`. Users see their own entries on **Activity Log**; superusers see everyone's in the Django admin
(**Activity Logs**).

## Restricting senders and content per user

Jasmin itself can refuse messages whose sender ID or content does not match a pattern. On the **Users** page, edit a
user and set the value filters:

| Filter | Example | Effect |
|--------|---------|--------|
| Source address | `^MYBANK$` | The user can only send as `MYBANK` |
| Destination address | `^\+33\d{9}$` | Only French mobile numbers |
| Content | `^(?!.*https?://).*$` | No links in messages |

This stops a leaked account from spoofing other senders, which is the usual first step of SMS phishing.

## Startup checks

With `config.settings.pro`:

- The panel **refuses to start** if `SECRET_KEY` is a value published in this repository (for example `change-me`
  from `sample.env`). Anyone knowing that key can forge sessions.
- A warning is logged while Jasmin's default telnet, HTTP or SMPP passwords are configured, or while `ALLOWED_HOSTS`
  accepts any host name.

## HTTP headers

Every response carries a `Content-Security-Policy` that blocks plugins, `<base>` hijacking, forms posting to other
sites and framing by other sites. Set `CONTENT_SECURITY_POLICY` to replace it, or to an empty value to remove it.
With `HTTPS_ONLY=True`, HSTS is sent for one hour by default (`SECURE_HSTS_SECONDS`); raise it once HTTPS is known
to work.
