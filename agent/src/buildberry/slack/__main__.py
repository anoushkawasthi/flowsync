"""Prints the Slack app's manifest, to paste at https://api.slack.com/apps."""

from .manifest import manifest

print(manifest())
