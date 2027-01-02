# Can gittuf guard the branch in place of our merge gate?

[gittuf](https://github.com/gittuf/gittuf) keeps a repository's rules, approvals and a log of every move of a branch in
the repository itself, all signed. An outside reader asked why Warrant guards branches with code of its own. So we tried
it: version 0.19.0, throwaway repositories and keys, 2027-01-02. `python3 trial.py` runs it again in about ten seconds,
and [output.txt](output.txt) is what it printed.

## What it does by itself

The gittuf column was run; the gate's is what its rules and their tests say.

| Case | gittuf | our gate |
| --- | --- | --- |
| nobody else approved, or only the author, or a key with no role | refuses | refuses |
| the approval was taken back before the merge | refuses | refuses |
| other content than was approved | refuses | refuses |
| a protected path changed without its owner | refuses | refuses |
| a branch rewritten by force | refuses | left to GitHub's ruleset |
| **a branch moved past the rules, seen afterwards** | **refuses** | **does not see it** |
| someone with a role objects to an approved change | verifies: there is nothing to say it with. Taking back an approval that is not one's own succeeds and changes nothing | refuses until the objection is answered |

Two more things our gate decides have no counterpart in gittuf 0.19.0's commands or design document: that the checks are
green, and that a change waited its time of silence. We did not try them.

## What it asks

A root key and a policy; every move of a guarded branch recorded and signed with `gittuf rsl record`, so the gate's own
workflow would need a key that the policy names. A branch must be recorded before its rule is made: its first state has
nobody who approved it, and the first try failed on that.

## The answer

Nothing of ours can go. What the two share (roles, owners' paths, same content) is a few lines of our gate, and it needs
the same records anyway to judge objections. What gittuf has and we lack is the last look: a stranger can tell from the
repository alone that `master` never moved past its rules. Today that rests on GitHub. It is worth adding beside Warrant
once a repository here is hosted where the host is not trusted, and is filed so.
