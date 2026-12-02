"""What can go wrong with a call. `ClaudeError` is all of them."""


class ClaudeError(Exception):
    """There's no usable reply. The message says why, in plain words."""


class LimitReached(ClaudeError):
    """The call could have passed the money limit, so it wasn't sent."""


class CounterBroken(ClaudeError):
    """The file that counts the money can't be read or written. Without it nothing is sent."""


class CallFailed(ClaudeError):
    """Claude couldn't be reached, or answered with an error, as often as it was tried."""


class BadReply(ClaudeError):
    """A reply came and can't be used: refused, cut short, or not in the pattern that was asked for."""


class NoSavedReply(ClaudeError):
    """Offline mode has no saved reply for this call."""
