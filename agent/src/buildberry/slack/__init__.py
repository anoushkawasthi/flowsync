"""The agent in Slack. Tagged in a thread, it reads only that thread and saves the decision once a person presses Final.

It uses Socket Mode: the program opens a connection to Slack, so nothing has to reach the server. Setting it up:

1. `uv run python -m buildberry.slack` prints the app's manifest, with the agent's name from `contracts/brand.json`.
2. At https://api.slack.com/apps: Create New App, From a manifest, pick the workspace, paste it, Create.
3. Basic Information, App-Level Tokens: Generate, with `connections:write`. It's `BUILDBERRY_SLACK_APP_TOKEN` (`xapp-`).
4. Install App: Install to the workspace. The Bot User OAuth Token is `BUILDBERRY_SLACK_BOT_TOKEN` (`xoxb-`).
5. Both go into `agent/.env`, and nowhere else. Then invite the app to a channel: `/invite @<its name>`.

Without the two tokens, the part says once that Slack is off, and everything else runs as before.
"""
