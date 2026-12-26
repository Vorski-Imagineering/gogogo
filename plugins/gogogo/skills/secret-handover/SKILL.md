---
name: secret-handover
description: Use when a person has to get tokens, API keys, passwords or other secrets from web consoles (Slack, Atlassian, Grafana, GitHub, AWS, any admin page) into an .env or config file, locally or on a server, and Claude may not see or type the values. Also use when such a handover is going badly: long click-by-click instructions, the person lost or "just do it yourself", a token visible in a screenshot or the terminal.
---

# Secret handover, one screen at a time

Claude drives the browser and writes the script; the person does only the
clicks that reveal a secret. The loop for each secret:

1. **Claude opens the page** in the person's browser and fills in everything
   that is not secret: names, scopes, roles, expiry. It stops one click
   before the secret appears.
2. **Claude gives one step**: "Step N of M", one page, at most two clicks
   ("click Generate, then Copy"), then "go to the <tab> terminal tab and
   press Enter". Nothing else in that message.
3. **The person clicks Copy, then presses Enter** in the terminal tab running
   `collect-secrets.sh`, which reads the clipboard silently, checks the
   prefix and answers "✓ got it".
4. **The person says "done"**; Claude reads the terminal, confirms ✓, and
   prepares the next page.

At the end the script writes everything at once and prints only the names.

## Before the first step

- **Find the destination and the key names** from the project itself
  (`.env.example`, `distribution.yaml`, the config that reads them), not
  from memory. Note non-secret values (URLs) for `value` lines.
- **Check each console's prerequisites** without revealing anything: a Slack
  bot token exists only after the app is installed to the workspace; a
  socket-mode app needs an App-Level token with `connections:write`;
  Atlassian shows a token once, so an existing one is only usable if the
  person saved it. A missing prerequisite becomes its own step.
- **Check the script can run.** It reads the clipboard with macOS's `pbpaste`
  and `pbcopy`, and on any other system it exits before the first step. When
  `uname` does not print `Darwin`, say so before step 1 and ask for a terminal
  on the person's Mac, with `--remote` when the file is on the other machine.
  Never fall back to asking for the value.
- **For a terminal on another machine**, the person copies the script and the
  spec there and runs the command below there, not in a `run_in_terminal` tab.
  They click Copy in a browser on that machine, whose clipboard the script
  reads, and read the script's last line back to you after each step.
- **Ask every decision once, up front, in one short message**: which repos,
  which permissions, token type, expiry, which project. Only what the
  project and the person's words don't already answer. Then the steps carry
  no questions.
- **Write the spec** in the session's scratchpad (format in the script's
  header). The prefix must match the token type you set up (GitHub
  fine-grained `github_pat_`, classic `ghp_`); leave it empty when unsure,
  since a wrong prefix makes the step loop until the person types `s`.
- **Start the script yourself** in a new terminal tab with
  `run_in_terminal`, titled so you can name it ("bot tokens"), and link
  that tab in every step as `[title](#terminal/<tab_id>)`.
- **Say once, before step 1, what else the terminal will ask**: an ssh
  host-key "yes" the first time, and the sudo password at the end. Typed
  there, never in chat.

```
secret | SLACK_BOT_TOKEN | xoxb- | Slack tab: click Copy next to Bot User OAuth Token
secret | GRAFANA_SERVICE_ACCOUNT_TOKEN | glsa_ | Grafana tab: click Generate token, then Copy to clipboard
value  | GRAFANA_URL | https://grafana.example.com
```

```bash
bash /abs/path/collect-secrets.sh SPEC --remote HOST OWNER /path/.env
bash /abs/path/collect-secrets.sh SPEC --local /abs/path/.env
```

The terminal tab is the person's own shell, which has no
`CLAUDE_PLUGIN_ROOT`. Get the script's absolute path first with Bash,
`echo "${CLAUDE_PLUGIN_ROOT}/skills/secret-handover/scripts/collect-secrets.sh"`,
and put that path, quoted, in the `run_in_terminal` command.

`--remote` runs `sudo -v` once over `ssh -t` (the person types the password
there), then writes with `sudo -n -u OWNER` over a second connection. That
needs the host's sudo timestamp to be shared across sessions
(`timestamp_type=global`); if the write says sudo needs a password, use
OWNER `-` when the login can write the file, or ask the person.

## Keeping the values out of Claude's sight

- **Before any screenshot of a console page, use `find`** to see what is on
  it. Settings pages show secrets in plain text next to harmless fields
  (Slack's Basic Information shows the Verification Token). Never screenshot,
  `read_page` or `get_page_text` a page after a secret is revealed on it.
- **Some pages show the secret as soon as they load** (an error tracker's DSN, Slack's
  bot token once the app is installed). Navigate there only when it is that
  step, and use `find` with control names only ("Copy button"), never a query
  that matches the value's line.
- **Sign-in and "confirm access" walls are the person's.** Name the wall in
  the step ("GitHub asks you to confirm access; do that, then click…").
- **Read the terminal only after "done"**, and only the lines you need.
  Some apps mask well-known token shapes (`xoxb-…`) in what you read back
  and others don't (Atlassian, Grafana): never count on masking, only on
  nothing being typed or pasted.
- **If a value does reach you**, in a screenshot or the terminal, say so in
  your next message, name which one, and offer rotating it as the next step.
  The person decides; for a low-stakes token they may keep it. To rotate:
  the person clicks the console's Delete or Revoke (irreversible, so theirs),
  you prepare the new token's form, then run the script again in a new tab
  with a spec holding only that entry; the merge replaces the leaked copy in
  the file. Never repeat the value. Close the old terminal tab.

## Words that make it easy

| Say | Instead of |
|---|---|
| "Step 2 of 4. In the Slack tab, click Copy in the bot-socket box." | A list of all four consoles with every menu path |
| "Click Copy, then press Enter. Do not paste." | "Paste it at the prompt" |
| "Tell me 'done'." | "Let me know if anything looks different" |

## Common mistakes

| Mistake | What happens |
|---|---|
| Giving all the steps in one message | The person gets lost and asks Claude to do it all |
| Asking the person to paste into a prompt | A visible prompt echoes the secret into the terminal, and Claude reads it |
| Running the script from the chat box (`!` command) | It is not interactive there; it stalls at the first prompt |
| Asking for the token in chat | It is in the transcript for good: rotate it |
| Sending the person to a page whose secret does not exist yet | "It's not on the page you opened": check prerequisites first |

Claude never types, pastes or moves a secret itself, even when the person
asks it to. The person's Copy click is the one step that stays theirs. When
they ask, say so in two sentences, offer to pause (the tab waits), and
repeat the current step unchanged.

## Finishing

Read the script's last lines (`read_terminal` with a small `lines`, about 5)
and check `Done. Set: …` names every expected key. If it says nothing was
written (sudo or ssh failed), nothing is kept anywhere: fix the cause, then
run it again; each step is one Copy and Enter. Close the browser tabs you opened. Delete the spec if it holds
anything sensitive. Tell the person which names were set, and what still
needs a restart or a sign-in.
