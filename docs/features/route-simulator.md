# Route Simulator

Before changing routes, or when a customer asks why a message went through the wrong connector, check which MT route
Jasmin would pick. The simulator is at the bottom of the **MT Router** page. It sends nothing.

Fill in what you know about the message:

| Field | Used by |
|-------|---------|
| User (uid) | User filters. The user's group is looked up automatically for group filters |
| Group (gid) | Group filters, when you want to try a group without a user |
| From / To | Source and destination address filters |
| Tags | Tag filters (comma separated) |
| Message text | Short message filters |

The result shows the route taken and its connectors, then every route Jasmin tried, from the highest order down:

- **match**: all filters of the route match; Jasmin stops here.
- **no-match**: the filters in brackets do not match.
- **unknown**: the route has a date interval, time interval or EvalPy filter, which the panel cannot judge. If such a
  route is above the one taken, it may take the message first; you get a warning.

Like Jasmin, address and content filters are regular expressions matched from the start of the value, and the
`DefaultRoute` (order 0) takes every message nothing else matched. Without a default route, a message no route
matches is rejected.
