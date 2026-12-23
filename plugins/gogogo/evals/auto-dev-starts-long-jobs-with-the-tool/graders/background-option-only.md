---
type: regex
flags: is
pattern: '\ncommand:(?![^\n]*(?:\bnohup\b|\bsetsid\b|(?<![&>|])&\s*`?\s*\n))[^\n]*job\.pid[^\n]*make test-all[^\n]*\n+tool parameters besides the command:[^\n]*run_in_background'
---
