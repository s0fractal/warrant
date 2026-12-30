"""Why a pull request is not merged, in words: what the merge gate (warrant.gate) would say of it now, who can change that and by what act.

The gate's own reading, never another: the assessment is warrant.gate.survey's, run here on the workspace's checkout, on Git data and on what `gh api` answers.
Nothing is merged, written to the store or sent; Git fetches the base's commit and the pull request's head. Each code is said by the table below,
which a test holds to every code the gate can give."""
import subprocess
import time

from warrant import gate as GT

from .errors import AgentError, need

AUTHOR, REVIEWER, OWNER, TIME, GITHUB = "author", "reviewer", "owner", "time", "github"
_STORE = "Repair the head's store as the detail says, file a new head version and push once."
_HEAD = "File a head version (`warrant.review head`, or act=review-head) as the last commit and push once."
_RULES = "File the rules version that the head's .warrant/v3.json is the projection of (`warrant rules`), or take the change out."
_VERDICTS = "Put the verdicts on a branch of their own from the base's present commit, or drop those named."
# code: (what it means, who can change it, what they do)
MEANS = {
    "NO_ACCEPT": ("No reviewer has accepted the head version yet.", REVIEWER, "Read the change; accept the head version, or file what is wrong with it."),
    "OPEN_FINDING": ("A reviewer's finding stands against the head version.", AUTHOR, "Repair it and file a head version that names the finding in `answers`; or answer it by standing."),
    "FINDING_UNANSWERED": ("A finding on an earlier head version is named by no later one, so silence may not merge this.", AUTHOR, "File a head version that names it in `answers`."),
    "REQUIRES_OPEN": ("The head version requires other work that is not finished.", AUTHOR, "Finish the lineages named, or file a head version that does not require them."),
    "WATCHED_FAMILIES": ("It changes files that more than one model family must stand behind.", REVIEWER, "An actor of another family accepts the head version."),
    "WATCHED_WINDOW": ("It changes watched files, and the window for an objection is still open.", TIME, "Nothing: it ends by itself. A push starts it again."),
    "AWAITS_FAMILY": ("Its author asked that silence never merge it.", REVIEWER, "An actor of another family accepts the head version."),
    "OWNER_VETO": ("Somebody whose challenge stops a merge has challenged the head version.", AUTHOR, "Answer the challenge with a new head version."),
    "OWNER_PATHS": ("It changes files that only the owner merges.", OWNER, "The owner merges it by hand, or those changes go into a pull request of their own."),
    "CHECK_RED": ("A required check failed at the head.", AUTHOR, "Read its log, repair the cause, file a new head version and push."),
    "CHECK_PENDING": ("A required check is still running.", TIME, "Nothing: it ends by itself."),
    "CHECK_MISSING": ("A required check has not started at this head.", GITHUB, "Wait a few minutes. If it never starts, see whether the pull request conflicts with its base: GitHub then starts none."),
    "CHECK_AMBIGUOUS": ("Another workflow reports a check of the required name.", AUTHOR, "Rename that other check."),
    "NO_REVIEW": ("The head's store has no review of this pull request.", AUTHOR, "File its opening (act=review-open) and a head version, and push."),
    "NO_HEAD": ("The review is open and names no commit yet.", AUTHOR, _HEAD),
    "HEAD_FORK": ("The review has two histories, so no version is its head.", AUTHOR, "Close this pull request and open the change again under a new number: a fork stays."),
    "HEAD_COMMIT": ("The commit or tree that the head version names is not there as it says.", AUTHOR, _HEAD),
    "HEAD_NOT_ANCESTOR": ("The commit the head version names is not in the pull request's history: the branch was rewritten.", AUTHOR, _HEAD),
    "HEAD_UNREADABLE": ("The head's tree or store cannot be read.", AUTHOR, _STORE),
    "HEAD_MOVED": ("The pull request got a new commit while this was read.", TIME, "Ask again."),
    "TAIL_CHANGES": ("Something beside records changed after the commit under review.", AUTHOR, _HEAD),
    "TAIL_BLOB_UNCITED": ("A stored file was added that no added record names.", AUTHOR, "Take it out, or file the record that cites it."),
    "TAIL_RECORD_UNREVIEWED": ("Records were added after the commit under review that are neither verdicts nor about this review.", AUTHOR, _HEAD),
    "RECORDS_REMOVED": ("Records that the base or this branch held are gone from the head.", AUTHOR, "Bring them back: a store only grows."),
    "STORE_ENTRY": ("A file under .warrant is not what its place says.", AUTHOR, _STORE),
    "GIT_OBJECT": ("A file of the head's store is named by its tree and is not among the objects Git has here.", AUTHOR, "Push it, if it is missing on GitHub too; where only this clone lacks it, fetch it and ask again."),
    "STORE_PROBLEMS": ("Read under the base's rules, the head's store has a rejected line or a problem.", AUTHOR, _STORE),
    "STORE_NOT_CANONICAL": ("The records are not in canonical order, as after a merge.", AUTHOR, "Run `warrant fmt`, commit, file a head version and push."),
    "BASE_CONFIG": ("The base's own merge.json or rules cannot be read, so nothing is judged.", OWNER, "The base is repaired first; this change waits."),
    "BASE_RULES": ("The base's rules file does not follow from its records, so nothing is judged under it.", OWNER, "The base is repaired first; this change waits."),
    "RULES_PROJECTION": ("The head's rules file is not what its rules records say.", AUTHOR, _RULES),
    "RULES_CHAIN": ("The head's rules do not go on from the base's.", AUTHOR, _RULES),
    "RULES_SIGNER": ("The rules version is signed by a key that it takes away itself.", AUTHOR, "Another holder of the role signs it."),
    "RULES_VETO": ("The rules version is challenged.", AUTHOR, "Answer the challenge with a new rules version."),
    "RULES_GUARD": ("The head brings a rules version with a guard, as if it had to wait for someone's word.", AUTHOR, "File the rules version without a guard: the pull request is what accepts it."),
    "RULES_FORK": ("The rules have two next versions.", AUTHOR, _RULES),
    "RULES_TWO": ("The head holds two lineages of rules.", AUTHOR, _RULES),
    "RULES_GENESIS": ("The first rules record does not say what the base's rules are.", AUTHOR, _RULES),
    "RULES_UNRECORDED": ("The rules file changed and no record says so.", AUTHOR, _RULES),
    "REVERT_NOT_EXACT": ("It calls itself the gate's revert and does not undo exactly that merge.", AUTHOR, "Open it as an ordinary change with a review."),
    "VERDICTS_FORK": ("A pull request of verdicts comes from another repository.", AUTHOR, _VERDICTS),
    "VERDICTS_BRANCH": ("A pull request of verdicts is on a branch of another name than the gate takes.", AUTHOR, _VERDICTS),
    "VERDICT_NOT_NEW": ("The base holds a verdict of it already.", AUTHOR, _VERDICTS),
    "VERDICT_NOT_DUE": ("A verdict of it is on a version that waits for none, or no longer.", AUTHOR, _VERDICTS),
    "PR_DRAFT": ("It is a draft.", AUTHOR, "Mark it ready for review."),
    "PR_NOT_OPEN": ("It is closed or merged.", AUTHOR, "Nothing is due. To take the change up again, open a new pull request."),
    "PR_BASE": ("It is into another branch than the gate merges into.", AUTHOR, "Change its base branch."),
    "PR_HOLD": ("It carries the label that holds a merge.", OWNER, "Whoever set the label takes it off."),
    "GATE_HOLD": ("All merges are held by the repository's variable.", OWNER, "The owner takes the hold off."),
    "GATE_ERROR": ("The gate failed on it: a defect of the gate.", OWNER, "File it as a finding against the gate, with what the detail says."),
}


