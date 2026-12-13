# Config Snapshots

A snapshot saves the whole gateway configuration (groups, users, filters, routes, connectors) so you can see what
changed later and roll back a bad change.

Open **Config Snapshots** in the sidebar (superusers; other staff need the *view config snapshot* permission).

## Take a snapshot

Choose **Add Config Snapshot**, write a note such as *before moving France to the new SMSC*, and save. The panel asks
Jasmin to save its running configuration under a new profile (`persist -p snapYYYYMMDDHHMMSS`) and keeps a copy of the
jcli listings for comparisons.

## See what changed

Open a snapshot to see two comparisons:

- **Changes since the previous snapshot**: what changed between the two snapshots.
- **What restoring would change (live → snapshot)**: the difference between the gateway now and this snapshot.

## Restore

Select one snapshot in the list and run the action **Restore the selected snapshot into Jasmin**. The panel first
takes a snapshot of the live configuration (note: *Before restoring ...*), so a restore can itself be undone, then
loads the snapshot (`load -p`) and persists it so it survives a Jasmin restart.

!!! note
    The snapshot profiles live in Jasmin's configuration store (`/etc/jasmin/store` in the Jasmin container). Keep
    that volume, otherwise snapshots still show their changes but can no longer be restored. Balances and SMS counts
    are part of the user configuration: restoring an old snapshot puts back the balances of that time.
