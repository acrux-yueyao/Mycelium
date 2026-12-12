"""
百家衣 surface for the patchwork plush: the Moony silhouette stays, the cloth over it is pieced the way the
museum 百家衣 are — 六角三菱 (tumbling blocks: three 60° rhombi make one little "cube", top light, left
mid, right dark, every rhombus its own fabric), high-saturation satin colours, black binding at the steps,
a red framed panel for the face (前襟红), a black panel at the back (后背黑), a dark-blue base (蓝 = 拦).

The pieced cloth is independent of the voxel grid: a piece is cut from pieced yardage, so the blocks run
across cell boundaries. The pattern lives in a (u, v) mm domain per piece — u along a strip / x across a
flat, v up a strip / z across a flat — and both the PDF fill and the preview sample the same function.
"""
import math
import random

S = 22.0                                                            # rhombus side, mm (cube ≈ 38 mm wide)
BIND = 4.5                                                          # binding width in the drawing, mm
FRAME = 8.0                                                         # face-panel frame
PALETTE = {                                                         # 百家衣 satins
    'red': '#c4302f', 'peach': '#e2628f', 'yellow': '#e9c43b', 'green': '#3a9a5b', 'blue': '#2d5fb3',
    'lake': '#5ba8c8', 'purple': '#7a4ea8', 'white': '#f1ece0', 'orange': '#e2823a', 'black': '#1d1c19',
    'navy': '#233a72', 'lilac': '#b89bd6', 'pink': '#f2b6c6', 'cream': '#f7e9c6', 'mint': '#a9d8c0', 'sky': '#aacbe8',
}
# tone pools per cube face (top / left / right) by zone; weights make the cap cooler and the body warmer
POOLS = {
    'cap':  {'top': ['white', 'cream', 'sky', 'mint', 'pink'], 'left': ['green', 'lake', 'yellow', 'lilac', 'peach'], 'right': ['blue', 'navy', 'purple', 'green', 'red']},
    'brim': {'top': ['white', 'cream', 'pink', 'sky', 'yellow'], 'left': ['lake', 'peach', 'orange', 'lilac', 'green'], 'right': ['navy', 'purple', 'red', 'blue', 'black']},
    'body': {'top': ['white', 'pink', 'cream', 'lilac', 'yellow'], 'left': ['peach', 'orange', 'purple', 'lake', 'red'], 'right': ['red', 'purple', 'navy', 'black', 'green']},
}
ZONE_ROW = {0: 'base', 1: 'body', 2: 'body', 3: 'body', 4: 'brim', 5: 'cap', 6: 'cap', 7: 'cap'}


def zone_of(face, cell):
    """which cloth a face is cut from: 'face' | 'back' | 'base' | 'cap' | 'brim' | 'body'"""
    axis, sign, x, y, z = face
    r = ZONE_ROW.get(y, 'cap')
    if r == 'body' and axis == 2 and sign == -1:
        return 'face'
    if r == 'body' and axis == 2 and sign == 1:
        return 'back'
    return r


def _pick(pool, i, j, k, seed):
    rnd = random.Random(hash((i, j, k, seed)) & 0xffffffff)
    return pool[rnd.randrange(len(pool))]


def cubes(u0, v0, u1, v1, zone, seed=7):
    """tumbling-block rhombi covering the domain rect: [(polygon [(u,v)...], hex colour)]"""
    pool = POOLS.get(zone, POOLS['body'])
    R = S; w = math.sqrt(3) * R; dy = 1.5 * R
    out = []
    j0, j1 = int(math.floor((v0 - R) / dy)) - 1, int(math.ceil((v1 + R) / dy)) + 1
    for j in range(j0, j1 + 1):
        cy = j * dy
        off = (w / 2) if j % 2 else 0.0
        i0, i1 = int(math.floor((u0 - off - w) / w)) - 1, int(math.ceil((u1 - off + w) / w)) + 1
        for i in range(i0, i1 + 1):
            cx = i * w + off
            V = {a: (cx + R * math.cos(math.radians(a)), cy + R * math.sin(math.radians(a))) for a in (30, 90, 150, 210, 270, 330)}
            c = (cx, cy)
            out.append(([c, V[30], V[90], V[150]], PALETTE[_pick(pool['top'], i, j, 0, seed)]))
            out.append(([c, V[150], V[210], V[270]], PALETTE[_pick(pool['left'], i, j, 1, seed)]))
            out.append(([c, V[270], V[330], V[30]], PALETTE[_pick(pool['right'], i, j, 2, seed)]))
    return out


def sample(u, v, zone, seed=7):
    """colour of the pieced cloth at (u, v) — for the preview"""
    if zone == 'base':
        return PALETTE['navy']
    if zone == 'back':
        return PALETTE['black']
    if zone == 'face':
        return PALETTE['red']
    pool = POOLS.get(zone, POOLS['body'])
    R = S; w = math.sqrt(3) * R; dy = 1.5 * R
    # nearest hex centre among the candidates around (u, v)
    best = None
    j = int(round(v / dy))
    for jj in (j - 1, j, j + 1):
        off = (w / 2) if jj % 2 else 0.0
        i = int(round((u - off) / w))
        for ii in (i - 1, i, i + 1):
            cx, cy = ii * w + off, jj * dy
            d = (u - cx) ** 2 + (v - cy) ** 2
            if best is None or d < best[0]:
                best = (d, ii, jj, cx, cy)
    _, i, j, cx, cy = best
    ang = math.degrees(math.atan2(v - cy, u - cx)) % 360
    if 30 <= ang < 150:
        return PALETTE[_pick(pool['top'], i, j, 0, seed)]
    if 150 <= ang < 270:
        return PALETTE[_pick(pool['left'], i, j, 1, seed)]
    return PALETTE[_pick(pool['right'], i, j, 2, seed)]


def yardage(area_cm2):
    """how many rhombi of each tone a pieced area needs (+15 % for cutting round the pieces)"""
    rh = S * S * math.sqrt(3) / 2 / 100                              # one rhombus, cm²
    n = int(math.ceil(area_cm2 * 1.15 / rh))
    return n, rh


def clip_rect(poly, x0, y0, x1, y1):
    """Sutherland–Hodgman: polygon ∩ axis-aligned rect (any y direction); [] when empty"""
    def clip(pts, inside, inter):
        out = []
        for i in range(len(pts)):
            a, b = pts[i - 1], pts[i]
            ia, ib = inside(a), inside(b)
            if ib:
                if not ia:
                    out.append(inter(a, b))
                out.append(b)
            elif ia:
                out.append(inter(a, b))
        return out
    lo_x, hi_x = min(x0, x1), max(x0, x1); lo_y, hi_y = min(y0, y1), max(y0, y1)
    def ix(a, b, X):
        t = (X - a[0]) / (b[0] - a[0]); return (X, a[1] + t * (b[1] - a[1]))
    def iy(a, b, Y):
        t = (Y - a[1]) / (b[1] - a[1]); return (a[0] + t * (b[0] - a[0]), Y)
    pts = list(poly)
    for inside, inter in ((lambda p: p[0] >= lo_x, lambda a, b: ix(a, b, lo_x)), (lambda p: p[0] <= hi_x, lambda a, b: ix(a, b, hi_x)),
                          (lambda p: p[1] >= lo_y, lambda a, b: iy(a, b, lo_y)), (lambda p: p[1] <= hi_y, lambda a, b: iy(a, b, hi_y))):
        pts = clip(pts, inside, inter)
        if len(pts) < 3:
            return []
    return pts
