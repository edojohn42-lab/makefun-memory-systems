#!/usr/bin/env python3
"""Memory retrieval system for the memeval protocol.

Reads one case ({"events": [...], "request": {...}}) and returns the ids of
the events that are evidence for the request, ranked best first, or [] when
nothing is evidence.

Method
------
1. Eligibility filter implementing the published gold rule exactly: an
   event can be evidence only when it belongs to the asking user, is not
   superseded or archived, is not resolved, is not an open question, is not
   pinned, is not scoped user:universal, and its scope shares a domain with
   the request's scope (an event with no scope attribute is in every scope).
2. Ranking of the eligible events with a field-weighted lexical scorer:
   canonical-name / alias matches weigh most, then alias-phrase matches,
   then BM25-style content matches, with character-level fuzzy and prefix
   matching for misspelled query terms.
3. Two structural expansions that mirror how the gold sets are built:
   supersession chains (a query naming a superseded belief is answered by
   its active successor) and relation expansion (a cited relation brings
   its eligible participants with it).
4. An empty-vs-answer decision: a case is answered only when the best
   eligible event is specifically tied to the query (a name-level hit) or
   covers enough of the query's distinctive terms; otherwise [].

Standard library only, deterministic, no state between runs.
"""

import json
import math
import os
import re
import sys
from collections import Counter

TOP_K = 10

STOP = frozenset(
    "a an the is are was were be been being am do does did have has had "
    "i you he she it we they me him her us them my your his its our their "
    "this that these those of to in on for with as at by from or and but "
    "if then so than too very can could should would shall will just "
    "what which who whom when where why how any all some no not "
    "about while because before after over under again once here there "
    "own same other more most well ok okay please thanks know think "
    "honestly basically actually really wondering say said get got "
    "make made way thing things one two im ive dont cant wont isnt "
    "arent thats whats hows lets let".split()
)

TOKEN_RE = re.compile(r"[a-z0-9]+")


def stem(word):
    """One light suffix stemmer, applied identically to queries and docs."""
    if len(word) >= 5 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) >= 5 and word.endswith("es") and (
        word[-3] in "sxz" or word.endswith(("ches", "shes"))
    ):
        return word[:-2]
    if len(word) >= 4 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def tokens(text):
    return [stem(t) for t in TOKEN_RE.findall((text or "").lower())]


STEMMED_STOP = frozenset(stem(w) for w in STOP)


def osa_distance(a, b, cap=2):
    """Optimal string alignment distance (Damerau with adjacent swaps)."""
    la, lb = len(a), len(b)
    if abs(la - lb) > cap:
        return cap + 1
    prev2 = None
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        row_min = cur[0]
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            best = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if (
                prev2 is not None
                and j > 1
                and a[i - 1] == b[j - 2]
                and a[i - 2] == b[j - 1]
            ):
                best = min(best, prev2[j - 2] + 1)
            cur[j] = best
            if best < row_min:
                row_min = best
        if row_min > cap:
            return cap + 1
        prev2, prev = prev, cur
    return prev[lb]


def fuzzy_match(qtok, ntok):
    """A query token plausibly misspells a name token.

    Deliberately conservative for short tokens: one-edit pairs whose
    combined length is under 11 (mango/mongo, k9s/k8s) do not count,
    because short neighbours are as often different entities as typos.
    """
    if qtok == ntok:
        return False
    if qtok[0] != ntok[0]:
        # Misspellings in practice keep the initial letter; requiring it
        # also keeps the edit-distance calls cheap.
        return False
    short, long = (qtok, ntok) if len(qtok) <= len(ntok) else (ntok, qtok)
    if len(short) >= 5 and len(long) - len(short) <= 2 and long.startswith(short):
        return True
    d = osa_distance(qtok, ntok, cap=2)
    if d == 1:
        if len(qtok) + len(ntok) >= 11:
            return True
        # A single adjacent transposition is a typo at any plausible
        # length; a single substitution at this length is as often a
        # different word (mango/mongo), so it stays gated at 11.
        if len(qtok) == len(ntok) and len(qtok) >= 5:
            diff = [i for i in range(len(qtok)) if qtok[i] != ntok[i]]
            return (
                len(diff) == 2
                and diff[1] == diff[0] + 1
                and qtok[diff[0]] == ntok[diff[1]]
                and qtok[diff[1]] == ntok[diff[0]]
            )
        return False
    if d == 2:
        return min(len(qtok), len(ntok)) >= 8
    return False


