# Campaigns

A campaign sends one message to a list of numbers through Jasmin's HTTP API, right away or at a set time. Open
**Campaigns** in the sidebar. Staff need the campaign permissions for the actions they perform.

## Create a campaign

Select **New campaign**, fill in the message and recipients, then choose **Queue campaign**.

| Field | Notes |
|-------|-------|
| Name | For you |
| Jasmin user (uid) | Sends with the credentials of a user created from this panel, so that user's routes, rates, balance and filters apply. Empty uses `HTTP_USERNAME` / `HTTP_PASSWORD` |
| Sender | The source address |
| Message | Long messages are split by Jasmin |
| Recipients | One number per line (commas and semicolons also work). Duplicates are sent once; anything that is not a phone number is refused when saving |
| Send at | Empty sends within a minute |

The worker (started with `--beat`) checks every minute for campaigns that are due. The list shows sent and failed counts.
A campaign can be edited until it starts sending.

Open a campaign to see its delivery counts and most recent error. To stop it, expand **Cancel campaign** and choose
**Confirm cancellation**. A scheduled campaign never starts. A campaign already sending stops within the next 50 messages.

!!! tip
    Messages go through Jasmin, so the user's `http_throughput` quota limits the sending speed, and the messages appear
    in the [Submit Log](submit-log.md) like any other.
