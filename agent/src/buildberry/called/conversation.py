"""Says when a conversation with the agent begins and when it's over. The voice plays a chime for each.

It begins when the agent is called: by its name, with the Ask button, or by calling on its raised hand. It's over when
the time for asking again without the name has passed, or when somebody told it to stop.
"""

from ..contracts.base import Pattern


class ConversationBegan(Pattern):
    """Somebody has called the agent and it listens. The sentence may still go on."""


class ConversationOver(Pattern):
    """From now on it has to be called again."""