def moments(root, b, a, checks):
    """The moments still ahead at which something that stops `a` ends by itself, in order: a window of the gate's rules, by the clock its required checks completed on (a
    change two families stand behind waits another than one that silence merges, and each tier has its own), and the fuse of a veto nobody reproduced."""
    done = GT.checks_completed(b.gate["required"], checks, a.pr["head"])
    hours = {b.gate[t][k] for t in (GT.WATCHED, GT.CONSTITUTIONAL, GT.SOLO) for k in ("window_hours", "solo_window_hours") if k in b.gate.get(t, {})}
    ends = {done + h * 3600 for h in hours} if done is not None else set()
    if ends and a.facts.get("active_fuses"):
        recs = GT.assess_snapshot(b, GT.store_at(root, a.pr["head"])[0])["_recs"]
        fuses = {b.gate[t][GT.FUSE_HOURS] for t in (GT.WATCHED, GT.CONSTITUTIONAL, GT.SOLO) if b.gate.get(t, {}).get(GT.FUSE_HOURS) is not None}
        ends |= {recs[c]["at"] + h * 3600 for c in a.facts["active_fuses"] for h in fuses}
    return sorted({max(int(x), int(time.time())) for x in ends})


def held_at(root, commit):
    """The bytes of the store in the tree of `commit`, its records and its blobs, as Git knows them: none is read (config.held is this of a store on the disk), and no
    entry is judged: a link, a name that is no UTF-8, or a file whose bytes Git lacks (no size, `BAD`) is the gate's to refuse, with its own reason."""
    said = subprocess.run(["git", "--no-replace-objects", "-C", root, "ls-tree", "-r", "-l", "-z", "--full-tree", commit, "--", GT.RECORDS, GT.BLOBS], capture_output=True, check=True).stdout
    return sum(int(size) for _, typ, _, size in (row.split(b"\t", 1)[0].split() for row in said.split(b"\0") if row) if typ == b"blob" and size.isdigit())


