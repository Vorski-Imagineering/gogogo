# /gogogo:auto-dev: the message a stopped run sends

Part of `/gogogo:auto-dev`. Read it in full. Section names and § numbers here are `SKILL.md`'s. `${CLAUDE_PLUGIN_ROOT}` below is not filled in for you: it is the plugin's folder, the one whose `scripts/` `SKILL.md` names in full.

A question asked in the session is seen only by someone looking at it, so a run that stops for a person sends one message first.

1. **Which stops.** Every stop of the whole run, wherever it is written: the profile check, a refused argument, a preflight item, §1, the merge rules, *Stop the whole run and ask when*. Not a stop of one issue (`needs_you` says that one), and not a run that closes (§9). A triage-only run sends nothing.
2. **When.** Last before the question, or before the closing words when nothing is asked: nothing after a question runs until it is answered. What the stop itself has to finish comes first (with several builders, they have pushed and stopped).
3. **What.** One event, by §8's rules for writing one:
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/notify.py" send --event <<'MSG'
   {"event": "run_stopped", "host": "<hostname>", "session": "<session id>", "reason": "<reason>"}
   MSG
   ```
   `<session id>` is `$CLAUDE_CODE_SESSION_ID`; leave `session` out when it is unset. `<reason>` is one or two short sentences: what stopped the run, and what the person has to decide or do. It holds no secret, no address of an environment, no path and no person's name.
4. **Once per stop.** Asking the same question again, or explaining it, sends nothing. A run that goes on after the answer and stops again later sends one for that stop.
5. **It never changes the stop.** Whatever the send prints or exits, ask the question next. §8's rules for a refused or failed send apply, except that a refusal naming the profile is not sent again: the event cannot correct it.
6. **No `run_closed` for a stop.** A run that goes on after the answer sends it at its own close (§9).
