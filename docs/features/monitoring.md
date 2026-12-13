# Monitoring and Alerts

Three checks run in the background (the Celery worker started with `--beat`, as in the provided Docker, systemd and
Kubernetes setups). Run only one worker with `--beat`, otherwise every check runs once per worker.

## Where alerts go

| Variable | Effect |
|----------|--------|
| `ALERT_EMAILS` | Comma-separated addresses, sent through the active **Email Server** (Django admin) |
| `ALERT_WEBHOOK_URL` | Receives a JSON `POST` with `text` and `subject`: works with Slack, Mattermost and Rocket.Chat incoming webhooks |

Alerts are always written to the worker log as warnings.

## SMPP connector health

Every `CONNECTOR_CHECK_SECONDS` (60), the worker checks the SMPP client connectors. When a started connector loses
its bind to the SMSC, you get *SMPP connector X is down*; when it binds again, *SMPP connector X is back*. Stopped
connectors are not reported: someone stopped them on purpose.

## SMS pumping detection

SMS pumping (artificially inflated traffic) is fraud where bots push messages to premium-rate numbers and the fraudster
earns a share of the termination fee you pay. It shows up as sudden bursts from one account or to one number range.

Every 5 minutes, with [Submit Log](submit-log.md) enabled, the worker compares the last `PUMPING_WINDOW_MINUTES` (10)
with the average of the 24 hours before, per user and per destination prefix (the first `PUMPING_PREFIX_LENGTH`
characters, 6 by default, e.g. `+88216`). It alerts when:

- at least `PUMPING_MIN_MESSAGES` (100) messages were sent in the window, **and**
- that is more than `PUMPING_SPIKE_FACTOR` (5) times the usual volume.

Each user or prefix is reported at most once an hour. With `PUMPING_AUTO_DISABLE=True`, a user with a spike is also
disabled in Jasmin at once; enable it again from the **Users** page after checking. Tune the thresholds to your
traffic: a user that sends a monthly campaign looks like a spike.

## Prometheus metrics

Set `METRICS_TOKEN` to a long random value to enable `GET /api/metrics` (it answers 404 while the token is empty):

```yaml
scrape_configs:
  - job_name: jasmin-web-panel
    metrics_path: /api/metrics
    authorization:
      credentials: "<METRICS_TOKEN>"
    static_configs:
      - targets: ["panel.example.com:8999"]
```

| Metric | Meaning |
|--------|---------|
| `jasmin_gateway_up` | 1 when the panel can reach jcli |
| `jasmin_submit_messages_24h{status}` | Messages in the submit log over the last 24 hours, by status |
| `jasmin_connector_started{cid}` | 1 when the SMPP client connector is started |
| `jasmin_connector_healthy{cid}` | 0 when a started connector is not bound |

Example alert rule: `jasmin_connector_healthy == 0` for 5 minutes.
