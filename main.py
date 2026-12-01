import json, os, re
def tk(x):
    return re.findall(r"[a-z0-9]+", (x or "").lower())
STOP = set("the a and of to for in an or on".split())
MOVED = set("move moved live lived moving living located based reside".split())
PLACE = MOVED | set("where country city home town".split())
def fz(q, n):
    a, b = len(q), len(n)
    if q[0] != n[0] or abs(a - b) > 1:
        return False
    i = 0
    while i < min(a, b) and q[i] == n[i]:
        i += 1
    j = 0
    while j < min(a, b) - i and q[-1 - j] == n[-1 - j]:
        j += 1
    x, y = a - i - j, b - i - j
    return (x + y == 1 or x == y == 1) and a + b >= 11 or x == 2 and y == 2 and a >= 5 and q[i:i + 2] == n[i:i + 2][::-1]
def dead(a):
    return a.get("superseded_by") or a.get("resolved_at") or a.get("epistemic_status") in ("superseded", "archived")
def solve(data):
    evs = data.get("events") or []
    req = data.get("request") or {}
    q = req.get("query") or ""
    if not q.strip(): return []
    u, rs = req.get("user"), req.get("scope") or []
    A = [e.get("attributes") or {} for e in evs]
    D = [a.get("scope") or [] for a in A]
    def vis(d):
        return not d or not rs or set(d) & set(rs)
    mb = (req.get("budget") or {}).get("maxBeliefs")
    if mb is not None and mb <= sum(1 for e, a, d in zip(evs, A, D) if e.get("owner") == u and a.get("pinned") and not dead(a) and vis(d)):
        return []
    if not any(a.get("canonical_name") for a in A):
        if set(tk(q)) & PLACE:
            return [e.get("id") for e in evs if e.get("owner") == u and set(tk(e.get("content"))) & MOVED][:10]
        return []
    Q = []
    for t in tk(q):
        if len(t) >= 2 and t not in STOP and t not in Q:
            Q.append(t)
    if not Q: return []
    ids = [e.get("id") for e in evs]
    pool = {}
    for k, e in enumerate(evs):
        a = A[k]
        if e.get("owner") == u and not dead(a) and a.get("type") != "open_question" and not a.get("pinned") and not (D[k] and set(D[k]) == {"user:universal"}) and vis(D[k]):
            s3 = set(tk(a.get("canonical_name") or ""))
            s12 = set()
            for al in a.get("aliases") or []:
                t = tk(al)
                s3.add(t[0]) if len(t) == 1 else s12.update(t)
            tot, hit, nw = 0, False, 0
            for t in Q:
                if t in s3:
                    tot += 3
                    hit = True
                elif any(fz(t, x) for x in s3):
                    tot += 1.8
                    hit = True
                elif t in s12 - s3:
                    tot += 1.2
                    nw += 1
            pool[ids[k]] = (tot, hit or nw >= 2)
    if not pool: return []
    rk = sorted(pool, key=lambda i: (-pool[i][0], i))
    top = pool[rk[0]]
    if not top[1]: return []
    return rk[:10]
def main():
    d, o = os.getenv("INPUT_DIR", "/input"), os.getenv("OUTPUT_DIR", "/output")
    n = [x for x in os.listdir(d) if x.endswith(".in")]
    if n:
        data = json.load(open(d + "/" + n[0], encoding="utf-8"))
        open(o + "/" + n[0][:-3] + ".out", "w").write(json.dumps(solve(data)))
if __name__ == "__main__":
    main()
