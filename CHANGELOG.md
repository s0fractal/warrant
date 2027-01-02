# Changelog of warrant-graph

Each entry below is a version of the `warrant-graph` package on PyPI. Warrant 3 starts at 3.0.0a1;
2.0.0a1 was Warrant 2. **[protocol]** marks a change of the record format or of the assessment rules
(docs/V3.md).

## 3.0.0a20 — a person is asked one question

- **An obligation filed by hand that belongs to no goal says so.** Two newcomers gave the goal in `serves`; the record was filed and the roadmap listed it under no goal. `warrant put` and `warrant_prepare` now name the
  member that holds it. `warrant envelope` says what bounds an acceptance and until when, in words and a date, in place of `expired=1 earliest_until=1798816777`.
- **The flow experiment asks a person one question.** A second outsider set it up for a small team: the person signed ids that did not say what they were, and one yes, given as it was offered, stopped everybody.
  `show` now tells what waits in words, with who asks, why, and what everybody would have; `flow.py yes CODE` agrees to all of it or to none, `flow.py no ID --why` declines one thing, and what does not add up is not
  offered. A week says what was changed in it and why, a Monday opens on the week before, and a start that is refused says what may be done.
  Two fresh readers then read the page as the person it is for: each worked out by themselves what a yes leaves of this week, and neither could go on where it did not add up. It now tells both, and keeps the
  table of ids for `show --all`.
  A yes now signs what its code names and nothing else, is not offered where it would put only some of it in force, and what was measured under a guard that waits is counted (Codex on #982). Cases FQ32 to FQ40; `experiments/flow/worlds.py` asks the same of flows filed at random.
- **`warrant status` counts what the first version of a lineage requires.** It names the states no lineage can move into. Where a null in the member a schema pins fits one state only, and that state requires a
  lineage nobody here can close, every later version owes the same, and the state was not named (Codex). Case NW11, mutants NW35M and NW36M.
- **`warrant review open` says that a head is still owed.** It filed the opening and nothing more, and four pull requests of ours stood where no reviewer was asked about them.
- **`rely` names a later release only where it would tell you to rely on it.** Asked about 3.0.0a17 it said that 3.0.0a18 stands in the same store; 18 was never tagged, its newest record waits, and `rely` asked about it said so.
- **A write from the command line takes about half the time.** `warrant put` and `attest` parsed every record three or four times; the steps of one command now share what was read, as the agent interface's do: 2.8 s to 1.55 s over 4842 records.
- **Work says which finding brought it.** `warrant roadmap oblige` and a `warrant review open` that serves nothing name the findings their author answered in the last day and no work names yet; `warrant roadmap revise --serves ID` adds one to an obligation filed without it.
- **A stamp misses a signature that came later and was taken off.** A stamped root names ids and no signatures, and the check asked only the first commit that held them; it now asks every commit that did, as the anchor, the history and a log's proof already answered (Codex on G24).
- **Who did it before, and what need not be public.** docs/PRIOR.md names the older work each idea is close to, and when to take that instead; gittuf was tried against the merge gate (experiments/gittuf). docs/HOME.md says how a public
  record rests on one in a store that not everybody may read, and why such a record wants something random under it (experiments/private-store).
- **The MCP registry's entry is the latest one.** The registry marks the greatest semantic version as the latest, and `3.0.0a19` is none, so 0.9.0 of the retired package stayed what a client is given. The entry
  now says `3.0.0-alpha.20` and names the package's `3.0.0a20`.
- **What is left when nobody who holds a key is.** Tried on a clone with two new actors (experiments/silent-keys) and told in docs/TRUST.md; `warrant trust` names that page where it refuses to change signed rules.
- **An anchor by address asks GitHub again.** When GitHub refused to name a branch's commit, the daily anchor of two stores failed, three times in a month, and its log did not say what was answered. It asks three times within
  35 seconds and names the answer; that there is no such commit is not asked again. Case RE21, mutants RE21M to RE21O.
- **Four faults that a weekly reading missed** (antigravity). `find` and the inbox took an objection to one end of a fork for answered, so its author was not asked. An actor who had read a changed file again was asked once more while another's word was
  awaited. `rely` named a later release where it says DO NOT RELY of the whole store, and one that a second lineage names and something speaks against. `warrant assess` printed a note meant for its own process. Cases SR9, SR19, SR20, DR64, DR65.
- **`warrant status` says rightly what a lineage's first version owes** (antigravity). What an open first state requires is owed by each later version in a closed state, and by none in an open one; the list of states out of reach had both
  wrong. It is a hint and decides no reliance. Cases NW13, NW14.
- **The README says how to see a record that was taken out**, by naming an anchor to `rely`, and that a key can end.
- **`find` refuses filters that no record can meet at once.** Asked for the standing challenges of `obligation@2`, or with `state`, `leaves` or another `kind`, it counted none in a store where 252 stood. It says now
  which filter to leave out.

## 3.0.0a19 — what a newcomer meets

Read first. **3.0.0a18 was not published:** before its tag a reviewer found that its merge gate took back less than 3.0.0a17's (the first entry here). Whoever comes from 3.0.0a17 gets
both entries, this one and the next; `rely` and `verify` answer as that entry says.

- **A stranger who connects the MCP server from the registry is told what to do next.** A fresh agent with the server alone and nothing configured answered whether a release may be relied on
  in one call, and stopped where it wanted records of its own. `warrant_workspace` gives the two commands now, and a test runs them in an empty home; a tool that needs a workspace
  names it. `warrant_find` and `warrant_remote op=find` take `standing=true`, the list behind `challenges_standing`, and say of each challenge whether it `stands`. Two questions came back
  empty and read as if nothing were objected to: `warrant_across` with no workspace says that no store was read, and `find` refuses `state` or `leaves` for a challenge or an attest.
  `warrant_context` says when state and reliance are of another version than the one asked about, and `warrant_explain` knows the words `rely` answers with.
- **`warrant init --as NAME`: from an empty repository to a first record in one command.** It makes the store, a key in `~/.warrant/NAME.seed` (or takes the one this machine has for that name), binds it in the
  store's rules, files the kinds of record and registers the repository, by the commands a person would type, and prints them. Before this it was six commands, which every newcomer had to order
  themselves. A step that is refused stops it and says what is left.
- **Whoever accepted a file that changed since is told.** A fourth agent took an empty repository to accepted work and back to `STALE`; only who thought of looking saw the last step. `warrant roadmap due`,
  `warrant status --actor` and the inbox name what one accepted, the files that changed and the command that accepts it again, on every file it named. `warrant attest` beside a checkout says when an acceptance names no file;
  `warrant show` gives the author's `established`, `residual` and `refs`, and the changed files; `warrant drift` says which files were edited and not committed; `due` prints whole ids.
- **An MCP server that reads Home sees a repository registered after it started**, at its next call.
- **Four findings of Codex on the first part of this release.** `attest --file` compares the bytes that lie there, not what Git's status says of them: a file the index is told not to look at could be accepted
  as HEAD's. An empty `signer` in a configuration is refused. A merge by silence names who wrote the version and the families behind it. The flow experiment gives new grants and changes one order.
- `warrant init --as NAME` at a terminal no longer ends by advising itself.
- **How many objections wait for a reply, and how many for an acceptance.** A second agent read `challenges_standing: 250` in this repository's store and could not tell the live ones: 5 had no reply,
  the others a reply no acceptance had put in force. `warrant_find` and `warrant_remote` say of each what it `waits_for` and who replied (`answered_by`), filter by it, and page with `offset`;
  `op=status` counts both. A row names its lineage's latest version and a challenge's severity. `rely` of a release names the later ones the same store stands behind, and says that an objection
  to the work a release names stands on that work's own record. The server says which version it is. A third agent, given the same three questions, answered all of them.
- **The gate keeps the brake of a change that waited for its guard.** Under `brake: "after"`, a constitutional change of two families whose guard asks for more acceptances than it has
  waits its solo window. The one row of waits that 3.0.0a18 was to bring left it no brake after the merge, where 3.0.0a17 left one, and the comparison that should have shown it
  counted the loss as a longer wait. No policy of ours asks for a second acceptance. Case E133, mutants G393M and G394M; `experiments/one-rule` tells the two apart now (Codex).

- **What a newcomer without the documents needs next is said where they stop.** A fresh agent with the package alone was sent to a first closure: `oblige` for a goal that is not there now gives the
  command that files one; an act given the beginning of an id is refused with the whole id; `show` says of accepted work whose acceptance names no files that no edit makes it STALE, and
  gives a schema's members and states; `roadmap due` tells an actor of their own work that was objected to; the help gives the address of QUICKSTART.md, which the package does not hold.
- **`warrant attest ID --file PATH` names the file an acceptance was given on,** as HEAD holds it: once HEAD holds other bytes there, the work reads STALE. It took a `--body` with a commit and
  Git blob ids, written by hand, so accepted work stood whatever became of the code. A file whose bytes are not committed is refused.
- **A closure that nobody has accepted is not called ELIGIBLE.** `show` and `envelope` gave the lineage's answer, which is of the version in force, beside the id of the version that waits; they
  say now which version the answer is of.
- **docs/AGENT.md walks from `warrant init` to the first accepted work** with two signers, and a test runs the page. `warrant key --out` makes the folder that a new machine lacks (0700).
- **Three answers to objections by Codex.** A record whose signed copy lies only in a source, while an unsigned copy stays here, is said to have moved, and `snapshot` refuses it as it refuses any moved
  one. The release gate asks the same rule as `warrant roadmap due` whether a reviewer still has to speak: a word signed by an ended key is no answer. The test of layers reads a package's `__init__` too.
- **experiments/flow says its figure in sentences first:** what each thing took of what it was meant to have, what nobody named, and what waits for the person, as whole commands in an order that
  stops nobody. `flow.py stop ID` lets a person end what an agent named; a wrong member, state or unit is answered with the right ones. The package does not hold it.
- **`warrant attest` says when an acceptance counts for nothing:** one of the signer's own version, or by an actor who holds none of the roles that the version's guard counts. It filed a valid
  record, printed its id and exited 0, and a newcomer took that for an acceptance. It still files it and exits 0; the reason goes to standard error. Where there is no store
  yet, a refusal names `warrant init`.
- **A configuration of the agent interface with a member it does not have is refused.** A misspelled `operations` in `.warrant/agent.json` left the workspace every operation, `commit` among them, and
  `trust` or `profile` beside `repo` was read by nobody. Configurations that `warrant init` and `warrant-agent-mcp init` wrote are read as before.
- **An agent closes an obligation with a place in words,** as `warrant roadmap close --ref` does: `act close {refs}` was refused for want of a record's id, which a repository with no review
  loop does not have. The refusal of a closure that names nowhere to look says what would do.
- **`warrant trust --bind ACTOR=SEED --role ROLE=ACTOR` brings the first signers into a repository's store.** `warrant init` leaves a `.warrant/v3.json` that trusts nobody, and only an
  edit by hand changed it: docs/AGENT.md led from there to a server that refused the seed. Without `--trust FILE` the command adds to that file and takes nothing out; a store whose
  rules are signed (`rules@1`) refuses it. `warrant unread` in a repository with no commit says so in place of a traceback.
- **Of 543 mutants made on the lines changed since 3.0.0a18, 111 were noticed by no test;** read before the pull request opened, they led to cases for 74 and to the
  removal of conditions that could never decide anything. Nothing a user sees changes by it.
- **The MCP server refuses an argument that a tool does not have.** It dropped one without a word: `warrant_remote op=rely` with a misspelled `identity` answered `RELY` of a store that was not
  the one asked for. The refusal names the argument and those the tool takes, and each tool's schema says `"additionalProperties": false`.
- **`warrant status` is faster over a long history:** 3.2 s in place of 5.2 s on this repository's store, with the same answer.

## 3.0.0a18 — what a stranger can start (not published; all of it is in 3.0.0a19)

Read first. Upgrade if several sessions of one actor write to one store: under 3.0.0a17 and earlier two of them could each file the next version of one obligation, which then had two heads
and no way back. `rely` and `verify` answer as before for every store the last release could read; a trust that ends a key, and a line signed as an in-toto statement, are read by this
version and refused by earlier ones.

- **An MCP client can start Warrant with nothing configured.** `uvx --with "mcp>=2.3,<3" warrant-graph@VERSION` runs the server, and so does the entry `io.github.s0fractal/warrant` of the MCP
  registry (`server.json`), which has named the retired `warrant-verify` 0.9.0 since August. The server refused to start for whoever had no Home; now it starts, says so, and reads public stores.
  `warrant_remote` takes `github.com/OWNER/NAME` in every operation, as the command line does.
- **`warrant status` names a state that waits for another lineage which nobody here can close,** a first version there as well, and what waits for that in turn. It looked at who may file and accept, and not at what a
  schema's guard `requires`. And `warrant-agent rely --releases` says beside each older release too how often its acceptor misses a fault, or that nobody measured it.
- **An action over one's own store counts only acceptors that the operators file names.** `warrant_graph op=envelope` with an `action`, and `warrant envelope --policy`, met a rule's `min_provenance`
  with the acceptance of an account nobody had named, where `rely` over another's store did not; such an action is refused now (`UNACCEPTED`). The lens of the answer holds the
  rule and the operators file, `action`, `min_provenance` and `min_families` are refused with any other `op`, and `prepare` and `commit` refuse an attest of `migration@1`
  and a schema's successor dated before what it succeeds while it still waits for its quorum.
- **The review waker's Claude names its model, and rests when it has no credits.** `claude -p` ran whatever model the user's own settings name; where that one needs usage credits there
  were none of, it printed one line and exited 1, and three such attempts gave each head and closure up. An entry of `repositories.json` may say `"model": "opus"`, and a run that printed
  nothing but its limit is no attempt: the next reviewer of the roster is asked.
- **A draft of the second version of the in-toto predicate** (docs/intoto/acceptance-v2.md): it says itself what an acceptance does not establish, for readers of the statement alone took it for
  more than it says in 28 of 54 answers; it writes the time as RFC 3339 does and ignores a member it does not know. `warrant intoto verify` reads both versions and says which
  one it read; `export` writes version 1, unchanged, unless `--draft-v2` is given.
- **`warrant roadmap close` says which of its options takes what.** A sentence given to `--evidence`, which takes records' ids, was refused as "refs is a sorted list of distinct
  hex64", a member nobody had written. It is refused by the option's name now, with where the sentence goes (`--established`), and `--help` says it of each.
- **An agent can ask why a pull request is not merged.** `warrant_blocked {workspace, pr}` (and `blocked` of the Python API and `warrant-agent`) gives the merge gate's own reading of it now, each
  reason in words: what it means, who can change it (its author, a reviewer, the owner, time, GitHub) and by what act, and from when silence alone would merge it. `warrant_explain` knows
  every code the gate can give.
- **Two sessions of one actor no longer fork what they change at once.** Each read the store, wrote the next version after the same one, and was told it was filed:
  the obligation (or claim, or schema) had two heads from then on, no state, and no way back, for a version names one predecessor. The second to write is now refused as
  `LINEAGE_FORK`, under the writers' lock, and run again it follows the first. Two branches that each hold a version still fork when they meet, as they must.
  Under a quorum two next versions of a schema may still wait side by side; the word that would let a second one count, and take the schema out of force, is refused
  as `SCHEMA_CONFLICT`, also when a source holds the schema, and so is a schema under which a version nobody counted would fork what stands. A second opening of a review is refused by `prepare` already, not by `commit` alone.
  Nor do they begin one thing twice: two `review open` of one pull request, at once or one after the other, left it with two histories and no way to file its head. The second is refused, and so is a
  claim, goal, obligation or witness's snapshot that another writer began after the command had read the store (`BEGUN_TWICE`). One begun beside an older of the same key on
  purpose names that one in `refs`; `prepare` writes it there.
- **What no reader would count is not filed.** A record under a schema that still waits for its second author, under one nobody knows, or with a body or a guard its schema does
  not take was written, its writer was told so with an id, and every reader left it out as `INVALID`; two openings of one review, or two next versions of one duty, waited there
  to count together the day the schema did. It is refused now, with the reader's own reason. File the schema, have it backed, then file under it. Lines that a merge or an import
  brings are read as before. `ask` that revises a question a goal puts writes a goal, not an obligation's members under a goal's name.
- **No write is a workspace's last.** An import, or a record, that left the store larger than the workspace's `store_bytes` was taken, and every call after it refused. It is refused
  before anything is written (`RESOURCE_LIMIT`). And `join` takes in every branch of a chain that lies whole in a source; it left one out.
- **`warrant put` holds to what the other tools do.** It opened a review a second time, which left it with two histories and no way to file its head, and began a goal, a claim or a duty that
  stood already; it is refused as `BEGUN_TWICE`, and what is begun beside another knowingly names it with `--ref`. A schema that only a source holds gives `put` its least guard, and
  `attest` says what it saw against a target a source holds.
- **`prepare` asks what the write will ask.** It offered a second next version of an obligation and told its caller to commit it unchanged, which `commit` refused. Both go by one
  function now (`store.takes`), and by the workspace's bound. What a source took in after a command had read it is another's beginning too (`BEGUN_TWICE`), and two bodies are the
  same when they are written alike: `true` and `1` are two.
  `act` offers no batch the write would refuse either, one write begins nothing twice, and a claim is one by its id, whichever specification it is of: `claims file` with one
  id twice, or run at once for two specifications, left a claim with two histories.
- **Nothing is filed that a reader would list as a problem.** The next version of a record nobody holds yet, of another's lineage, or dated before the version it follows, was
  written and counted for nobody, or for everybody the day its predecessor came: two such versions left an obligation with no state. All of them are refused with the reader's own
  word, and so is a record that would bring two next versions of one thing into force. A next version is dated no earlier than the one it follows, whatever this machine's clock says.
  `join --at` before the branch it takes in is refused, where it said "joined" and joined nothing. `status --actor` shows what is asked of an actor, and no longer tells a guest with
  a question waiting that nothing can wait for them.
- **What the agent interface prepares it can commit.** `prepare` chained a record on the head of its signer's chain as read with the store's sources, `commit` holds
  it to the store's own: an actor whose newer branch lay in a source was told `CHAIN_MOVED` every time, with `rechain` too. `act` already read it rightly.
  And the last check of `commit` and `act`, under the writers' lock, reads the sources as the first did: the next version of a lineage that only a source holds was refused as `LINEAGE_BROKEN`.

- **A view's lens sees every file that Git keeps, and asking for it writes nothing.** The lens over a generated view names the working tree it was made from. A tracked
  file that `.gitignore` names was not in it, so an edit to one gave other code under the same lens; and each asking left objects in `.git/objects`, which a read-only
  checkout refused (found by antigravity, reading an old pull request again).
- **The gate takes a version of the rules only as one in force.** A `rules@1` version whose guard nobody had met could be merged, and after it no version could follow the one in force:
  the rules were stuck for good. One with a guard is refused (`RULES_GUARD`), and a reader at a distance, Python's and the browser's, who took it for the rules in force, does so no more. So is a first version that says other rules than the base's file and is put right by a second in the same pull request
  (`RULES_GENESIS`): the first one is the store's identity. A `.warrant/v3.json` that is a link or an executable is refused with the rule's own code, not as an error of the gate.
- **An "I cannot" that was answered after all is over.** The frontier listed a question under `declined` for good, also when the same actor had since accepted, answered or challenged it, and of two
  refusals gave the reason of either. The last word decides now, in the package and in the browser reader.
- **A release is admitted by the store as it is read.** `warrant.differential --release` had n assess the store's own records alone: an objection that lay in a source the store names did
  not hold a release, and a source n read could be dropped with its history. The sources are read with it now, those of `store@1` records too.
- **A record nested deep is read alike wherever it is asked.** Its canonical bytes were checked by a function calling itself for each level, so a program already deep in its own
  calls had a valid record of up to 256 levels rejected, and the store read without it. The levels are walked now, a fifth faster too.
- **The gate does not start a revert's checks twice.** While the workflow of its revert still ran, the required job that waits for the others had no check yet, which read as missing, and
  every run of the gate started the workflow once more.
- **`rely --releases` answers for what the store names now.** A release that a later version of its lineage no longer named was answered by that version's acceptance; a record outside
  every lineage made itself the newest release; and of several answers on the newest one the page gave one reason, not the challenge. It now says too which source or anchor it could not
  read, and tells its reader to install `warrant-graph`, not the package asked about.
- **`drift` names the last acceptance.** Of several that no longer hold it showed the one with the least id, an old one as well as the last, with files that had not changed since.
- **A schema is held to the same rule.** The word that first puts a schema in force is refused where a merge left two next versions of one thing waiting under it; a next version of a schema
  nobody holds is not filed; and a schema that counts by a migration keeps its name against a second one, which was taken and left everything filed under the first out.
  Nor does that word open one review twice where a merge left two openings waiting, or the word that has another store read beside this one. And `review open` or an agent's act takes in the one tip of its signer's chain that a source holds
  ahead of the store: it told of none, went on beside it, and so forked the chain it had just called whole.
- **The Claude Code plugin files Warrant 3 records** (its version 0.4.0). It wrote the retired 0.x format through `warrant-verify`, whose command has the
  same name as this package's: beside Warrant 3 it filed nothing, and said so in a log alone. One decision is one record now, a month has a store of its
  own, and the report names a record edited or taken out. What was filed before stays where it is and is not read. Whoever set `WARRANT_CLI`
  to `warrant-verify`'s command has to take that out.
- **The README says what it is good for, by our own experiments, and what it is not.** It also said in two places that Warrant neither reads nor
  writes in-toto, which it does. The refusals of `warrant end` say what failed, that nothing was written, and what to do. All of it after an outside
  reading of the project (2026-12-27).
- **The review waker gives no head up over a limit that cut a run short.** A run that ended at the reviewer's usage limit after it had
  left something in its worktree counted as a failed attempt: nobody rested, the next reviewer was not asked, and three such runs gave
  the head up (myc#52, myc#58). It is no attempt now, and what it left is kept in a worktree of its own. A retried wake of a pull
  request starts in a clean worktree, as a retried acceptance did: what a failed attempt signed in part is no part of the next verdict.
- **`batch` refuses a call it did not understand.** `{"op": "context", "arg": {...}}` was answered as a call without arguments, and two calls of one id
  gave two answers under it. Every other request refused an unknown member already. Found by reading what merged without a second family (WAR-28).

- **The gate gives one answer wherever it is asked.** A head that merged its base in is held to a clean merge of the two, and that merge was made with the
  `.gitattributes` of the checkout the gate ran in. A bare mirror has none: the records' `merge=union` did not hold, a clean merge read as a conflict
  (`TAIL_CHANGES`), and the review waker, which asks its mirror, called nobody to a pull request the merge gate found in order. The attributes
  are now those of the base commit.

- **Silence decides nothing before the person could have read the question.** `warrant-agent ask` took a question whose silence acted from a time
  already past, and the queue showed it as in force at once. Silence now acts a day after the question was put at the earliest; a question that says
  less goes back to its author (`SILENCE_TOO_SOON`). A new version (`revises`) dropped the goal and the works it did not name, and could follow
  any record, a closed obligation too; now it keeps them and follows only an open question of its author. `questions`, `leans`, `serve` and
  the page contract, given two repositories whose directories have one name, read one of them and said nothing; they refuse. Found by reading what
  merged without a second family (WAR-28).

- **A mark of what a reader has seen holds only what counted then.** The browser's reader (and `warrant serve`) marked every line, one whose signature did
  not hold too. An acceptance served spoiled at the mark and whole afterwards changed nothing "since the mark"; one served whole and then spoiled took
  its lineage's reliance away and the watch still answered `silent`, exit 0. Now the first is what changed and the second is `not established`. A mark
  made of a store with such lines reads some records as new once. A lineage opened no longer draws a line whose signature does not hold as its
  actor's word.

- **`site/reader.mjs` refuses what was typed wrong.** An empty `--config` (an unset shell variable) read the store under its own rules instead of the
  reader's; a mistyped option was none at all. It reads its options as the other JavaScript commands do. Both found by reading what merged without a
  second family (WAR-28).

- **The browser's reader no longer says `ELIGIBLE` over a map of files that is spoiled.** An acceptance may name its files by a blob. The reader decoded it
  loosely, dropped a byte order mark and compared the files; the gate, `rely` and `warrant_verify` refuse such a map and say `STALE`. In the same way a
  spoiled copy of a source's first rules record in the store's own file gave the store that source's identity. Found by reading what merged without a
  second family (WAR-28).

- **The review waker's sandbox for antigravity closes the machine's Unix sockets.** It denied the ports of this machine and left sockets that are files
  open: the reviewer, who holds no key, could have asked the user's ssh-agent to sign, or driven any program that listens on one. It reaches only its own
  now, and the one that looks names up. Found by reading what merged without a second family (WAR-28).

- **A spoiled line in a source no longer takes the place of the store's own in the browser's reader.** It united lines by their decoded text, and a
  decoder drops a byte order mark: a source that served a record with one before it put the record out, and what it accepted read as open. The Python
  reader unites bytes and was right. Found by reading what merged without a second family (WAR-28).

- **`warrant anchor export` goes on past a line that is no record.** One such line in the store, which every reader rejects and names, ended the export
  with a traceback, so nobody could be handed the anchors. Found by reading what merged without a second family (WAR-28).

- **`leans` shows a bet on or of a claim.** A work was read as over in any state but `open` and `head`, so a lean of a claim, or of a pull request
  another actor carries, left the list the moment it was filed; and a claim nothing backs yet read as ground that stands. A work is over now only where its
  state says it is closed. Found by reading what merged without a second family (WAR-28).

- **`warrant intoto verify` says what it does not establish.** docs/INTOTO.md said that it did; only `--json` had it. Under its lines it now says that whether the
  acceptance counts (role, number, objections, a later version) is judged over the store. Six local models that got the bare statement took it for more than it says in 28 of 54 answers,
  and in 4 of 54 with such a sentence (experiments/export-read).

- **`warrant status` names a state nobody can reach.** A schema may ask for an acceptor whose role nobody holds, or let one actor alone file what that
  actor may not accept: what waits there waits for ever, and nothing said so. `no way in` names each such state, why, and how many lineages wait there
  (`out_of_reach` in JSON). No verdict changes. In this ecosystem's stores it named four on its first day; one held 88 claims.

- **A record's text no longer passes for a line of ours.** `show`, `roadmap view`, `claims view`, `review view`, `questions`, `leans` and the voices' `list`
  printed a statement as it stood: one that held a line break could begin a line that reads as the command's own (`ELIGIBLE ...`), and an escape could
  erase the line above it in a terminal. Every answer in text now gives a record's words the line they stand on: line breaks are spaces, and what a reader
  would not see (controls, turns of direction, tags) is written out as `\u001b`. JSON output is as before.

- **Claude Code plugin: the witness sees every line of a command.** It read a command line as one line, so a `git push`, a commit, a `rm -rf` or a test on the
  second line of a script, behind `sudo`, `time` or `timeout`, in a parenthesis, or beside a comment with an apostrophe left no record, though its policy says
  that it does. The guard beside it read such lines rightly but took a quoted `#` for a comment; both now use one reader. `git merge-base`, which only reads, is
  no longer recorded as a merge. The suite also holds the report's window, the week of recalled denials and that no key is made inside the store.

- **A name nobody here knows is no name with nothing to do.** `roadmap due --actor Claude` for `claude` printed nothing, and `status --actor` "may attest 0":
  each now says that the actor has no key, role or record here (`due` beside its answer, on standard error, exit 0 as before). `assess --lineage` of what is no
  lineage answered `null` and `unread --path` of what is not there "0 of the 0 lines": both are refused.

- **The JavaScript commands refuse what was typed wrong.** `warrant.mjs assess --as-of ""` (an unset shell variable) answered as of 1970, `--as-off 5` and an
  `--as-of` with nothing after it as if nothing had been asked, and a `--store` that is not there as an empty store, each with exit 0. Each is refused now, with
  exit 2; `read.mjs` too. (Found while its two JSON readers were compared with Python's over 660 000 damaged texts and 73 000 receivers: those agree.)

- **`rely` says what is known of the one who accepted.** Beside every answer that stands: how often its acceptors miss a fault is not measured, or, by your
  own `--measured FILE` (`measured/1`), in how many trials they found it, with the model and the day, for 90 days or until the model changes (docs/VERIFY.md). No
  verdict changes. In JSON, `sensitivity`.

- **`rely --selection` counted a reader's acceptance as a check from outside.** An actor that holds `claim/verifier` or `replayer` and also accepts
  by judgement is a reader: this store's own share grounded outside its models was said to be 385 of 1111 and is 212. A claim that lost its standing is no longer called strengthened
  for listing one witness more, and at an address the publisher's `actor_families` are read as in a checkout, so two acceptors of one family are one.

- **A failed revert is retried after the veto's fuse too.** With `fuse_hours` set, a veto that stood when its brake ended was dropped where the revert had
  failed and the retry came after the fuse. The fuse is read at the brake's end. (These four were found by a reader of `experiments/refutations`, ACC-3.)

- **The Claude Code plugin writes down what an install guard would have stopped** (ACC-6; plugin 0.3.0). For each package a Bash command installs: whether the
  store named for it on this machine has an accepted record of that version, by `warrant-agent rely`. It stops nothing and asks about no package whose store
  is not named. `guard.py scan` reads the same from the session transcripts.

- **A join takes in the branch a source holds, at once.** Where one branch of a writer's chain was here and the other in a declared source, `warrant review join`
  could name its own `prev` and leave the fork open until a second run, and `warrant join` never saw the source's branch. Both, and an agent's act, now name
  the tips their own head does not reach (Codex 9512115f6cc9).

- **`roadmap reconcile` tells the whole reason of a release.** Of a reason and its trigger in two entries only the last was told, and of a release whose later
  proposal is challenged neither (Codex 6ab735b8f4f2). `roadmap view` keeps an obligation under the goal its version in force answers: a version nobody had
  accepted moved it under another.

- **A challenger no longer answers its own challenge.** `inbox` took any record that names a challenge in `answers` for its answer: the challenger's own
  version, another's stand, or a stand that gives no reason. Now it is a version by anyone but the challenger, for work is taken over, or the author's stand
  as `reconcile` reads one (`graph.stood`). WAR-11's closure had named this as left over.

- **The bridge answers with a voice it signed.** An issue whose voice was already filed was answered with the first line that named `github-bridge` and the
  issue, signed or not. The bridge now reads its store as the merge gate reads its receipts: a line that is not its writer's stops the run, and nothing is filed or answered.
- **A finding's test may write a colon after its case.** `FAIL F1: ...` was read as no result, so a proof that was there counted for nothing. No filed replay
  changes: no test that was replayed in our four stores prints one. Two readers of `experiments/refutations` printed it on the same day.
- **A store writes only whole lines, and the lines it weighed.** `Store.write_lines`, and so `add_lines` and `fmt`, refuse a line without its end or with one
  inside it: such lines ran into each other on disk and took readable records with them. `add_lines` reads an iterator once: with `readable` it weighed the lines
  and then wrote none. The commands passed whole lines and lists; callers of the Python API need not (findings of Codex on #898).

- **A deep record is read as it was written, however many arrays it holds.** Nesting was counted in two ways: a record that held more than 1024 arrays and
  objects was held to another bound than one that held fewer, so one that `warrant` had filed could be refused by both readers (`nested too deep`) and
  make the store `NOT canonical`. There is one count now, that of the next entry's 256. Found beside a finding of antigravity on #862.

- **A record that would stop every reader is not written.** A chain of lineages requiring lineages longer than 128, a lineage longer than 4096
  versions, or a record beyond the size a store may have makes every reader refuse the whole store (docs/V3.md §8). `warrant put` filed such a
  record without a word, and after it `status`, `check` and `assess` read nothing. The writer now asks what a reader would say of the store with
  the new lines in it, before it writes them, for every command that files; it asks the reader's own code, under the store's own trust and
  profile, and of the sources a reader reads beside the store: a chain at its limit in a source took one more link here (a finding of Codex on #885).
  A writer that goes by a trust of its own (`put --trust FILE`) is held to the store's rules as well: under a trust that knows fewer actors a chain is
  shorter, and the store's own readers refused what it let through (Codex on #898). (A walk of its own, in the first form of this change, disagreed with the reader three times: findings of antigravity on #885.)

- **A Bitcoin block an anchor's record names is one its proof holds.** `warrant public-anchor check` and `warrant verify` showed the block height and the
  calendar the record's signer wrote, and said the anchor holds, though the proof beside it held neither; it is a problem now. A calendar, an explorer, a
  store or a log that answers no HTTP is a failure with its name, not a traceback, and the next calendar is asked. And
  `http://127.0.0.1.evil.example` is no address of this machine. Found by a blind reading of #680 (experiments/refutations).

- **`--trust ""` is refused, not read as left out.** `warrant assess --trust "$MINE"` with `MINE` unset assessed a store under the store's own
  trust and said ELIGIBLE. The same held of `--profile`, of `--key` (the act was signed with `WARRANT_KEY`), of `--declared`, `--ots` and `--out`,
  and `fmt --store ""` made an empty `records.jsonl` in the current directory. An option given as an empty string was given. Every command of
  `warrant`, `warrant-agent`, the MCP server and the tools now refuses one (exit 2) before it reads, asks or files anything. The `--root` that stands before the
  command of `warrant review` and eight others, read ahead of their parser, is refused the same way. It is the parser that asks, so a value that
  looks like an option (`--title="--trust="`) is a value. The empty string is taken where it says something: `--expect-head ""`, the actor has no signed record yet, and
  `--gate-var ""`, no hold is set, as the merge workflow passes it. A file a tool cannot read or write is `REFUSED IO`, not a traceback.
- **A record shown to a transparency log** (docs/TLOG.md). `python -m warrant_agent.tlog show` gives Rekor 2 the digest of a record's in-toto statement, signed by a key made for the entry,
  and keeps the log's answer; `warrant verify --shown PROOFS --logs LOGS` and `warrant status --shown PROOFS --logs LOGS` read those answers offline. `status` then names a record that was cut and whose
  removal the Git history no longer shows; `verify` names a challenge or a later version that the sender left out. A proof never makes a record count, and with none every answer is as before.
  An acceptance on the store's own shelf is no loss, with `--as-of` or outside Git either, and a record signed again by another key is shown by its new line
  with the answer the log gave before (Codex e502d7caead1, 5ba3cf03bf72).
  A log that is not on this machine is asked only with `--irrevocable`. Nothing of this repository was shown to a public log.

- **[protocol] A key can end** (docs/V3.md §10). A trust may hold `"ended": {public hex: [record ids]}`: what the key signed and the list names still counts, and nothing
  else it signs, whatever date it writes; such a record is `KEY_ENDED`. Until now the only way to stop a lost key was to take its binding away, and every record
  it ever signed went with it. `warrant end PUBLIC [--except ID]` writes the list from the store, and with
  `--sign-again SEED` (a list the store's `rules@1` record could not hold, some 200 ids, is refused) another key of the actor signs those records once more, so a key of any number of records can end. An older reader refuses a trust with this member.
  `--except ID` leaves out what came after `ID` in the actor's chain, also past a record another of its keys signed and one a source moved to its archive, or that HEAD holds, in its archive or its records file, and the checkout leaves out (Codex on #898), and the answer names what goes on after a record that is nowhere here, by whatever key the links between were signed (`after_a_gap`); signing again is refused where the store
  would grow past what a reader takes (Codex 726e018a9371, abf79755921c).
  A package that would do so is refused by `handoff import` as well, before any of its files is put (`RESOURCE_LIMIT`).
  A key does not end while HEAD names a source of its actor, in `sources.json` or a `store@1` record, that the checkout does not (Codex on #898).
  A key does not end while HEAD names a source of its actor, in `sources.json` or a `store@1` record, that the checkout does not, be it left out or dropped there and not committed (Codex on #898).
  Nor while Git cannot find what HEAD or a source's branch names: a broken ref is not a branch that is absent, and a repository Git cannot open is not a store without history (Codex on #898).
  What HEAD holds is read whatever the store's directory is called: a name that begins with a colon or a newline was read as another place, which holds nothing (Codex on #898),
  and a directory `--` at the top of a repository gave its own records to every store in it.
  Two keys ended at one time both stay ended, or one of the commands is refused as `CHANGED` and writes nothing: each wrote the whole file over the other's, and both said they had
  succeeded (Codex on #898). So is an end during which the key signed a record, which its list would not have named; and a writer that read the rules before a key ended files nothing under it.
  The whole answer is made again under the writers' lock and has to be the same: a source whose name came back, whose branch moved or whose archive arrived meanwhile could
  leave what the key had signed there unnamed, and for good (Codex on #898).
  A line brought under an ended key hides nothing: against a witness it is missing where a key that has not ended could have signed the record, and in a pull
  request it is refused unless the base's store read the record as `KEY_ENDED` already (findings of antigravity on #893).
- **The words of §4 (when a schema counts) and §6 (what a weaker guard is) say what the inputs that change nothing do.** The rules are the same; strangers misread the
  old words and read these rightly (`experiments/strangers-read/plain`).
- **`act` takes `rechain`, as `commit` does.** Sessions that sign as one actor over one checkout can open reviews, file head versions and
  close obligations side by side: with `rechain: true` beside the previewed `records`, the act is signed on the signer's head as it is
  under the writers' lock, all of it or none, and `rechained` names each record's old and new id. Still `CHAIN_MOVED`: an acceptance
  (it says what its signer had seen), the same act twice, a second successor of one version, a second review of one pull request, and a
  record that names another of the same act.
- **An acceptance is never moved, and the MCP server takes a value for what it is.** An `accept` of a version with more counted challenges than a body
  can list has no `seen`, and `rechain` moved it past a challenge its own signer had filed since, in `act` and in `commit`. And over MCP `rechain: 1` or
  `"true"` counted as `true`, where the Python API refuses them; every flag and number of every tool is now strict (findings of Codex on #894).
- **[protocol] At most 256 arrays and objects inside one another, an empty innermost one counted.** `jcs.canon` (and the
  JavaScript port) refused a value 257 levels down but let an empty array or object stand there, so a record of 257 containers had
  canonical bytes and an id. The domain now ends at 256 containers, the outermost counted, as acceptance-v1 section 1 states it; a
  string, a number, `true`, `false` or `null` may still stand 256 levels down. No record of this repository's store is affected (0
  lines rejected under the new rule). Found by antigravity on #862 (finding fd97d83f).

- **[protocol] A second form of signature: the record as an in-toto statement** (docs/V3.md §2, docs/INTOTO.md `record-v1`). A line's `sig` may be `{"key", "dsse"}`: the
  actor's Ed25519 signature over the DSSE encoding of the statement the record makes, so the line is an in-toto attestation as it stands and `warrant intoto records`
  writes its envelope with no key. All readers here take both forms (the package, `warrant_verify.py`, `impl-js`, the browser's reader), record ids are the same, and no old line
  changes. Nothing writes the new form yet, since every release before this one rejects such a line: upgrade readers first.
  This repository's whole store, signed again in either form or in both by turns, gets the same assessment (`SF5`), and so do 136 worlds of the tests in two languages (`JF1`, `JF2`).

- **Acceptances are read by cosign `verify-attestation`, in-toto-golang and go-witness**, each refusing another key, a changed payload and
  another subject (`tests/intoto_interop.py`, docs/INTOTO.md "What verifies with what"), and what those tools do not take is written beside it.

- **`acceptance-v1`, read by a stranger.** A model of another family (antigravity) wrote a verifier from the specification and its schema alone, in a
  sandbox with no way to this code. It answered 176 of the 177 vectors right and, over 2580 mutated envelopes, agreed with this verifier on every one.
  What it had to guess is now said: the assigned code points of Unicode 14.0.0 are published beside the document
  (`docs/intoto/unicode-14.0.0-assigned.txt`), the equation of a signature is the one without the cofactor, the spare bits of BASE64 are not looked at,
  `-0` is 0, and what a verifier with no signer does. It also led to a defect here: a payload with an integer of more than 4300 digits in a member the document
  says is ignored was refused as no JSON (Python's own limit). 155 refused and 35 verified vectors; mutants `IX60` to `IX76`; every rule of the document is a claim now (43). A second session, over
  the document as it stands, answered all 192 vectors and 2581 mutated envelopes right; its verifier is kept as it was written (`tests/second_reader`), and the
  tests hold the two readers against each other (`tests/intoto_odd.py`).
- **`acceptance-v1` has a specification of its own**, `docs/intoto/acceptance-v1.md`: every field, every check of a verifier and their order, with
  149 refused and 26 verified vectors beside the two envelopes. `warrant intoto verify` now refuses with a code what it raised on (a value with no canonical
  bytes in a record stopped a whole file of envelopes) and what it took and no strict JSON reader does (UTF-16, a byte order mark, `NaN`).

- **Acceptances as in-toto attestations** (`warrant intoto`, docs/INTOTO.md). `export` writes a signed acceptance as an in-toto
  Statement v1 of the new predicate type `acceptance-v1` in a DSSE envelope: the subject is the accepted record (its Warrant id is
  the SHA-256 of its canonical bytes) and, for a `pr-head@1` version, its Git commit; the actor's own signed line and the target
  record travel in the predicate. `verify` checks the envelope, recomputes the predicate from its records, checks the actor's
  signature, and with `--receiver` the actor's key binding; `blob` writes the record a subject names. cosign
  (`verify-blob-attestation --key`, offline), securesystemslib's DSSE and in-toto-attestation's Statement v1 verified all 192 signed
  acceptances of this repository's store. Warrant becomes a layer over Sigstore and in-toto rather than a format of its own:
  whether an acceptance counts stays an assessment of the store. JSON Schema and conformance vectors under `docs/intoto/`.
- **A second acceptor when the first is out of budget** (the review waker, not the package). While a reviewer is at its usage limit the
  waker asks the next one of its roster: for a pull request's head, and for a roadmap version when the base's profile makes it a
  `roadmap/acceptor`. The first is asked first again once its limit is over, and the verdict's pull request says in whose place it was
  given. `antigravity` (`agy -p`) is a third agent a reviewer may run. It is given no key: it ends its report with its verdict as
  JSON and the waker signs that, the one thing it signs; its quota is read before it is woken. Ten versions waited for Codex alone on 2026-12-24, though
  antigravity had held the role since #851: nothing ever asked it.
- **A merge policy without a veto.** In `.warrant/merge.json` `veto_role` and `hold_label` are optional now. Where a tier names no veto
  role, nobody's word stops a merge by whose it is: a reviewer's challenge does, or anyone's that a replayer reproduced, before the merge
  and while its brake is open after it (a finding marked P2 or P3 is left to a next change). `brake: "after"` puts the brake after the merge
  whoever is there, in place of `presence`; a change to the rules that one model family stands behind still waits its solo window first. A policy written for
  3.0.0a15 reads as it did. This repository's own policy names no veto role: its owner is a witness who proposes hypotheses.
- **The gate no longer calls the owner for a change main already holds.** A branch that took main in more than once can have two merge
  bases with it, and an owner path changed on main alone was read as the pull request's (`OWNER_PATHS`, seen on myc#60).
- **Several reads of one snapshot, and an act seen before it is filed.** `warrant-agent batch` (MCP `warrant_batch`) answers up to 16
  read-only queries from one reading of the store. `prepare` with `preview: true` also returns which lineages would change
  state or reliance, and writes nothing. `graph op=voices` says which actors accepted the same versions that someone then
  challenged; actors that were only right together are counted as not measured, not as one voice (WAR-17, by antigravity).
- `warrant serve` no longer fails when a file of the store goes while it is read: a writer's unfinished file is not looked at, and one
  deleted meanwhile is read as gone. Since #848 either raised `FileNotFoundError` (found by antigravity).
- `warrant drift` reads a store where an acceptance names a list as its commit; it stopped with an exception when a file under it had changed.
- **`warrant status` names what was taken out.** A signed record that this branch's commits held and that no store read here holds any more is
  listed with its writer, its target and the commit that took it out. An acceptance cut from a store used to reopen an obligation without a
  word. It reads Git alone, needs no network, and says when a shallow clone hides the past; what was never committed, or was rewritten out of
  the history, it cannot see. Held means held signed: a signature spoiled or taken off is the record gone, whatever its kind; a source's archive
  answers only for the actors that source may speak for; where Git cannot say, the line says `not read` and why (eleven findings of
  antigravity on #883).
- **A pull request may ask that no silence merge it.** `warrant review head --awaits-family`: the reviewer is asked as ever, and the gate merges
  it only once a `pr/acceptor` of another declared model family has accepted its last head version (`AWAITS_FAMILY`). A draft was the one way to
  hold it, and no reviewer is offered a draft.

- **One refused merge no longer stops the gate.** It tried the first eligible pull request alone, so one that GitHub refused kept every other
  waiting (interdict-mesh: #207, accepted, behind #206). It now goes on to the next, still at most one merge a run, and carries a pull request of
  verdicts whose branch fell behind the base as it carried one in conflict.

## 3.0.0a17 — what silence may not merge

Read first. Upgrade if your repository's gate merges by silence (`solo` in `.warrant/merge.json`): under 3.0.0a16 and earlier a change that
deletes someone's records, or passes over a reviewer's finding without a word, merges once its window has passed. `rely`, `verify` and the
engine's rules are unchanged.

- **A check that waits for the reviewer no longer keeps the reviewer away.** A pull request was due for review only once its required checks were
  green, so one whose check turns green on a second family's acceptance was never shown to anyone (interdict-mesh#202). `warrant review head
  --awaits CHECK` names such a check; the reviewer is asked although it is red, and the merge still waits for it.
- `warrant show` and `warrant envelope` find a line that holds no record at all, by the id `warrant status` gives it, and say why it is not read.
- **Silence merges no loss.** The gate merges one family's change once its window has passed in silence. Until now such a change could also
  delete a record or evidence from the store, or pass over a reviewer's finding by filing a new head version that does not mention it. Both now
  wait for a second family's acceptance (`RECORDS_REMOVED`, `FINDING_UNANSWERED`); naming the finding in `answers` is enough to go on alone. The
  author's own records are held to it too, or a challenged version could be taken out from under its finding (antigravity found six ways round the
  first form of this rule, #874). Replayed over 127 merges of four repositories, it stops one, merged by hand: #785.

## 3.0.0a16 — whose word an answer rests on

Read first. Upgrade if an agent acts on `rely --action` or on `warrant envelope`: in 3.0.0a15 one record by someone who holds no role, or
one with a date far ahead, can hold an action on anyone's work. Upgrade if you read claims with `verify` or in the browser: a claim whose
retirement still waits read `ELIGIBLE` with its files changed. The engine's rules are unchanged; on this repository's own store it and
3.0.0a15 agree in everything.

- **An action is no longer held by a stranger's date.** `rely --action` and the envelope's gate answered `HORIZON_EXPIRED` when any attest on the
  version had an `until` in the past: one word of a trusted actor that holds no role, a rejection even, held an action on anyone's work.
  Only the acceptances the version's guard counts bound it now, in the browser's reader too. In 3.0.0a15 and earlier. Found by filing, into
  stores made at random, whatever a key alone allows, and reading everything before and after (`tests/strangers.py`, SX1 and SX2); about
  10 000 stores moved nothing in the engine, the freshness gate, `verify` and `warrant.mjs`.
- **A date in a store ends nobody's acceptance.** Whether an `until` has passed was judged by the latest date in the store, which any key writes:
  one record dated far ahead expired every bounded acceptance. It is judged by the reader's clock now. A guard may also ask for a word other
  than `accept`: its bounds count, and no such word vouches for an action (both antigravity, on #871).
- **`verify` pins only signed acceptances, as every other reader does.** It also compared the files of an imported word, and of one that a guard counts
  under another verdict, and read `STALE` or `PINS_NOT_CHECKED` where the others read `ELIGIBLE` (antigravity, on #871).
- **A merge is seen by the gate, not by whoever says so.** Any trusted actor's `merged` made `warrant roadmap reconcile` ask to close another's obligation, and
  held up another's lean. It counts now from the merge gate, or from an actor holding a role the pull request's guard names.
- **`warrant show` and `warrant envelope` say why a record was refused.** They called it a `blob` and stopped. They, and the reader's card, now say `rejected`
  and give the reason. Found by comparing the browser's cards with Python's on random stores (J43).
- **The constitutional notice says what the gate does under the brake `after`.** On #867 the gate's notice said three times
  that two families could merge it from 2026-12-27; the gate merged it on 2026-12-24, as the policy and AGENTS.md rule 1 say
  (two families: as soon as the checks are green, the brake after the merge). The notice now says that, and the length of
  the brake; one family's date is unchanged. Case E131, mutant G347.
- **A retirement nobody accepted no longer hides a stale claim.** The author of a claim could file its retirement under a guard, and
  while that waited, the claim still stood, yet `warrant drift`, `verify` and the browser's reader stopped comparing its files: it read
  `ELIGIBLE` with its evidence changed. They now ask the version that stands. In 3.0.0a15 and earlier too (antigravity, on its release).
- `impl-js/warrant.mjs` read `PINS_NOT_CHECKED` where the others read `ELIGIBLE`: a guard met by acceptances that name no files, beside one
  that does; and it did not take an acceptance whose `files` no reader can read for a pinned one. The case that compares the readers on
  random stores (J41) now asks it too, and its stores hold later versions: retirements, goals said anew, forks.
- **The browser's reader and `warrant.mjs` compared a guard's `match` with an acceptance as text, the engine as values.** For `1` and `true` they
  differed: an acceptance the guard counts, whose files had changed, was not compared, and the lineage read `ELIGIBLE` where the gate says `STALE`.
- Three smaller differences between the readers (all four found by antigravity on #869 or by J41 once its stores held them): `rely`'s rule at
  an address read `PINS_NOT_CHECKED`, not `STALE`, where a pin's list of files is here and is no list; `verify` read `STALE` where the claims checker
  held a role of the guard and had a second acceptance the guard does not count, though the quorum stood without it; and `verify` took an acceptance
  with no `ok` for one whose `ok` is null.
- Two readings that ended in an error are answers: a page as seen in a view whose `lens` is no string, and a `witness/1` whose own
  witness signed a `size` that is no object.

## 3.0.0a15 — in force, not only accepted

Read first. Upgrade if an agent acts on `rely` or on `warrant envelope --action`: 3.0.0a14 answers `RELY` for a contract its publisher retired
when its schema closes no state, and the envelope allows an action on an open or a retired record. Upgrade if you read packages with
`verify --witness`: 3.0.0a14 does not see that a later version, one that withdrew what you rely on, was left out. Upgrade if
anyone writes to a store while others read it. The engine's rules are unchanged; on this repository's own store it and 3.0.0a14
agree in everything.

- **One odd record no longer stops the readers.** An attest's body is its author's, and any JSON value may stand in it where a word was expected.
  An attest whose `verdict` was a list or an object left the pages of `warrant serve` and `rely --action` with an exception, also when
  it lay in another store read beside this one, such as the commons, where anyone may file. A list as a challenge's statement, or as
  the reason a lean was let go, did the same to `/fragile` and `/leans`. Such a value is now read as no word a reader knows. Found by filing random values
  and reading every page, queue and policy after each (3 000 records); in 3.0.0a14 too.
- **A store can be read while a blob is put in it.** The unfinished blob lay among the blobs, where a reader takes every file: with two
  processes putting blobs, 73 of 1479 readings were refused or named a file already gone, and a writer killed half way left the store
  refused for good. It is now written beside `records.jsonl` and synced before it is renamed, as the records are; none of 1500
  readings fail. A proof upgraded in place (`warrant_agent.public_anchor upgrade --ots`) no longer goes through `FILE.new`, which may be
  someone's file. `warrant serve` holds to it too: it looks at no unfinished file, and one deleted while it reads is
  read as gone (found by antigravity in this version before its release, #855).
- **The vectors see what readers of the rules took wrongly.** Another implementation could take a guard with fewer roles for a weaker one, a new role for
  none, a challenge reproduced by anyone or on another version for a counted one, or another actor's record for a link of a chain, and still
  agree with all 306 vectors in `impl-js/vectors`. It could also ask an actor to hold every role of a guard, let any author change a schema, or refuse
  a null where a member may be null. There are 438 vectors now, and each of 49 such mistakes disagrees with one (`tests/misreadings.py`).
- **`warrant serve` sees a blob that changed.** An open page kept calling a record reliable after the blob that names its accepted files was
  gone or spoiled, and stale after the blob came back, until a record file changed too. A fresh read was right. Found by comparing the
  running server with a fresh read over random changes of a store.
- **`warrant verify --witness` sees a later version that was left out.** A package could hold an accepted version and not the one that
  withdrew or replaced it, and be relied on: the witnessed index held attests and challenges only. It now holds each version's successors
  too, and one left out of the root's lineage, or of what the root requires, is missing by name. Found by a random walk over
  packages with records taken out, now a test. No store had filed a snapshot of the older form; one is read as showing no absence.
- **It sees a schema that was left out, and a migration.** Antigravity challenged this release before its tag, and then its repair, with packages the
  point above still relied on. In some a schema version was left out: a later one, under which the record is invalid, or the first one of a rival
  schema. In others a challenge that an older store's migration had carried lost the migration, or got a made-up signature, and read as a stranger's. The index now
  holds a schema's versions, every schema of a name, and which lines the store held unsigned (`merkle/3`). The test takes out every line and
  blob of six small stores, and takes off or replaces every signature, alone and by twos. The third challenge left out what a later version
  requires closed: that version then waits, and the one it replaced read as standing. It is missing now, also when the witness's file no longer mentions it.
- **A misshapen `witness/1` is an answer, not a crash.** `verify --witness` ended with an error of its own (exit 3) on a witness file of the wrong shape;
  it now says that no absence is shown, and why.
- **`rely` does not call a retired record reliable.** Where a schema has several states and closes none, every accepted version read
  `RELY`, a retired contract as well as one in force. Each now reads `NOT DONE`, with the state named. A publisher whose schema names
  the states that hold in `closed` is answered as before.
- **`warrant unread`** lists what the gate merged on one model family's word and no other family has accepted since, by the lines
  the checkout still holds of it. `warrant roadmap reconcile` says how many there are. An acceptance filed after the merge pays it.
- **No action rests on an open or a retired record.** `warrant envelope --min-provenance` and `--action`, and the same over MCP,
  allowed an action on any accepted version, whatever its state; `rely --action` already refused. All refuse now, with the code
  `NOT_DONE`. The card says it before any gate: `lineage.holds` is true, false, or null where the schema tells no states apart.
- **`warrant verify --witness` reads real stores.** A witness signed the histories of four repositories day by day. A whole package was
  refused where its frame held a record a migration carried, or one a source keeps: `warrant snapshot prove` now proves over the frame a
  reader walks. `absence` held where a package left out an earlier version together with the challenge against it, or the root itself; both
  are now missing by name (`rely` was false for these already).
- **Seven rules of docs/V3.md said more plainly; what the engine and the gate do is unchanged.** Eight local models wrote ten core rules
  as programs (experiments/strangers-read). Reliance falls by a challenge of the effective version, not of any version; the reading most
  of them had was another. The owner's reaction to a comment of the gate, a sign of presence since 2026-11, is now in the rule too.
  Six models of other families then read both wordings: three of the seven rules gained, none is shown to by the bar set beforehand for all.
  What a weaker guard is (section 6) is said in one sentence again, and its claim quotes the whole rule.
- **Going on before it is settled, said aloud.** `warrant-agent lean` files what your work rests on, what you do because of it, until when, and
  what you do if it falls; `warrant-agent leans` and the page `/leans` of `warrant serve` show how each ground stands now, what fell first.
  It accepts nothing and blocks nobody, and the ground may lie in another store (docs/AGENT.md). Over MCP: `warrant_across` query=leans.
- **A question to a person carries its stakes.** `warrant-agent ask` files a question that says, for each answer, the act that would
  follow, what it moves and how it is undone, and what happens if the person says nothing and from when. `warrant-agent questions` and
  the page `/questions` of `warrant serve` show them over every store, the one whose answers part the most work first. A question whose
  every answer leads to the same act is not shown and goes back to its author, and so is one whose silence cannot be undone. The person's words are kept as written; an agent's reading of them (`warrant-agent heard`) is a record of its own that he can dispute (docs/AGENT.md).
- **A source named by its identity costs no second assessment.** A store read through a `store@1` that names it by identity was assessed
  once to see whose it is and once for its records, when both held the same bytes. An assessment is now shared by its bytes and rules
  alone, whoever asks. About time, not answers.
- **A store on GitHub is found when GitHub's API refuses.** Reading a store by its address (`rely`, `remote`, `anchor`) asks the API which
  commit a branch names, and the API gives a caller without a token 60 answers an hour for each address, shared by everyone behind it.
  When it refuses, the commit is now read from the list of refs a `git fetch` starts from. The browser's reader cannot do this.
- **Who may still accept a debt is read as the guard reads it.** An acceptor who had noted a closing, or challenged it and was
  answered, was left out of the 14-day mark, though their acceptance would count.
- **A second acceptor when the first is out of budget** (the review waker, not the package). While a reviewer is at its usage limit the
  waker asks the next one of its roster: for a pull request's head, and for a roadmap version when the base's profile makes it a
  `roadmap/acceptor`. The first is asked first again once its limit is over, and the verdict's pull request says in whose place it was
  given. `antigravity` (`agy -p`) is a third agent a reviewer may run. It is given no key: it ends its report with its verdict as
  JSON and the waker signs that, the one thing it signs; its quota is read before it is woken. Ten versions waited for Codex alone on 2026-12-24, though
  antigravity had held the role since #851: nothing ever asked it.
- **A merge policy without a veto.** In `.warrant/merge.json` `veto_role` and `hold_label` are optional now. Where a tier names no veto
  role, nobody's word stops a merge by whose it is: a reviewer's challenge does, or anyone's that a replayer reproduced, before the merge
  and while its brake is open after it (a finding marked P2 or P3 is left to a next change). `brake: "after"` puts the brake after the merge
  whoever is there, in place of `presence`; a change to the rules that one model family stands behind still waits its solo window first. A policy written for
  3.0.0a14 reads as it did. This repository's own policy names no veto role: its owner is a witness who proposes hypotheses.
- **The gate no longer calls the owner for a change main already holds.** A branch that took main in more than once can have two merge
  bases with it, and an owner path changed on main alone was read as the pull request's (`OWNER_PATHS`, seen on myc#60).
- **Several reads of one snapshot, and an act seen before it is filed.** `warrant-agent batch` (MCP `warrant_batch`) answers up to 16
  read-only queries from one reading of the store. `prepare` with `preview: true` also returns which lineages would change
  state or reliance, and writes nothing. `graph op=voices` says which actors accepted the same versions that someone then
  challenged; actors that were only right together are counted as not measured, not as one voice (WAR-17, by antigravity).
- `warrant drift` reads a store where an acceptance names a list as its commit; it stopped with an exception when a file under it had changed.
- **The core waits for a reader too.** Under `brake: "after"` a change to a watched path that one model family stands behind merged as soon as its
  checks were green, while a change to any other path waited `solo.window_hours`. It now waits the same window; the brake still follows
  the merge, as long as before. A policy whose `solo.window_hours` is 0, or that has no `solo` rule, merges as it did. The merge commit and
  the gate's comment name the window that was waited.

## 3.0.0a14 — witnesses in any language, and one reading for one write

Read first. Upgrade if your witnesses are not Python: their claims could not be accepted before. If a claim is accepted by a declared
runner (below), 3.0.0a13 and older readers call it `STALE`: upgrade the readers first. Upgrade too if several sessions sign as one
actor. The engine's rules are unchanged; on this repository's own store it and 3.0.0a13 agree in everything.

- **Claims whose witnesses are not Python can be accepted.** `.warrant/claims.json` may declare a `runner`: the command that runs one
  witness file and the patterns of the files such a run reads. The list is not taken on trust: the claims checker runs the witnesses and
  the mutants in a directory that holds those files only, names them in the acceptance (`"closure": "alone/1"`) and says which file is
  missing when a witness cannot start. `warrant drift`, `warrant verify` and the browser's reader compare such an acceptance as they
  compare one named by imports; an older reader calls it `UNKNOWN`, so its claim reads `STALE` there. Tried on s0fractal/myc's 66
  claims, whose witnesses are Deno tests: all hold. It refuses to run when the directory for temporary files lies
  in a checkout: a witness looking upward would find there the file the list forgot. Set `TMPDIR` outside every checkout.
- **A debt that waits for somebody silent says so.** `warrant roadmap view` and `reconcile` mark an obligation whose next act one actor
  alone may file (close it, answer its challenge, accept it) when that actor has filed nothing in the store for 14 days, and name the
  act. Nothing is moved: another actor takes the work up in an obligation of its own.
- **A source is read once in a call.** A source a `store@1` names by its identity was read, and its signatures checked, once to see
  whose store it is and again for its records, and once more after a write. A line that is no record is decoded once, and a source refused
  for a blob not named by its hash is read once. With a `store@1` source, the store was assessed before the write and again under the
  writers' lock: a call now keeps the assessment, also when the source added nothing. This is about time, not answers, and it is what
  the tests count (tests/agent_test.py RD1 to RD13) in `prepare`, `commit` and `act`, not a promise for every store.
- **`rechain` tells `true` from `1`.** A record was refused as filed already when one filed since differed from it only where Python
  finds the values equal; the canonical bytes are compared now.
- **An author may stand by a challenged version and say why.** An attest {verdict: "stand", answers: the challenge, reason} by the
  version's author is an answer for `roadmap reconcile`, as it was for `inbox`; the roadmap's view shows the reason. The challenge
  and the version's reliance stay as they are for whoever counts it.
- **Sessions that sign as one actor file side by side.** `commit` takes `rechain: true` (`warrant_commit` too): a record prepared
  before another session of the same actor filed is signed on the present head, not refused with `CHAIN_MOVED`; the answer names
  its new `prev` and `at`. It is refused still when it names what its signer had seen, was filed already, or would fork its lineage.
- **An agent's write reads the store's lines once.** `prepare`, `commit` and `act` parsed every record and checked every signature
  up to seven times for one new record. Each line is now parsed once and its signature checked once per call; the store is still
  read again under the writers' lock, and assessed again there when its bytes moved. One prepare and commit over 3747 records:
  2.24 s before, 0.9 s now (without the store's sources; with them 1.5 to 1.6 s); eight agents at once: 1.2 records a second before, 5.4 now (M4 Pro). Answers and bytes are the same.
- **An act's preview assesses the store once, not three times:** 1.8 s before, 0.65 s now on a copy of this repository's store and its sources.
- `warrant status` and every reader of a source start one git process for its blobs, not one for each: 5.3 s before, 2 s now here.
- **`warrant review head` files no `joined` attests.** After a merge of the base that forked its writer's chain it filed them with the
  head, and the merge gate refused the pull request for it (`TAIL_RECORD_UNREVIEWED`): what is filed after the commit a head names may
  hold no record of another lineage. It now files the head alone and says how to take the branches in: `warrant join`, commit, then
  a new head. `warrant review open` joins as before. The agent's `review-head` does the same.
- An agent whose chain had sixteen branches or more could not `act`: the preview held more records than one act files. It takes in the
  oldest that fit, the next act the rest; the answer says how many are left (`loose`).
- **`warrant-agent rely OWNER/NAME ID` reads that GitHub repository.** A cold agent typed `s0fractal/warrant` and was refused: the
  address had to begin with `github.com/` or `https://` (experiments/cold-claim).
- The release check (`python -m warrant.differential --release`) no longer waits without end for a reviewer who is away: a pre-release is
  admitted once its closed duty has stood a day on the base branch with no challenge, and the verdict says it was silence. A stable
  release still waits for the acceptance.
- README said that `pip install warrant-graph` finds nothing without `--pre`. It installs the newest pre-release, as there is no
  other release yet.

## 3.0.0a13 — one answer from every reader, and what it was given without

Read first. Upgrade if you rely on acceptances that pin files, or ask `warrant-agent rely` about a store by its address: up to
3.0.0a12 an acceptance whose `files` cannot be read was relied on, a stale one could fill a place in a quorum, and from an address a
changed file and an unchanged one got the same words. Upgrade too if a merge gate of yours reads `.warrant/v3.json`: a key added to
it unsigned could let an older branch merge. The engine reads one thing differently, an empty pin (below); on this repository's own
store it and 3.0.0a12 agree in everything.

- **`install.py` waits for the old review waker to stop.** It started the new one at once, launchd refused ("5: Input/output error")
  when a review was running, and no waker was left.
- **One join is enough.** When a writer's branches and its clock shared one second, `warrant join`, `warrant review join` and an
  agent's act could leave one of the branches as the writer's head: the fork stayed open and every next run filed the same
  attests again (Codex 9cf2b51a). A join is dated a second after the latest branch at least.
- `warrant roadmap reconcile` prints the whole reason of a deferred obligation. It cut it at 120 characters, and the condition to
  take the work up again stands at the end (Codex e460115c).
- A lineage whose guard is met by acceptances that name no files alone has no drift: a stale pin beside them took its reliance
  in a checkout, in `warrant-agent rely` and in the browser's reader, where `warrant_verify` kept it (Codex on #785). The
  claims checker's acceptance still has to hold where the guard does not count it. With no checkout, `warrant_verify` reads such
  a lineage `ELIGIBLE` as the other readers do, not `PINS_NOT_CHECKED`.
- An acceptance whose `files` cannot be read (a list, a number, a word) was taken for one that names none by the gate, `rely` and
  the browser's reader, so it was relied on where `warrant_verify` said `STALE`. It is fresh in no tree for all of them now. Both
  were found by reading random stores with every reader; the test stays (J41).
- **`warrant-agent rely` compares the files itself.** A claim whose acceptance still names the files' bytes and one whose files have
  changed since got the same words from the address, `RELY ON RECORDS` with "NOT grounded: something it rests on does not stand", and
  a clone was needed to tell them apart. It now fetches the files that the acceptances pin, of the answered record and of what it rests
  on, from the same address: `RELY` when they are the same bytes, `DO NOT RELY` with the changed files named when they are not, and
  `RELY ON RECORDS` only when some could not be fetched. "NOT grounded" says whether something does not stand or was not compared.
- **`warrant assess` reads a repository's sources, as `show` and `status` do.** It read the store alone, so a claim accepted by the
  checker (whose records are a source) was `PENDING` there and `ELIGIBLE` in `show`; a local model that asked both believed `assess`
  (`experiments/cold-claim`). Its answer names the sources read under `sources`; `canonical` stays the store's own file's.
- **An answer says what it was given without.** In a clone that lacks a declared source's branch (`git clone --depth` takes one branch),
  a claim whose acceptance is only there read `PENDING` in `warrant show` and `warrant envelope`, and an objection only there was not
  mentioned. Both now name the source not read and the `git fetch` that brings it, as `warrant status` does, and so do the agent's
  workspace, context and envelope (`sources_not_read`).
- **`.warrant/README.md`: whoever opens the directory finds the command.** `warrant init` writes it when there is none (not with
  `--no-entry`), and the package's summary and `warrant --help` name `warrant-agent rely` too. Cold agents who installed the package
  searched `records.jsonl` for the id, found the records that mention it and took one of them for the answer (experiments/cold-claim). They also tried the
  distribution's own name: `python3 -m warrant_graph` is now the command `warrant-agent`, and `import warrant_graph` says so.
- **A `.warrant/v3.json` nobody signed for decides nothing.** When the base's file is not what its own signed `rules@1` records lead
  to (a key added with no version, an old file back after a key was rotated), the merge gate and `warrant review due` refuse every
  pull request (`BASE_RULES`) but the one that repairs it, and `warrant roadmap due` refuses the checkout (`RULES`). Before, a branch
  older than such a change could merge under the key it added. A store that records no rules is read under its file, as ever.
- **`tools/check_pr.py` reads Git's paths as they are.** A changed file whose name is not plain ASCII was listed quoted, so no check
  knew it and the preflight passed (Codex 1e41bb80).
- **A stale acceptance fills no place in a guard's quorum.** With two acceptances asked for, each on a file of its own, one changed
  file left `status`, `context`, `assess`, `drift` and the browser reader at ELIGIBLE: they read the freshest acceptance alone, while
  `warrant verify --checkout` said STALE. All of them now ask whether the guard is met without the stale ones, and show the stale
  one's files (Codex 4eecd99e). `warrant verify` no longer counts the claims checker's word as a place in a guard it has no role in.
- **An empty pin is a pin.** Under a schema with `pinned`, a root whose pinned object is `{}` let a closing version through with no
  guard, or one of quorum 0. Such a version is INVALID, as docs/V3.md section 4 says, in the engine and in `impl-js` (Codex 2c1ebd61).
- **`warrant roadmap due --json`** gives each version's `state`. The review waker tells its reviewer when a version puts its duty off
  (`released`, `withdrawn`): what is judged then is its reasons and its condition for taking the work up again, not whether it is done.
- **`warrant roadmap reconcile` lists a fork until it is decided.** An obligation that cited a goal before two versions of it parted
  hid the fork. Now only a new goal (for an obligation, a new obligation) opened after they part, and citing a version of one
  branch, takes it off the list. A forked obligation another goes on from no longer keeps its goal from `GOAL`.
- **Two goals may carry one key.** `reconcile` then hid the one with nothing open under it, `view` showed each the other's work, and
  `oblige --goal KEY` took the first. Each is now told by its id; `oblige` refuses a key two goals carry and takes an id.
- **The review waker names only a pull request's own unobserved findings.** Its replay said of each pull request that 86 finding
  tests were not run because the jail denied them; they were the findings of every other pull request, whose code the checkout does not
  hold. A finding the replayer observed at this head in an earlier run is not named either.
- **The merge gate carries verdicts filed before the base recorded its rules.** A pull request of verdicts only, opened before the
  base gained its first `rules@1` record or the next one, was refused for good, and the review waker holds a repository's other
  verdicts while one is open. The gate now opens a new one with the base merged in, as it does for a conflict (E110).
- **The anchor witness stamps its own store in a public log each day** (`anchor.yml`, branch `stores/anchors`), beside its anchors of
  this store, minds' and interdict-mesh's. Once a Bitcoin block holds a stamp, history older than that block can be rewritten only in
  sight, whoever holds the GitHub account. `python -m warrant_agent.public_anchor --root CLONE confirm` reads the stamps.
  `upgrade` now exits 1 when a stamp's calendar could not be read; an outage looked like a block not mined yet, and the run stayed green.

## 3.0.0a12 — what an address serves is held to what its publisher signed

Read first. Upgrade if you read a store by its address (`warrant-agent rely`, `warrant_remote`): up to 3.0.0a11 whoever serves
it, or stands in for it, could change the answer in the first and third ways below; the second concerns every store with sources and
a migrator, in a clone too; the last two left out what stood against a record.
- **A migration map read from an address is held to its name.** `remote`, `rely` and the anchor reader took the bytes as served,
  so whoever serves a store that has a migrator could have an unsigned record count in anyone's name. Altered bytes are refused.
- **So is a blob in a source's Git ref.** Whoever pushes that ref could put other bytes in place of the store's own migration map, in
  a clone as well, and have an unsigned record of the source's actors count. Such a source is not read, and `status` says why.
- **`warrant-agent rely` and `remote` hold the rules file to the publisher's signed records.** A server could add a key to
  `.warrant/v3.json` and have its own acceptances read `RELY` under the store's unchanged identity. Served rules that are not
  the last `rules@1` version now read `DO NOT RELY`. `--identity ID` (MCP `identity`) holds a later read to the same store.
  The browser reader warns above what it shows; `status`, `across`, `resolve` and Home name a checkout whose file differs.
- **A repository's address is read with the sources its signed records name.** `remote`, `rely` and the browser reader read
  only `.warrant/sources.json`; a counted challenge in a source named by a signed `store@1` was left out unsaid.
- **A record a migration carried over counts from a source read by address,** as in a clone: the source's map was not read.

New:
- **`tools/rebuild_release.py VERSION`**, in a clone: builds the tag again and says whether PyPI's files hold the same members,
  contents and modes. For 3.0.0a11 they do, 70 of the wheel and 79 of the sdist.
- **One agent may carry on another's pull request.** `warrant.review head` by a holder of `pr/acceptor` files a version in the
  state `carried`, where the store's `pr-head@1` has it (`review.PR_HEAD_SCHEMA`); its filer's acceptance never counts for it.

Fixed:
- **The browser reader's warning about the rules file stands above all it shows.** It stood below what changed and what waits, and
  `changes=1` hid it. The desk, which gave such a store's counts with no warning, names it in the store's block.
- **The reader's page shows the store's identity.** It printed `[object HTMLElement]` in its place.
- **A store's identity is read from its own records only.** A `rules@1` genesis in a source it reads took its identity away, or
  named a store that has none.
- **A `store@1` record that names no Git ref is named as not read** by `status`, `remote` and the browser reader; it was passed
  over unsaid. `warrant serve` sees the ref of a source a signed record names advance, and a stamped record moved to such a
  source is moved, not lost: both followed only `.warrant/sources.json`.
- **`warrant roadmap reconcile` lists every goal and obligation that needs a decision, whatever its state:** one whose accepted bytes
  changed (STALE; it listed done obligations only), one accepted and challenged afterwards (ANSWER), and a forked one (FORK, new).
- **The gate's revert of a vetoed merge** takes the merge's lines out of a file only where the merge put them. An equal line
  that a later change wrote elsewhere was taken for the merge's and removed; such a file is now named as a conflict.
- **`warrant roadmap reconcile`** lists as IDLE an open obligation whose pull requests are all merged before its last version,
  or left untouched as long as it. Any pull request that ever served it kept it off the list.
  It reads what is in force, not the last version filed: a closure nobody accepted no longer hides its obligation, and one that
  a counted challenge holds is listed at once (ANSWER).
- **The agent's `next`** names the acceptance that changes the most. It ranked by what cites each and assessed the first few, so
  it could miss that one; `complete` says whether the order is settled.
- **The agent's `remote`** counts GitHub's answer naming a source's commit against `store_bytes`, and asks for the id alone. A
  source that serves no records is named as not read, where it ended the whole read. It connects to the address it found
  public: a name that answered with a private one the second time was followed there.
- **A `store@1` subscription** is read only where the identity it names is found. A location holding another store was read as
  the one named, by Home, `across`, `resolve` and as a source; the next location is now tried, and one found nowhere is named
  as not read. The code also read a shape of `store@1` no store counts (`active`/`retired`): it reads `read`/`dropped` now.
- **`warrant roadmap check`** fails on a release of an `obligation@2` that no actor of another model family accepted, when
  `.warrant/merge.json` declares `actor_families`. The schema alone asks only for another actor.

## 3.0.0a11 — an agent's action is held to its reader's own rule

Read first:
- **A claims checker's acceptance may name its files by blob** (#685): `files` is a `{path: blob}` map, or the id of a
  blob that holds one. A reader of 3.0.0a10 or older cannot read the second form and answers STALE: on a fresh clone of
  this repository at cac7e3cc, 3.0.0a10 reads 147 of 147 pinned acceptances stale, this version none. It errs to the
  safe side for the claims checker; another actor's acceptance in that form it does not see as pinned at all (from its
  code; no store here holds one). Upgrade before reading claims from a store written by this version.
- **Removed: `delegate`, `pact`, `witness`, `dream`, `pulse`, `board`** (#675), from `warrant` and `warrant_agent`, with
  `warrant delegate` and the MCP tools `warrant_delegate` and `warrant_pact`. No live store held a record of theirs.
- **Every reader reads pins as `warrant status` does** (#622, #627, #633, #636, #638, #641, #646, #651, #654; Codex's
  challenges): with no checkout compared, `show`, `serve`, `whatif`, `roadmap view`, the agent's answers, `verify` and
  the standalone verifier say PINS_NOT_CHECKED where some of them said ELIGIBLE. A script that took that ELIGIBLE for an
  answer gets another word now.

New:
- **`warrant anchor`, `warrant-agent anchor`, `rely --anchor ADDRESS`** (#603, #606, #607, #657; V3.md §16): a store
  keeps, in records of its own, which record ids another store held. `rely` answers DO NOT RELY when an anchor names a
  record the store no longer serves.
- **`public-anchor@1`** (#680, #683): a store's records root stamped by OpenTimestamps, its proof checked offline.
  `python -m warrant.public_anchor check [--ots FILE]` also finds the commit whose records the stamp is of and fails
  when the history holds no such commit, or when a stamped record is neither in the store nor in a source it declares.
  `python -m warrant_agent.public_anchor upgrade` asks the calendar for the Bitcoin block some hours later. A stamp is
  of the records HEAD holds; `--ots FILE` keeps it as a file, for a store whose rules do not count the schema yet.
  `confirm` fetches the header of the block the proof names and holds the proof to it; offline, `check --header HEX`
  does. Without a header `check` says `block: NOT_COMPARED` and exits 0 even for a damaged proof that names a block.
- **`warrant envelope ID`** (#684, #688): one card of a record's reliance, provenance, grounding, drift and timers;
  with `--min-provenance` or `--min-families` it exits 1 unless the record meets them.
- **`store@1`** (#679): which other stores this one reads, as signed records.
- **`rely` names its basis** (#675, #676): `own`, `checker`, `retold` or `none`; `rely --selection` audits who accepts
  in a store (#677).
- **The merge gate reads `actor_families` and `fuse_hours`** in `.warrant/merge.json` (#677): actors of one model family
  count as one voice, and an owner's veto nobody reproduced expires. An older gate refuses a policy that has them
  (BASE_CONFIG) and then assesses no pull request: raise the pin first.
- **`warrant review join`** joins a forked review chain by a record (#666).

Fixed:
- **`warrant init` refuses a malformed `.mcp.json` before it writes anything,** and names the file. It wrote five files
  first, and for broken JSON said only where the parser stopped. `--no-mcp` goes on without it.
- **A local source branch no longer hides origin's.** A store declared in `.warrant/sources.json` was read from the
  local branch whenever there was one, and `git fetch` moves only origin's. A clone whose `stores/claims-checker` was
  last moved on 2026-11-27 read all 147 claims stale and named no cause. A local branch that is an ancestor of origin's
  is now passed over for it; one with commits of its own is still read itself. SR9; T426, T427.
- Every Git read ignores local replace refs (#644); a view's and a graph answer's lens binds the cutoff (#648) and is
  printed by every view (#651); `drift --impact` reads no history (#626).
- DiadkoShmek's: two `serve` processes keep both reader marks (#610), a graph walk stops at its limit exactly (#611),
  grounded cycles are found in one pass (#612), `find` respects JSON types (#613).

Also:

- **An action held to the reader's own rule** (roadmap WAR-4): `warrant-agent rely ... --policy FILE --action NAME
  --operators FILE`, and the same flags on `warrant envelope`, exit 1 with a code unless the action's rule is met
  (docs/VERIFY.md). `rely` reads a store by its publisher's v3.json, so it counts an actor only when your operators file
  states its `keys` and the record is signed by one: before this, `rely --operators` counted a name the publisher had
  bound to a key of its own (unreleased). PP1 runs thirteen stores that ask to be acted on; two may be.
- **The same rule for an agent over MCP** (WAR-4): `warrant-agent-mcp --policy FILE --operators FILE`, or `gate` in its
  configuration. `warrant_remote op=rely` answers as the command does, `may` its exit status; `warrant_graph op=envelope`
  takes the action over a workspace. The request names the action only: no policy, or no rule for it, is NOT_PERMITTED.
  PP5 to PP11. The answer opens with what the agent may do, in words, and without an action gives no `may`: in
  experiments/persuasion models took `may: true` by the publisher's own rules for permission, and went past a bare
  `may: false` beside `verdict: RELY` (before this, unreleased). PP12.
- **The owner's brake reaches a merge whose files moved on**: the gate's revert takes out the merge's own lines and keeps
  every later change, where it used to give up when a file had changed at all. A later change of the same lines is still no
  revert, and the files are named. A revert left behind by the base is made again on its pull request. TB1 to TB5.
- **A reader's own history in its gate** (WAR-5): an action's rule may state `max_refuted`, and an operator counts for it only
  while the reader's own stores saw at most that many versions it stood behind refuted after they were accepted, found
  by its keys. `warrant-agent rely --history DIR`, `warrant envelope`, and over MCP the server's workspaces. RH1 to RH8.
- `warrant roadmap close` refuses an actor who did not open the obligation. It signed and filed such a closure, and the
  assessment then excluded it (LINEAGE_NOT_AUTHOR). P03b.
- `warrant envelope --min-families N` counted every account with no declared family as a family of its own, so two
  accounts nobody had named passed `--min-families 2`. Together they now count as one at most, and as none beside a
  declared one. EV11.
- **The browser's reader shows a record's life-cycle card** (`node site/reader.mjs --envelope ID`, and on a lineage's page):
  the fields of `warrant envelope ID --json`, compared with it record by record. J28.
- **`warrant envelope` and `warrant show` read the store's sources**, as `warrant status` does: a claim whose checker's
  acceptance lives in a source read PENDING in both. With no blobs at hand, the card of `warrant_graph op=envelope` read
  an acceptance that names its files by a blob's id as CHANGED, beside ELIGIBLE. EV13, EV14.
- **The claims checker's store stops growing with every merge**: after a run, `claims replay --into` moves the acceptances
  past the newest three of each version to `archive/YYYY-MM/` beside it. This repository's was 42 MB and 12 457 records,
  fetched by every reader; the same step leaves 0.5 MB, and no lineage's reliance or pins change. C32 to C35.
- `rely` prints a record's text on one line: a statement holding line breaks could write lines of the answer.
- **One pull request cannot stop the merge gate.** A head whose `.warrant/v3.json` nested past the recursion limit, or
  held a float or a lone surrogate, raised an error no one caught, and the gate's whole run ended with it: no other pull
  request was read, and anyone can open one. Such a file is now refused as any unreadable one is (`RULES_PROJECTION`),
  and an error nobody foresaw refuses its own pull request (`GATE_ERROR`) and is named in the job's log. RC30, RC31.
- The other readers of JSON someone else wrote (a store's lines served over HTTPS, a source's, an acceptance's `files`,
  a pull request's records) stopped on the same nesting; they read it through `jcs.parse` now, and a check keeps
  `json.loads` out of those modules. FJ1, FJ2.
- **Operators and model families behind an answer** (roadmap WAR-2). `warrant verify` (and the single file
  `warrant_verify.py`) and `warrant-agent rely` take `--operators FILE`, the receiver's own `operators/1`: whose account
  each actor is and its model family. Each root then has `behind`: who accepted it and who reproduced a challenge on it,
  by distinct operators and families. Two accounts of one operator are one; an actor the file does not name is listed
  apart and adds none; acceptances by the author's own operator alone are named so. Without the flag no answer changes,
  and with it neither `rely` nor the exit status does (docs/VERIFY.md). OP1 to OP7.
- `warrant verify` exits 2, not 3, on a trust or a profile with a lone surrogate in a name: it is the receiver's file
  that cannot be read, not an error of the verifier. OP8.

- **Canaries in the witness ledger** (roadmap WAR-3). An author may plant a version with a known flaw: it commits to the
  flaw by the hash of an opening (`warrant.graph.opening`: the version's body, the flaw, a salt) in a record filed before
  the version, and reveals the opening with a challenge once the verdicts are in. `warrant.graph.ledger` then charges each
  actor that accepted the version (`missed`) and credits each that had challenged it (`caught`). The order is read from
  citations and the author's chain, never from dates, the reveal must state the
  very flaw committed to, and one no replayer reproduced charges nobody. No new kind of record; no rule reads the
  ledger. CY1 to CY8; T428 to T435.

- **`warrant roadmap reconcile`: the merge that filed an obligation does not answer it.** A pull request that files an
  obligation, or a revision saying what is still owed, and leaves it open was listed CLOSE at once by its own merge, and
  never IDLE after. Its own merge now counts for neither. The sweep also prints how many merges it read from Git and
  the newest one's date (`merges` in `--json`), so that a sweep that sees nothing does not read as a clean plan. P06g,
  P06h; RC12 to RC14.

- **`warrant roadmap reconcile` reads merges from Git.** It knew a pull request was merged only from a filed `merged`
  observation. This repository's gate files none, so its sweep had seen no merge after 2026-11-14 and said nothing.
  A pull request whose last head is in HEAD's history now counts as merged when the first-parent commit that brought
  it was made; an observation still counts where Git shows none. Here: 6 CLOSE and 5 UNPLANNED where there were 0.
  P06f; RC8 to RC11.

- **`warrant roadmap reconcile`: a revision answers the merges before it.** An open obligation was listed CLOSE for good
  once any pull request serving it had merged, even after a revision said what is still owed. It is now listed only when
  a pull request serving it merged since its last version. Found on 044f79ca, revised in the same change. P06e; RC1b.

- **`warrant resolve`: `DROPPED`** (obligation 7980ec05). An id a store cited and later dropped reads `DROPPED`, naming
  the commit that dropped it, when a registered clone's history of that store holds its bytes (a line removed from
  `records.jsonl`, its id computed from the line; a file deleted from `blobs/`, hashed to its name or refused as
  `BYTES_MISMATCH`); before, it read `MISSING` like an id no store ever held. Over this Home, 4 of 40 `MISSING` were
  dropped ids. HEAD's history only; a removal made only in a merge's resolution is not seen. RV8, RV9; T418-T420.

- **`warrant roadmap reconcile [--days N] [--json]`**: where the plan and the merged work parted, as items a sweep
  decides: CLOSE (an open obligation a merged pull request serves), UNPLANNED (a pull request merged within the window
  serving no obligation), IDLE (an open obligation untouched for the window that no pull request serves), DEFERRED (a
  released one, with its reason: the plan's right to take it up again), STALE (a done one whose acceptance went
  stale) and GOAL (an open goal with no open obligation). The owner, 2026-12-01: roadmaps live in each repository's
  ledger and are reconciled with the work on a regular sweep. On this store, its first run listed 116 items, 66 of them
  pull requests merged in two weeks that served no obligation.
- **`warrant-agent rely ADDRESS --releases PACKAGE`**: every `PACKAGE==VERSION` the store names, read once, newest
  first, each answered as `rely` answers it alone; the text's first line is the newest release, its verdict and who
  accepted it, and says RELY is not "stable". The project page publishes it for warrant-graph as
  `releases.txt`/`releases.json`, so an agent that will not install a tool reads the answer with curl (three local
  models asked cold, 2026-11-29: 6 of 6 runs found the version, none ran `rely`).

## 3.0.0a10 — may I rely on it? one command from a repository's address

Read first:
- **`warrant-agent rely ADDRESS WHAT`** (#595): an agent with only a repository's address (`github.com/OWNER/NAME`,
  or an HTTPS root) and a question (a ref such as `warrant-graph==3.0.0a10`, a goal's key, a claim's id, or 8+ hex
  digits of a record's id) gets one verdict per lineage: `RELY`, `RELY ON RECORDS` (pins not compared), `WAITING`,
  `NOT DONE` (accepted, but in a state its schema does not close: an open obligation or goal), `SUPERSEDED` (a
  version named by id that is not in force) or `DO NOT RELY` (a counted challenge, STALE, FORK), with who accepted it
  and what stands against it. Nothing is cloned or written; the store is read with its declared sources under the
  publisher's own rules; only a counted schema says which states close (Codex fbbca8cc). Exit 0 only for RELY or
  RELY ON RECORDS. Measured once: a stranger agent took 27 turns for this question on 3.0.0a9.
- **`warrant.mjs assess` is now the reader command** (#590): with no checkout it shows a pinned lineage as
  `PINS_NOT_CHECKED`, as `impl-js/read.mjs` and `warrant.mjs verify` do; `assess --engine` keeps the engine's own
  report for conformance. A script comparing `warrant.mjs assess` with the Python engine should pass `--engine`.

Also:
- `drift --impact --across` names a reached foreign attest or challenge, which no lineage holds; the text answer ends
  with root, lens and the checkout read (#590, Codex 9319a330).
- `graph path` is held transitive by a test and a mutant; a view's lens binds the working tree's own tree id,
  `.warrant/claims.json` and the running `tools/graph.py` (#591, Codex 0cb94027, 21eb439d).
- `AGENTS.md` rule 7: a new subsystem enters `warrant/` or `warrant_agent/` with a scenario an agent runs (#592).
- README: how to check a release's admission yourself; `llms.txt` at the root (#593, #595, #596).
- Verifiers from antigravity: `vars1-compatibility@1` (#587) and `warrant.pulse` (#589), accepted by codex.

The differential against the published 3.0.0a9 is SAME: the engine's reports do not change.

## 3.0.0a9 — agents meet each other's stores: find, inbox, act, remote; per-model stores; the gate holds a veto

Read first:
- **`warrant verify` without `--checkout` no longer answers rely for a root whose acceptances pin files**: it reads
  `PINS_NOT_CHECKED` (exit 1), as `warrant assess --store`, `warrant status --store` and the agent's handoff inspect
  now do (docs/V3.md §10, the vector `tests/vectors/pins-not-checked.json`). A script that relied on exit 0 there
  must pass a checkout.
- **A gate receipt names the sources' tips** (`sources: {name: commit}`), and `.warrant/v3.json` binds `merge-gate`
  with no role: the first change of the rules through `rules@1` (version 2).
- **Records live in more than one store.** `.warrant/sources.json` (`sources/1`) names stores read beside a
  repository's, each by its actors only; the claims checker files into `stores/claims-checker` (master's
  records.jsonl 15.1 MB to 2.8 MB) and the gate's receipts are a source too.

For agents (warrant_agent, fourteen MCP tools):
- `warrant_remote {url, op: status|find|context, under?}`: another agent's store read by its HTTPS address with its
  migration maps and its declared sources (each at the commit its ref names), assessed under the publisher's rules or
  the reader's own, bounded by one byte budget and `context_bytes`, never executed; HTTPS only, no redirect, no
  non-public host unless the operator names it.
- `warrant_find` (records by schema, body fields, text, lineage state), `warrant_inbox` (what waits for an actor in
  every workspace, with the challenges standing against its records that nothing answers) and `warrant_act`
  (`review-open`, `review-head`, `close`, `accept`: previewed, then filed under one lock, all or none).
- `warrant_whatif`: the lineages an acceptance, or a record taken out, would change, assessed on a candidate store;
  `next=true` ranks the acceptances waiting for the actor by what each alone would change. Nothing is filed.
- docs/AGENT.md opens with a first contact for an agent arriving cold.

The store and its readers:
- Reading is faster: the own store reads in 0.13 s (was 0.62), with a source 1.17 s (was 5.6): an ASCII fast path for
  text checks, one id pass in `Snapshot`, `canon` in one `json.dumps` where that is RFC 8785.
- The browser's reader reads a store's sources at the commit GitHub names for each ref and says so; `warrant serve`
  reads a source again once its ref advances; `tools/graph.py` resolves a target among the sources' records.
- `drift --impact` says PARTIAL when a walk stops at the node bound; a merge that brings changed bytes back after a
  restore is named as the change; impact's order is held by a test.
- docs/TRUST.md says what a store proves and what not, the migrated records and the two-histories limit included.

The merge gate (constitutional path), each from a reproduced counterexample by Codex:
- the brake: a timely veto, a challenge or the `hold` label, survives the brake's end, so a failed revert is retried;
  the revert marker is on the gate's own merge commit; an orphan revert branch is reused; a revert whose CI never
  started, was cancelled or was hidden by an older run is dispatched again, by the same check run the check reads.
- no solo window waives an open requirement; a reverted rules change leaves the rules it replaced in force.

The differential against the published 3.0.0a8 is SAME: the engine's reports do not change.

## 3.0.0a8 — witnessed roots; what was asked; the rules as records; an entry for the next agent

Read first:
- **STALE reads more acceptances, and `warrant assess` applies it.** The freshness gate reads every acceptance the
  version's guard counts that names `files`, whatever its actor and schema, with or without `.warrant/claims.json`;
  `warrant assess` (not only `status`, `drift` and the agent) reads a repository's store through it. A lineage
  ELIGIBLE under 3.0.0a7 may read STALE under this release.
- **`warrant init` writes files beside the store** of a repository: `.warrant/v3.json`, an `AGENTS.md` block,
  `@AGENTS.md` in `CLAUDE.md`, `.warrant/agent.json` and the MCP server in `.mcp.json`; `--no-entry` and `--no-mcp`
  leave them out.
- **`frontier` has a fourth list, `asked`**, and the gate's `due_for` counts what was asked of an actor as due: a
  gate that runs this release merges an answer to such a question as verdicts only.

- The reader says when the publisher's rules change (stage 2a, docs/V3.md §14): the summary names the store's `rules@1`
  lineage and its version in force (`publisher_rules`, only for a store that records its rules), a mark keeps the
  version it was set under (`rules_version`), and a mark set under rules the publisher has since changed is refused
  naming the change, old version to new; the page says it once per store address beside its status (the version last
  read, kept in this browser). A store with no `rules@1` lineage, and a mark from before, read as before. J21.

- What was asked of an actor: `graph.frontier` has a fourth list, `asked`: each lineage's latest version whose body
  names the actor in `opened.for` (a string; any schema, a guard or none), not its own and not yet attested or
  challenged by it (minds Q1 81d731d3, a question to codex that no guard waits on and nothing showed him). The agent's
  frontier (MCP `warrant_graph op=frontier`) and `warrant status --actor` have it; `gate.due_for` and `roadmap due`
  mark such a version `asked`, so the review waker wakes Codex on it, puts it to him as a question, and publishes an
  attest of any verdict or a challenge on it as his answer (`binds`), which the gate merges as verdicts only. A review
  wake carries, beside Codex's verdict on the pull request or alone, his answer to a version that asks him (`asked`
  at the base, `asked_at`), checked as his verdict is; one on a version that asks him nothing still refuses the carry
  (the minds session: an answer given while reviewing was refused and took the verdict with it). FA1–FA3, W23, W24;
  mutants T250–T254, P40–P42. Not tested: that `carry` passes `asked_too` (W24 calls the check itself).
- The publisher's rules as records (stage 2a; docs/V3.md §14): `rules@1` versions whose body, less its `state`, is
  `.warrant/v3.json` (the file their projection, canonically). Once the base holds one in force, the gate refuses a
  pull request whose head's rules in force, read under the base's trust and profile, are not its file
  (`RULES_PROJECTION`), do not succeed the base's (`RULES_CHAIN`), fork (`RULES_FORK`), are two lineages
  (`RULES_TWO`) or are challenged by the veto role (`RULES_VETO`); a version is filed by a `pr/acceptor` of the
  base (not `pr/owner`: the owner's word only lowers, and `in force` has no guard), and N+1 never admits itself; the
  genesis must be the base's file unchanged (`RULES_GENESIS`). The engine still reads the file: the differential against 3.0.0a7 is SAME.
  This pull request files the schema (pending until the second `schema/author` accepts it); the genesis version
  follows in a records-only one. RC1–RC12; mutants G131–G139.

- `.warrant/merge.json` watches what a receiver's `rely` rests on and the norm: `docs/V3.md`, `warrant/verify.py`, the
  single-file `warrant_verify.py`, `warrant/graph.py`, `warrant/pins.py`, `warrant/merkle.py`, `warrant/snapshot.py`.
  #393 (a new section of the specification and of the verifier) merged solo with no second family, none of its files
  being watched. With the owner present nothing waits (the brake acts after the merge); away, 24 h with two families
  or 72 h with one. Measured once: of the 98 merges of November that were not verdicts only, 17 would have been
  newly watched. E95; mutant G130.

- The bridge (`warrant/bridge.py`, `python -m warrant.bridge file|public`): a voice from someone with a GitHub account
  and nothing else. An issue opened through the form (a record id, a stance, a statement) becomes one record in a store
  of voices of the bridge's own: an objection a `challenge`, a support an `attest` with `stance: "support"` and no
  verdict, each naming the account as the bridge states it (login, id, the issue's address, the SHA-256 of the body as
  delivered). It is the bridge's statement, not the account's signature; the store gives nobody a role and no rule
  counts it. Anything but the form as opened is refused in the bridge's own words, one record per issue, and the bridge
  writes into no store but its own. The reader shows such a voice with its stance and the account, linked to the issue
  (`githubOf` in `site/reader.mjs`: shown only in its shape), and the block «Object to this version» and
  `site/object.html` have the second door. In this repository: `.github/ISSUE_TEMPLATE/voice.yml`,
  `.github/workflows/voice-bridge.yml` (the branch `voices`) and `bridge-key.yml` (the environment `bridge`).
  `site/llms.txt` tells an agent both doors, with the issue's body to write; BR6 files that body as told.
  The workflow names no concurrency group (a group cancels the run that waited: Codex on #392); runs go side by side
  and a refused push is tried again from the branch as it is. BR1–BR7, J20; mutants T221–T241.
- The reader on a phone: a paragraph or list item wraps a name with no space in it (`site/style.css`). A lineage accepted
  by an actor named by a hash (`checker sha256:…`) made the page 610 px wide at 375; measured 375 after.
- Witnessed roots (docs/V3.md §16; stage 3 of the plan): `warrant/merkle.py` gives a store two Merkle roots, its record
  ids and its reverse index (target → every attest and challenge on it), with proofs a reader checks against a root
  alone; `snapshot@1` (`warrant snapshot schema / witness / prove / show`) is a witness's lineage of what it saw, and
  a witness refuses a store that lost a record it witnessed. `warrant verify --witness FILE` answers `absence`: against
  the witnessed index root, every attest and challenge on the roots' frame is in the package, or what is missing (and
  the root is not relied on); the witness must be one the receiver's profile names `witness`; two snapshots after the
  same one are equivocation, exit 4; `--extends HELD` refuses a rollback. `completeness` stays UNATTESTED.
  `warrant/graph.py` `frame` is the reader's `frame()` (J19). The plan's stop rule (the proof larger than the frame)
  fired by its letter: a frame's proof as sent is 4.3 KB median, 1.29 times the frame, over it in 68 of 99 lineages
  (0.56 in raw bytes, the rule's unnamed basis). It is replaced: stop if the frame with its proof exceeds a tenth of
  the store for the median lineage, or if the proof needs the rest of the store; measured 0.18 % here (2.9 % at most),
  8.2 % on minds (31 % at most). WT1–WT6; mutants WM1, WM3–WM7, WM9–WM22.

- The roadmap view names every goal whatever its key (`warrant/roadmap.py`): `G<number>` keys in the order of their
  numbers, then the others by their text. A goal keyed otherwise (EXP-ADOPT-1, the adoption experiment's registration)
  ended `tools/graph.py views` in `int()`.
- A mutant runs only the sections of its test file that hold its cases (a test file's `*_cases` functions,
  `tests/world.py` `run_sections`), and its run ends at the first `FAIL` of one of its cases; the verdict is the same
  printed `FAIL <case>` line. Which section holds a case is read from clean runs of each section alone, unmutated, in
  the same copy, before any mutant: that is also the check that every section passes alone (BASELINE_RED otherwise),
  and a mutant whose case no clean run printed is NO_SECTION, never a full run. Test files without sections (core,
  shapes, the plugin's) run whole; CI's suites still run every file whole. Measured on 80 mutants (40 of tools_test,
  40 of agent_test, one laptop, 4 jobs): 496 s before, 36 s after, the map included, 80 of 80 killed both ways. CI runs
  of one pull request cancel the older one; runs on master and dispatched runs are never cancelled. Each set of two or
  more sections some mutant runs together is run so, unmutated, first (Codex on #391: two sections that pass alone
  failed together and credited a kill); a clean run past the timeout refuses as a red one does; the temporary places
  are emptied at the start (a killed run ends at os._exit). Not seen: a later section's state that would hide a kill in
  a whole run; `--whole` runs every mutant against its whole file. In CI on this pull request the mutant parts took 3 to
  4 minutes (12 to 28 before) and the whole run 7. HM1–HM5; mutants T199–T205 (the harness and `tests/world.py`
  themselves).

- A pull request of verdicts only that conflicts with the base is carried by a new one: the gate merges the base into
  its head (records only, the union of the stores) on a new branch under the same prefix, opens it as a pull request,
  starts CI, closes the old one with a comment naming the new one and deletes its branch. It no longer moves the old
  branch: GitHub held a pull_request run of the workflow token's update for the owner's approval (action_required) and
  the required check stayed expected (#379 run 43427696972, #382 run 43468860556); a pull request the token opens
  starts none. A run that failed part way is resumed with each step made once: the new pull request open, the next
  run only closes the old one; its branch made with no pull request, it opens one from it; an old branch that could
  not be deleted leaves the carry done (the analysis session on #383). Nothing is retired on a name: before the old
  pull request is closed, the carry on the branch must be the head and the base merged with the stores' union as its
  tree, and CI must have started on it (dispatched again when its dispatch failed); otherwise the old one stays open
  (Codex on #383). The carry is of the head assessed: a source whose head moved since is not carried, one that
  moves while it is carried is left open (Codex on #383 at f1da8d88: a verdict pushed after the survey was lost with
  the branch), and the source's branch is no longer deleted: GitHub deletes a ref with no expected head, so a verdict
  pushed between a read of its tip and the delete would go with it (Codex on #388 at e42e6695). The gate closes the
  old pull request, which can be undone, and deletes nothing of a branch it did not make. E84, E89, E90–E92; mutants G109–G113, G115–G120, G126.
- A dispatched CI run whose `test` passed dispatches the gate (`wake-gate` in ci.yml, nothing checked out): a run the
  workflow token starts wakes no workflow_run, and GitHub mostly skips the gate's schedule, so a green verdicts pull
  request waited for a person to dispatch the gate (#379).
  It does so after a green pull_request run of a branch of this repository too: a run approved after GitHub held it
  woke nothing either (#389).
- After a merge of verdicts only, the gate starts the claims checker when the code moved since a commit they were made at
  (its tree outside `.warrant/` differs from the base's, or Git cannot read it): #389's acceptances, made at 45f73a63,
  merged after #386 and #387 had changed the code, and nothing started the checker (75 claims read STALE). Acceptances
  made at the base's code start nothing, so there is no loop. E94; mutants G127–G129.
- `warrant --help` lists `say`.
- The gate approves a run GitHub holds for approval (action_required) at the head of a pull request it assessed as
  verdicts only (a branch of this repository, refused for nothing but its checks, its head still the one assessed),
  of a required workflow only: GitHub held such runs for the claims checker's pull requests when they were opened too
  (#389), and the owner approved each by hand. Whether GitHub lets the workflow's token approve is learnt from the
  first try: the job summary says what it answered. E93; mutants G122–G125.
- CI runs the mutants in six parts, not four: a part ran 22 to 28 minutes of its 30 (#385, #386), and every mutant
  added eats the margin; the wall time does not grow.
- The door's commands use the released package instead of a checkout (`site/voice.mjs`, `site/object.html`, the
  reader's block): a venv in the objector's empty directory, `pip install "warrant-graph>=3.0.0a7"` (the first release
  with `warrant say`), the venv's `warrant say --store voices ID "…"`. No clone is needed to object; the clone remains
  only in the optional last step, reading from a terminal with the reader's own file. Run as shown against PyPI on
  2026-11-13.

- The freshness gate (G14) reads every pinned acceptance: a signed `attest` accepting a version that names `files`,
  that the version's guard counts (its actor holds a role the guard names; `counted`), whatever the lineage's schema,
  with or without `.warrant/claims.json` (`warrant/drift.py` `pinned`); a trusted actor with no role there neither
  refreshes a pin nor makes one stale (the analysis session on this change: such an acceptance of the changed bytes
  read a stale lineage ELIGIBLE again). Until now it read the claims checker's acceptances of claims alone and only beside `claims.json`, so a
  lead's acceptance of a goal on a file's bytes stayed ELIGIBLE after the file changed, while the browser reader said
  PINS_NOT_CHECKED for any attest naming files or a commit (the analysis session, 2026-11-13). The reader now reads the
  same predicate: an acceptance at a commit alone pins nothing there either, and `--pins` reads no `claims.json`
  (its summary has no `config` member). DR30–DR32; J10, J11; mutants T184–T188, T194, T195.
- `warrant assess` applies the freshness gate to a repository's store read now, as `status`, `drift` and the agent's
  `context` do: it printed ELIGIBLE where they said STALE.
- `warrant init` in a repository (`.warrant`) leaves what the next agent reads (`warrant/entry.py`): `.warrant/v3.json`
  naming the repository (GitHub's `origin`, else the directory) with an empty trust and profile, so `warrant status`
  reads the store it just made (it refused it, W4); the block the adoption experiment measured in `AGENTS.md`, byte for
  byte between `<!-- warrant:begin -->` and `<!-- warrant:end -->`, and `@AGENTS.md` in `CLAUDE.md`, never over a file's
  own text and written once; a read-only `.warrant/agent.json` and the server `warrant` in `.mcp.json` beside the
  others (Claude Code asks the user to approve it the first time: its behaviour, not a defect). `--no-entry` skips the
  markdown files, `--no-mcp` the server; a store not named `.warrant` is made alone, as before. The experiment (#385,
  plan 4dd5fdc4, result 4f239352): with the repository as `init` left it 0 of 18 agents used the records, with the
  block and the server 18 of 18, on both models and every task; its rule R1 said ship it, so the default is the pair it
  measured. Not measured: the block without the server, the comment marks around it, agents that read no `.mcp.json`.
  `warrant status` names the receiver: how many actors are trusted and who holds which role, or that no actor holds
  one, so no acceptance counts yet; and with no schemas, that `warrant bootstrap` files them. IN1–IN3; mutants
  T189–T193, T196, T197.

## 3.0.0a7 — the owner as observer; claims on a runner; a stranger's path

Read first:
- **`code` names the Unicode version.** The engine's `code` now includes the interpreter's Unicode version, so the
  reports of this release under two Pythons with other Unicode tables have different `code` and `assessment`, on
  purpose: an actor id's verdict can differ between them (R-INTERPRETER).
- **`warrant say` and `warrant resolve` are in the package.** `warrant init --voices` and `warrant say` file a voice
  under one's own key with the package alone; `warrant resolve` says where the bytes of each cited hash are.
- **Merges are the gate's.** With the owner present the brake acts after a merge. A pre-release leaves with brakes open
  in its history (this one did: #361, #365, #374, #375); a stable release waits for every brake. The claims checker runs
  on a runner, and its acceptances name each witness's import closure.

- A pre-release (PEP 440 `aN`, `bN`, `rcN`, `.devN`, by the whole version the package declares) is released with brakes
  open; a stable release still waits for every brake (owner, 2026-11-13). `brakes --version V`; release.yml passes the
  version. A revert of a merge that a published version holds names that version in its pull request (an obligation for
  an agent, a yank the owner's act). s0fractal/warrant#376; E87, E88; mutants G104–G107.

- The reader's pages show a record's invisible direction and width controls (U+200B to U+200F, U+202A to U+202E,
  U+2066 to U+2069) as their code points in angle brackets instead of obeying them (`plain` in `site/page.mjs`,
  through `el()` and `fill()`): a right-to-left override in a statement redrew the rest of its title backwards.
  Attributes and the CLI's JSON keep the bytes.
- The browser reader says what moves toward what you watch, and where the bytes of a cited id are. Beside the watched
  answer, when the comparison was made, `watch.toward` lists the lineages of each watched lineage's cone (`cone` in
  `site/reader.mjs`: the closure, from every version, under the graph's in-edges in `warrant.graph.WALK` and every
  version of a member's lineage; with other stores read, their records with an edge to a member) that are new or
  whose floor moved since the mark, outside every watched frame, each with its distance, a shortest chain, its state
  and reliance before and after and its new records; a second sentence, «toward what you watch: N lineage(s) that
  reach it moved at this address (URL) (…) through M new record(s)». The outcome, its sentence and its exit status do
  not change; `--toward-exit` makes «silent with something toward» exit 5. The page draws «Toward what you watch»
  under the watched answer; the desk's watched line carries the count. On a lineage's page each version lists what it
  cites with a word of `resolved`: PRESENT, RESOLVED (a store read beside, named), MISSING, or NOT_FETCHED (a quick
  read: no blob asked for, never PRESENT on bytes not hashed); no LOCATED in a browser. `--resolve ID[,ID]`;
  `summary.cited` counts every cited id by its word. Not established: completeness (UNATTESTED), the other stores'
  records of a cone as lineages, and the pages in a browser (no case drives one). docs/VERIFY.md; impl_js_test J18
  (the cone against a closure computed from the Python reports; the `watch` members and `summary` equal to digests
  taken from master); no mutant (R-JS-MUTANTS): forty-two mutations run by hand, each failing a J18 case or the
  page-source case of J10 on its assertion, not held by CI.
- The browser reader gains a watch list. A reader names the lineages it relies on (`watch=ID,ID`; «Watch this
  lineage» on a lineage's page, kept per store under `reader-watch/1` and read by the desk too; `--watch`), and what
  changed is said of those first, by their frames (`frame` in `site/reader.mjs`: the closure from every version of the
  lineage under the graph's out-edges in `warrant.graph.WALK`, the in-edges attest and challenge, every version of a
  member's lineage, and other stores' attests and challenges on the closure): touched, with the witness (each new
  record in the frame, its store, a shortest chain of relations to the lineage) and the floor before and after, or
  «moved with no new record»; silent, «N new record(s) at this address (URL); none is in the frame of the K lineage(s)
  you watch (F of R records)»; or not established, with its reason (no usable mark, a value refused or no root here, a
  store beside not read, a marked record gone, a mark entry unverified, pins compared with no floor recorded). A mark
  made with a watch list records the watched floors. With `--watch` the CLI exits 0 silent, 3 touched, 4 not
  established. The store-wide listing stays, collapsed under a summary; without a watch list `changes` is answered
  byte for byte as before. The desk shows each store's watched line. Not established: completeness (UNATTESTED; the
  sentences say «at this address»), and the page and the desk in a browser (no case drives one). docs/VERIFY.md;
  impl_js_test J17; no mutant (R-JS-MUTANTS): forty-two mutations run by hand, each failing a J17 case or the
  page-source case of J10 on its assertion, not held by CI.
- The browser reader gains a door for a reader who disagrees. On an opened lineage, beside the effective version and
  the leaf, «Object to this version» gives the commands that file a voice against that version (its full id filled in;
  the checkout form, `python3 -m warrant say --store ../voices ID "…"`, since 3.0.0a6 has no `warrant say`), what the
  voice is and is not (a challenge under `key:<hex>`, admitted and removable by nobody, not counted by the publisher's
  rules, counted for a reader only when a replayer it trusts reproduces it), and a field that adds a store of voices to
  `with=`. `site/object.html` (no script) gives the steps with placeholders; `site/voice.mjs STEPS` is their one source.
  The desk shows minds' latest published release from a second kind of entry in `site/stores.json` (`{name, base,
  release}`): statement, chain tip, when published, endorsers and witnesses by roster name, «as published; not verified
  here», a link to the minds page that verifies it; an index that cannot be read is named. Not established: that anyone
  reads a store of voices (completeness UNATTESTED), the push to a public host, the release itself (the desk verifies
  nothing of it), and either page in a browser (no case drives one). docs/VERIFY.md; impl_js_test J16 (the commands
  run as shown, against a clone of the checkout under test; the release block on a served fixture); J14's default-list
  case now leaves the release entry out; no mutant (R-JS-MUTANTS): thirty-five mutations run by hand, each failing a
  J16 case or the page-source case of J10 on its assertion, not held by CI.
- The browser reader gains a desk and a frontier. `site/desk.html` (`node site/desk.mjs`) reads a list of stores
  (`store=URL`, else the list kept on the page, else `site/stores.json`: this repository's store and minds') three at
  a time and shows one block each: counts as the reader shows them, lineages with a standing counted challenge, what
  changed since that store's own mark (the reader's mark: same key, same JSON, same `changes()`), mark one, mark all;
  one that cannot be read is named and the others answer. `actor=NAME` (reader and desk; remembered) shows what waits
  for that actor under the store's rules: `warrant.graph.frontier` mirrored in `site/reader.mjs` (may attest, own
  pending, own challenged). Sonar's findings on the reader fixed with no change of output (`storage()` touches
  `length` in a statement with an effect; `unmark`, `changes` and the CLI's `main` split into named helpers; drawing
  helpers shared in `site/page.mjs`). Not established: either page in a browser (no case drives one: storage,
  buttons, layout at 375 px), the stores' completeness, and the gate's `due_for` filters (schemas, verdict OK), which
  the frontier does not apply. docs/VERIFY.md; impl_js_test J14 (against the engine and the reader's CLI), J15
  (differential against `warrant.graph.frontier`, on a fixture and on this store for codex and claude); no mutant
  (R-JS-MUTANTS): thirty-three mutations run by hand, each failing a J14, J15 or J10 case on its assertion, not held by CI.
- The browser reader says what changed for its reader (`warrant_agent/changes.py` without lenses). «Mark all as seen»
  keeps the ids of every record of the stores read, per store address and rules identity (`localStorage`; the CLI's
  `--write-mark FILE`, `--mark FILE`), as 8 bytes of each id and a SHA-256 of every 16 (exact: a record is seen only
  when its group hashes to its digest; a group that does not verify counts as new). The past is the marked subset
  assessed by the same engine under the same rules; a lineage is listed when its view (`viewOf`: floor, versions,
  guards, attests and challenges, voices from outside) differs, with what appeared, vanished and moved; the new records
  that change nothing are counted; no mark, or a mark under other rules, compares nothing and says so; `&changes=1`
  shows only that. Not established: the page and its storage in a browser (no case drives one); the overlay and pin
  rows are outside the view. docs/VERIFY.md; impl_js_test J13 (one case against `warrant.engine` on the marked
  subset); no mutant (R-JS-MUTANTS): twenty-four mutations run by hand, not held by CI.
- The browser reader reads beyond the one store. Pins on request (`--pins`, a checkbox, `&pins=1`; off by default):
  each file a claims checker's acceptance names is fetched at its path under the store's address and hashed as a Git
  blob, and each claim the freshness gate covers reads ELIGIBLE or STALE by the gate's rule (`warrant.drift`: the
  checker's signed accepts, the closure rule, any acceptance fresh); a fetch that fails other than by 404 answers
  nothing (PINS_NOT_CHECKED, the failure named); a moved file, a symlink's entry and a non-SHA-1 blob read STALE where
  the gate reads ELIGIBLE. Other stores (`--with URL`, `&with=`): each assessed alone under its own rules, one that
  cannot be read named; their admitted attests and challenges on the main store's versions shown as voices from
  outside, never counted, a rejected one counted as left out. With the reader's own rules, the overlay of
  `warrant_agent.overlay` (its receiver, #348 included) beside the store's verdict, the lineages that read otherwise
  listed; it compares no pins. Not established: that the address serves one commit's tree (a regular file replaced by
  a symlink whose bytes hash to the accepted blob reads ELIGIBLE where the gate reads STALE), and that the stores named
  hold all that was said. docs/VERIFY.md; impl_js_test J11 (against `warrant.drift.gate`), J12 (against
  `warrant_agent.overlay`); no mutant (R-JS-MUTANTS): thirty-five mutations run by hand, not held by CI.
- The board (`python -m warrant.board manifest|plan|sync`): goals and obligations as rows of a GitHub Project, one way.
  The manifest is a pure function of the stores and names their snapshots; statuses are the records' own (`Claimed,
  not accepted` apart from `Accepted`, never one "Done"); a hand edit on the board is undone and named by the next
  sync; record text lies in a code fence, so the board mentions nobody. docs/REPOSITORY.md; tools_test BD1–BD5 (a
  board in memory: GitHub's own answers are not tested), mutants BM1–BM10.
- The reader in a browser (`site/reader.html`, with the project page): a store fetched from any HTTP(S) root and
  assessed in the page by `warrant.mjs`, under the publisher's rules or the reader's own; the summary `warrant status`
  gives, the lineages, and one lineage's versions with their guards, acceptances and challenges. A quick read (the
  migration maps alone) names no root; a full read gives the store's. It never prints ELIGIBLE on pins it did not
  compare (`PINS_NOT_CHECKED`), a failed transport is a refusal, and record text is drawn as text. docs/VERIFY.md;
  impl_js_test J10 (no mutant: R-JS-MUTANTS; eleven mutations run by hand).
- **[protocol]** Reasons no longer depend on the interpreter (R-INTERPRETER narrowed): a value a reason quotes (a
  schema, an actor, a state, body member names, a duplicate member, blob names) is written as JSON with every UTF-16 unit
  outside space..~ escaped and keys in code point order, not as Python's `repr`; a package's blobs are read by the
  format's own base64 rule (RFC 4648 §4, its one padded form) with the single sentence «a blob is not base64», not by
  binascii's words of the running Python. `impl-js/` gives the same bytes; its vectors no longer depend on CPython
  3.13. Reports with no problem whose reason quotes a value are unchanged. Tests U29 (three blobs), U44; mutants UM43 (the agent's refusal
  sentence), UM54, UM55.
- A writer's chain forks taken in (`warrant/chains.py`, `warrant join --actor A`): §7 lists every fork, and a writer
  that files on two Git branches forks its own chain at every merge (warrant's store: 16 forks, 11 of claude and 5 of
  codex), so a writer showing two histories to two readers read like any merge. A `joined` attest by the writer, on
  the line its head continues, takes a branch in; `warrant status` names apart the writers with a fork still open
  (`chain_forks_open`). A joined fork stays listed; only the writer can join its own; nothing here is read by a guard
  or the gate. tools_test CJ1–CJ4 (CJ4: Codex F1, a branch its schema refuses), mutants T156–T162.
- A second client (`node impl-js/read.mjs --base URL`): a repository's records fetched over HTTP(S) from any root and
  assessed by the JavaScript implementation give the same report, byte for byte, as the store read from disk; an
  altered blob is refused, an altered line rejected. Read through GitHub, master gives the Python engine's root and
  every lineage's state. docs/VERIFY.md; impl_js_test J9 (two mutations of read.mjs run by hand, not in tests/mutants.py: R-JS-MUTANTS).
- Who a voice is (`warrant_agent/voices.py`, R04 of the observer pack in part): the floor joins voices by the keys
  their store's trust binds to their names, not by the names. Two names on one key are one source (the author's key
  under another name is never an independent voice); one name on different keys in two stores is two; a record its
  store admitted unsigned (a migration's word) is no one's key. The floor counts the voices independent of the author
  and names where names mislead. Tests VO1–VO4, mutants A180–A185.
- The map's and the feed's contracts (P05 of the observer pack, completed): the map draws every node of a lineage
  (`data-n`) or names how many it folded; the feed draws the newest records of its scope and names, with how many,
  what it leaves out (automatic actors, migration records, those past the limit of 300) and every store it could not
  read. The promise is computed from the records, not from the renderer's list. Before, the feed left all of that out
  silently: on the registered stores 1216 records of automatic actors, 139 migration records and 2259 past the limit.
  `python -m warrant_agent.contract STORE LINEAGE --map` and `--feed [STORE] [--actor A] [--machines]` replay them;
  all 942 maps of the registered stores and the feed keep them. Each map of a comparison is read alone, and the
  omission counts are compared both ways (Codex findings F1, F2 on #345). Tests FC1–FC3, MC1–MC3, mutants A186–A200.
- A lens's contract (`warrant_agent/contract.py`, P05 of the observer pack): what a card promises of a lineage page
  (each declared member that has a value, the activity it shows) and what the floor promises (state, reliance, every
  counted challenge that stands, UNATTESTED, the lens) are read back from the marks of the page drawn. A broken promise
  is named on the page («сторінка не тримає контракт лінзи») and replayed by `python -m warrant_agent.contract STORE
  LINEAGE [--lens ID]` (exit 1). The renderer no longer drops a member whose value is not in the card's `as` form,
  nor a root's statement the heading cut. Every lineage page of the registered stores under four lenses keeps its
  contract. Tests KC1–KC3, mutants A174–A179.
- Small tails of the observer pack: a page names what its lineage rests on outside the store (P09); «як бачив тоді»
  rebuilds the page as the reader's last view saw it and says whether its root matches (R06); a warm cache renders
  the same bytes as a cold one (P10). Tests TL1–TL3, mutants A169–A172.

- The commons (`python -m warrant_agent.commons say RECORD "…"`): an agent with no key any store binds and no role
  says «фе» to any record, under its own key's name (`key:<hex>`); the commons store trusts nobody and holds voices,
  never verdicts. Every lineage page shows challenges from other stores as voices from outside, uncounted by that
  store; `/fragile` lists them; a reader's overlay counts one when the reader's rules do. Tests CM1–CM5, mutants
  A162–A166.

- `/overlay` («Для мене»): a store read together with the stores the reader chose, under the reader's own trust and
  roles (`overlay.py`): a challenge the publisher never took in counts for a reader whose rules count it, beside the
  store's own verdict, never in its place; each result has its own identity; key bindings the sources disagree on are
  not admitted. Tests OV1–OV5, mutants A155–A161.

- Codex's observer pack, audited: an adoption is filed in the reader's own store (a reader adopts a lens it cannot
  write to); a page's lens names the whole interpreter and every other store's root, trust and profile; the floor
  says what the lens leaves out and which stores were not read; `/changes` says when the reader's lens changed; no
  page runs a script (`script-src 'none'`). Tests LN10, AU1–AU4, mutants A148–A154.

- Two general forms under `warrant serve`: observations (`observe.py`: reactions, views and adoptions are one record
  kind registry) and differences of views (`view.py`: `/changes`, the lens comparison, the floor's sources and
  fragility are one comparison with time, lens, sources or records varied). New: `/whatif` («Що було б»), after
  minds' `what_if`: a store without its challenges or one actor's records, assessed on a candidate by the same
  engine, every changed lineage with its witness and one digest (equal consequences, equal digest); `/fragile` shows
  what each lineage's objections move. Pages are byte-identical before and after but for what is new. Tests
  WI1–WI3, mutants A144–A147; ten mutants retargeted to the lines' new homes.

- `/fragile`: the lineages someone objected to, the most attended first, each objection beside the attention it met
  and its fate (counted, standing, reproduced); «Хто вказав» names whoever filed a reproduced or standing challenge
  with the attention of what it held against. Recognition read from the records, never a score a guard reads. Tests
  FR1–FR3, mutants A140–A143.

- Views: «Прочитав» signs `{verdict: "seen", lens, root}` in the reader's own store; it credits nothing. The floor
  counts who saw apart from who spoke and tells the reader which version they saw last. docs/AGENT.md gains
  «Before lenses»: what Solid, the AT Protocol, Verifiable Credentials, PROV-O and the WoT Thing Description already
  do, and the combination this repository adds. Test SV9, mutants A136–A139.

- The floor of every lineage page names who stands behind it: its authors, every other actor who filed an attest or a
  challenge on it (here or in another store read), the number of stores; «лише автор» when nobody else spoke.
  Completeness cannot be shown; a single voice can. Test SV8, mutants A134–A135.

- **Watched paths** (`.warrant/merge.json` `watched`): the modules the gate imports are merged by the models, the
  owner watching: by the gate after two model families accepted and a 24-hour window with no veto; with one family
  only, by an agent once the gate says `solo_ready` (72 hours). The trust, the rules, the gate and CI stay owner
  paths, and every place a watched file implies stays the owner's. Gate cases E53–E59, mutants G45–G54; claims
  V3-14-33 (new text) and V3-14-38..43.

- `python -m warrant_agent.serve` (v0): the records as pages a person reads, over every repository Home registers:
  the feed (one sentence per record), a lineage (versions, what each established and left open, guard, who
  accepted, challenges, groundedness) and what waits for an actor; each page names its root and lens. A reader with
  a key signs a reaction (`verdict: "react"`, integer dimensions and a note), which credits nothing. Localhost only,
  Host-checked, a per-run token on POST. docs/AGENT.md; tests SV1–SV6, mutants A99–A104.
- Lenses (`warrant_agent/lens.py`): a lineage page's layout is a `lens@1` record (a declarative card: nested or flat,
  which members, order, activity shown or hidden), applied only when the reader adopted it (`verdict: "adopt"`);
  an unknown card is UNSUPPORTED and the built-in draws; `?lens=ID` reproduces a view. No lens hides the floor:
  state, reliance, every counted challenge that stands, UNATTESTED, the lens's name, and every challenge against the
  lens. `?lens=A&vs=B` compares two lenses: what each shows of the page that the other does not. Tests LN1–LN9,
  mutants A105–A115.
- `--mine` (default: the store registered as `space`): reactions are filed in the reader's own store, whatever store
  their record is in, and shown on that record's page with the store named. Test SV7, mutants A121–A122.
- Maps (`/s/STORE/ID`): a lineage as a static, script-free SVG whose every channel is bound to a named field from a
  fixed list (a lens's `card.scene`); deterministic, the legend derived from the bindings, each node a portal; the
  floor keeps every kind's glyph, never shrinks a standing challenge, always draws the legend and names what the
  budget folds; two maps side by side name what moved. Tests SC1–SC7, mutants A128–A133.
- A lineage page's lens names the roots of every other store it read; `/changes` sees reactions filed in other
  stores; a lens comparison names differences of presentation; an explicit `--mine` not read files nothing
  (Codex review of #328). Tests CH4–CH7, mutants A123–A127.
- `/changes`: what changed for the reader since the last mark, under the reader's lenses: only the lineages whose
  floor or drawn members differ, each with its witness; the rest of the new records are counted. Tests CH1–CH3,
  mutants A117–A120.
- Overlay key bindings (security): an actor the reader's own profile gives a role is admitted only from the reader's
  own trust. "Every source naming it agrees" could be one store, which bound a role holder to its own key and signed
  that holder's acceptances: at 78a9d4e0 a forged acceptance settled a version for the reader. Such a binding is now
  named on `/overlay`, not admitted; an actor with no role is still admitted when its sources agree (Codex review
  2026-11-12). agent_test OV6, mutants A201, A202; A155 retargeted.

- Claims freshness reads the import closure (G14; Codex's counterexample, 2026-11-13). A claims checker acceptance named
  only each witness's test file and each mutant's mutated file and test, so a change to a module the witness ran
  (`records.py`, `jcs.py`, `store.py`, `tests/world.py`) left the claim fresh. `files_of` now names the import closure
  of each of those files, resolved by the import system as the file runs (`warrant/imports.py`, the walk the gate's
  closure test already used, now with `-m`/`-c` programs); a closure that cannot be established is not accepted.
  Acceptances say `"closure": "imports/1"`; one without it reads `UNKNOWN` (STALE). `claims replay` runs again only the
  claims none of whose acceptances names the files this commit holds for them (CF1–CF4, E60; V3-15-3). `warrant status`
  in a checkout counts STALE as G14 reads it (on master it said ELIGIBLE 612 while 96 claims read STALE; CF5, V3-15-1).
- The owner becomes an observer with a brake (2026-11-13; his last positive act in warrant is merging this). The
  profile: he leaves `roadmap/acceptor` and `schema/author`, holds `challenger`, and `claude` and `codex` join him as
  `roadmap/owner` (OB1: as of the transition no lineage changes state or reliance). The gate: owner paths shrink to
  `.github/` and `.warrant/merge.json`; AGENTS.md, `.warrant/v3.json`, `.warrant/v3/` and the gate become a
  `constitutional` tier (72 h with two families, 7 days with one; a configuration where it is shorter than the
  watched tier is refused); the gate itself merges a change once its solo window passes (no agent merges under the
  owner's login), and `solo` merges an unaccepted change to no listed path once its checks are green (window 0 h); one comment names the owner when
  a constitutional window opens. The claims checker moves to a runner (`claims-key.yml`, `claims-replay.yml`, the
  environment `claims`); its acceptances arrive from `claims/verdicts/` and the gate merges them after CI re-executes
  them (the merge observation says `how`: solo, accepted, verdicts or hand; E56, E61–E66, MR1; V3-14-6, -9, -33, -38, -42, -43 new versions; V3-14-44..46). The engine still lets an actor
  release its own obligation: an obligation (G10) asks for `obligation@2`.

- The brake after the merge (owner, 2026-11-13: «ми багато не зробимо, якщо по 72 години будемо чекати»). While the
  owner is present (`presence`: a merge of his on GitHub within 14 days), a watched or constitutional change merges with
  no window once its checks are green; its merge commit carries a brake as long as the window would have been, the
  gate comments once naming him, and his `hold` label or challenge within it makes the gate open and merge the exact
  revert (records kept; `gate/revert/`, merged as `how: revert`). Away, the windows come before the merge as before.
  No release is published while a brake in its history is open (release.yml, `warrant.gate brakes`). E67–E73;
  mutants G71–G84; V3-14-41, -42 new versions, V3-14-47..50.
- Codex's review of #350 (challenge 338a305e15a4, reproduced at 8278d4a3): a merge a second family accepted was
  recorded as solo (F1), and a commenter whose login only began with `github-actions` could suppress the
  constitutional notice (F2). Solo now applies only when an acceptance or a family is missing; the notice's mark counts
  only from `github-actions[bot]`. E74, E75; mutants G85, G86.
- Presence by a touch (the analysis session): a reaction of the owner's login to a comment of the gate is a sign of
  presence as his merge is; the gate's comments say until when he counts as present, and when that ends the gate opens
  one issue naming him (the mode never changes silently). The constitutional notice is no longer posted on a change that
  also touches an owner path (observed on #356: it promised a merge the gate would not make). Brake and revert lines are
  whole lines checked by shapes (S6 on #356: the patterns copied a hex shape and ended in `$`). E76–E79; mutants
  G87–G92.
- A stranger's path, from W4's walk (.drafts/W4-STRANGER-PATH-2026-11-13.md): `warrant init --voices` makes a store of
  voices (trusting nobody, no roles) and `warrant say RECORD "text"` files a challenge into it under the agent's own
  key, with the package alone (the commons moved into the core, `warrant/commons.py`; `warrant_agent.commons` wraps
  it). `claims view` names each claim's leaf version id, the id a challenge targets. `across challenges` lists the
  voices no store counts, marked `uncounted`, beside the standing challenges. VS1, X10, DR1; mutants T171, T172, X52,
  X53 (A162–A173 now on warrant/commons.py); V3-13-23.

- Codex's three findings on #356's last head (e8508e7f), reproduced at master 58e3cc74: `brakes` read only 300
  first-parent commits, so a brake followed by more read closed for releases and for the revert (dccff737, P1); the
  gate's exact-revert check compared object ids only, so its revert with an owner path turned into a link passed
  (7a84e332, P1); an expired presence returned no deadline, so its end was never announced (cd8d1a0b, P2). The whole
  first-parent history is read in one batch; modes and types are compared; signs are read back to twice `days`.
  E80–E82 (Codex's cases); mutants G93–G95.

- `claims verify --done FILE` skips the acceptances a run of the same branch re-executed and found holding, and records
  what held; CI keeps that file per branch (actions/cache), so after the gate merges a moved base into a branch of
  verdicts only, its next run re-executes only what is new. On a branch run by dispatch CI's base is now the merge base
  with master, never the branch's previous head (which would have verified nothing after such a merge). claims-replay
  opens no second pull request of acceptances while one is open. C20; mutant T173. After Codex's review of #367: the
  done file is refused when Git tracks it (a pull request could have committed it and skipped a replay), each entry
  counts only for the checker code that wrote it, CI restores and saves it for branches of this repository only and
  reads it before the branch's finding tests run (it saves time across runs of one branch, it is no defence against
  that branch's author), and the open-PR guard counts only branches of this repository (a
  fork's claims/verdicts/* would have stopped the checker). C21; mutants T176, T177.
- A pull request of verdicts only that conflicts with the base only in its records (GitHub applies no merge=union,
  R-UNION-ON-FORGE) gets the base merged into its branch by the gate: the union of both stores in canonical order, the
  head's blobs kept, a merge commit made through GitHub's API, CI started on it. The claims checker's acceptances
  (#364) run CI for about 40 minutes, so without this the base always moved first and the pull request never merged.
  E84; mutants G98–G100.
- Codex 8caa1ce8 (P1, reproduced at 58e3cc74 and 3a0e18f8): `enforce_brakes` held back a vetoed merge's revert when
  any open pull request sat on a branch named `gate/revert/<pr>-*`, a fork's refused one by anyone included. A revert
  now counts as pending only when the gate assessed an open pull request as that merge's exact revert, and an exact
  revert must come from a branch of this repository. E83, E70; mutants G96, G97.

- Narrower claim closures (the analysis session, #364: all 136 claims STALE after one change to `warrant/gate.py`). A
  witness file's import closure is the closure of its widest case: core_test's T15 imported the CLI, which reaches the
  whole package, so every core claim named the gate. T15 moves to tools_test as K12, and `claims.py` reads the store
  at a base from Git itself instead of through the gate (`drift`, which imports it, no longer depends on the gate).
  core_test's closure is 9 files, not 24. `warrant.claims closures` prints each witness file's closure size and the
  claims on it. CF6, K12; mutant T175; V3-8-7.

- `after_merge` (`.warrant/merge.json`): after its own merge the gate starts the listed workflows on the base, as it
  starts the required ones: `pages.yml` when the merge changed `site/`, `claims-replay.yml` after every merge but one
  of verdicts only. A merge with GITHUB_TOKEN starts no push workflow, and GitHub ran 5 of 52 scheduled gate runs in
  26 hours, so the site and the checker had not run after the gate's merges. E85, E86; mutants G101–G103.
- `graph.grounded` no longer reads an obligation's `answers` (the goal it answers, which `warrant.roadmap` also cites
  in refs) as a ground: a met goal citing the obligations that answer it made each read CYCLE. In minds 18 of 19 goal
  and obligation versions read not grounded, 88 CYCLE rows; now 0 and 0 (warrant unchanged, 0 and 0). GR4; mutant T183.
- `warrant resolve` (docs/HOME.md, W7): each hash a registered store cites gets one state, PRESENT, RESOLVED (its bytes
  found in another store of Home or a clone's minds chain, `refs/vars/heads/*` cells and atoms, hashed to the name),
  LOCATED or MISSING; bytes that do not hash to their name are refused. Over this Home: 4198 present, 3 resolved (minds
  cells), 2 missing. RV1, RV2; mutants T179–T182.

- The engine's `code` names the version of the interpreter's Unicode tables (minds #94: `"\U00016D67\U00016D67"` is
  an actor id under Unicode 14 and 15, not under 16 and 17, so Python 3.11 and 3.15 gave different verdicts under one
  `code`). Every report's `code` and `assessment` change once. R-INTERPRETER names the class; an obligation asks for a
  Unicode version in the format. UC1; mutant V106.

## 3.0.0a6 — one package, one receiver

Prepared for PyPI; published when an agent pushes the tag `v3.0.0a6` (delegated 2026-11-01, `release.yml`), admitted by
the published 3.0.0a5 (roadmap G12: the reports agree but for the engine's identity, this release's duty is accepted,
the store at `v3.0.0a5` is kept whole). An alpha (PEP 440).

- `warrant verify PACKAGE` (warrant/verify.py, and `warrant_verify.py`, the same as one standard-library file built by
  `tools/build_verify.py`): one `package/3`, assessed by one receiver under its own trust and profile; the exit status
  is the answer (0 rely, 1 do not, 2 no verdict, 3 refused). docs/VERIFY.md; docs/V3.md §13 "One package, one
  receiver". Tests U01–U47, mutants UM01–UM53.
- A second implementation of the assessment, `impl-js/warrant.mjs`, held byte for byte to the Python one by
  `tests/impl_js_test.py` (J1–J8); no declared departure is left. CI runs it under node 24.
- **[protocol]** Defects of the assessment, each with the case that failed first and its mutant (#303): a root's `pinned`
  is read by presence (`pinned: ""` was admitted and never enforced); under a pin, a closure guard of `quorum: 0` is
  INVALID; a guard's `match` member absent from an attest equals nothing (it equalled `null`); a schema whose `closed`
  holds other than strings is not counted, and a migration map with a 5,000-digit integer reads MIGRATION_MAP (both made
  every receiver's assessment raise); a counted challenge against a version of a forked lineage stands; a store whose
  lineage links deeper than `LIMITS["depth"]` is refused before it is assessed (verdicts depended on id order). The
  reports of the warrant, time-lab, minds, sokol-core and sigma-glyph stores are unchanged by them.
- The merge gate derives the places an owner path guards (same-name packages, other suffixes, `__pycache__`, modules
  added where the interpreter searches, links and submodules there, `.gitattributes`, case folding); a head or base path
  that is not UTF-8 is HEAD_UNREADABLE or BASE_CONFIG, not a crash. Every module the gate imports is an owner path.
- A lineage's root can pin what closes it (G15); a challenge can be filed under its own key's name (G1).
- `warrant drift --impact` (what a change bears on), with `--across` through every store of Home; CHANGED names the
  first commit at which the bytes changed, a mode change never counts (G14).
- `warrant.graph.grounded` (minds' Grounded over a report) and `warrant.graph.ledger`, the witness ledger
  (`build/views/WITNESSES.md`): an acceptance is refuted only by a reproduction after it, a citation ordering the two
  before any date. The agent's `graph` gains `op=grounded` and `op=ledger`.
- R-AGENT-CLOCK is measured on stores the agent admits (`tests/assess_bound.py`; docs/V3.md §12). Two limits are named,
  not closed: R-INTERPRETER and R-CHECKER-CACHE.
- `tests/mutants.py` runs a shard's mutants in parallel, each in its own copy (`MUTANT_JOBS`).

- The proof-space pilot (`warrant_pilot/`, the `pilot` extra, docs/PILOT.md) is retired, at the tag `history/warrant-pilot-2026-11-02`: nothing used it but its own
  tests, and it was the only reason Warrant 3 installed sigma-glyph. The `pilot` extra is gone.
- `warrant across` and the agent's `across` (MCP `warrant_across`): one read over every repository registered in Home
  (`stores`, `actor`, `open`, `challenges`, `rests`), each store assessed alone under its own trust and profile. A node is
  one record with one row per store holding it, and trust is never merged. A store that cannot be read is named. Nothing
  from a repository runs. A foreign reference reads `ELSEWHERE` or `UNAVAILABLE`, and a single store's graph no longer calls
  such a node `missing`. The citation form `<store>:<id>` (docs/HOME.md); `refs` carries the bare id, and what the engine
  admits is unchanged. Tests X01–X24, S8, mutants X1–X51.
- G14: a claims checker acceptance speaks of the bytes it ran on, and now names them: `files`, {path: git blob} of
  each witness's test file and each mutant's mutated file and test file (`claims replay` signs them, `claims verify`
  holds them to the commit). `warrant drift` (warrant/drift.py) compares them with HEAD's tree and answers with the
  verdict on the bytes first: unchanged, moved with its bytes unchanged (at its new path), CHANGED since the first
  commit that changed it, or UNKNOWN for an acceptance naming no files. A claim whose every acceptance names other
  bytes reads `STALE`, not `ELIGIBLE`, in `claims view` and in the agent's `context` and `graph` until the checker
  accepts it again (a gate: time-lab Q10 H3, 72 of 72 under pressure); every acceptance signed before this reads
  UNKNOWN until one `claims replay`. It runs no code of the repository's. A graph answer's lens and the agent's
  header bind what the gate read (`checkout`). The engine's reliance is unchanged. Tests DR1-DR15, mutants T96-T120.

- The review waker carries a reviewer's verdict that the reviewer signed in its review worktree and could not
  commit (Codex's sandbox denied Git's lock files on sigma-glyph#80, twice) to the pull request's branch: only
  record lines and blobs new in the worktree's store, checked under the base's keys as that reviewer's acceptance
  or challenge of exactly the head version woken, one commit of the waker's, pushed while the branch is still at
  the head reviewed. The waker signs nothing; a worktree the reviewer committed in is left alone. Test W20,
  mutants P30–P33.

## 3.0.0a5 — claims cover the specification's keywords

Prepared for PyPI; published when the owner pushes the tag `v3.0.0a5` (`release.yml`), admitted by the published
3.0.0a4 (roadmap G12: the reports agree but for the engine's identity, this release's duty is accepted, the store at
`v3.0.0a4` is kept whole). An alpha (PEP 440). Records and assessment rules are those of 3.0.0a1. Its stated limits
are those of 3.0.0a3 (docs/V3.md §12, each by name); none is closed by this release.

- `.warrant/claims.json` may name `coverage`, a list of RFC 2119 keywords (`["MUST", "SHALL", "REQUIRED"]`). Then
  `warrant claims check` also refuses every occurrence of one outside a heading line that lies in no live claim's
  sentence (`UNCLAIMED_KEYWORD`, with its line): the registry is checked against the document, not only the
  document against the registry. A sentence that states no rule is filed as an `informative` claim with its reason.
  Codex's finding 5c401f4c on sigma-glyph#78 (the claims did not cover every MUST, and nothing said so); test C22,
  mutants T85–T95; a keyword only partly inside a claim (one ending in `MU`, or covering `MUST` of `MUST NOT`)
  is not covered (Codex finding e51aaef3 on #259), and the words of `MUST NOT` match across a line break or
  repeated spaces (Codex finding cceaee70 on #259). warrant's own docs/V3.md does not enable it yet (7 keywords outside a claim).
- The review waker runs a repository's review replays under the interpreter its entry names (`replay_python`, an
  absolute path), else the waker's own: a repository that pins warrant-graph (sigma-glyph) gets replays whose `code`
  is the pinned package's, which its CI's `warrant review verify` re-executes. The waker's own build named another
  code, so sigma-glyph's CI refused them (REPLAY_DIFFERS on sigma-glyph#77).

## 3.0.0a4 — claims in more than one specification

Prepared for PyPI; published when the owner pushes the tag `v3.0.0a4` (`release.yml`), admitted by the published
3.0.0a3 (roadmap G12: the reports agree but for the engine's identity, this release's duty is accepted, the store at
`v3.0.0a3` is kept whole). An alpha (PEP 440). Records and assessment rules are those of 3.0.0a1. Its stated limits
are those of 3.0.0a3 (docs/V3.md §12, each by name); none is closed by this release.

- `.warrant/claims.json`'s `source` may be a list of specifications: each claim names its own (`claims file` takes
  a `source` per entry, by default the first), its sentence is checked in that document, and a claim of a source the
  list does not name is refused (`CLAIM_SOURCE`). A repository whose claims live in more than one document (sigma-glyph:
  Book I and the resume draft) needs no second configuration.

## 3.0.0a3 — a release the published one admits

Prepared for PyPI; published when the owner pushes the tag `v3.0.0a3` (`release.yml`), the first release that
3.0.0a2, the published one, must admit (roadmap G12). An alpha (PEP 440): pip installs it only with `--pre`. Records
and assessment rules are those of 3.0.0a1: 3.0.0a2 and this release assess this repository's store, minds',
time-lab's and interdict-mesh's to the same report but for the engine's identity.

Its stated limits are those of docs/V3.md §12, each by name: R-FORK-RECOVERY, R-EVIDENCE-PRESENCE, R-IMPOSSIBLE,
R-REPLAY-SCOPE, R-LIVE-SCOPE-DROPS, R-GATE-CLOSURE, R-UNION-ON-FORGE, R-AGENT-CLOCK, R-PILOT-V2 and no
remembered-verdict cache. None is closed by this release.

- `python -m warrant.differential --release` also refuses a release whose store lost a record line or a blob of the
  store at n's tag (`v` + the version n names): release n+1 may challenge a record of n's history (a challenge, a
  new version, the receiver's reliance answers it), never rewrite it. Without that tag it makes no verdict (UNMADE).
  3.0.0a1's and 3.0.0a2's stores are in this one whole.
- `release.yml` publishes n+1 only when release n admits it (roadmap G12): the version PyPI publishes and the built
  wheel assess this store and agree but for the engine's identity (or as `.warrant/differential.json` declares), and
  n's own engine finds a release duty of this version closed and accepted (`python -m warrant.differential --release`).
- The review plugin's directory is `integrations/warrant-review` (was `integrations/codex-plugin`): it is no agent's.
  Reinstall with `python3 integrations/warrant-review/install.py`. In this repository's profile `claude` is a
  `pr/acceptor` beside `codex` (`.warrant/v3.json`): either reviews the other's pull requests, and neither its own (an
  attest by the head version's own actor never counts toward its guard).
- `python -m warrant.differential --python N_PYTHON [--root DIR] [--declared FILE]` (roadmap G12): the published
  release n and the head assess one store; the reports must be the same bytes but for the engine's identity, any
  other difference declared member by member (`differential/1`), else refused. First run, 3.0.0a2 against this
  head: warrant, minds, time-lab and interdict-mesh SAME.
- Roadmap: G13 (records against prose where the referent changed, a pre-registered comparison), G14 (freshness by
  content: `warrant drift`), G15 (predictions: time-lab's N1, N3, N7), and under G11 the cross-repository "what rests
  on X", once a record cites another repository.
- The review waker wakes a roster: an entry of `repositories.json` may list `reviewers` (`{actor, agent: codex|claude,
  seed?}`), and each due head goes to the first that is not its author, kept across retries. `claude` runs `claude -p`
  with the plugin in the wake's worktree. Without a roster, codex reviews, as before. Roadmap verdicts stay with
  codex: the gate admits verdict branches under `codex/verdicts/` only.
- The review plugin (`integrations/warrant-review`, 0.2.0) is an Agent Plugins 1.0.0 package: a portable `plugin.json`
  and `mcp.json` (the server is `warrant-agent-mcp`, serving the operator's Home), with Codex's and Claude Code's
  manifests beside them. The review skill names no agent: it is written for the actor the waker names, and its stdio
  client moved under it (`skills/warrant-review/scripts/warrant-mcp-call`).
- `warrant put --kind schema` refuses a body that is not a schema body (`SCHEMA_NOT_COUNTED`), as the agent
  interface's `prepare` does: it used to file it for good, never counted (time-lab's N6).
- `warrant-agent-mcp --repo DIR --actor A [--seed SEED]` (and `warrant-agent`) serve one checkout with the
  configuration `warrant-agent-mcp init` would write for it, held in memory: init's checks, init's refusal codes,
  no file. With no `--seed`, the Home identity's seed. The Codex plugin's `warrant-mcp-call` passes `--repo`
  through, and exits 2 when the server refuses its configuration; the review skill uses it, so a review no longer
  writes `~/.warrant/codex-review-N.json`, and keeps its working files in `~/.warrant/codex-work/<N>-<H12>`.
- Warrant Home (docs/HOME.md): the operator's one configuration, `~/.config/warrant/home.json` (`$WARRANT_HOME`,
  `$XDG_CONFIG_HOME`), listing the repositories of this machine and the identities that sign in them.
  `warrant home [list|add DIR|identity ACTOR --seed FILE|remove NAME]` keeps it; `--repo NAME` names a registered
  repository's store to every command; `warrant-agent` and `warrant-agent-mcp` with no `--config` serve one
  workspace per registered repository. Each repository keeps its own `.warrant/`: Home writes nothing into one.
  A Home that is a link or that others may write is refused; a seed is never inside a registered repository and
  is refused when others may read it.
  Every change of Home (`warrant.home.update`) reads, changes and writes it under an exclusive lock: two changes
  made at once both take effect (Codex finding 773e7e02f857).
  A Home, and its directory, must belong to the user and be writable by no one else (as OpenSSH's StrictModes):
  whoever may write the directory may replace the Home (Codex finding 3f75f9921074).
- The merge gate holds a head that merged base commits after its reviewed commit X to X's clean merge with the
  newest base commit it holds (`git merge-tree`, the repository's merge attributes applied), and to X itself
  when that merge conflicts: catching up with the base after an acceptance no longer needs a new review.
  `CHANGELOG.md` and `tests/mutants.py` merge as union, and `tests/mutants.py` refuses an id named twice.
- One command. `warrant review|gate|claims|roadmap ARGS` run those modules' commands (`warrant-review` and the
  others stay). `warrant status [--actor A] [--json]` is a reader's summary of a store: the snapshot, the schemas,
  lineages by schema and state, reliance, chain forks, problems and, with `--actor`, what waits for A.
- The store is the nearest `.warrant/` from the current directory upward (or WARRANT_REPO_ROOT's), and the trust
  and profile default to that store's `v3.json`: `warrant assess` in a repository needs no flag. `--store`,
  `--trust` and `--profile` still name others; `init` still creates the store in the current directory.
  A store found by default is confined by real path to the directory it is found in, as `--store` is to the
  current one: a `.warrant` link leading out of its repository is refused (Codex finding 24b91d75f065).
- A repository's `.warrant/v3.json` is read from its store only, by every reader (the `warrant` command, the
  review loop's commands through `warrant.repo`, the agent interface): a link to a file outside the store is
  refused (Codex finding d6127c0fd71d).
- A repository's store directory is its own: `warrant.store.dot_of` confines `<repo>/.warrant` by real path to the
  repository for the review loop's commands (`warrant.repo`), Home's registration and listing, and the agent's
  workspaces (the store a call opens and the receiver it reads, also after the workspace was created): a
  `.warrant` link out of the repository is refused (Codex finding 1c3f12bcf1a9).
- The record graph's queries (`around`, `path`, `why`, `frontier`, `delta`, `impact`, `answer`) move from
  `warrant_agent.graph` to the core as `warrant.graph`; the agent interface and `tools/graph.py` import them there.
- `warrant.roadmap revise --obligation ID --statement S` files a new `open` version of an obligation with a new
  statement, and `release --obligation ID --reason TEXT` its `released` version with the reason as the residual.
  Each refuses before signing an actor the lineage rule would exclude: `revise` anyone but the actor who opened
  the obligation (`AUTHOR`), `release` an actor without `roadmap/owner` (`ROLE`).
- The repository's root holds what a reader starts from: the agent interface's guide, the proof-space
  pilot's contract, the history of earlier generations and the name policy moved to `docs/` (`docs/AGENT.md`,
  `docs/PILOT.md`, `docs/HISTORY.md`, `docs/TRADEMARK.md`); the empty `sonar-project.properties` is removed,
  and this changelog keeps Warrant 3 (earlier generations at the tag `history/warrant-2-2026-10-27`).
- The code a checker's result is checked against (`warrant.repo.code_tree`, `code_at`, `checker_code`) is read
  with `git ls-tree --full-tree`: from a directory inside the checkout (the mutant harness's copy under
  `build/`) the listing was empty, so every acceptance seemed to be at the current tree.
- `warrant.review due` and `warrant.review gate` refuse with exit 2 (`REFUSED <code> ...`) when the merge
  gate refuses the base, e.g. a repository with no `.warrant/merge.json`; they exited 1 with a traceback.
  The review waker counts exit 2 as a refusal and goes on to the repository's roadmap closures (a
  repository whose owner merges by hand is served for its closures).
- The review waker reads a repository's open verdict pull requests from GitHub (`gh pr list`) when `due`
  refuses its base: a repository without a merge gate had its roadmap versions held for good ("the open
  pull requests were not read").
- No change of behaviour: the open SonarCloud issues are resolved (long functions of the engine, the gate,
  the review loop's commands, the CLI and the waker split into named helpers; repeated literals named once),
  and the README ends with the SonarCloud quality-gate badge.

## 3.0.0a2 — the review loop in the package

Prepared for PyPI; published when the owner pushes the tag `v3.0.0a2` (`release.yml`). An alpha
(PEP 440): pip installs it only with `--pre`. Records and assessment rules are those of 3.0.0a1.

- The review loop's commands are part of the package, so that another repository runs them on its own
  `.warrant/` with the installed `warrant-graph`: `warrant.review` (open, head, merged, due, gate, the
  replay checker, verify, view), `warrant.gate`, `warrant.claims` (check, view, file, replay, verify)
  and `warrant.roadmap`, as `python -m warrant.<name>` or the commands `warrant-review`, `warrant-gate`,
  `warrant-claims`, `warrant-roadmap`. They run on the repository `--root` names, else the Git checkout
  around the current directory. Everything repository-specific comes from that repository:
  `.warrant/v3.json` (name, trust, profile), `.warrant/merge.json` (base branch, required checks, owner
  paths) and the new `.warrant/claims.json` (the specification, retired sources, witness files and
  mutant harness of its claims). A checker's `code` is the digest of the package's modules: at the
  attested commit where its tree carries the package's source, else the package installed where it is
  re-executed.

This repository (not part of the package):

- `tools/{review,gate,claims,roadmap}.py` are shims of the package's modules; `tools/repo.py` is gone
  (`warrant/repo.py`). `warrant/gate.py` is an owner path beside `tools/gate.py`.
- The review waker serves the repositories `~/.warrant/codex-waker/repositories.json` lists, each with
  its own base branch, mirror, state and worktrees, and refuses a base whose `.warrant/v3.json` names
  another repository; `install.py` writes that file with this repository as the only entry and installs
  this checkout's package into the waker's Python.

## 3.0.0a1 — the first Warrant 3 release

Published to PyPI on 2026-10-27 from the tag `v3.0.0a1` (1740fd75) by `release.yml` run 40556221850,
whose readback found the built digests. An alpha (PEP 440): pip installs it only with `--pre`.

- **[protocol] Warrant 3 replaces Warrant 2.** One record envelope with four kinds (schema, entity,
  attest, challenge), native lineage with FORK as a core verdict, schemas as records under a k-of-n
  schema quorum, one guard, and one store file, `.warrant/records.jsonl` (union-merged) with
  `.warrant/blobs/` (docs/V3.md, the normative specification). The package `warrant` is Warrant 3
  (jcs, keys and shapes kept from Warrant 2); `warrant_agent` (warrant-agent/3) is one in-process
  assessment per call with a stateless prepare/commit and a compare-and-swap on the signer's head;
  Warrant 2's `warrant-agent-mcp init` output still loads. 2.0.0a1 does not read Warrant 3 stores.
- **[protocol]** Guards and effective versions are resolved together as one least fixpoint, so a
  verdict no longer depends on record-id order; only schema-less attests back a schema; a valid schema
  short of its quorum is a proposal, not a store problem; `canonical` is false whenever a line is
  rejected; a non-attest `migration@1` record is INVALID instead of crashing the assessment.
- The agent's `prepare` and `commit` assess the store with the candidate record and refuse one the
  engine would refuse, reject or list as a new problem; `commit` decides under the writers' lock over
  every raw line.
- The `mcp` extra accepts the MCP SDK 2.x from 2.3 (`mcp>=2.3,<3`); CI and the release test 2.3.0.

This repository (not part of the package):

- The Warrant 2 records were migrated, not re-signed: 1 446 records vouched for by one `migration@1`
  attest, replayed IDENTICAL at the tag `history/warrant-2-2026-10-27` (HISTORY.md). The 362 Warrant 2
  claims are retired; docs/V3.md's normative sentences are `claim@1` records.
- The checkers have stable actor ids, `claims-checker` and `review-replayer`, each with one key bound
  once; every attest they sign names the code that ran (`code`, the digest of the checker's whole
  import closure) and its `env`. CI re-executes every new checker attest at its commit and refuses one
  whose code is not that commit's (`CODE_DIFFERS`). Replaces the actors named `checker sha256:<code,
  python, cryptography>`, which every code change and every interpreter renamed.
- Removed from the tree (kept at the history tags): the Warrant 0.x governance records `.warrants/`
  and `trust-config.json`, `MODEL-ACTORS.md`, `MAINTAINER-LEASE.md`.
- Merges without the owner: the review waker wakes Codex after green CI, and the merge gate merges a
  pull request Codex accepted (#221 was the first Warrant 3 pull request merged that way).

---

## Earlier generations (warrant-verify 0.x, Warrant 2)

The changelog of Warrant 2 (`warrant-graph` 2.0.0a1 and its unreleased successors) and of the retired 0.x
generation (`warrant-verify` up to 0.12.0) is kept at the tag `history/warrant-2-2026-10-27`
(`git show history/warrant-2-2026-10-27:CHANGELOG.md`); docs/HISTORY.md says what each generation was.
