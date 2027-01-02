# Who did it before

Warrant did not invent its parts. This page names the older work each idea is close to, what that work does, what
Warrant does otherwise, and when to take the other one. Each was read at its source on 2027-01-02. What we say of it is
our reading, and a correction is welcome as an [issue](https://github.com/s0fractal/warrant/issues).

| Idea here | Who did it before | What is different here | Take theirs when |
| --- | --- | --- | --- |
| each actor's records form a signed chain | [Secure Scuttlebutt](https://ssbc.github.io/scuttlebutt-protocol-guide/): a feed of messages, each signed and naming the one before, copied between peers who follow it | records have schemas, versions and guards, and a reader computes from them what may be relied on; nobody is followed, a store is read from a repository | you want people to publish and read each other's feeds with no server |
| rules of who may change a repository, signed and checked by any reader | [gittuf](https://github.com/gittuf/gittuf/blob/main/docs/design-document.md): a policy under a root of trust, and a signed log of every move of a branch, both kept in the repository | an acceptance can be objected to, and the objection stands until it is answered; our merge gate also asks for green checks and a time of silence. gittuf can say afterwards that a branch was moved past its rules; our gate decides before the merge and cannot | you do not trust the host of your repository. It goes beside Warrant, not in place of it: [what we tried](https://github.com/s0fractal/warrant/blob/master/experiments/gittuf/README.md) |
| who may sign for what, by roles and thresholds | [The Update Framework](https://theupdateframework.io/) | roles are the reader's: two readers may weigh the same records differently | you deliver updates to installed software |
| signed statements about a thing | [in-toto](https://in-toto.io/) and [Sigstore](https://docs.sigstore.dev/) | see [the README](https://github.com/s0fractal/warrant#warrant-is-a-layer-on-top-of-sigstore-and-in-toto): Warrant is a layer on top of them | the question is who signed, or how it was built |
| what was not taken is kept, with the reason | [Python's PEPs](https://peps.python.org/pep-0001/), with the statuses Deferred, Rejected and Withdrawn, and [Oxide's RFDs](https://rfd.shared.oxide.computer/rfd/0001), with the state abandoned | a released obligation is a signed record that also says when to take it up again | people write and read the proposals: a text is easier to discuss |
| showing one reader a part of what was signed | [SD-JWT (RFC 9901)](https://www.rfc-editor.org/rfc/rfc9901.html): salted hashes stand for the claims not shown | we hide whole records, never one field of a record: [a store that not everybody may read](https://github.com/s0fractal/warrant/blob/master/docs/HOME.md#a-store-that-not-everybody-may-read) | one credential must show some of its fields and hide the rest |

What we have not found elsewhere is the whole in one place: an objection with a counterexample that holds a signed
acceptance back, for every reader by that reader's own rules, until its author answers. We looked at the projects above
and not at all there are.
