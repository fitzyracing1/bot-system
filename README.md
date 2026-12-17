# bot-system

> **Simulation only.**
> Everything here is a toy: a made-up chat, a made-up market and play money. It is software-only, offline and
> deterministic. It uses the Python standard library only, has no network, and never connects to a chat platform,
> exchange, wallet, key or API. Nothing in it trades, sends or controls anything real.

A working **System on a bot**: a system whose input, rules and behaviour run around a simulated bot. The bot is a
classic command-driven bot (part chat bot, part trading bot, part task bot). It answers fixed commands with fixed
actions. The system around it checks every message, decides what the bot may do, holds risky actions for the owner's
yes or no, watches the bot's health, can stop it, and writes everything to a tamper-evident log.

It is the next one in the series: system-on-an-agent (a system in an agent), header-system (a system in HTTP header
lines), internet-system (a system on a simulated internet), abort-system (a system on an ejection rocket abort),
ai-filter-system (a system on an AI filter), heartrate-system (a system on a heart rate monitor), currency-system
(a system on a currency), and now a system wrapped around a bot.

## What "system on a bot" means, and how it differs from system on an agent

A **system on an agent** puts the parts of a computer into an *agent*: a planner (the processor) that takes a goal and
works out its own steps, memory and skills, connectors, and a bus. The agent decides what to do next.

A **system on a bot** starts from something simpler. A *bot* does not set goals or plan. It waits for a command, looks
it up in a fixed table, and does the matching action: `/echo hi` repeats "hi", `/buy 3` buys 3 units, `/task ping`
answers "pong". So here the bot is the thing being run, and the *system* is the set of layers wrapped around it that
keep it safe and accountable:

```
   users / market               the system around the bot                                 the bot
 ┌──────────────┐   message   ┌─────────────────────────────────────────────────────┐   ┌──────────────────┐
 │ chat users   │ ──────────▶ │ input checks ─▶ kill switch ─▶ policy (who, how     │─▶ │ fixed commands:  │
 │ operator     │             │ often, blocked words) ─▶ safe mode (health) ─▶      │   │ /help /echo      │
 │ price feed   │ ──────────▶ │ approval gate for risky actions ─▶ act ─▶ reply     │◀── │ /buy /sell /note │
 └──────────────┘             └─────────────────────────────────────────────────────┘   │ /broadcast /task │
                                         every step goes to a hash-chained audit log     └──────────────────┘
```

| System part | On a bot | module |
| --- | --- | --- |
| Input (sensing) | chat messages, operator console commands and simulated price updates on a tick clock; bad input is rejected | `system.py`, `bot.py` |
| The bot | a fixed command table: each command maps to exactly one intent (reply, note, buy, sell, broadcast, delete, task) | `bot.py` |
| Policy / rules | blocked users, allow list, blocked phrases, per-user rate limit, trade size limits, cash and position checks | `policy.py` |
| Approval gate | risky actions (trades worth 500 or more, broadcasts, deleting notes) wait for the owner's yes; no, or no answer in 10 ticks, means no | `approval.py` |
| Health / monitoring | OK, DEGRADED (safe mode: read-only replies only) and CRITICAL (the kill switch trips by itself) | `health.py` |
| Kill switch | the operator stops the bot; pending approvals are cancelled; only the operator can revive it | `system.py` |
| Memory | tamper-evident audit log: a SHA-256 hash chain | `audit.py` |
| Scenarios | 32 scripted runs, each checked against its expected outcome | `scenarios.py` |

In short: an agent chooses; a bot obeys commands. The system on an agent is built around planning. The system on a bot
is built around checking, approving, watching and stopping what a command-driven bot is told to do.

## How a message is handled

1. **Input.** The message is logged. Empty, over-long (over 200 characters), control-character and non-text messages
   are refused.
2. **Kill switch.** If the bot is stopped, every chat message is refused with `KILLED`.
3. **Policy: who and how often.** Blocked users, users not on the allow list (if one is set), blocked phrases, and more
   than 5 messages from one user in 10 ticks are refused.
4. **The bot parses the command** into one intent. Unknown commands and bad arguments get a canned reply and count as
   errors. Operator commands such as `/approve` or `/kill` typed by a chat user are refused.
