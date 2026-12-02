import re, os, json
def T(x):
  return re.findall(r"[a-z\d]+", (x or "").lower())
M = {"live", "moved"}
def solve(data):
  req = data.get("request") or {}
  q = req.get("query") or ""
  u, R = req.get("user"), set(req.get("scope") or [])
  def v(a):
    d = a.get("scope") or []
    return set(d) & R or not R or not d
  b = (req.get("budget") or {}).get("maxBeliefs")
  Q = [t for t in T(q) if t != "on"]
  mq = set(Q) & M
  c, z, p = 0, [], []
  for e in data.get("events") or []:
    if e.get("owner") != u:
      continue
    a = e.get("attributes") or {}
    if mq and set(T(e.get("content"))) & M:
      z.append(e.get("id"))
    d = not (a.get("superseded_by") or a.get("resolved_at"))
    if a.get("pinned"):
      if d and v(a):
        c += 1
    elif d and v(a):
      s = set(T(a.get("canonical_name")))
      w = set()
      for y in a.get("aliases") or []:
        (s if len(T(y)) == 1 else w).update(T(y))
      o = 0
      for t in Q:
        if t in s:
          o += 5
        elif any(f(t, x) for x in s):
          o += 3
        elif t in w - s:
          o += 2
      p.append((-o, e.get("id")))
  if b != None and b <= c:
    return []
  if mq:
    return z[:10]
  p.sort()
  return p and p[0][0] < -2 and [y[1] for y in p[:10]] or []
C = os.path.commonprefix
def f(q, n):
  i = len(C([q, n]))
  j = len(C([q[i:][::-1], n[i:][::-1]]))
  x, y = len(q) - i - j, len(n) - i - j
  return (x | y) == 1 and len(q) + len(n) >= 11 or x == y == 2 and q[i:i+2] == n[i+1] + n[i]

if __name__ == "__main__":
  d, o = os.getenv("INPUT_DIR", "/input"), os.getenv("OUTPUT_DIR", "/output")
  n = [x for x in os.listdir(d) if x[-3:] == ".in"][0]
  open(o+"/"+n[:-3]+".out", "w").write(json.dumps(solve(json.load(open(d+"/"+n, encoding="utf-8")))))
