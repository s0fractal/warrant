"""Static meanings of the words warrant-agent/3 answers with (`explain`): what each means here and what
it does not establish. Nothing in this table comes from a record, a request or the configuration; a
test holds it to the engine's and the interface's tuples (every word they can answer with has an entry)."""

from .blocked import MEANS

NOT_TRUTH = "It does not establish that the record's text or evidence is true."
NOTHING_WRITTEN = "Nothing was written."
TERMS = {
    # reliance of a lineage (docs/V3.md §10)
    "ELIGIBLE": ("Under this receiver's trust and profile the lineage is not forked, its effective version exists and "
                 "no counted challenge stands against it.",
                 "It does not establish that the source is complete (completeness stays UNATTESTED). " + NOT_TRUTH),
    "CHALLENGED": ("A challenge this receiver counts stands against the lineage's effective version.",
                   "It does not establish that the challenge is right; it holds reliance until a successor is effective."),
    "STALE": ("In a repository's checkout: the lineage is a claim whose every claims checker acceptance names a commit "
              "where its witness or mutant files are not the bytes at this checkout's HEAD (warrant.drift, G14). It is "
              "not ELIGIBLE until the checker accepts it again at a commit holding those bytes.",
              "It does not establish that the claim is false: only that what was checked is not what is here."),
    "PINS_NOT_CHECKED": ("Read with no checkout beside the store: the lineage's effective version has a pinned "
                         "acceptance (one naming files at a commit, warrant.drift pinned), and nobody compared those "
                         "files with a tree, so it is not shown ELIGIBLE (docs/V3.md §10).",
                         "It does not establish that the pins are stale: read the store in a checkout to know."),
    "FORK": ("Two admitted versions succeed the same version: the lineage has no leaf and no state (§3). As a lineage "
             "verdict, every branch is listed and nothing is excluded.", "Neither branch is preferred."),
    # guard verdicts (§6)
    "PENDING": ("The version's guard waits: `waiting` names the attests by roles, or the required lineages not yet "
                "closed. As reliance: no version of the lineage is effective yet.", "Nothing is credited while it waits."),
    "MET": ("Enough distinct actors holding the guard's roles, none the version's own actor, attested it with the "
            "match, and every lineage it requires is closed.", "It rests on those actors' signatures. " + NOT_TRUTH),
    "NONE": ("The version has no guard and enters no closed state: it is effective as filed.", NOT_TRUTH),
    "OK": ("The lineage does not fork.", "It says nothing about its state."),
    # bases (§9)
    "SIGNED": ("A signature over the record's id verifies under a key this receiver's trust binds to its actor.",
               "The trust binds keys to actors; it authorizes nothing. " + NOT_TRUTH),
    "MIGRATED": ("The record has no signature; a migration@1 attest by an actor this receiver's profile names as "
                 "migrator lists it in its map.", "It is never a signature by the record's actor."),
    "UNSIGNED": ("A record with no signature that no accepted migration lists: rejected.", "Not credited."),
    "BAD_SIGNATURE": ("No signature of the record verifies under a key the trust binds to its actor: rejected.",
                      "It does not establish intent; another receiver's trust may bind another key."),
    "KEY_ENDED": ("Signed by a key this receiver's trust has ended, and not among the records of it that still count: rejected.",
                  "It does not say who signed it: its owner late, or whoever took the key."),
    "UNATTESTED": ("Completeness of the source: nothing shows that the view holds every record that exists.",
                   "A result never says nothing else was filed."),
    # problems (§§3-4, 9)
    "LINEAGE_BROKEN": ("A version names a predecessor that is not an admitted version of its kind and schema: it is "
                       "in no lineage.", "The record is still listed."),
    "LINEAGE_NOT_AUTHOR": ("A successor filed by an actor the schema does not allow for its state (the root's actor, "
                           "or the roles `successors` names): excluded.", "The record is still listed."),
    "LINEAGE_BACKDATED": ("A successor dated before what it succeeds. It still counts: the id witnesses the order.",
                          "Claimed time orders nothing."),
    "SCHEMA_NOT_COUNTED": ("A schema record whose body is not a schema body: no record is read under it. A valid "
                           "schema short of its quorum is not this problem; it waits in schemas_pending.",
                           "It may count for another receiver."),
    "SCHEMA_CONFLICT": ("A schema lineage forks, or two counted schema lineages name one name: every record of that "
                        "name is invalid until one is retired.", "Neither schema is preferred."),
    "INVALID": ("A record's body does not fit the schema this receiver counts, or its guard is weaker than the "
                "schema's minimal guard: listed, counted nowhere.", "It may be valid for another receiver."),
    "MIGRATION_MAP": ("A migration attest whose target is not a map blob in the view: it vouches for nothing.",
                      "Not credited."),
    "line": ("A line that is not a canonical {record, sig}, not a record, or too long: rejected.", "Not read."),
    # a reference read across stores (warrant/across.py)
    "ELSEWHERE": ("A store holding the citing record does not hold what it cites; the stores named do. Each reads it "
                  "under its own trust and profile.", "No store's verdict counts for another."),
    "UNAVAILABLE": ("No store read here holds what the record cites.", "It does not say it does not exist: an unregistered "
                    "or unreadable store may hold it, and completeness stays UNATTESTED."),
    # what `rely` answers (warrant_agent/rely.py)
    "RELY": ("The version in force is accepted as its guard requires, nothing counted stands against it, and the files its acceptances pin, if any, are the same bytes at this address.",
             "It is the publisher's own rule met by the publisher's own actors: no audit, no permission to act, and nothing of a later release. " + NOT_TRUTH),
    "RELY ON RECORDS": ("As RELY, but not all file bytes that its acceptances pin were compared here.", "It does not establish that those files are what was accepted: clone the store and run `warrant status`."),
    "WAITING": ("The version's guard waits for somebody's word.", "Nothing is credited while it waits."),
    "NOT DONE": ("The record stands, and its state is not one its schema closes: what it states is still to be done.", "It does not say that the work was refused."),
    "SUPERSEDED": ("A later version of the same lineage is in force; the answer names it.", "It does not establish that this version was wrong."),
    "DO NOT RELY": ("Something stands against it, or its acceptance cannot be read as one: `why` says which.", "It does not establish that the work is bad."),
    "replayed": ("`reliance_basis`: among those who accepted it is a checker, an actor that runs tests and signs what they gave.", "It does not say what the tests cover."),
    "retold": ("`reliance_basis`: accepted by word alone. Actors read it and said yes; no checker that runs tests is among them.", "It does not say what they looked at; an acceptance that names files at a commit says that much."),
    "sensitivity": ("Of each actor whose word this rests on: how often it was seen to miss a planted fault, where the reader gave such a measurement. `measured` null: nobody gave one.",
                    "No measurement is no sign that the actor is good or bad."),
    # what stands beside a record in find, context and status
    "standing": ("Of a challenge: it counts under these rules, and no later version of what it is against is in force. `stands` true in a row; "
                 "`challenges_standing` is their number; find with standing=true lists them.",
                 "It does not establish that the fault is still there. A later version may answer it and wait for acceptance, or the repair may have been made elsewhere."),
    "waits_for": ("Of a challenge that stands: `answer` while nobody has replied; `acceptance` once somebody has (a version names it in `answers`, its author stands by the work with a reason, or a newer "
                  "version was filed) and no acceptance has put a later version in force.", "A reply is its author's word: it does not establish that the fault is mended."),
    "later": ("Releases of the same package, newer than the one asked about, that the same publisher's store also answers for as accepted. The newest comes first.",
              "It does not say what is wrong with the one asked about: read what the later one was owed for."),
    "obligation": ("Work somebody owes: its first version says what will be so when it is done, a later one (`done`) that it is, and an acceptance by another actor closes it.", NOT_TRUTH),
    "goal": ("What a store's work is for; obligations name the goal they answer.", "It does not say that anybody works on it."),
    "solo": ("A change merged after a wait in silence, with no acceptance: nobody else said yes.", "It does not establish that anybody looked."),
    "brake": ("The time after a merge without acceptance in which an objection holds the next such merges.", "It reverts nothing."),
    "lineage": ("All versions of one thing, each naming the one before. `root` is the first, `leaf` the latest filed, `effective` the one in force: the latest whose guard is met.",
                "State and reliance are of the version in force, not of the latest."),
    "guard": ("What a version waits for before it is in force: how many acceptances, by holders of which roles, and which other lineages closed.", "Its author's own acceptance never counts."),
    "grounded": ("The version and everything it rests on, each in force and ELIGIBLE. `failing` names what is not, and why.", NOT_TRUTH),
    "horizons": ("For each acceptance, the store its signer said they had seen (`root`) and the counted challenges against the version that it does not list (`unseen`). null: it names nothing it saw.",
                 "It does not say that they read what they had seen."),
    # refusals of the interface (warrant_agent/errors.py)
    "BAD_REQUEST": ("The request is not one this interface reads.", "Nothing was read or written."),
    "UNSUPPORTED_VERSION": ("The configuration declares another agent_api.", "Nothing was read."),
    "NOT_PERMITTED": ("The operator did not permit this operation for the workspace.", "Nothing was read or written."),
    "UNKNOWN_WORKSPACE": ("No workspace of that handle is configured.", "Nothing was read."),
    "NOT_FOUND": ("No record or blob of that id (or prefix) is in the store, or a prefix names several.",
                  "It does not say it exists nowhere."),
    "CHAIN_MOVED": ("The signer's head moved since prepare: another record of the same actor was filed. Prepare again, or commit (or act) with "
                    "`rechain` to file the same record on the head as it is now.",
                    NOTHING_WRITTEN),
    "RESOURCE_LIMIT": ("The store or a result exceeds a limit of the workspace or the engine.", "Nothing was assessed."),
    "NO_SIGNER": ("The workspace has no signer: prepare and commit need one.", NOTHING_WRITTEN),
    "SIGNER_NOT_TRUSTED": ("The signer's key is not a key the workspace's trust binds to its actor: its records would "
                           "be rejected.", NOTHING_WRITTEN),
    "INVALID_RECORD": ("The record is malformed, does not fit its schema, or its lineage rule refuses it.",
                       NOTHING_WRITTEN),
    "REFUSED": ("The store refused the write (for example a record dated before the signer's head).",
                NOTHING_WRITTEN),
}


TERMS.update({code: (f"{means} Who can change it: {who}. {do}", "It is what the merge gate read at one moment. It does not establish that the change is right or wrong.")
              for code, (means, who, do) in MEANS.items()})       # why a pull request is not merged


TERMS["stands"] = TERMS["standing"]                # the field's own name


def explain(word):
    means, not_ = TERMS[word]
    return {"word": word, "means": means, "does_not_establish": not_}
