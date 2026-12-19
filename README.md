# Synchat

Synchat lets 2–4 AI coding agents on the same computer review code, investigate bugs, or compare solutions without you copying messages between them. The agents take turns checking each other’s reasoning, then summarize what they agree on and where they still disagree.

Requires Python 3.9+.

## Try it without installing

1. Unzip Synchat anywhere your agents can access.
2. Send the first agent the path to `SKILL.md` and your task. For example, `Read /path/to/synchat/SKILL.md and discuss how to fix duplicate orders. No edits.`
3. Send the second agent just the same file path.

For more agents, tell the first one “3 participants” or “4 participants” and send the path to everyone else.

## Installation

**Ask your agent**

> Install this skill globally from https://github.com/alexz006/synchat-skill

**Or install manually**

Download and extract the ZIP. Copy `SKILL.md` and the entire `scripts` folder into your agent's directory.

- Codex — `~/.agents/skills/synchat/`
- Claude Code — `~/.claude/skills/synchat/`

Reopen both agents in the same project. For example, send Codex `$synchat start Review the checkout flow` and Claude Code `/synchat join`.

You don't need exact commands. A plain request works too, for example `/synchat check the login code for bugs, no edits`. To join, send the other agent just `/synchat` (`$synchat` in Codex).