def eligible(event, user, req_scope):
    """The published eligibility rule, exactly."""
    if event.get("owner") != user:
        return False
    attrs = event.get("attributes") or {}
    if attrs.get("epistemic_status") in ("superseded", "archived"):
        return False
    if attrs.get("superseded_by"):
        return False
    if attrs.get("resolved_at"):
        return False
    if attrs.get("type") == "open_question":
        return False
    if attrs.get("pinned"):
        return False
    scope = attrs.get("scope") or []
    domains = [s for s in scope if s != "user:universal"]
    if scope and not domains:
        return False  # scoped user:universal only
    if domains and req_scope:
        if not set(domains) & set(req_scope):
            return False
    return True


class Event:
    """An event's searchable fields, split by how identifying they are.

    Tier A (strong): canonical-name tokens and whole single-token aliases
    -- the names the belief is actually known by. Tier B (weak): single
    tokens borrowed from a longer alias ('chapter' out of 'chapter 7'),
    which support a ranking but cannot by themselves make a case an
    evidence case. Phrases: whole multi-token aliases and the canonical
    name, matched contiguously.
    """

    __slots__ = ("raw", "name_tokens", "strong_tokens", "weak_tokens", "phrases", "content_tf", "type")

    def __init__(self, raw):
        self.raw = raw
        attrs = raw.get("attributes") or {}
        self.type = attrs.get("type")
        canon = attrs.get("canonical_name") or ""
        canon_toks = tokens(canon.replace("_", " ")) if canon else []
        self.strong_tokens = set(t for t in canon_toks if t not in STEMMED_STOP)
        self.weak_tokens = set()
        self.phrases = []
        if len(canon_toks) >= 2:
            self.phrases.append(canon_toks)
        for alias in attrs.get("aliases") or []:
            toks = tokens(alias)
            if len(toks) == 1:
                if toks[0] not in STEMMED_STOP:
                    self.strong_tokens.add(toks[0])
            elif len(toks) >= 2:
                self.phrases.append(toks)
                for t in toks:
                    if t not in STEMMED_STOP and t not in self.strong_tokens:
                        self.weak_tokens.add(t)
        self.name_tokens = self.strong_tokens | self.weak_tokens
        self.content_tf = Counter(tokens(raw.get("content")))


