#!/usr/bin/env python3
"""Generate the judge data of the rehearsal contest into contests/rehearsal/data/.

    python3 contests/rehearsal/tools/gen.py (or ./icpc fetch rehearsal)

The output is deterministic (fixed seeds).  Test cases are named 01, 02, ...
and the first `samples` of them (see contests/rehearsal/contest.json) are the samples
shown in the statement.  The expected answers are computed by the reference
solutions in this file, so this file is a spoiler for the rehearsal problems.
"""
import math
import os
import random

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data'))


# ============================================================ A: Welcome to Yokohama
def solve_a(text):
    a, b = map(int, text.split())
    return f'{a + b}\n'


def gen_a():
    cases = ['3 5\n', '1000 0\n',                       # samples
             '0 0\n', '1000 1000\n', '0 1000\n', '1 1\n']
    rnd = random.Random(101)
    for _ in range(3):
        cases.append(f'{rnd.randint(0, 1000)} {rnd.randint(0, 1000)}\n')
    return cases


# ===================================================================== B: Family Tree
def solve_b(text):
    it = text.split()
    n = int(it[0])
    children = [[] for _ in range(n + 1)]
    for i in range(2, n + 1):
        children[int(it[i - 1])].append(i)
    generations, frontier = 0, [1]
    while frontier:
        generations += 1
        frontier = [c for v in frontier for c in children[v]]
    return f'{generations}\n'


def fmt_b(n, parent):
    return f'{n}\n' + ' '.join(str(parent[i]) for i in range(2, n + 1)) + '\n'


def tree_from_order(order, pick):
    """order[0] == 1; the parent of order[k] is order[pick(k)] with pick(k) < k."""
    parent = [0] * (len(order) + 1)
    for k in range(1, len(order)):
        parent[order[k]] = order[pick(k)]
    return parent


def random_order(n, rnd):
    rest = list(range(2, n + 1))
    rnd.shuffle(rest)
    return [1] + rest


