"""The rule an action is held to, as the operator gave it to this process: an action-policy/1 and an operators/1 file,
named on the command line (`--policy FILE --operators FILE`) or in the configuration (`gate: {policy, operators}`). A
request names the action and nothing else of it, so the agent that asks cannot lower what its action needs. Both files
are read again for every call, as the receiver's trust is."""
from pathlib import Path

from warrant import envelope as EV
from warrant import graph as G
from warrant import verify as V

from .errors import AgentError, need

FILES = ("policy", "operators")


def own(path, flag, problem):
    """The reader's own file named by `flag`, of the shape `problem` finds none in, or AgentError."""
    try:
        doc = V.read_json(Path(path).read_bytes())   # NOSONAR S8707: the reader's own file, named by its operator
        why = problem(doc)
    except (OSError, V.Refusal) as e:
        why = type(e).__name__
    if why:
        raise AgentError("BAD_REQUEST", f"{flag} {path}: {why}")
    return doc


def files(doc, where):
    """`doc` as the pair of files a gate is, or None for no gate: one without the other counts nobody or holds nothing."""
    if doc is None:
        return None
    need(isinstance(doc, dict) and set(doc) == set(FILES) and all(isinstance(doc[k], str) and doc[k] for k in FILES),
         "BAD_REQUEST", f"{where} is a policy file and an operators file, both: the policy counts operators and families by your own "
                        "operators file")
    return {k: doc[k] for k in FILES}


def rules(gate):
    """({action: its rule}, the operators/1) of a gate."""
    return (own(gate["policy"], "policy", EV.policy_problem)["actions"], own(gate["operators"], "operators", G.operators_problem))


def rule_for(cfg, action):
    """((action, its rule), operators/1) for the action a request names. With no gate given to this process, or no rule for
    the action, the action is refused: what nobody wrote a rule for rests on nothing."""
    gate = getattr(cfg, "gate", None)
    need(isinstance(action, str) and action, "BAD_REQUEST", "action is the name of an action of the operator's policy")
    need(gate is not None, "NOT_PERMITTED", "this server was given no action policy, so no action may rest on what it reads: "
         "its operator starts it with --policy FILE --operators FILE (docs/AGENT.md)")
    actions, operators = rules(gate)
    need(action in actions, "NOT_PERMITTED", f"the operator's policy names no action {action!r}: {', '.join(sorted(actions))}")
    why = EV.history_problem(actions[action], operators)
    need(why is None, "BAD_REQUEST", f"operators {gate['operators']}: {why}")
    return (action, actions[action]), operators


def history(rule, stores):
    """What the reader's own `stores` (an iterable of (report, trust keys, records, blobs), each read under its own rules) saw refuted of
    whom, joined by key (graph.refuted_keys); None when the action's rule asks for no history, and then none is read."""
    if rule is None or "max_refuted" not in rule[1]:
        return None
    out = {}
    for store in stores:
        for k, rows in G.refuted_keys(*store).items():
            out[k] = [list(x) for x in sorted({tuple(x) for x in [*out.get(k, ()), *rows]})]
    return out
