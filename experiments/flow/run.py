"""Start work only where it says what it is for, how much it may take and until when, and measure it (README.md; WAR-22).

    python3 experiments/flow/run.py --root DIR --meter ACTOR --key SEED --by ACTOR --what TEXT --grant ID --limit 90m [--beside CHECKOUT ...] -- COMMAND ...
    python3 experiments/flow/run.py --root DIR --meter ACTOR --key SEED --by ACTOR --what TEXT --unplanned "why" [--limit 90m] -- COMMAND ...

The launcher signs, not the agent: before the command a spend@1 that is `running` and holds its limit, after it a version
that says the seconds it took. A run that never came back stays `running`: not measured, never zero. The command ends
within its limit: what the limit holds is all it is charged, so its process group is told to end ten seconds before (of a short
limit, a quarter of it before) and is ended in time. Exit: the command's own, 124 when the limit ended it, 2 when it was
not started, 125 when it ran and that could not be written down: it is not to be run again for that."""
import argparse
import math
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent)]

import flow as F                            # noqa: E402  (it puts the repository's root on the path)
from warrant import plain as PL             # noqa: E402
from warrant import records as R            # noqa: E402
from warrant import sources as SRC          # noqa: E402
from warrant.repo import Failed, Repo, load_key       # noqa: E402
from warrant.store import Refused           # noqa: E402

GRACE, SLACK, LATE, UNTOLD, UNITS = 10, 0.5, 124, 125, {"s": 1, "m": 60, "h": 3600}      # SLACK: seconds left to end a group by force and to see it gone


class Unbegun(Exception):
    """The command never started."""


class Untold(Exception):
    """The command ran, and the store did not take the record of it."""


def seconds(word):
    m = re.fullmatch(r"([1-9][0-9]{0,6})([smh])", word)
    if not m:
        raise Refused(f"{word!r} is no limit: 90m, 2h or 45s")
    return int(m[1]) * UNITS[m[2]]


def grant_of(rep, word):
    """The grant a full id or 8 and more digits of one names."""
    met = sorted({L for L, lin in rep["lineages"].items() if lin["schema"] == "grant@1" for v in lin["versions"] if len(word) >= 8 and v.startswith(word)})
    if len(met) != 1:
        raise Refused(f"{word!r} names {len(met)} grants of this store")
    return met[0]


def may_start(rep, cycle, outside, grant, by, limit, now):
    """Why work on `grant` may not start, or None."""
    f, L = F.flow(rep, cycle, outside), grant
    n = F.find(f, L)
    if n is None:
        why = next((x["why"] for x in f["idle"] if x["id"] == L), "a person has not accepted it" if any(x["id"] == L for x in f["waiting"]) else f"its source does not flow in {cycle}")
        return f"{L[:12]} gives nothing: {why}"
    if not n["live"]:
        return f"{L[:12]} gives nothing in {cycle}: {n['why']}"
    if n["to"] != by:
        return f"{L[:12]} was given to {n['to']}, not to {by}"
    if n["currency"] != "s":
        return f"{L[:12]} is in {n['currency']}, and this launcher measures seconds"
    room = F.room(f, L)
    if room is None or limit > room:
        held = f" ({F.amount(n['held'], 's')} is held by what runs)" if n["held"] else ""
        less = f"start less of it now (--limit up to {room}s), or " if room is not None and room > 0 else ""
        return (f"{L[:12]} has {F.amount(max(room, 0), 's')} left in {cycle}{held}, less than {F.amount(limit, 's')}. What you may do: {less}wait for the next week, or ask for a larger share: "
                f"flow.py file grant@1 with --lineage {L[:12]} and --why; where all is given out, whoever holds another share files a smaller one, and the person says yes to both" if room is not None else
                f"a run without a limit is under way on {L[:12]}")
    return _outruns(L, n["until"], limit, now)


def _outruns(L, until, limit, now):
    return f"{L[:12]} ends with {until}, before the limit would" if now + limit > F.ends(until) else None


def _turned(cycle, now):
    """Why work counted to `cycle` may not begin at `now`, or None."""
    return None if F.cycle_of(now) == cycle else f"{cycle} ended before the work could begin: nothing was started. Run it again, in {F.cycle_of(now)}"


def file(repo, meter, key, body, lineage=None, admit=None):
    trust, profile, _ = repo.config()
    r = dict(F.entity("spend@1", body, lineage), actor=meter, at=int(time.time()))
    return repo.store.extend([r], key, trust, profile=profile, no_earlier=True, admit=admit, joined=SRC.joined(repo.root))[0]


