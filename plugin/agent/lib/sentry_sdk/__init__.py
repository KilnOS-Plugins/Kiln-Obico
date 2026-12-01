# No-op stand-in for sentry-sdk (Kiln OS plugin "obico").
#
# moonraker-obico imports sentry_sdk at startup but only reports errors when
# the owner opts in (sentry_opt = in). The real package is large for a
# 256 MiB printer, so this plugin ships these no-ops instead: opting in
# does nothing here.


def init(*args, **kwargs):
    return None


def capture_exception(*args, **kwargs):
    return None


def capture_message(*args, **kwargs):
    return None


def set_tag(*args, **kwargs):
    return None


def set_user(*args, **kwargs):
    return None