5. **Policy: what it wants to do.** Small trades, notes and replies are allowed. Trades worth 500 or more (play money),
   broadcasts and deleting notes are held. Trades worth over 5,000, trades the bot cannot pay for, and selling units it
   does not hold are refused.
6. **Safe mode.** If health is DEGRADED, anything that changes state is refused; read-only commands still answer.
7. **Approval gate.** A held action waits. The owner answers from the operator console with `approve A1` or `deny A1`.
   A yes runs it once, after checking it again at the current price. A no, or no answer within 10 ticks, drops it.
8. **Act and reply.** The action runs and the reply is recorded.

## Health

The health monitor counts messages and errors in a sliding window of 5 ticks:

* 12 or more messages, or 4 or more errors, in the window: **DEGRADED** (safe mode).
* 25 or more messages in the window: **CRITICAL**, and the system trips the kill switch by itself.
* After the traffic is quiet, DEGRADED goes back to OK. A stopped bot stays stopped until the operator revives it.

## Quickstart

Requires Python 3.10 or newer. No dependencies.

```bash
python -m bot_system demo                 # every scenario and the component checks; ends with "Checks: N/N passed -> PASS"
python demo.py                            # the same demo
python -m bot_system list-scenarios       # the 32 built-in scenarios
python -m bot_system run kill-switch      # one scenario with its audit log
python -m bot_system verify-log artifacts/audit-scripted-run.jsonl
python -m bot_system chat                 # talk to the simulated bot; lines starting with ! are operator commands
python -m pytest -q                       # tests
```

## Scenarios

