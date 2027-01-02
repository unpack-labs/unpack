# Recorded Kiro sessions

Sessions recorded with Kiro CLI **3.14.0** (Linux, x86_64, installed with the install script from kiro.dev) in an invented demo
project (`acme-shop`, git user `ana`). One folder per case, and each folder keeps Kiro's own layout:
`<case>/<workspace>/sess_<id>/` with `session.json`, `messages.jsonl`, and `sub-executions/` and `snapshots/` where Kiro wrote them.
The workspace folder is made up (`1a2b3c4d5e6f7a8b`). The converter (`unpack_core/kiro_atif.py`) reads these folders; `tests/test_kiro_mocks.py` checks that
nothing private is left in them.

The sign-in was a free Builder ID account on the Kiro Free plan (50 credits). The sessions below used about 0.5 credits in their turns; a few runs that were not kept used a little more.

## Which folder shows which case

| Folder | Case | How it was recorded | What to look at |
| --- | --- | --- | --- |
| `normal/` | Normal task: add a function, run it | `kiro-cli chat --v3 --no-interactive --trust-all-tools`, `qwen3-coder-next` | Shell and file tool calls; `turn_end` with `end_turn` |
| `failed-command/` | A shell command that exits with 3 | same, `python3 -c 'import sys; sys.exit(3)'` | `tool_result` with `status: Failed`; the answer still reports the exit code |
| `file-edits/` | Create a file, then edit another | same | Four tool calls: create and replace; `snapshots/` holds the file states |
| `steering-and-skill/` | Skill `count-words` from `.kiro/skills/` | same | `steering_inclusion` for `.kiro/steering/style.md` (this is loaded in every case, since it is in the demo project); the skill is run as a shell command |
| `refused/` | A deletion that needs approval, no trust flag | same, without `--trust-all-tools` | `pending_interaction`, then `interaction_resolved` with `outcome: selected` and `selectedOption: reject`; `tool_result` with `status: denied`. In a non-interactive run the prompt is answered with "reject" by Kiro itself: this is not a person's answer in a live window |
| `refused-by-rule/` | A deletion blocked by an agent rule | `--v3 --agent demo-locked`; its config has `toolsSettings.shell.deniedCommands: ["rm .*"]` | `tool_result` with `status: denied` and `policyDenial` (`matchedRule`); there is no approval prompt |
| `resumed/` | Two turns in one session | `--no-interactive`, then `--resume-id <id>` | Both turns are in one file; `user` and `turn_end` appear twice |
| `rewind/` | The session before a rewind | tmux, interactive: two prompts (`ONE-ONE`, `TWO-TWO`) | Two complete turns |
| `rewind-fork/` | The new session made by `/rewind` | tmux: `/rewind`, fork from the first prompt, new prompt `THREE-THREE` | `createdReason: rewind`; the first turn is copied, then the new prompt |
| `interrupted-and-compacted/` | An interrupted turn, a message after it, and `/compact` | tmux, interactive: a long request, Escape, then a new message; then `/compact` | `turn_end` with `stopReason: cancelled`; `interaction_resolved` with `outcome: cancelled` (Escape was pressed on the tool approval prompt, not while the text was streaming); a summary after `/compact` |
| `subagent/` | Subagent | `--agent demo-lead`, which has the `subagent` tool | `sub_agent_start` and `sub_agent_complete`; `sub-executions/<id>.jsonl` holds the subagent's log |
| `custom-agent/` | Custom agent | `--agent demo-reviewer` (`.kiro/agents/demo-reviewer.json`) | The agent's name is in `session_start` |
| `mcp/` | MCP tool | `.kiro/settings/mcp.json` with a local stdio server `demo-math` | `tool_call` to `demo-math/add_numbers`; `mcpTool` in `_meta.kiro` |
| `model-minimax/` | Another model: `minimax-m2.1` (0.15x) | `--model minimax-m2.1` | Same kind of task as `normal/`; several assistant messages |
| `model-haiku/` | Another model: `claude-haiku-4.5` (0.40x) | `--model claude-haiku-4.5` | A short read-and-answer task |

Most cases use `qwen3-coder-next` (0.05x, the cheapest model on the list). The model is in `session.json` (`modelId`).
Each case folder holds one session; a subagent's log sits beside it in `sub-executions/`.

## Not recorded

- **Workflow step** (`workflow_step` records): not recorded. A workflow needs a definition, and the format was not known, so none was made up. `/workflow list` showed no jobs.
- **Kiro CLI v2 sessions** (`sessions/cli/`): not recorded. The converter reads the V3 layout only. Runs without `--v3` wrote v2 files, and those were left out.
- **Plan mode, Kiro IDE, desktop app, cloud sessions, Crew**: not recorded. They were not available on this machine.
- **A refusal answered by a person**: the `refused` case was answered by Kiro in a non-interactive run. A real answer typed in a live window was not recorded.
- **Rewind without a new prompt**: not recorded. `/rewind` was used with a new prompt only.
- **Escape while the answer is streaming**: not recorded. The Escape in `interrupted-and-compacted/` landed on an approval prompt.

## What was cleaned

Made by `scrub.py`, a script that is not in the repository. It changes only string values, and keeps record types, field names,
their order, list lengths, numbers (including token counts and credits) and timestamps.

- Session, execution, turn, message, subagent and request ids (UUIDs): replaced by sequential made-up ids, the same id wherever the real one repeated.
- Tool call ids (`call_…`, also `run_command_call_…` and `invoke_subagent_call_…`): the whole id replaced by `call_0000…`.
- The workspace folder name (a hash of the machine path): replaced by `1a2b3c4d5e6f7a8b`.
- Machine paths: the scratch folder is `/work/ana`, and the home folder is `/home/ana`.
- Thinking signatures (`reasoningSignature`): replaced by `[removed]`.
- System prompts (`session_start` and `agent_note` content): replaced by `[system prompt removed]`.
- No account, email, host name or web address was found in the logs, and none is in the cleaned files.

## How it was checked

- `tests/test_kiro_mocks.py` searches every file here for the private patterns above, checks that every line parses, that each session has
  `session.json` and `messages.jsonl`, that every thinking signature is `[removed]`, and that the allowed made-up forms are allowed.
- The cleaning was compared with the raw logs record by record: the same key order, list lengths, numbers and timestamps. The raw logs were never printed or committed.
- The converter reads all 15 folders without an error (the subagent folder yields one subagent log).

## Making a new recording

Record in an invented demo project, never in the repository. Clean with the same replacements, run the privacy test, and add the case to the table above.
