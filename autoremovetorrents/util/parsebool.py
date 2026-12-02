# -*- coding:utf-8 -*-

# Parse a yes/no setting from the configuration file.
# YAML already turns true/false/yes/no into booleans, but quoted values ("false")
# are strings, and a non-empty string would otherwise count as True.
def parse_bool(value, key):
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ('true', 'yes', 'on', '1'):
            return True
        if text in ('false', 'no', 'off', '0'):
            return False
    raise ValueError("'%s' must be true or false, not %r." % (key, value))