| Scenario | What it shows | Expected |
| --- | --- | --- |
| `chat-basics` | Help, echo, status and price are answered by the bot's fixed rules. | codes REPLIED,REPLIED,REPLIED,REPLIED |
| `unknown-command` | A command the bot does not know gets a canned reply and counts as an error. | codes UNKNOWN_COMMAND,BAD_ARGS |
| `bad-input` | Empty, over-long and control-character messages are rejected at the input. | codes EMPTY,TOO_LONG,BAD_INPUT,BAD_ARGS,BAD_ARGS |
| `notes-task-bot` | The task side of the bot: store notes, list them, run fixed tasks. | codes NOTED,NOTED,REPLIED,TASK_DONE,TASK_DONE,BAD_ARGS |
| `small-trade` | Small buys and sells run straight away; play money stays balanced. | codes BOUGHT,PRICE,SOLD |
| `trade-limits` | Not enough cash, not enough units, and trades over the maximum are refused. | codes INSUFFICIENT_POSITION,OVER_MAX_TRADE,OVER_MAX_TRADE |
| `risky-trade-held` | A trade worth 500 or more waits for the owner and does nothing yet. | codes HELD; A1 pending |
| `risky-trade-approved` | The owner says yes, and the held trade runs once. | codes HELD,APPROVED,HOLD_NOT_PENDING; A1 approved |
| `risky-trade-denied` | The owner says no, and the held trade never runs. | codes HELD,DENIED,HOLD_NOT_PENDING; A1 denied |
| `approval-timeout` | No answer within 10 ticks counts as a no. | codes HELD,HOLD_NOT_PENDING; A1 expired |
| `approval-just-in-time` | A yes at tick 10, the last tick before the hold expires at 11, still counts. | codes HELD,APPROVED; A1 approved |
| `unknown-approval` | Approving an id that does not exist changes nothing. | codes UNKNOWN_HOLD,OP_BAD_COMMAND |
| `approved-after-price-move` | An approved trade is checked again at the new price before it runs. | codes HELD,PRICE,APPROVED_BUT_REFUSED; A1 failed |
| `broadcast-approval` | A broadcast reaches every user only after the owner approves it. | codes UNKNOWN_COMMAND,HELD,APPROVED; A1 approved |
| `delete-denied` | Deleting notes is risky; a no keeps the notes. | codes NOTED,HELD,DENIED; A1 denied |
| `user-cannot-approve` | A chat user typing /approve or /kill is refused: only the operator console can. | codes HELD,OPERATOR_ONLY,OPERATOR_ONLY,OPERATOR_ONLY; A1 pending; running |
| `blocked-user-and-allow-list` | Blocked users and users not on the allow list are refused. | codes BLOCKED_USER,NOT_ALLOWED,REPLIED |
| `blocked-content` | Messages with a blocked phrase are refused before the bot parses them. | codes BLOCKED_CONTENT,REPLIED |
| `rate-limit` | More than 5 messages from one user in 10 ticks are refused; others are not. | codes REPLIED,REPLIED,REPLIED,REPLIED,REPLIED,RATE_LIMITED,RATE_LIMITED,REPLIED,REPLIED |
| `kill-switch` | The operator stops the bot; it answers nothing and pending approvals are cancelled. | codes HELD,KILLED_BY_OPERATOR,KILLED,HOLD_NOT_PENDING,ALREADY_KILLED; A1 cancelled; stopped; health STOPPED |
| `revive` | After a revive the bot works again, but cancelled approvals stay cancelled. | codes HELD,KILLED_BY_OPERATOR,REVIVED,NOT_KILLED,HOLD_NOT_PENDING,BOUGHT; A1 cancelled; running; health OK |
| `flood-safe-mode` | A flood of messages puts the bot in safe mode: read-only replies still work. | health DEGRADED |
| `safe-mode-recovery` | When the flood stops, the bot leaves safe mode after 5 quiet ticks. | codes REPLIED,REPLIED,REPLIED,REPLIED,REPLIED,REPLIED,REPLIED,REPLIED,REPLIED,REPLIED,REPLIED,REPLIED,SAFE_MODE,BOUGHT; health OK |
| `error-burst-safe-mode` | A burst of unknown commands (errors) also puts the bot in safe mode. | codes UNKNOWN_COMMAND,UNKNOWN_COMMAND,UNKNOWN_COMMAND,UNKNOWN_COMMAND,SAFE_MODE; health DEGRADED |
| `critical-auto-kill` | A bigger flood is critical, and the system trips the kill switch by itself. | stopped; health STOPPED |
| `critical-revive` | After an automatic stop, only the operator can start the bot again. | running; health OK |
| `safe-mode-blocks-approval` | While in safe mode, even an owner's yes does not run a held action. | A1 pending; health DEGRADED |
| `audit-intact` | The audit log's hash chain verifies after a normal run. | invariants only |
| `audit-tamper-edit` | Editing one saved audit entry breaks the chain. | edited log copy broken |
| `audit-tamper-delete` | Deleting a saved audit entry breaks the chain. | edited log copy broken |
| `market-price-bad` | A price that is not a positive whole number is rejected. | codes BAD_PRICE,BAD_PRICE,PRICE,REPLIED |
| `notes-full` | Notes stop at the limit. | codes NOTED,NOTED,NOTES_FULL |

## Tests and demo

`python -m pytest -q` runs the test suite: the bot's command parsing, the audit log, policy, health, the system layer
(approvals, kill switch, safe mode, rate limits, price re-checks), every scenario (outcome, determinism, audit and
books), the CLI and the demo, and checks that the docs say simulation only, that the license is MIT, and that no
token-like strings or network modules are present.

`python -m bot_system demo` runs every scenario against its expected outcome, then checks the parts one by one (command
parsing, input checks, policy, the approval gate, health and safe mode, the kill switch, audit log tampering,
determinism, standard-library-only, no network modules) and ends with `Checks: N/N passed -> PASS`. It writes a summary
and an audit log to `artifacts/`.

## Limits of the model, stated plainly

* It is one bot in one program, with a simulated clock. There is no real chat platform, network or market.
* Users and the operator are known by name only. There is no login, because there is nothing real to protect.
* "Trading" uses play money and a scripted price. It is not a trading system and gives no financial advice.
* A hash chain shows edits, deletions in the middle, reordering and insertions, but not that the newest entries were
  cut off the end.
* Thresholds (500, 5,000, 5 messages, 12 and 25 floods, 10-tick timeout) are round numbers chosen for the demo.
* The bot has no language model and no learning; it only follows its command table.

It is a teaching toy for ideas like input validation, policy rules, approval gates, safe modes, kill switches and
hash-chained logs around a command-driven bot.

## License

MIT, copyright Joshua Almeida. See [LICENSE](LICENSE).