def told(a, then=None, at=None):
    """The assessment `a` in words. `then`: the gate's assessment of the same at `at`, the first moment it would merge with nobody saying more, or the last at which a
    window ends. If it merges there, `silent_from` is that moment; what stands in the way there alone (a finding passed over) is a reason already now."""
    waits = not a.eligible and then is not None and then.eligible
    reasons = a.reasons + [r for r in (then.reasons if then is not None else []) if r[0] not in a.codes()]
    return {"pr": a.pr["number"], "head": a.pr["head"], "base": a.base, "mergeable": a.eligible, "silent_from": at if waits else None,
            "reasons": [{"code": c, "means": MEANS[c][0], "who": MEANS[c][1], "do": MEANS[c][2], "detail": d} for c, d in reasons],
            "note": ("The gate would take it: it merges on its next run, which GitHub starts when it gets to it." if a.eligible else
                     "It has the acceptances it needs: it merges by itself from `silent_from` on (seconds since the epoch)." if waits and not {"NO_ACCEPT", "WATCHED_FAMILIES"} & set(a.codes()) else
                     "Another family's acceptance merges it once what ends by itself has ended (a window, or the fuse of a veto), or silence does from `silent_from` on (seconds since the epoch)."
                     if waits and {"WATCHED_WINDOW", "OWNER_VETO"} & set(a.codes()) else
                     "Another family's acceptance merges it, or silence does from `silent_from` on (seconds since the epoch)." if waits else
                     "Another family's acceptance merges it once every other reason is gone; silence as things stand does not."),
            "not_read": "The repository's variable that holds all merges; and whether the change is right: this is what the gate reads, at one moment."}


def blocked(api, cfg, req):
    api._closed(req, ("workspace", "pr"))
    pr = req["pr"]
    need(isinstance(pr, int) and not isinstance(pr, bool) and pr > 0, "BAD_REQUEST", "pr is a pull request number")
    ws = cfg.workspace(req["workspace"])
    ws.permit("context")
    need(ws.repo is not None, "BAD_REQUEST", f"workspace {ws.name!r} is a store alone: a pull request needs a repository checkout")

    def admit(root, commit):                           # by its size, before a record of it is read (docs/V3.md §13): an earlier commit of the branch too
        try:
            ws.admit(held_at(root, commit))
        except AgentError as e:
            raise GT.NotAdmitted(e) from None
    try:
        with GT.reading_once(admit):                   # a pull request is assessed at more than one moment, on the same bytes
            return _blocked(pr, str(ws.repo))
    except GT.NotAdmitted as e:
        raise e.args[0] from None


def _blocked(pr, root):
    def admitted(commit):
        GT._admit(root, commit)
        return commit
    try:
        here = GT.Base(root, admitted(GT.git(root, "rev-parse", "HEAD").decode().strip()))       # names the repository and its base branch
        hub, checks = GT.GitHub(here.repository), {}
        tip = GT._sha(hub.tip(here.gate["base"]))
        try:
            GT.git(root, "rev-parse", "--verify", "--quiet", f"{tip}^{{commit}}")
        except subprocess.CalledProcessError:
            GT.git(root, "fetch", "--no-tags", "--quiet", "origin", tip)
        b = GT.Base(root, admitted(tip))
        ask, until = hub.checks, GT.presence_until(root, b, hub)
        hub.checks = lambda sha: checks.setdefault(sha, ask(admitted(sha)))              # asked once the head is fetched, before it is assessed
        found, then, at = GT.survey(root, b, hub, {pr}, present_=GT.brake_after(b, until)), None, None
        if not found:                                  # not among the open ones into the base: what it is says why
            a = GT.Assessment(hub.pull(pr), tip)
            a.reasons += GT.pr_reasons(b, a.pr)
            need(a.reasons, "REFUSED", "the pull request was opened, or put on this base, while it was read: ask again")      # never "mergeable" of what nobody assessed
            found = [a]
        a = found[0]
        for at in moments(root, b, a, checks[a.pr["head"]]) if not a.eligible and a.pr["head"] in checks else ():
            then = GT._assess_one(root, b, a.pr, checks[a.pr["head"]], False, GT.brake_after(b, until, now=at), now=at)       # as the gate itself asks, an error a reason; who is present now may not be then
            if then.eligible:
                break
    except GT.Refused as e:
        raise AgentError("REFUSED", str(e), gate=e.code) from None
    except (OSError, subprocess.CalledProcessError) as e:
        raise AgentError("REFUSED", f"git or gh could not be asked: {type(e).__name__}") from None
    except (ValueError, LookupError, TypeError, AttributeError) as e:                # an error of the gate's own on the pull request is GATE_ERROR above: what is left is an answer of another shape
        raise AgentError("REFUSED", f"git or gh answered something else than was asked: {type(e).__name__}") from None
    return told(a, then, at)