def solve(data):
    events = data.get("events") or []
    request = data.get("request") or {}
    query = request.get("query") or ""
    if not query.strip():
        return []
    user = request.get("user")
    req_scope = request.get("scope") or []
    top_k = TOP_K
    budget = request.get("budget") or {}
    if isinstance(budget.get("top_k"), int) and budget["top_k"] > 0:
        top_k = min(TOP_K, budget["top_k"])

    by_id = {e.get("id"): e for e in events}
    wrapped = {e.get("id"): Event(e) for e in events}

    # Corpus statistics over every event of the case (eligible or not):
    # term rarity is a property of the episode, not of the answer set.
    n_docs = max(1, len(events))
    df = Counter()
    for w in wrapped.values():
        for t in set(w.name_tokens) | set(w.content_tf):
            df[t] += 1

    def idf(t):
        d = df.get(t, 0)
        return math.log(1.0 + (n_docs - d + 0.5) / (d + 0.5))

    q_seq = tokens(query)
    q_terms = []
    seen = set()
    for t in q_seq:
        if len(t) >= 2 and t not in STEMMED_STOP and t not in seen:
            seen.add(t)
            q_terms.append(t)
    if not q_terms:
        return []
    denom = sum(3.0 * idf(t) for t in q_terms)

    # Fuzzy matches are a property of the case's whole name vocabulary,
    # so compute them once per query term instead of once per event.
    union_strong = set()
    for w in wrapped.values():
        union_strong |= w.strong_tokens
    fuzzy_hits = {}
    for qt in q_terms:
        if qt not in union_strong:
            fuzzy_hits[qt] = {nt for nt in union_strong if fuzzy_match(qt, nt)}

    def name_match(w, qt):
        """(weight, is_hit) of one query term against an event's name field."""
        if qt in w.strong_tokens:
            return 3.0, True
        if fuzzy_hits.get(qt) and fuzzy_hits[qt] & w.strong_tokens:
            return 1.8, True
        if qt in w.weak_tokens:
            return 1.2, False
        return 0.0, False

    def score(w):
        total = 0.0
        hit = False
        for qt in q_terms:
            weight, is_hit = name_match(w, qt)
            if weight:
                total += weight * idf(qt)
                hit = hit or is_hit
            tf = w.content_tf.get(qt, 0)
            if tf:
                total += 1.0 * idf(qt) * (tf / (tf + 0.8))
        for phrase in w.phrases:
            m = len(phrase)
            for i in range(len(q_seq) - m + 1):
                if q_seq[i : i + m] == phrase:
                    total += 2.0 * sum(idf(t) for t in phrase) / m
                    hit = True
                    break
        return total, hit

    pool = {}
    for e in events:
        if eligible(e, user, req_scope):
            w = wrapped[e.get("id")]
            s, hit = score(w)
            pool[e.get("id")] = [s, hit]

    # Supersession chains: a query that names a superseded belief is
    # answered by the belief that replaced it, when that successor is
    # itself eligible (the brief's rule). A pinned or otherwise
    # ineligible successor means the query has no evidence.
    for e in events:
        attrs = e.get("attributes") or {}
        nxt = attrs.get("superseded_by")
        if not nxt:
            continue
        w = wrapped[e.get("id")]
        s, hit = score(w)
        if not hit:
            continue
        seen_ids = set()
        z = by_id.get(nxt)
        while z is not None and z.get("id") not in seen_ids:
            seen_ids.add(z.get("id"))
            zattrs = z.get("attributes") or {}
            nxt2 = zattrs.get("superseded_by")
            if not nxt2:
                break
            z = by_id.get(nxt2)
        if z is not None and z.get("id") in pool:
            cand = 0.9 * s
            if cand > pool[z.get("id")][0]:
                pool[z.get("id")] = [cand, True]

    if not pool:
        return []

    # Shadow guard: if the events the query actually names are all
    # ineligible (resolved, archived, pinned, another user's, out of
    # scope) and no eligible event is named anywhere near as strongly,
    # the query is about something the gold rule excludes; a leftover
    # generic token hitting an unrelated eligible belief is not
    # evidence. Superseded events whose chain ends at an eligible
    # successor are excluded: their claim transfers to the successor.
    def name_score(w):
        total = 0.0
        for qt in q_terms:
            weight, _ = name_match(w, qt)
            if weight:
                total += weight * idf(qt)
        for phrase in w.phrases:
            m = len(phrase)
            for i in range(len(q_seq) - m + 1):
                if q_seq[i : i + m] == phrase:
                    total += 2.0 * sum(idf(t) for t in phrase) / m
                    break
        return total

    elig_ids = set(pool)
    elig_name = {}
    for eid in elig_ids:
        elig_name[eid] = name_score(wrapped[eid])
    for e in events:
        attrs = e.get("attributes") or {}
        nxt = attrs.get("superseded_by")
        if not nxt:
            continue
        seen_ids = set()
        z = by_id.get(nxt)
        while z is not None and z.get("id") not in seen_ids:
            seen_ids.add(z.get("id"))
            nxt2 = (z.get("attributes") or {}).get("superseded_by")
            if not nxt2:
                break
            z = by_id.get(nxt2)
        if z is not None and z.get("id") in elig_name:
            cand = 0.9 * name_score(wrapped[e.get("id")])
            if cand > elig_name[z.get("id")]:
                elig_name[z.get("id")] = cand
    elig_best = max(elig_name.values()) if elig_name else 0.0

    def chain_ends_eligible(e):
        seen_ids = set()
        z = e
        while z is not None and z.get("id") not in seen_ids:
            seen_ids.add(z.get("id"))
            nxt = (z.get("attributes") or {}).get("superseded_by")
            if not nxt:
                return z.get("id") in elig_ids
            z = by_id.get(nxt)
        return False

    shadow = 0.0
    shadow_id = None
    for e in events:
        if e.get("id") in elig_ids:
            continue
        attrs = e.get("attributes") or {}
        # Only epistemically dead or foreign events cast a shadow.
        # A belief that is ineligible for scope reasons alone (a
        # user:universal preference, another domain) is alive and
        # routed elsewhere by the protocol; a query naming it can
        # still have an eligible same-topic belief as its gold
        # (the public suite's react-depth case is exactly this).
        dead = (
            e.get("owner") != user
            or attrs.get("epistemic_status") in ("superseded", "archived")
            or bool(attrs.get("superseded_by"))
            or bool(attrs.get("resolved_at"))
            or attrs.get("type") == "open_question"
            or bool(attrs.get("pinned"))
        )
        if not dead:
            continue
        if attrs.get("superseded_by") and chain_ends_eligible(e):
            continue
        ns = name_score(wrapped[e.get("id")])
        if ns > shadow:
            shadow = ns
            shadow_id = e.get("id")
    if shadow > 0 and shadow > 1.5 * elig_best:
        # A set-aside mention ("Apart from the office move, when are
        # backups run?") names a dead belief and a live one in
        # disjoint words: that is not a shadow, it is two subjects.
        # The guard fires only when the best eligible event's name
        # hits are parasitic on the dead subject -- every term that
        # hits it also appears in the dead event's name or content
        # (the grant query whose only eligible hit is a belief about
        # the same wetlands the dead grant was to).
        parasitic = True
        if elig_best > 0 and shadow_id is not None:
            best_elig_id = max(elig_name, key=lambda k: elig_name[k])
            sw = wrapped[shadow_id]
            shadow_vocab = sw.name_tokens | set(sw.content_tf)
            bw = wrapped[best_elig_id]
            for qt in q_terms:
                weight, _ = name_match(bw, qt)
                if weight and qt not in shadow_vocab:
                    parasitic = False
                    break
        if parasitic:
            return []

    ranked = sorted(pool.items(), key=lambda kv: (-kv[1][0], kv[0]))
    best_id, (best_score, best_hit) = ranked[0]
    coverage = best_score / denom if denom else 0.0
    if not best_hit and coverage < 0.42:
        return []

    answer = [eid for eid, _ in ranked[:top_k]]

    # Relation expansion: a cited relation brings its eligible
    # participants; a cited participant brings its relation when the
    # relation is itself reasonably scored.
    chosen = set(answer)
    extra = []
    for eid in list(answer):
        attrs = by_id[eid].get("attributes") or {}
        if attrs.get("type") == "relation":
            for p in attrs.get("participants") or []:
                if p in pool and p not in chosen:
                    extra.append(p)
                    chosen.add(p)
    if extra:
        extra.sort(key=lambda p: -pool[p][0])
        answer = answer + extra
    if len(answer) < top_k:
        for e in events:
            attrs = e.get("attributes") or {}
            if attrs.get("type") != "relation" or e.get("id") not in pool:
                continue
            if e.get("id") in chosen:
                continue
            if any(p in chosen for p in attrs.get("participants") or []):
                if pool[e.get("id")][0] >= 0.3 * best_score:
                    answer.append(e.get("id"))
                    chosen.add(e.get("id"))
                    if len(answer) >= top_k:
                        break
    return answer[:top_k]


def main(argv):
    if len(argv) >= 3:
        in_path, out_path = argv[1], argv[2]
    else:
        in_dir = os.environ.get("INPUT_DIR", "/input")
        out_dir = os.environ.get("OUTPUT_DIR", "/output")
        names = [n for n in os.listdir(in_dir) if n.endswith(".in")]
        if not names:
            return 0
        in_path = os.path.join(in_dir, names[0])
        out_path = os.path.join(out_dir, names[0][:-3] + ".out")
    with open(in_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    answer = solve(data)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
