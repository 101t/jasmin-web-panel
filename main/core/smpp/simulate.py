"""Replay Jasmin's MT routing on the ``mtrouter -l`` listing: which route would take a message?

Jasmin tries routes from the highest order down and takes the first whose filters all match;
the DefaultRoute (order 0) catches the rest. Address and content filters are regular
expressions matched from the start of the value, as Jasmin does.
"""
import re

# "<U (uid=u1)>", "<T>", "<DA (dst_addr=^\+33\d+)>", long names such as "<UserFilter (uid=u1)>" too.
FILTER_RE = re.compile(r'^<(\w+)(?:\s+\((.*)\))?>$', re.S)
# filter argument -> message field, and whether it is a regular expression
FIELDS = {
    'uid': ('uid', False), 'gid': ('gid', False), 'cid': ('cid', False), 'tag': ('tags', False),
    'src_addr': ('source_addr', True), 'source_addr': ('source_addr', True),
    'dst_addr': ('destination_addr', True), 'destination_addr': ('destination_addr', True),
    'msg': ('short_message', True), 'short_message': ('short_message', True),
}


def filter_matches(description, message):
    """True or False, or None when the filter cannot be judged here (date, time, EvalPy)."""
    match = FILTER_RE.match(description.strip())
    if not match:
        return None
    kind, args = match.groups()
    if kind in ('T', 'TransparentFilter'):
        return True
    key, _, value = (args or '').partition('=')
    field = FIELDS.get(key.strip())
    if field is None:
        return None
    name, is_regex = field
    if name == 'tags':
        return value.strip() in [str(t).strip() for t in message.get('tags') or []]
    actual = message.get(name) or ''
    if is_regex:
        try:
            return re.match(value, actual) is not None
        except re.error:
            return None
    return actual == value


def simulate(routes, message):
    """Return ``{"route": the route taken or None, "steps": [per-route verdicts, highest order first]}``."""
    steps = []
    for route in sorted(routes, key=lambda r: int(r['order']), reverse=True):
        results = [(f, filter_matches(f, message)) for f in route.get('filters') or []]
        failed = [f for f, ok in results if ok is False]
        unknown = [f for f, ok in results if ok is None]
        verdict = 'no-match' if failed else 'unknown' if unknown else 'match'
        steps.append(dict(route, verdict=verdict, failed=failed, unknown=unknown))
        if verdict == 'match':
            return {'route': route, 'steps': steps}
    return {'route': None, 'steps': steps}
