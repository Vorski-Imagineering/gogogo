#!/usr/bin/env bash
# Collects secrets from the person one at a time, through the clipboard, and
# writes them as KEY=VALUE into an env file, locally or on a server.
#
# Why the clipboard and not a prompt: the person clicks Copy in the browser
# and presses Enter here. Nothing is typed or pasted, so nothing can echo.
# A visible `read` once echoed a pasted token into the terminal, where the
# assistant reads it back and it lands in the transcript: that token was
# leaked and had to be rotated. So the prompt is silent (`read -s`) as well,
# in case someone pastes anyway, and the value is never printed, only "✓".
#
# Usage:
#   bash collect-secrets.sh SPEC --local  /path/to/.env
#   bash collect-secrets.sh SPEC --remote HOST OWNER /path/to/.env
#     OWNER: the account that owns the file on HOST (written with
#     sudo -u OWNER), or "-" to write as the ssh login itself.
#
# SPEC, one line per entry, fields separated by " | ":
#   secret | SLACK_BOT_TOKEN | xoxb- | Slack tab: click Copy next to Bot User OAuth Token
#   value  | GRAFANA_URL     | https://grafana.example.com
# A secret's prefix may be empty. Lines starting with # are ignored.
# macOS only (pbpaste/pbcopy).
set -uo pipefail
for tool in pbpaste pbcopy; do
  command -v "$tool" >/dev/null || {
    echo "$tool not found: this script reads the clipboard and runs on macOS only. Nothing was asked and nothing was written." >&2
    exit 3
  }
done

spec=${1:?spec file}; mode=${2:?--local or --remote}
case "$mode" in
  --local)  envfile=${3:?env file}; host=""; owner="" ;;
  --remote) host=${3:?host}; owner=${4:?owner}; envfile=${5:?env file} ;;
  *) echo "mode must be --local or --remote" >&2; exit 2 ;;
esac

trim() { local s=$1; s=${s#"${s%%[![:space:]]*}"}; printf '%s' "${s%"${s##*[![:space:]]}"}"; }

entries=(); while IFS= read -r line; do
  [[ -z "${line// }" || "$line" == \#* ]] || entries+=("$line")
done < "$spec"
total=0; for e in "${entries[@]}"; do [[ "$(trim "${e%%|*}")" == secret ]] && total=$((total+1)); done

pairs=""; n=0
for e in "${entries[@]}"; do
  IFS='|' read -r kind name third rest <<<"$e"
  kind=$(trim "$kind"); name=$(trim "$name"); third=$(trim "$third"); rest=$(trim "${rest:-}")
  if [[ "$kind" == value ]]; then pairs+="$name=$third"$'\n'; continue; fi
  n=$((n+1))
  while :; do
    printf '\n\033[1mStep %d of %d: %s\033[0m\n  %s\n  Then press Enter here. Do not paste. (s + Enter skips this one) ' \
      "$n" "$total" "$name" "$rest"
    IFS= read -rs ans; echo
    [[ "$ans" == s ]] && { echo "  skipped"; break; }
    v=$(pbpaste | tr -d '\r\n')
    v=$(trim "$v")
    if [[ -z "$v" ]]; then echo "  The clipboard is empty. Click Copy, then press Enter."; continue; fi
    if [[ -n "$third" && "$v" != "$third"* ]]; then
      echo "  The clipboard doesn't hold a ${third}… value yet. Click Copy, then press Enter."; continue
    fi
    pairs+="$name=$v"$'\n'; printf '' | pbcopy; echo "  ✓ got it"; break
  done
done

# The writer: merge into the file, keep every other line and comment, mode
# 600, atomic replace. The values arrive on stdin, never on a command line.
writer='
import os, sys
path = sys.argv[1]
new = dict(l.split("=", 1) for l in sys.stdin.read().splitlines() if "=" in l)
lines = open(path).read().splitlines() if os.path.exists(path) else []
out, seen = [], set()
for l in lines:
    k = l.split("=", 1)[0].strip()
    if k in new and not l.lstrip().startswith("#"):
        out.append(k + "=" + new[k]); seen.add(k)
    else:
        out.append(l)
out += [k + "=" + v for k, v in new.items() if k not in seen]
fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
os.write(fd, ("\n".join(out) + "\n").encode()); os.close(fd)
os.replace(path + ".tmp", path)
print("\nDone. Set: " + ", ".join(sorted(new)))
'
[[ -z "$pairs" ]] && { echo "Nothing to write."; exit 0; }

if [[ "$mode" == --local ]]; then
  printf '%s' "$pairs" | python3 -c "$writer" "$envfile"
  exit
fi

q=$(printf '%q' "$writer"); f=$(printf '%q' "$envfile")
if [[ "$owner" == - ]]; then
  printf '%s' "$pairs" | ssh "$host" "python3 -c $q $f" || { echo "Writing failed; nothing was written. Fix it, then run again."; exit 1; }
else
  printf '\nNow your sudo password on %s (type it; it stays hidden):\n' "$host"
  ssh -t "$host" sudo -v || { echo "sudo failed; nothing was written."; exit 1; }
  printf '%s' "$pairs" | ssh "$host" "sudo -n -u $(printf '%q' "$owner") python3 -c $q $f" \
    || { echo "Writing failed (sudo or ssh); nothing was written. Fix it, then run again."; exit 1; }
fi