def launch(root, meter, key, by, what, command, grant=None, limit=None, unplanned=None, others=(), grace=GRACE):
    """Run `command` under a grant, or unplanned and saying why; (its exit status, the spend's first record)."""
    repo = Repo(root)
    if (grant is None) == (not (unplanned or "").strip()):
        raise Refused("name the grant it is done under (--grant), or say why there is none (--unplanned)")
    if grant is not None and limit is None:
        raise Refused("work under a grant names the most it may take (--limit)")
    if limit is not None and limit < 1:
        raise Refused("a limit is a second at least (--limit)")
    _, profile, _ = repo.config()
    if meter not in profile["roles"].get(F.METER, []):
        raise Refused(f"{meter} is no meter of this store ({F.METER})")
    cycle = F.cycle_of(time.time())
    grant = grant if grant is None else grant_of(repo.report(), grant)
    until = []                              # the last cycle of the grant, as the store had it when the promise was let in

    def admit(snap, signed):                # under the writers' lock: two launchers never promise the same hour
        if grant is not None:                                   # with the stores each names: a run that only one of them holds is under way too
            rep, missed = F.read(repo.root, snap)
            outside = F.beside(others, missed)
        now = max(time.time(), signed[0]["at"])                 # the reading and the lock may have taken long: what counts is when it starts
        why = _turned(cycle, now)
        if why or grant is None:
            return [why] if why else []
        if missed:                                              # what was not read is not taken for nothing
            return [f"what it may take cannot be told without what was not read: {'; '.join(missed)}"]
        why = may_start(rep, cycle, outside, grant, by, limit, now)
        if not why:
            until.append(rep["_recs"][rep["lineages"][grant]["effective"]]["body"]["until"])
        return [why] if why else []
    body = {"state": "running", "grant": grant, "cycle": cycle, "currency": "s", "limit": limit, "what": what, "by": by, "unplanned": unplanned}
    first = file(repo, meter, key, body, admit=admit)
    began, status, why = None, None, None

    def told(*_):                           # once: told again while it ends the group and writes down what it took, it does both all the same
        for sig in before:
            signal.signal(sig, signal.SIG_IGN)
        raise KeyboardInterrupt
    before = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP) if signal.getsignal(sig) != signal.SIG_IGN}
    try:
        for sig in before:
            signal.signal(sig, told)
        now = time.time()                   # to write the promise down took time too: a run that may no longer begin takes none of it
        why = _turned(cycle, now) or (_outruns(grant, until[0], limit, now) if grant is not None else None)
        if why:
            raise Refused(why)
        began = time.monotonic()
        try:
            status = _run(command, limit, grace)
        except Unbegun as e:                # no second of anybody's was spent (Codex 1fbc7d92 on #906)
            print(PL.lines([f"it could not begin: {e}"]), file=sys.stderr)
            status, began, why = 127, None, "the command could not begin"
    finally:                                # also when it could not begin, and when the launcher itself is told to end
        took = 0 if began is None else math.ceil(time.monotonic() - began)
        try:
            file(repo, meter, key, dict(body, state="measured", amount=took, exit=status), first)
        except (Refused, Failed, R.Invalid, OSError) as e:
            why_not = str(e).split(". ")[0]                     # without the store's advice to do it again: the work is done
            if began is None:
                raise Refused(f"{why or 'it was told to end'}; and its promise {first[:12]} could not be settled at nothing: {why_not}") from e
            raise Untold(f"it ran for {F.amount(took, 's')} and ended with {status}, which could not be written down: {why_not}. Do not run it again for that: "
                         f"see what the store says of the spend {first[:12]}, and let its meter settle it") from e
        finally:
            for sig, was in before.items():
                signal.signal(sig, was)
    return status, first


def _run(command, limit, grace):
    """The exit status of `command`; Unbegun where nothing of it ran. All of it, its ending too, fits in `limit` seconds from now."""
    began = time.monotonic()
    slack = 0 if limit is None else min(SLACK, limit / 4)
    grace = grace if limit is None else min(grace, limit / 4)
    try:
        p = subprocess.Popen(command, start_new_session=True)
    except (OSError, ValueError) as e:
        raise Unbegun(str(e)) from None
    try:
        return p.wait(None if limit is None else max(0, began + limit - grace - slack - time.monotonic()))
    except subprocess.TimeoutExpired:
        print("the limit ended it", file=sys.stderr)            # said here: a command may exit with 124 of its own
        return LATE
    finally:
        _end(p, grace)


def _end(p, grace):
    """Nothing the command began in its group goes on after it."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(p.pid, sig)
        except (ProcessLookupError, PermissionError):       # nobody is left in the group (macOS says EPERM of a group of the ended)
            break
        until = time.monotonic() + grace
        while time.monotonic() < until and _alive(p):
            time.sleep(0.02)
    p.wait()


def _alive(p):
    p.poll()
    try:
        os.killpg(p.pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], prog="run.py")
    for k in ("root", "meter", "key", "by", "what"):
        p.add_argument(f"--{k}", required=True)
    for k in ("grant", "limit", "unplanned"):
        p.add_argument(f"--{k}")
    p.add_argument("--beside", action="append", default=[])
    p.add_argument("command", nargs=argparse.REMAINDER)
    a = p.parse_args(argv)
    command = a.command[1:] if a.command[:1] == ["--"] else a.command
    try:
        if not command:
            raise Refused("name the command after --")
        status, _ = launch(a.root, a.meter, load_key(a.key, a.root), a.by, a.what, command, a.grant,
                           seconds(a.limit) if a.limit else None, a.unplanned, a.beside)
        return status if status >= 0 else 128 - status
    except (Refused, Failed, R.Invalid) as e:
        print(PL.lines([f"NOT STARTED {e}"]), file=sys.stderr)
        return 2
    except Untold as e:
        print(PL.lines([f"NOT WRITTEN DOWN {e}"]), file=sys.stderr)
        return UNTOLD
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
