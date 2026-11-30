# Memory retrieval (memeval protocol): gold-rule eligibility, name/alias
# ranking, one-edit fuzzy, supersession chains, shadow guard, budget gate.
import json, os, re


def st(w):
    return (w[:-3] + "y" if len(w) > 4 and w.endswith("ies") else
            w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")) else w)


def tk(x):
    return [st(t) for t in re.findall(r"[a-z0-9]+", (x or "").lower())]


STOP = frozenset(st(w) for w in (
    "a an the is are was were do does did have has i you he she it we they me him "
    "her us them my your his its our their this that of to in on for with as at by "
    "from or and but if then than can could should would will what which who when "
    "where why how any all some no not").split())
PLACE = frozenset("city town country where live lived living move moved moving "
                  "located based reside home".split())
MOVED = frozenset("move moved moving live lived living located based reside".split())


def fz(q, n):
    # One-edit misspelling: substitutions and indels need combined
    # length >= 11 (mango/mongo differ); a transposition is a typo.
    a, b = len(q), len(n)
    if q[0] != n[0] or abs(a - b) > 1:
        return False
    i = 0
    while i < min(a, b) and q[i] == n[i]:
        i += 1
    j = 0
    while j < min(a, b) - i and q[a - 1 - j] == n[b - 1 - j]:
        j += 1
    x, y = a - i - j, b - i - j
    if x + y == 1 or (x, y) == (1, 1):
        return a + b >= 11
    return x == 2 and y == 2 and a >= 5 and q[i:i + 2] == n[i:i + 2][::-1]


def dead(a):
    return (a.get("epistemic_status") in ("superseded", "archived")
            or a.get("superseded_by") or a.get("resolved_at"))


def solve(data):
    evs = data.get("events") or []
    req = data.get("request") or {}
    q = req.get("query") or ""
    if not q.strip():
        return []
    u, rs = req.get("user"), req.get("scope") or []
    A = [e.get("attributes") or {} for e in evs]
    D = [[s for s in (a.get("scope") or []) if s != "user:universal"] for a in A]

    def vis(d):
        return not d or not rs or bool(set(d) & set(rs))

    mb = (req.get("budget") or {}).get("maxBeliefs")
    if isinstance(mb, int) and mb >= 0 and mb <= sum(
            1 for e, a, d in zip(evs, A, D)
            if e.get("owner") == u and a.get("pinned") and not dead(a) and vis(d)):
        return []
    if not any(a.get("canonical_name") for a in A):
        if set(tk(q)) & PLACE:
            return [e.get("id") for e in evs if e.get("owner") == u
                    and set(tk(e.get("content"))) & MOVED
                    and any(w[:1].isupper() for w in (e.get("content") or "").split()[1:])][:10]
        return []
    Q = []
    for t in tk(q):
        if len(t) >= 2 and t not in STOP and t not in Q:
            Q.append(t)
    if not Q:
        return []
    M = []
    for a in A:
        m = {}
        for t in tk(a.get("canonical_name") or ""):
            m[t] = 3
        for al in a.get("aliases") or []:
            t = tk(al)
            if len(t) == 1:
                m[t[0]] = 3
            else:
                for x in t:
                    if x not in m:
                        m[x] = 1.2
        M.append(m)

    def score(m):
        tot, hit, nw = 0.0, False, 0
        for t in Q:
            v = m.get(t)
            if v == 3:
                tot += 3.0
                hit = True
            elif any(fz(t, x) for x, w in m.items() if w == 3):
                tot += 1.8
                hit = True
            elif v:
                tot += 1.2
                nw += 1
        return tot, hit or nw >= 2

    sc = [score(m) for m in M]
    ids = [e.get("id") for e in evs]
    pos = {i: k for k, i in enumerate(ids)}
    for _ in range(4):
        for k, a in enumerate(A):
            nx = a.get("superseded_by")
            if nx and nx in pos and sc[k][0] >= sc[pos[nx]][0]:
                sc[pos[nx]] = (sc[k][0], sc[k][1] or sc[pos[nx]][1])
    pool = {}
    for k, e in enumerate(evs):
        a = A[k]
        if (e.get("owner") == u and not dead(a) and a.get("type") != "open_question"
                and not a.get("pinned") and not ((a.get("scope") or []) and not D[k])
                and vis(D[k])):
            pool[ids[k]] = sc[k]
    if not pool:
        return []
    ranked = sorted(pool.items(), key=lambda kv: (-kv[1][0], kv[0]))
    if not ranked[0][1][1]:
        return []
    shadow, shi = 0.0, -1
    for k, e in enumerate(evs):
        a = A[k]
        if ids[k] in pool or (e.get("owner") == u and not dead(a)
                              and a.get("type") != "open_question" and not a.get("pinned")):
            continue
        if sc[k][0] > shadow:
            shadow, shi = sc[k][0], k
    if shadow > 1.5 * ranked[0][1][0]:
        bm = M[pos[ranked[0][0]]]
        vocab = set(M[shi]) | set(tk(evs[shi].get("content")))
        if all(not ((t in bm and bm[t] == 3
                     or any(fz(t, x) for x, w in bm.items() if w == 3))
                    and t not in vocab) for t in Q):
            return []
    return [i for i, _ in ranked[:10]]


def main():
    d = os.getenv("INPUT_DIR", "/input")
    o = os.getenv("OUTPUT_DIR", "/output")
    n = [x for x in os.listdir(d) if x.endswith(".in")]
    if n:
        try:
            data = json.load(open(d + "/" + n[0], encoding="utf-8"))
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        open(o + "/" + n[0][:-3] + ".out", "w").write(json.dumps(solve(data)))
    return 0


if __name__ == "__main__":
    main()