def gen_b():
    cases = [fmt_b(5, [0, 0, 1, 1, 2, 3]),               # samples
             fmt_b(4, [0, 0, 3, 4, 1]),
             fmt_b(2, [0, 0, 1])]
    rnd = random.Random(202)
    for n in (10, 50):
        order = random_order(n, rnd)
        cases.append(fmt_b(n, tree_from_order(order, lambda k: rnd.randrange(k))))
    n = 200000
    # a path 1 - x - y - ... with shuffled labels: 200000 generations
    cases.append(fmt_b(n, tree_from_order(random_order(n, rnd), lambda k: k - 1)))
    # a path in label order (p_i = i - 1) and in reverse order (1 - n - (n-1) - ... - 2)
    cases.append(fmt_b(n, [0, 0] + list(range(1, n))))
    cases.append(fmt_b(n, [0, 0] + list(range(3, n + 1)) + [1]))
    # a star (2 generations) and a complete binary tree
    cases.append(fmt_b(n, [0, 0] + [1] * (n - 1)))
    cases.append(fmt_b(n, [0, 0] + [i // 2 for i in range(2, n + 1)]))
    # random recursive tree (shallow), deep random tree, broom (path + star)
    cases.append(fmt_b(n, tree_from_order(random_order(n, rnd), lambda k: rnd.randrange(k))))
    cases.append(fmt_b(n, tree_from_order(random_order(n, rnd), lambda k: max(0, k - rnd.randint(1, 3)))))
    cases.append(fmt_b(n, tree_from_order(random_order(n, rnd), lambda k: k - 1 if k <= n // 2 else n // 2)))
    return cases


# ====================================================================== C: Round Trip
def solve_c(text):
    it = list(map(int, text.split()))
    n = it[0]
    path = [(0, 0)] + [(it[1 + 2 * i], it[2 + 2 * i]) for i in range(n)] + [(0, 0)]
    total = math.fsum(math.hypot(x2 - x1, y2 - y1) for (x1, y1), (x2, y2) in zip(path, path[1:]))
    return f'{total:.10f}\n'


def fmt_c(points):
    return f'{len(points)}\n' + ''.join(f'{x} {y}\n' for x, y in points)


def gen_c():
    cases = [fmt_c([(3, 4)]),                            # samples
             fmt_c([(1, 0), (1, 1)]),
             fmt_c([(-1, -1), (1, -1), (1, 1), (-1, 1)])]
    rnd = random.Random(303)
    L = 10000
    cases.append(fmt_c([(0, 0)]))
    cases.append(fmt_c([(L, -L)] * 3))
    cases.append(fmt_c([(-L, -L) if i % 2 == 0 else (L, L) for i in range(1000)]))
    cases.append(fmt_c([(rnd.randint(-L, L), rnd.randint(-L, L)) for _ in range(1000)]))
    cases.append(fmt_c([(rnd.randint(-3, 3), rnd.randint(-3, 3)) for _ in range(1000)]))
    pts = [(rnd.randint(-L, L), rnd.randint(-L, L)) for _ in range(1000)]
    pts.sort(key=lambda p: math.atan2(p[1], p[0]))
    cases.append(fmt_c(pts))
    cases.append(fmt_c([(rnd.randint(-L, L), rnd.randint(-L, L)) for _ in range(rnd.randint(2, 20))]))
    return cases


# ======================================================================== D: Pair Sum
def solve_d(text):
    it = list(map(int, text.split()))
    n, s = it[0], it[1]
    first = {}
    for j in range(n):
        x = it[2 + j]
        if s - x in first:
            return f'{first[s - x] + 1} {j + 1}\n'
        first.setdefault(x, j)
    return '-1\n'


def fmt_d(s, a):
    return f'{len(a)} {s}\n' + ' '.join(map(str, a)) + '\n'


def gen_d():
    cases = [fmt_d(10, [1, 3, 5, 7, 9]),                 # samples
             fmt_d(5, [1, 1, 1, 1]),
             fmt_d(4, [2, 5, 2])]
    rnd = random.Random(404)
    G, n = 10 ** 9, 200000
    cases.append(fmt_d(0, [1, -1]))
    cases.append(fmt_d(3, [1, 1]))
    cases.append(fmt_d(10, [5, 1, 2]))                   # 5 + 5, but there is only one 5
    # only one 0 and positive numbers, s = 0: no pair
    a = [rnd.randint(1, G) for _ in range(n - 1)] + [0]
    rnd.shuffle(a)
    cases.append(fmt_d(0, a))
    # the only pair is (1, n)
    cases.append(fmt_d(2 * G - 1, [G - 1] + [2 * rnd.randint(-G // 2, 5 * 10 ** 7) for _ in range(n - 2)] + [G]))
    # all equal
    cases.append(fmt_d(14, [7] * n))
    cases.append(fmt_d(7, [7] * n))
    # s = +-2 * 10^9: only the two extreme values add up to s
    for sign in (1, -1):
        a = [rnd.randint(-G + 1, G - 1) for _ in range(n - 2)] + [sign * G, sign * G]
        rnd.shuffle(a)
        cases.append(fmt_d(sign * 2 * G, a))
    # many pairs; no pair (all even, s odd); a random pair
    cases.append(fmt_d(100, [rnd.randint(1, 100) for _ in range(n)]))
    cases.append(fmt_d(2 * rnd.randint(-G // 2, G // 2) + 1, [2 * rnd.randint(-G // 2, G // 2) for _ in range(n)]))
    a = [rnd.randint(-G, G) for _ in range(n)]
    x, y = rnd.sample(range(n), 2)
    cases.append(fmt_d(a[x] + a[y], a))
    return cases


# ================================================================== E: Treasure Hunt
def solve_e(text):
    return text.split()[1] + '\n'                         # the position of the treasure


def gen_e():
    rnd = random.Random(505)
    G = 10 ** 9
    nt = [(10, 7), (1, 1), (2, 1), (2, 2), (3, 2), (10, 1), (10, 10),
          (G, 1), (G, G), (G, G // 2), (G, 2 ** 29), (G, 2 ** 29 + 1), (G - 1, G - 2)]
    nt += [(G, rnd.randint(1, G)) for _ in range(3)]
    for _ in range(2):
        n = rnd.randint(1, 1000)
        nt.append((n, rnd.randint(1, n)))
    return [f'{n} {t}\n' for n, t in nt]


PROBLEMS = {'A': (gen_a, solve_a), 'B': (gen_b, solve_b), 'C': (gen_c, solve_c),
            'D': (gen_d, solve_d), 'E': (gen_e, solve_e)}


def main():
    for label, (gen, solve) in PROBLEMS.items():
        d = os.path.join(ROOT, label)
        os.makedirs(d, exist_ok=True)
        for f in os.listdir(d):
            if f.endswith(('.in', '.ans')):
                os.unlink(os.path.join(d, f))
        cases = gen()
        for i, text in enumerate(cases, 1):
            with open(os.path.join(d, f'{i:02d}.in'), 'w', newline='\n') as f:
                f.write(text)
            with open(os.path.join(d, f'{i:02d}.ans'), 'w', newline='\n') as f:
                f.write(solve(text))
        print(f'{label}: {len(cases)} test cases')


if __name__ == '__main__':
    main()
