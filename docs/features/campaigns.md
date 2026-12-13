# Campaigns

A campaign sends one message to a list of numbers through Jasmin's HTTP API, right away or at a set time. Open
**Campaigns** in the sidebar (superusers; other staff need the *campaign* permissions).

## Create a campaign

| Field | Notes |
|-------|-------|
| Name | For you |
| Jasmin user (uid) | Sends with the credentials of a user created from this panel, so that user's routes, rates, balance and filters apply. Empty uses `HTTP_USERNAME` / `HTTP_PASSWORD` |
| Sender | The source address |
| Message | Long messages are split by Jasmin |
| Recipients | One number per line (commas and semicolons also work). Duplicates are sent once; anything that is not a phone number is refused when saving |
| Send at | Empty sends within a minute |

The worker (started with `--beat`) checks every minute for campaigns that are due. The list shows the progress
(sent, failed) and the last error. A campaign can be edited until it starts sending.

To stop a campaign, select it and run **Cancel the selected campaigns**: a scheduled campaign never starts, a
sending one stops within the next 50 messages.

!!! tip
    Messages go through Jasmin, so the user's `http_throughput` quota limits the sending speed, and the messages appear
    in the [Submit Log](submit-log.md) like any other.
