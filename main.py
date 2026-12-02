import re, os, json
M = set("move moved live lived moving living located based reside".split())
L = M | set("where country city home town".split())
def solve(data):
  req = data.get("request") or {}
  u, R = req.get("user"), set(req.get("scope") or [])
  b = (req.get("budget") or {}).get("maxBeliefs")
  Q = [t for t in dict.fromkeys(re.findall(r"[a-z\d]+", (req.get("query") or "").lower())) if t != "on"]
  mq = set(Q) & L
  hn = any((e.get("attributes") or {}).get("canonical_name") for e in data.get("events") or [])
  c, z, S, U, G = 0, [], {}, {}, []
  for e in data.get("events") or []:
    if e.get("owner") != u:
      continue
    a = e.get("attributes") or {}
    if mq and set(re.findall(r"[a-z\d]+", (e.get("content") or "").lower())) & M:
      z.append(e.get("id"))
    d = not (a.get("superseded_by") or a.get("resolved_at") or a.get("epistemic_status") in ("superseded", "archived"))
    if a.get("pinned"):
      if d and (set(a.get("scope") or []) & R or not R or not (a.get("scope") or [])):
        c += 1
    else:
      s = set(re.findall(r"[a-z\d]+", (a.get("canonical_name") or "").lower()))
      w = set()
      for y in a.get("aliases") or []:
        (s if len(re.findall(r"[a-z\d]+", (y or "").lower())) == 1 else w).update(re.findall(r"[a-z\d]+", (y or "").lower()))
      o = sum(5 if t in s else 3 if any(f(t, x) for x in s) else 2 if t in w - s else 0 for t in Q)
      S[e.get("id")] = o
      U[e.get("id")] = a.get("superseded_by")
      if d and (set(a.get("scope") or []) & R or not R or not (a.get("scope") or [])) and a.get("type") != "open_question" and set(a.get("scope") or []) != {"user:universal"}:
        G.append(e.get("id"))
  if b != None and b <= c:
    return []
  if mq and not hn:
    return z[:10]
  for _ in range(4):
    for i, nx in U.items():
      if nx in S:
        S[nx] = max(S[nx], S[i])
  p = sorted((-S[i], i) for i in G)
  return p and p[0][0] < -2 and [y[1] for y in p[:10]] or []
def f(q, n):
  i = len(os.path.commonprefix([q, n]))
  j = len(os.path.commonprefix([q[i:][::-1], n[i:][::-1]]))
  x, y = len(q) - i - j, len(n) - i - j
  return q[0] == n[0] and ((x | y) == 1 and len(q + n) >= 11 or x == y == 2 and len(q) >= 5 and q[i:i+2] == n[i+1] + n[i])

if __name__ == "__main__":
  d = os.getenv("INPUT_DIR", "/input")
  n = [x for x in os.listdir(d) if x[-3:] == ".in"][0]
  open(os.getenv("OUTPUT_DIR", "/output")+"/"+n[:-3]+".out", "w").write(json.dumps(solve(json.load(open(d+"/"+n, encoding="utf-8")))))
