# Config Snapshots

A snapshot saves the whole gateway configuration (groups, users, filters, routes, connectors) so you can see what
changed later and roll back a bad change.

Open **Config Snapshots** in the sidebar (superusers; other staff need the *view config snapshot* permission).

## Take a snapshot

Choose **Take snapshot**, add an optional note, and confirm. The panel asks
Jasmin to save its running configuration under a new profile (`persist -p snapYYYYMMDDHHMMSS`) and keeps a copy of the
jcli listings for comparisons.

## See what changed

Open a snapshot to see its changes. Select **Compare with live configuration** to load the live comparison.

- **Changes since the previous snapshot**: what changed between the two snapshots.
- **What restoring would change (live → snapshot)**: the difference between the gateway now and this snapshot.

## Restore

Open the snapshot, expand **Restore snapshot**, and select **Confirm restore**. The panel first saves the live configuration
as a backup with the note *Before restoring …*. It then loads the selected snapshot and persists it across a Jasmin restart.

!!! note
    The snapshot profiles live in Jasmin's configuration store (`/etc/jasmin/store` in the Jasmin container). Keep
    that volume, otherwise snapshots still show their changes but can no longer be restored. Balances and SMS counts
    are part of the user configuration: restoring an old snapshot puts back the balances of that time.

## Delete a snapshot

Select **Delete** in the snapshot list or **Delete snapshot** in its details, then confirm. This removes the panel record and
its comparison data. The saved profile stays in Jasmin’s configuration store.
