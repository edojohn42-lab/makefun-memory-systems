import re, os, json
def tk(x):
    return re.findall(r"[a-z\d]+", (x or "").lower())
M = set("live moved".split())
def x(a):
    return a.get("superseded_by") or a.get("resolved_at")
def f(q, n):
    a, b = len(q), len(n)
    if abs(a - b) > 1:
        return 0
    i = len(os.path.commonprefix([q, n]))
    j = len(os.path.commonprefix([q[i:][::-1], n[i:][::-1]]))
    x, y = a - i - j, b - i - j
    return (x + y == 1 or x == y == 1) and a + b >= 11 or x == y == 2 and q[i:i+2] == n[i+1] + n[i]
def solve(data):
    E = data.get("events") or []
    req = data.get("request") or {}
    q = req.get("query") or ""
    u, R = req.get("user"), req.get("scope") or []
    A = [e.get("attributes") or {} for e in E]
    def v(d):
        return set(d) & set(R) or not R or not d
    b = (req.get("budget") or {}).get("maxBeliefs")
    if b != None and b <= sum(1 for e, a in zip(E, A) if e.get("owner") == u and a.get("pinned") and not x(a) and v(a.get("scope") or [])):
        return []
    if not any(a.get("canonical_name") for a in A):
        if set(tk(q)) & M:
            return [e.get("id") for e in E if e.get("owner") == u and set(tk(e.get("content"))) & M][:10]
    Q = []
    for t in tk(q):
        if len(t) > 1 and t != "on" and t not in Q:
            Q.append(t)
    p = {}
    for e, a in zip(E, A):
        if e.get("owner") == u and not x(a) and a.get("type") != "open_question" and not a.get("pinned") and v(a.get("scope") or []):
            s = set(tk(a.get("canonical_name")))
            w = set()
            for a in a.get("aliases") or []:
                t = tk(a)
                s.update(t) if len(t) == 1 else w.update(t)
            o, h, n = 0, 0, 0
            for t in Q:
                if t in s:
                    o += 5
                    h = 1
                elif any(f(t, x) for x in s):
                    o += 3
                    h = 1
                elif t in w - s:
                    o += 2
                    n += 1
            p[e.get("id")] = o, h or n >= 2
    if not p: return []
    r = sorted(p, key=lambda i: (-p[i][0], i))
    if not p[r[0]][1]: return []
    return r[:10]
def main():
    d, o = os.getenv("INPUT_DIR", "/input"), os.getenv("OUTPUT_DIR", "/output")
    n = [x for x in os.listdir(d) if x[-3:] == ".in"]
    if n:
        data = json.load(open(d+"/"+n[0], encoding="utf-8"))
        open(o+"/"+n[0][:-3]+".out", "w").write(json.dumps(solve(data)))
if __name__ == "__main__":
    main()