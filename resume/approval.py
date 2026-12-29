"""
resume/approval.py — Per-bullet diff view and approval flow for LLM-generated rewrites.

Change types that need explicit approval (critical):
  reframed | strengthened | quantified

Automatically handled (no prompt):
  unchanged  → auto-accepted
  gap_flagged → displayed as an informational warning, no accept/reject

Approval statuses written back to each change dict:
  accepted | rejected | edited | skipped | flagged
"""
import difflib

from rich.console import Console
from rich.prompt import Prompt
from rich.text import Text

console = Console()

# change_types that require the user to explicitly accept or reject
_CRITICAL_TYPES = frozenset({"reframed", "strengthened", "quantified"})


def display_diff(original: str, rewritten: str) -> None:
    """
    Render a word-level diff between two strings in git-diff style.

    Removed words appear in red (strikethrough), added words in green.
    Unchanged words are shown in normal style on both lines.
    """
    orig_words = original.split()
    new_words = rewritten.split()
    matcher = difflib.SequenceMatcher(None, orig_words, new_words, autojunk=False)

    orig_styled = Text()
    new_styled = Text()

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            chunk = " ".join(orig_words[i1:i2])
            orig_styled.append(chunk + " ")
            new_styled.append(chunk + " ")
        elif tag == "delete":
            orig_styled.append(" ".join(orig_words[i1:i2]) + " ", style="red strike")
        elif tag == "insert":
            new_styled.append(" ".join(new_words[j1:j2]) + " ", style="green bold")
        elif tag == "replace":
            orig_styled.append(" ".join(orig_words[i1:i2]) + " ", style="red strike")
            new_styled.append(" ".join(new_words[j1:j2]) + " ", style="green bold")

    console.print("  [red]-[/red] ", end="")
    console.print(orig_styled)
    console.print("  [green]+[/green] ", end="")
    console.print(new_styled)


def run_approval_flow(changes: list[dict]) -> list[dict]:
    """
    Interactive per-bullet approval flow.

    For each LLM-proposed critical change, shows a before/after diff and prompts:
      [A]ccept  [R]eject  [E]dit  [S]kip all remaining

    Unchanged bullets are auto-accepted silently.
    Gap-flagged items are displayed as warnings (no accept/reject decision needed).

    Returns the full annotated list with a 'status' key added to every change.
    The caller is responsible for filtering to only approved (accepted/edited) bullets
    and for checking whether any critical changes were skipped (has_unapproved).
    """
    if not changes:
        return []

    results: list[dict] = []
    skip_rest = False
    counts = {"accepted": 0, "rejected": 0, "edited": 0, "skipped": 0, "flagged": 0}

    critical_changes = [c for c in changes if c["change_type"] in _CRITICAL_TYPES]
    total_critical = len(critical_changes)
    reviewed = 0

    for change in changes:
        change_type = change["change_type"]
        original = change["original"]
        rewritten = change["rewritten"]
        reasoning = change.get("reasoning", "")

        # Auto-accept bullets the model left unchanged
        if change_type == "unchanged" or original == rewritten:
            results.append({**change, "status": "accepted"})
            counts["accepted"] += 1
            continue

        # Display gap flags as warnings — no approval decision required
        if change_type == "gap_flagged":
            console.print(f"\n  [yellow bold]GAP FLAG[/yellow bold]  {original}")
            console.print(f"  [dim]{reasoning}[/dim]")
            results.append({**change, "status": "flagged"})
            counts["flagged"] += 1
            continue

        # User already chose S — mark remaining critical changes as skipped
        if skip_rest:
            results.append({**change, "status": "skipped"})
            counts["skipped"] += 1
            continue

        reviewed += 1
        console.print(
            f"\n[bold]Change {reviewed} of {total_critical}[/bold]"
            f"  [dim]type: {change_type}[/dim]"
        )
        display_diff(original, rewritten)
        console.print(f"  [dim]Reason: {reasoning}[/dim]")

        while True:
            raw = Prompt.ask(
                "\n  [bold][A]ccept  [R]eject  [E]dit  [S]kip all[/bold]",
                default="a",
                console=console,
            ).strip().lower()

            if raw in ("a", "accept"):
                results.append({**change, "status": "accepted"})
                counts["accepted"] += 1
                break

            elif raw in ("r", "reject"):
                # Rejected: keep original, but record the proposed rewrite
                results.append({**change, "rewritten": original, "status": "rejected"})
                counts["rejected"] += 1
                break

            elif raw in ("e", "edit"):
                user_version = Prompt.ask(
                    "  Your version",
                    default=rewritten,
                    console=console,
                ).strip()
                final = user_version if user_version else rewritten
                results.append({**change, "rewritten": final, "status": "edited"})
                counts["edited"] += 1
                break

            elif raw in ("s", "skip"):
                # Skip this one and all remaining critical changes
                results.append({**change, "status": "skipped"})
                counts["skipped"] += 1
                skip_rest = True
                break

            else:
                console.print("  [yellow]Please enter A, R, E, or S.[/yellow]")

    console.print(
        f"\n[bold]Review complete[/bold]  "
        f"[green]{counts['accepted']} accepted[/green]  "
        f"[red]{counts['rejected']} rejected[/red]  "
        f"[cyan]{counts['edited']} edited[/cyan]  "
        f"[dim]{counts['skipped']} skipped[/dim]"
        + (f"  [yellow]{counts['flagged']} gaps flagged[/yellow]" if counts["flagged"] else "")
    )

    return results


def has_unapproved_critical(changes: list[dict]) -> bool:
    """Return True if any critical change was skipped (not yet reviewed by the user)."""
    return any(
        c["change_type"] in _CRITICAL_TYPES and c.get("status") == "skipped"
        for c in changes
    )


def approved_only(changes: list[dict]) -> list[dict]:
    """Return only the accepted and edited changes (the approved subset)."""
    return [c for c in changes if c.get("status") in ("accepted", "edited")]
