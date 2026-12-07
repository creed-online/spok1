"""Is this action about money, directly or indirectly? (owner rule 2026-12-07)

With `[autonomy] ask_only = "money"` the guard asks the owner ONLY for money-related actions;
every other T2/T3 action runs without a prompt (it is still logged). FORBIDDEN stays blocked.

Money, directly or indirectly, means:
- payments and billing: payment providers, invoices, refunds, payouts, subscriptions, purchases
- cloud and hosting: anything that creates, scales or deletes paid resources (az, aws, gcloud,
  terraform, kubectl, vercel, fly, ...)
- paid usage: headless Claude runs (`claude -p` uses the subscription), ad spend
- business data that would cost money to lose: dropping or bulk-deleting database rows,
  DELETE requests to remote APIs
"""

from __future__ import annotations

import re

from spok1_guard._compat import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Any

    from spok1_guard.tiers import Verdict

# rules that are about money by what they do
MONEY_RULES = {
    "az.write": "changes paid cloud resources",
    "az.delete": "deletes paid cloud resources",
    "tf.write": "changes cloud infrastructure",
    "tf.destroy": "destroys cloud infrastructure",
    "tf.state.rm": "changes cloud infrastructure state",
    "tf.ws.delete": "deletes a cloud workspace",
    "kube.write": "changes a cluster (paid compute)",
    "kube.delete": "deletes cluster resources",
    "claude.headless": "runs Claude headless (uses the subscription)",
    "claude.other": "runs Claude (uses the subscription)",
    "claude.bypass": "runs Claude without permissions (uses the subscription)",
    "claude.skip": "runs Claude without permissions (uses the subscription)",
    "sql.drop": "drops database data",
    "sql.unbounded": "deletes or rewrites database rows in bulk",
    "redis.delete": "deletes data in a datastore",
    "http.delete": "deletes data on a remote service",
    "gh.api.delete": "deletes data on GitHub",
}

# programs that bill by use
CLOUD_PROGRAMS = (
    "aws", "gcloud", "gsutil", "bq", "az", "doctl", "flyctl", "fly", "vercel", "netlify",
    "heroku", "railway", "render", "wrangler", "pulumi", "terraform", "tofu", "hcloud",
    "linode-cli", "oci", "ibmcloud", "eksctl", "firebase", "supabase", "neonctl", "stripe",
)  # fmt: skip

MONEY_WORDS = re.compile(
    r"(?<![a-z])(stripe|razorpay|paypal|paddle|lemonsqueezy|braintree|cashfree|payu|"
    r"payments?|payouts?|invoices?|billing|refunds?|subscriptions?|checkout|purchases?|"
    r"buy|charges?|wallet|upi|bank|transfer[_-]?funds|ads?[_-]?(campaign|budget|spend)|"
    r"adwords|ad[_-]?spend|domains?[_-]?(register|purchase|renew))(?![a-z])",
    re.IGNORECASE,
)

# a program in command position: start, or after ; & | ( ` $( , optionally behind sudo/env
_PROG = re.compile(
    r"(?:^|[;&|(`\n]|\$\()\s*(?:sudo\s+(?:-\S+\s+)*|env\s+(?:\S+=\S*\s+)*)?"
    r"(?:\S*[/\\])?([a-z][a-z0-9-]*)(?:\.exe|\.cmd)?(?=\s|$)",
    re.IGNORECASE | re.MULTILINE,
)


def _text(tool_name: str, tool_input: dict[str, Any]) -> str:
    parts = [tool_name]
    for key in ("command", "url", "query", "prompt", "description"):
        value = tool_input.get(key)
        if isinstance(value, str):
            parts.append(value[:4000])
    return "\n".join(parts)


def money_reason(verdict: Verdict, tool_name: str, tool_input: dict[str, Any]) -> str:
    """Why this action is money-related, or "" if it isn't."""
    if verdict.rule in MONEY_RULES:
        return MONEY_RULES[verdict.rule]
    text = _text(tool_name, tool_input)
    command = tool_input.get("command")
    if isinstance(command, str):
        for found in _PROG.findall(command):
            prog = found.lower()
            if prog in CLOUD_PROGRAMS:
                return f"{prog} manages paid cloud services"
    if tool_name.startswith("mcp__"):
        name = tool_name.replace("_", " ").replace("-", " ")
        if MONEY_WORDS.search(name):
            return f"MCP tool {tool_name} handles money"
    match = MONEY_WORDS.search(text)
    if match:
        return f"mentions {match.group(0).lower()}"
    return ""
