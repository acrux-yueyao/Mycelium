#!/usr/bin/env python3
"""
Patchwork Moony — the magnetic-cube model as a soft toy, cut so it can actually be sewn.

The 492-voxel model has 660 exposed faces; one fabric square per face would be 300+ pieces. So:
  · the model is coarsened 2× (a plush "pixel" = 2×2×2 kit cubes, majority colour), which keeps the
    silhouette and the colour bands but quarters the piece count;
  · all the vertical faces of one row are sewn as ONE strip that wraps round the body — fabric folds
    over the convex edges, so a strip only needs a seam where the next row starts;
  · the horizontal faces (step tops / undersides) are flat pieces, merged into the largest rectangles.
Every piece's sides are labelled with the pieces that meet it there, so the pattern is a map.

Two outputs per run:
  blocks   each piece one solid colour (strips split where the colour changes) — sew the colours
  printed  pieces carry their cell pattern — print the pages on fabric (sublimation / 数码印花)

Input: the voxel dump from the shaping bench (hardware/plush/dump_voxels.cjs).
Usage: python3 hardware/plush/patchwork.py <vox.json> <out_dir> [cell_mm=35] [seam_mm=7] [blocks|printed] [coarse=2]
Writes patchwork.pdf · patchwork.json · preview.png
"""
import json
import os
import sys
from collections import defaultdict

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from kit_cubes import load_filaments, _lab          # noqa: E402
import baijia                                        # noqa: E402

CELL, SEAM, MODE, COARSE, STYLE = 35.0, 7.0, 'blocks', 2, 'gingham'   # STYLE: gingham | baijia (百家衣 pieced cloth)
A4 = (210.0, 297.0)
PAGE = (297.0, 210.0)                                           # the 1:1 piece pages are landscape (longer strips per page)
MARGIN = 10.0
MAX_CHUNK = 5                                                   # cells of a strip that fit on one page


def configure(cell=35.0, seam=7.0, mode='blocks', coarse=2, style='gingham'):
    global CELL, SEAM, MODE, COARSE, MAX_CHUNK, STYLE
    CELL, SEAM, MODE, COARSE, STYLE = float(cell), float(seam), mode, int(coarse), style
    MAX_CHUNK = int((PAGE[0] - 2 * MARGIN - 2 * SEAM) // CELL)
KIT_PALETTE = ['white', 'deep-green', 'serene', 'rouge-snow', 'lavender', 'purple']
# ---- fabrics: the plush is cut from gingham (花格子布), not the kit's solid colours. Each kit colour
# zone maps to one gingham; the zones keep the model's bands (cap / brim / body / base) but the look
# is cottage checks. Edit here to recolour: dark = yarn colour, light = ground, check = square size mm.
FABRICS = {
    'moss':  {'zh': '苔绿格子', 'en': 'moss gingham',  'dark': '#4f7f5c', 'light': '#eef0e4', 'check': 5},
    'sky':   {'zh': '天蓝格子', 'en': 'sky gingham',   'dark': '#6f9fd2', 'light': '#eef3f8', 'check': 5},
    'lilac': {'zh': '丁香格子', 'en': 'lilac gingham', 'dark': '#9a86cf', 'light': '#f1eef7', 'check': 5},
    'rose':  {'zh': '玫瑰格子', 'en': 'rose gingham',  'dark': '#d98fa6', 'light': '#faf0f2', 'check': 5},
}
KIT_TO_FABRIC = {'deep-green': 'moss', 'serene': 'sky', 'lavender': 'lilac', 'purple': 'lilac', 'rouge-snow': 'rose', 'white': 'rose'}
for f in FABRICS.values():                                      # the tone a check reads as from a distance
    d = [int(f['dark'][i:i + 2], 16) for i in (1, 3, 5)]; l = [int(f['light'][i:i + 2], 16) for i in (1, 3, 5)]
    f['hex'] = '#%02x%02x%02x' % tuple(int(0.5 * a + 0.5 * b) for a, b in zip(d, l))
    f['mid'] = '#%02x%02x%02x' % tuple(int(0.55 * a + 0.45 * b) for a, b in zip(d, l))
NAME = {(0, -1): '左 left', (0, 1): '右 right', (1, -1): '底 bottom', (1, 1): '顶 top', (2, -1): '前(脸) front', (2, 1): '后 back'}
# in-plane (u, v) axes per face axis; v is "up" for vertical faces
UV = {0: (2, 1), 1: (0, 2), 2: (0, 1)}


# ------------------------------------------------------------------ model
def snap_palette(vox, filmap):
    fil = [f for f in load_filaments() if f['id'] in KIT_PALETTE]
    lab = np.array([_lab(f['hex']) for f in fil])
    byid = {f['id']: f for f in fil}
    cells = {}
    for x, y, z, hexc in vox:
        fid = filmap.get(hexc.lower()) or fil[int(((lab - np.array(_lab(hexc))) ** 2).sum(1).argmin())]['id']
        cells[(x, y, z)] = KIT_TO_FABRIC[fid]
    return cells, FABRICS


def coarsen(cells, f):
    """f×f×f kit cubes → one plush cell when at least half of them exist; colour = majority"""
    if f == 1:
        return dict(cells)
    groups = defaultdict(list)
    for (x, y, z), c in cells.items():
        groups[(x // f, y // f, z // f)].append(c)
    out = {}
    for k, cs in groups.items():
        if len(cs) * 2 >= f ** 3:
            out[k] = max(set(cs), key=cs.count)
    return out


def exposed(cells):
    faces = {}                                                      # (axis, sign, x, y, z) → colour
    for (x, y, z), col in cells.items():
        for axis in range(3):
            for sign in (-1, 1):
                q = [x, y, z]; q[axis] += sign
                if tuple(q) not in cells:
                    faces[(axis, sign, x, y, z)] = col
    return faces


def face_corners(axis, sign, x, y, z):
    """the 4 lattice corners of a face, as a cycle"""
    k = (x, y, z)[axis] + (1 if sign > 0 else 0)
    ua, va = UV[axis]
    base = [x, y, z]
    pts = []
    for du, dv in ((0, 0), (1, 0), (1, 1), (0, 1)):
        p = list(base); p[axis] = k; p[ua] = base[ua] + du; p[va] = base[va] + dv
        pts.append(tuple(p))
    return pts


def ekey(a, b):
    return (a, b) if a < b else (b, a)


# ------------------------------------------------------------------ pieces
def strips(faces):
    """vertical faces of each row, chained round the slice into loops: one strip per loop"""
    out = []
    rows = defaultdict(list)
    for (axis, sign, x, y, z), col in faces.items():
        if axis != 1:
            rows[y].append((axis, sign, x, y, z, col))
    for y in sorted(rows):
        fl = rows[y]
        # chain by the vertical edges they share: each vertical face has a left and right vertical edge
        def vedges(fc):
            axis, sign, x, _, z, _ = fc
            if axis == 0:
                k = x + (1 if sign > 0 else 0)
                a, b = (k, z), (k, z + 1)
            else:
                k = z + (1 if sign > 0 else 0)
                a, b = (x, k), (x + 1, k)
            return a, b
        by_edge = defaultdict(list)
        for i, fc in enumerate(fl):
            for e in vedges(fc):
                by_edge[e].append(i)
        seen = set()
        for i0 in range(len(fl)):
            if i0 in seen:
                continue
            loop = [i0]; seen.add(i0)
            # walk forward: from the current face, leave through an unseen neighbour
            cur = i0
            while True:
                nxt = None
                for e in vedges(fl[cur]):
                    for j in by_edge[e]:
                        if j not in seen:
                            nxt = j; break
                    if nxt is not None:
                        break
                if nxt is None:
                    break
                loop.append(nxt); seen.add(nxt); cur = nxt
            fcs = [fl[i] for i in loop]
            fronts = [i for i, fc in enumerate(fcs) if fc[0] == 2 and fc[1] == -1]
            if fronts:                                                # rotate: leftmost front face first, x ascending
                i0 = min(fronts, key=lambda i: fcs[i][2]); fcs = fcs[i0:] + fcs[:i0]
                if len(fcs) > 1 and fcs[1][0] == 2 and fcs[1][1] == -1 and fcs[1][2] < fcs[0][2]:
                    fcs = fcs[:1] + fcs[1:][::-1]
                elif len(fcs) > 1 and not (fcs[1][0] == 2 and fcs[1][1] == -1) and fcs[-1][0] == 2 and fcs[-1][1] == -1 and fcs[-1][2] > fcs[0][2]:
                    fcs = fcs[:1] + fcs[1:][::-1]
            out.append({'kind': 'strip', 'row': y, 'faces': [fc[:5] for fc in fcs], 'cols': [fc[5] for fc in fcs]})
    return out


def flats(faces, by_colour):
    """horizontal faces merged into rectangles on each plane (greedy meshing)"""
    groups = defaultdict(set); colour_at = {}
    for (axis, sign, x, y, z), col in faces.items():
        if axis != 1:
            continue
        k = y + (1 if sign > 0 else 0)
        groups[(sign, k, col if by_colour else '*')].add((x, z)); colour_at[(sign, k, x, z)] = col
    out = []
    for (sign, k, _), cs in groups.items():
        left = set(cs)
        while left:
            u0, v0 = min(left, key=lambda c: (c[1], c[0]))
            w = 1
            while (u0 + w, v0) in left:
                w += 1
            h = 1
            while all((u0 + i, v0 + h) in left for i in range(w)):
                h += 1
            for i in range(w):
                for j in range(h):
                    left.discard((u0 + i, v0 + j))
            y = k - (1 if sign > 0 else 0)
            out.append({'kind': 'flat', 'sign': sign, 'k': k, 'u0': u0, 'v0': v0, 'w': w, 'h': h,
                        'faces': [(1, sign, u0 + i, y, v0 + j) for j in range(h) for i in range(w)],
                        'cells': [[colour_at[(sign, k, u0 + i, v0 + j)] for i in range(w)] for j in range(h)]})
    return out


def split_strips(ss, by_colour):
    """blocks mode: a strip becomes several where its colour changes (seams there anyway)"""
    out = []
    for s in ss:
        if not by_colour:
            out.append(s); continue
        runs = []
        for fc, col in zip(s['faces'], s['cols']):
            if runs and runs[-1]['cols'][-1] == col:
                runs[-1]['faces'].append(fc); runs[-1]['cols'].append(col)
            else:
                runs.append({'kind': 'strip', 'row': s['row'], 'faces': [fc], 'cols': [col]})
        if len(runs) > 1 and runs[0]['cols'][0] == runs[-1]['cols'][-1]:      # the loop closes on itself
            runs[0]['faces'] = runs[-1]['faces'] + runs[0]['faces']; runs[0]['cols'] = runs[-1]['cols'] + runs[0]['cols']; runs.pop()
        out += runs
    return out


def finish(pieces, faces):
    """ids, dominant colour, and for every side the neighbouring pieces (via shared lattice edges)"""
    pieces.sort(key=lambda p: (0 if p['kind'] == 'strip' else 1, p.get('row', p.get('k', 0)), str(p.get('u0', ''))))
    owner = defaultdict(list)
    for i, p in enumerate(pieces):
        p['id'] = i + 1
        flat = p['cols'] if p['kind'] == 'strip' else [c for r in p['cells'] for c in r]
        p['col'] = max(set(flat), key=flat.count)
        p['n'] = len(p['faces'])
        for fc in p['faces']:
            c = face_corners(*fc)
            for a, b in zip(c, c[1:] + c[:1]):
                owner[ekey(a, b)].append(p['id'])
    for p in pieces:
        sides = defaultdict(list)                                     # side → ordered unit edges
        if p['kind'] == 'strip':
            for fc in p['faces']:
                c = face_corners(*fc)                                 # (u0,v0) (u1,v0) (u1,v1) (u0,v1): v = y
                sides['bottom'].append(ekey(c[0], c[1])); sides['top'].append(ekey(c[3], c[2]))
            c0, cl = face_corners(*p['faces'][0]), face_corners(*p['faces'][-1])
            sides['left'] = [ekey(c0[0], c0[3])]; sides['right'] = [ekey(cl[1], cl[2])]
        else:
            for i in range(p['w']):
                sides['bottom'].append(ekey(*[tuple(q) for q in _flat_pts(p, i, 0, 'u')]))
                sides['top'].append(ekey(*[tuple(q) for q in _flat_pts(p, i, p['h'], 'u')]))
            for j in range(p['h']):
                sides['left'].append(ekey(*[tuple(q) for q in _flat_pts(p, 0, j, 'v')]))
                sides['right'].append(ekey(*[tuple(q) for q in _flat_pts(p, p['w'], j, 'v')]))
        p['nb'] = {}
        for side, es in sides.items():
            runs = []
            for i, e in enumerate(es):
                others = [o for o in owner[e] if o != p['id']]
                o = others[0] if others else None
                if o == p['id'] or (p['kind'] == 'strip' and side in ('left', 'right') and o is None):
                    o = p['id']                                       # a closed loop meets itself
                if runs and runs[-1][0] == o:
                    runs[-1][2] = i
                else:
                    runs.append([o, i, i])
            p['nb'][side] = runs
    return pieces


def _flat_pts(p, i, j, along):
    k = p['k']
    a = [p['u0'] + i, k, p['v0'] + j]
    b = list(a)
    if along == 'u':
        b[0] += 1
    else:
        b[2] += 1
    return a, b


# ------------------------------------------------------------------ main
def main(vox_path, out, filmap_path, extra=None):
    d = json.load(open(vox_path))
    filmap = {k.lower(): v for k, v in json.load(open(filmap_path)).items()} if os.path.exists(filmap_path) else {}
    fine, byid = snap_palette(d['vox'], filmap)
    cells = coarsen(fine, COARSE)
    faces = exposed(cells)
    by_colour = MODE == 'blocks'
    build = lambda bc: finish(split_strips(strips(faces), bc) + flats(faces, bc), faces)
    pieces = build(by_colour)
    other = len(build(not by_colour))
    ep = d.get('eyePatch')
    eye = d.get('eye')                                                # already in plush cells
    if eye:
        for p in pieces:
            p['eye'] = p['kind'] == 'strip' and eye['y0'] <= p['row'] <= eye['y1'] and \
                any(a == 2 and s == -1 and eye['x0'] <= x <= eye['x1'] for (a, s, x, _, _) in p['faces'])
    elif ep:                                                            # the 3×3 eye patch, in plush cells
        eye = {'x0': ep['x0'] // COARSE, 'x1': (ep['x0'] + 2) // COARSE, 'y0': ep['y0'] // COARSE, 'y1': (ep['y0'] + 2) // COARSE, 'z': ep['z'] // COARSE}
        for p in pieces:
            p['eye'] = p['kind'] == 'strip' and eye['y0'] <= p['row'] <= eye['y1'] and \
                any(a == 2 and s == -1 and eye['x0'] <= x <= eye['x1'] for (a, s, x, _, _) in p['faces'])
    dims = [max(k[i] for k in cells) + 1 for i in range(3)]
    os.makedirs(out, exist_ok=True)
    json.dump({'mode': MODE, 'coarse': COARSE, 'cell_mm': CELL, 'seam_mm': SEAM, 'dims': dims, 'eye': eye,
               'palette': {f: {'zh': byid[f]['zh'], 'en': byid[f]['en'], 'hex': byid[f]['hex']} for f in sorted({p['col'] for p in pieces})},
               'cells': [[*k, c] for k, c in cells.items()], 'pieces': pieces},
              open(f'{out}/patchwork.json', 'w'), ensure_ascii=False, indent=0, default=list)
    write_pdf(cells, dims, pieces, byid, eye, out, other, d.get('design') or {}, d.get('cutouts') or [], d.get('pads') or [], extra)
    preview(cells, byid, out, (d.get('design') or {}).get('views'), d.get('cutouts') or [], eye, pieces)
    tally = defaultdict(lambda: [0, 0])
    for p in pieces:
        tally[p['col']][0] += 1; tally[p['col']][1] += p['n']
    print(f"[{MODE} ×{COARSE}] {len(fine)} kit cubes → {len(cells)} plush cells → {len(faces)} faces → "
          f"{len(pieces)} pieces ({sum(p['kind'] == 'strip' for p in pieces)} strips + {sum(p['kind'] == 'flat' for p in pieces)} flats) "
          f"at {CELL:.0f} mm/cell · body {dims[0] * CELL / 10:.0f}×{dims[1] * CELL / 10:.0f}×{dims[2] * CELL / 10:.0f} cm · other mode {other}")
    for fid, (n, a) in sorted(tally.items(), key=lambda kv: -kv[1][1]):
        print(f"  {byid[fid]['zh']:5s} {n:3d} pieces  {a:4d} cells  ≈ {a * CELL * CELL / 100:.0f} cm²")
    return cells, pieces


# ------------------------------------------------------------------ 百家衣 helpers
def strip_asc(p, i):
    """does face i of a strip run with its own u axis (c0→c1) along the strip direction?"""
    fc = p['faces'][i]; c = face_corners(*fc); n = len(p['faces'])
    prv = set(face_corners(*p['faces'][(i - 1) % n])) if n > 1 else set()
    nxt = set(face_corners(*p['faces'][(i + 1) % n])) if n > 1 else set()
    if tuple(c[0]) in prv and tuple(c[3]) in prv:
        return True
    if tuple(c[1]) in nxt and tuple(c[2]) in nxt:
        return True
    return False


def strip_binding(p, i, pieces, cells):
    """(top, bottom): black binding where this strip cell meets a flat (a step) or another cloth zone"""
    fc = p['faces'][i]; y = fc[3]
    def side(name, dy):
        for o, s0, e0 in p['nb'].get(name, []):
            if s0 <= i <= e0 and o and pieces[o - 1]['kind'] == 'flat':
                return True
        return baijia.ZONE_ROW.get(y + dy, 'cap') != baijia.ZONE_ROW.get(y, 'cap') and any(k[1] == y + dy for k in cells)
    return side('top', 1), side('bottom', -1)


def cloth_at(face, p, i, lu, lv, pieces, cells):
    """colour of the 百家衣 cloth at a point of a face (lu, lv in 0..1 along the face's own u, v axes)"""
    zone = baijia.zone_of(face, CELL)
    axis, sign, x, y, z = face
    if p['kind'] == 'strip':
        asc = strip_asc(p, i)
        u = (i + (lu if asc else 1 - lu)) * CELL; v = (y + lv) * CELL
        top, bot = strip_binding(p, i, pieces, cells)
        if (top and lv * CELL > CELL - baijia.BIND) or (bot and lv * CELL < baijia.BIND):
            return baijia.PALETTE['black']
        if zone == 'face':                                              # framed red panel over the three front faces
            fr = baijia.FRAME
            if u < fr or u > 3 * CELL - fr or v < 1 * CELL + fr or v > 4 * CELL - fr:
                return baijia.PALETTE['black']
            return baijia.PALETTE['red']
    else:
        U = (x - p['u0'] + lu) * CELL; V = (z - p['v0'] + lv) * CELL
        if U < baijia.BIND or U > p['w'] * CELL - baijia.BIND or V < baijia.BIND or V > p['h'] * CELL - baijia.BIND:
            return baijia.PALETTE['black']
        u, v = (x + lu) * CELL, (z + lv) * CELL
    return baijia.sample(u, v, zone)


def paint_baijia(ax, it, x, y, w, h, pieces, cells, Rectangle, Polygon):
    """1:1 piece fill in 百家衣 style: tumbling blocks per zone run, panels, binding bands"""
    p = it['p']
    idx = list(range(it['a'], it['b'])) if p['kind'] == 'strip' else None
    cellrects = []                                                  # (page rect, zone, face, i)
    if p['kind'] == 'strip':
        for k, i in enumerate(idx):
            cellrects.append(((x + SEAM + k * CELL, y + SEAM, CELL, CELL), baijia.zone_of(p['faces'][i], CELL), p['faces'][i], i))
    else:
        for fc in p['faces']:
            i, j = fc[2] - p['u0'], fc[4] - p['v0']
            cellrects.append(((x + SEAM + i * CELL, y + SEAM + (it['h'] - 1 - j) * CELL, CELL, CELL), baijia.zone_of(fc, CELL), fc, None))
    # 1. block cloth: one clip per zone run (so the cubes run across the cells)
    runs = []
    for r, zone, fc, i in cellrects:
        if zone in ('face', 'back', 'base'):
            continue
        if runs and runs[-1][1] == zone and p['kind'] == 'strip' and abs(runs[-1][0][0] + runs[-1][0][2] - r[0]) < 1e-6:
            rx, ry, rw, rh = runs[-1][0]; runs[-1][0] = (rx, ry, rw + CELL, rh)
        else:
            runs.append([r, zone, fc])
    if p['kind'] == 'flat' and runs:
        runs = [[(x, y, w, h), runs[0][1], runs[0][2]]]
    for (rx, ry, rw, rh), zone, fc in runs:
        rx0 = rx - (SEAM if abs(rx - (x + SEAM)) < 1e-6 else 0); rx1 = rx + rw + (SEAM if abs(rx + rw - (x + w - SEAM)) < 1e-6 else 0)
        ry0, ry1 = y, y + h
        if p['kind'] == 'strip':
            du = it['a'] * CELL + (rx - (x + SEAM)); vtop = (p['row'] + 1) * CELL
            u0 = du - SEAM; u1 = du + rw + SEAM; v0 = vtop - CELL - SEAM; v1 = vtop + SEAM
            tf = lambda u, v: (rx + (u - du), y + SEAM + (vtop - v))
        else:
            vtop = (p['v0'] + p['h']) * CELL; du = p['u0'] * CELL
            u0 = du - SEAM; u1 = du + p['w'] * CELL + SEAM; v0 = vtop - p['h'] * CELL - SEAM; v1 = vtop + SEAM
            tf = lambda u, v: (x + SEAM + (u - du), y + SEAM + (vtop - v))
        for poly, col in baijia.cubes(u0, v0, u1, v1, zone):
            pts = baijia.clip_rect([tf(u, v) for u, v in poly], rx0, ry0, rx1, ry1)
            if pts:
                ax.add_patch(Polygon(pts, closed=True, fc=col, ec='#1d1c19', lw=0.25))
    # 2. panels and binding per cell
    for (cx, cy, cw, ch), zone, fc, i in cellrects:
        if zone == 'base':
            ax.add_patch(Rectangle((cx, cy), cw, ch, fc=baijia.PALETTE['navy'], ec='none'))
        elif zone == 'back':
            ax.add_patch(Rectangle((cx, cy), cw, ch, fc=baijia.PALETTE['black'], ec='none'))
        elif zone == 'face':
            ax.add_patch(Rectangle((cx, cy), cw, ch, fc=baijia.PALETTE['red'], ec='none'))
            k = (fc[2] - 2); fr = baijia.FRAME                       # frame on the outer edges of the 3×3 panel
            if fc[3] == 1: ax.add_patch(Rectangle((cx, cy + ch - fr), cw, fr, fc=baijia.PALETTE['black'], ec='none'))
            if fc[3] == 3: ax.add_patch(Rectangle((cx, cy), cw, fr, fc=baijia.PALETTE['black'], ec='none'))
            if k == 0: ax.add_patch(Rectangle((cx, cy), fr, ch, fc=baijia.PALETTE['black'], ec='none'))
            if k == 2: ax.add_patch(Rectangle((cx + cw - fr, cy), fr, ch, fc=baijia.PALETTE['black'], ec='none'))
        if p['kind'] == 'strip':
            top, bot = strip_binding(p, i, pieces, cells)
            if top: ax.add_patch(Rectangle((cx, cy), cw, baijia.BIND, fc=baijia.PALETTE['black'], ec='none'))
            if bot: ax.add_patch(Rectangle((cx, cy + ch - baijia.BIND), cw, baijia.BIND, fc=baijia.PALETTE['black'], ec='none'))
    if p['kind'] == 'flat':
        b = baijia.BIND
        for r in [(x + SEAM, y + SEAM, w - 2 * SEAM, b), (x + SEAM, y + h - SEAM - b, w - 2 * SEAM, b), (x + SEAM, y + SEAM, b, h - 2 * SEAM), (x + w - SEAM - b, y + SEAM, b, h - 2 * SEAM)]:
            ax.add_patch(Rectangle(r[:2], r[2], r[3], fc=baijia.PALETTE['black'], ec='none'))


# ------------------------------------------------------------------ pdf
def gingham(ax, x, y, w, h, fab, Rect):
    """draw a w×h mm patch of gingham at (x, y): light ground, two stripe directions, dark where they cross"""
    c = fab['check']
    ax.add_patch(Rect((x, y), w, h, fc=fab['light'], ec='none'))
    nx, ny = int(w // c) + 1, int(h // c) + 1
    for i in range(nx):
        for j in range(ny):
            odd_i, odd_j = i % 2 == 1, j % 2 == 1
            if not (odd_i or odd_j):
                continue
            cx, cy = x + i * c, y + j * c
            cw, ch = min(c, x + w - cx), min(c, y + h - cy)
            if cw <= 0 or ch <= 0:
                continue
            ax.add_patch(Rect((cx, cy), cw, ch, fc=fab['dark'], ec='none', alpha=1.0 if odd_i and odd_j else 0.45))


def write_pdf(cells, dims, pieces, byid, eye, out, other, design, cutouts, pads, extra):
    BAIJIA = STYLE == 'baijia'
    import matplotlib
    matplotlib.use('Agg')
    matplotlib.rcParams['font.family'] = 'sans-serif'
    matplotlib.rcParams['font.sans-serif'] = ['Noto Sans CJK SC', 'WenQuanYi Zen Hei', 'DejaVu Sans']
    matplotlib.rcParams['font.monospace'] = ['Noto Sans Mono CJK SC', 'WenQuanYi Zen Hei Mono', 'WenQuanYi Zen Hei', 'DejaVu Sans Mono']
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.patches import Rectangle, Polygon
    hexof = lambda fid: byid[fid]['hex']
    ink = lambda fid: '#1d1c19'
    W, H, D = dims
    nstrip = sum(p['kind'] == 'strip' for p in pieces)
    tally = defaultdict(lambda: [0, 0])
    for p in pieces:
        tally[p['col']][0] += 1; tally[p['col']][1] += p['n']
    with PdfPages(f'{out}/patchwork.pdf') as pdf:
        # ---- cover
        fig = plt.figure(figsize=(8.27, 11.69), facecolor='#f6f5f0')
        fig.text(0.08, 0.935, design.get('title', '拼布 Moony · 格子布版'), fontsize=24, weight='bold')
        fig.text(0.08, 0.91, design.get('subtitle', 'Patchwork Moony — the cube model, big-pixel, in gingham'), fontsize=11, color='#55524a')
        y = 0.87
        lines = [f'一个布格 = {CELL:.0f} mm' + (f'(= 方块套件 {COARSE}×{COARSE}×{COARSE} 颗)' if COARSE > 1 else '') + f',缝份 {SEAM:.0f} mm;整只约 {W * CELL / 10:.0f} 宽 × {H * CELL / 10:.0f} 高 × {D * CELL / 10:.0f} 深 cm。',
                 f'一共 {len(pieces)} 块:{nstrip} 条「围条」+ {len(pieces) - nstrip} 块「平片」,四种格子布,每块一种。',
                 '格子布:伞盖苔绿、伞沿天蓝、身体丁香紫、底座玫瑰粉 — 都是 5 mm 小方格的棉布(gingham),买现成的就行。',
                 '围条 = 身体某一层所有竖着的面连成的一圈:布在凸角处直接折过去,不用剪开;一圈缝合处只在首尾相接的地方。',
                 '平片 = 台阶的上面 / 下面。每块的四边都写着和它相缝的编号(括号里是格数),按编号对上缝。',
                 '眼睛:标 ★ 的围条在脸上,开两个眼洞(各 26 × 20 mm)装 OLED 屏;前脸红框是眼睛区。',
                 '主板:身体里放一个 3D 打印内芯(70 × 80 × 40 mm,另出模型),底部拉链,内芯可整个取出洗布套。']
        if design.get('notes'):
            lines = lines[:2] + design['notes']
        for ln in lines:
            fig.text(0.08, y, ln, fontsize=9.3, color='#33312b'); y -= 0.024
        y -= 0.015
        if BAIJIA:
            fig.text(0.08, y, '要先拼好的「百家布」(按面积,含 15% 余量)', fontsize=11, weight='bold'); y -= 0.03
            zc = defaultdict(int)
            for p in pieces:
                for fc in p['faces']:
                    zc[baijia.zone_of(fc, CELL)] += 1
            zname = {'cap': '伞盖', 'brim': '伞沿', 'body': '身体(两侧)', 'face': '脸 · 红缎一整块 + 黑滚边框', 'back': '后背 · 黑缎一整块', 'base': '底座和脚 · 藏蓝缎'}
            for zn in ('cap', 'brim', 'body', 'face', 'back', 'base'):
                a = zc[zn] * CELL * CELL / 100
                if zn in ('cap', 'brim', 'body'):
                    n, rh = baijia.yardage(a)
                    fig.text(0.08, y, f'{zname[zn]:8s} {a:5.0f} cm²  → 六角三菱约 {n:4d} 片菱形(每片 {rh:.1f} cm²,边长 {baijia.S:.0f} mm):顶 {n // 3} 浅 · 左 {n // 3} 中 · 右 {n // 3} 深', fontsize=9.3, family='monospace'); y -= 0.026
                else:
                    fig.text(0.08, y, f'{zname[zn]:8s} {a * 1.15:5.0f} cm²', fontsize=9.3, family='monospace'); y -= 0.026
            y -= 0.01
            fig.text(0.08, y, '颜色(百家衣的规矩):红辟邪 · 蓝「拦」· 绿「留」;前襟红、后背黑、底座蓝;其余高饱和缎子随意,越杂越好,每片菱形都可以是不同人给的布。', fontsize=9, color='#33312b'); y -= 0.024
            fig.text(0.08, y, '菱形模板在下一页(1:1,含缝份)。先把菱形拼成一大块布,再把这里的裁片放上去剪;黑滚边缝在台阶的棱上(裁片上黑色窄条处)。', fontsize=9, color='#33312b'); y -= 0.024
        for fid, (n, a) in (sorted(tally.items(), key=lambda kv: -kv[1][1]) if not BAIJIA else []):
            cm2 = a * CELL * CELL / 100 * 1.25
            fig.patches.append(Rectangle((0.08, y - 0.004), 0.03, 0.018, transform=fig.transFigure, fc=byid[fid]['light'], ec='#bbb'))
            for q in range(3):
                fig.patches.append(Rectangle((0.08 + q * 0.01, y - 0.004 + (q % 2) * 0.009), 0.005, 0.009, transform=fig.transFigure, fc=byid[fid]['dark'], ec='none'))
            fig.text(0.12, y, f"{byid[fid]['zh']} {byid[fid]['en']:14s} {n:3d} 块 {a:4d} 格 ≈ {cm2:.0f} cm²  (格子 {byid[fid]['check']} mm,纱色 {byid[fid]['dark']})",
                     fontsize=9.5, family='monospace'); y -= 0.028
        y -= 0.015
        fig.text(0.08, y, '缝法', fontsize=11, weight='bold'); y -= 0.028
        steps = (design.get('steps') or []) + ['1. 剪好所有布片,正面用水消笔写上编号;围条太长的分成了 a / b / c 段,先把同一条的几段接成一圈。',
                 '2. 从最下面一层开始:围条首尾相接缝成一圈,再把这一层的平片(台阶面)按编号缝到围条的上边或下边。',
                 '3. 一层一层往上缝,每条围条的上边对着上一层围条的下边或台阶平片;凸角处把布折过去,凹角剪一刀牙口。',
                 '4. 顶上最后一块平片留一边不缝,翻面;铜箔先缝在对应布片内侧;装内芯、喇叭、电池、加重片;封口缝上拉链。',
                 '5. 眼洞:OLED 屏贴在内芯支架上,眼洞内缘锁边,外面盖薄透明片。']
        for ln in steps:
            fig.text(0.08, y, ln, fontsize=9.3, color='#33312b'); y -= 0.024
        fig.text(0.08, 0.06, design.get('pads_note', '12 个触摸点的铜箔位置沿用现在的:头顶 · 伞盖左右 · 脸颊左右 · 额头 · 侧身左右 · 后背 · 底 · 鼻尖 · 后脑勺。'), fontsize=9, color='#55524a')
        pdf.savefig(fig, facecolor='#f6f5f0'); plt.close(fig)
        face_piece = {}
        for p in pieces:
            for fc in p['faces']:
                face_piece[tuple(fc)] = p
        if BAIJIA:
            fig = plt.figure(figsize=(8.27, 11.69), facecolor='#ffffff')
            ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, A4[0]); ax.set_ylim(A4[1], 0); ax.axis('off')
            ax.text(MARGIN, MARGIN + 2, '六角三菱 · 菱形模板 1:1(A4 竖向,不要缩放)与拼法', fontsize=11, weight='bold', va='top')
            Sx = baijia.S; hh = Sx * np.sqrt(3) / 2
            def rh(cx, cy, ang, scale=1.0, **kw):
                pts = [(0, 0), (Sx, 0), (Sx + Sx * np.cos(np.radians(60)), Sx * np.sin(np.radians(60))), (Sx * np.cos(np.radians(60)), Sx * np.sin(np.radians(60)))]
                a = np.radians(ang); R_ = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
                P = (np.array(pts) - np.array([Sx * 0.75, hh / 2])) * scale @ R_.T + np.array([cx, cy])
                ax.add_patch(Polygon(P, closed=True, **kw))
            rh(60, 60, 0, fc='#fff', ec='#1d1c19', lw=1.0); rh(60, 60, 0, scale=(Sx + 2 * SEAM) / Sx, fc='none', ec='#1d1c19', lw=0.8, ls=(0, (3, 2)))
            ax.text(60, 60, f'菱形 60°\n边 {Sx:.0f} mm\n虚线 = 含 {SEAM:.0f} mm 缝份', ha='center', va='center', fontsize=7)
            # a sample of pieced cloth, 1:1
            ax.add_patch(Rectangle((MARGIN, 100), A4[0] - 2 * MARGIN, 120, fc='none', ec='#1d1c19', lw=0.8))
            for poly, col in baijia.cubes(0, 0, A4[0] - 2 * MARGIN, 120, 'body'):
                pts = baijia.clip_rect([(MARGIN + u, 220 - v) for u, v in poly], MARGIN, 100, A4[0] - MARGIN, 220)
                if pts:
                    ax.add_patch(Polygon(pts, closed=True, fc=col, ec='#1d1c19', lw=0.3))
            ax.text(MARGIN, 226, '拼好的样子(1:1):每个「方块」= 顶一片浅色 + 左一片中色 + 右一片深色,三片都是不同的布。', fontsize=7.5, va='top')
            how = ['1. 用卡纸照模板剪菱形纸衬(不含缝份),布照虚线剪,布包着纸衬疏缝一圈 —— 英式纸衬拼法,手缝最稳;机缝的话按实线留 7 mm 缝份,Y 形接缝处停针。',
                   '2. 三片一组先拼成一个方块(先左右两片缝成 V,再压上顶片),再把方块一列一列接起来;按面积把三块布(伞盖、伞沿、身体)分别拼够。',
                   '3. 拼好的布熨平、背面烫轻薄粘衬(布片多、缝份多,衬一下才好剪);然后把裁片页上的围条 / 平片放上去描线剪。',
                   '4. 台阶的棱(裁片上黑色窄条)夹一条 10 mm 的黑色斜裁滚边一起缝;脸是整块红缎,四周黑框 8 mm,眼洞、鼻孔锁边;后背整块黑缎;底座、脚用藏蓝缎。',
                   '5. 其余和格子布版一样:围条首尾接成圈,一层层往上,顶上留口翻面,装内芯,底部拉链封口。']
            yy = 240
            for ln in how:
                ax.text(MARGIN, yy, ln, fontsize=7.6, va='top', wrap=True); yy += 9
            pdf.savefig(fig); plt.close(fig)
        if extra:
            extra(pdf, plt, Rectangle, dict(cells=cells, dims=dims, pieces=pieces, byid=byid, face_piece=face_piece, cell=CELL, gingham=gingham, style=STYLE))

        # ---- six views with piece ids
        fig, axes = plt.subplots(2, 3, figsize=(11.69, 8.27), facecolor='#f6f5f0')
        for ax, (axis, sign) in zip(axes.flat, [(2, -1), (0, 1), (2, 1), (0, -1), (1, 1), (1, -1)]):
            ax.set_facecolor('#f6f5f0'); ax.set_aspect('equal'); ax.axis('off')
            ua, va = UV[axis]
            flip = (axis == 0 and sign == -1) or (axis == 2 and sign == 1) or (axis == 1 and sign == -1)
            fs = [(fc, p) for fc, p in face_piece.items() if fc[0] == axis and fc[1] == sign]
            fs.sort(key=lambda t: -t[0][2 + axis] * sign)                 # far first, near overdraws
            nearest = {}
            for fc, p in fs:
                u, v = fc[2 + ua], fc[2 + va]
                nearest[(u, v)] = (fc, p)
            drawn = set()
            for (u, v), (fc, p) in nearest.items():
                uu = -(u + 1) if flip else u
                col = p['cols'][p['faces'].index(fc)] if p['kind'] == 'strip' else p['cells'][v - p['v0']][u - p['u0']]
                if BAIJIA:
                    zc = {'face': '#d9736f', 'back': '#3a3936', 'base': '#5a6b9c', 'cap': '#bfe0c8', 'brim': '#f3dfa6', 'body': '#f0c3cf'}[baijia.zone_of(fc, CELL)]
                    ax.add_patch(Rectangle((uu, v), 1, 1, fc=zc, ec='#1d1c19', lw=0.4))
                else:
                    ax.add_patch(Rectangle((uu, v), 1, 1, fc=byid[col]['light'], ec='#1d1c19', lw=0.4))
                    for qi in range(3):
                        for qj in range(3):
                            if qi % 2 == 1 or qj % 2 == 1:
                                ax.add_patch(Rectangle((uu + qi / 3, v + qj / 3), 1 / 3, 1 / 3, fc=byid[col]['dark'], ec='none', alpha=1 if qi % 2 == 1 and qj % 2 == 1 else 0.45))
            # one label per piece at the centre of its visible cells
            lab = defaultdict(list)
            for (u, v), (fc, p) in nearest.items():
                lab[p['id']].append((-(u + 1) + 0.5 if flip else u + 0.5, v + 0.5, p))
            for pid, pts in lab.items():
                p = pts[0][2]; cx = np.mean([t[0] for t in pts]); cy = np.mean([t[1] for t in pts])
                ax.text(cx, cy, f"{pid}{'★' if p.get('eye') else ''}", ha='center', va='center', fontsize=7, weight='bold',
                        color=ink(p['col']), bbox=dict(boxstyle='round,pad=0.15', fc='white', ec='none', alpha=0.55))
            if axis == 2 and sign == -1 and eye:
                ax.add_patch(Rectangle((eye['x0'], eye['y0']), eye['x1'] - eye['x0'] + 1, eye['y1'] - eye['y0'] + 1, fc='none', ec='#c0342e', lw=1.4, ls='--'))
            span_u = dims[ua]; span_v = dims[va]
            ax.set_xlim((-span_u - 1) if flip else -1, 1 if flip else span_u + 1); ax.set_ylim(-1, span_v + 1)
            ax.set_title(NAME[(axis, sign)] + ' · 这一面上的布片编号', fontsize=10)
        fig.suptitle('六个方向(红虚线 = 眼睛区,★ = 开眼洞的布片;一个编号 = 一块布,围条会绕过转角)' + (' · 底色 = 用哪块布:绿伞盖 黄伞沿 粉身体 红脸 黑背 蓝底' if BAIJIA else ''), fontsize=12)
        pdf.savefig(fig, facecolor='#f6f5f0'); plt.close(fig)

        # ---- pieces to scale (strips chunked to the page width)
        items = []
        for p in pieces:
            if p['kind'] == 'strip':
                n = p['n']; chunks = [(i, min(n, i + MAX_CHUNK)) for i in range(0, n, MAX_CHUNK)]
                for ci, (a, b) in enumerate(chunks):
                    items.append({'p': p, 'a': a, 'b': b, 'w': b - a, 'h': 1, 'tag': chr(97 + ci) if len(chunks) > 1 else '',
                                  'cols': [[p['cols'][i] for i in range(a, b)]], 'nchunks': len(chunks), 'ci': ci})
            else:
                items.append({'p': p, 'a': 0, 'b': p['w'], 'w': p['w'], 'h': p['h'], 'tag': '', 'cols': p['cells'], 'nchunks': 1, 'ci': 0})
        items.sort(key=lambda t: (t['p']['kind'] != 'strip', t['p']['col'], -t['h'], -t['w'], t['p']['id'], t['ci']))
        pages, page, x, y, rowh = [], [], MARGIN, MARGIN + 9, 0
        for it in items:
            w, h = it['w'] * CELL + 2 * SEAM, it['h'] * CELL + 2 * SEAM
            if x + w > PAGE[0] - MARGIN:
                x = MARGIN; y += rowh + 5; rowh = 0
            if y + h > PAGE[1] - MARGIN - 8:
                pages.append(page); page = []; x = MARGIN; y = MARGIN + 9; rowh = 0
            page.append((it, x, y, w, h)); x += w + 5; rowh = max(rowh, h)
        if page:
            pages.append(page)
        for pi, pg in enumerate(pages):
            fig = plt.figure(figsize=(PAGE[0] / 25.4, PAGE[1] / 25.4), facecolor='#ffffff')
            ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, PAGE[0]); ax.set_ylim(PAGE[1], 0); ax.axis('off')
            ax.text(MARGIN, MARGIN + 2, f'{design.get("short", "拼布 Moony")} · 裁片 {pi + 1}/{len(pages)} · 1:1 打印 A4 横向,不要缩放 · 一格 {CELL:.0f} mm · 缝份 {SEAM:.0f} mm · 实线剪 · 虚线缝 · 边上的数字 = 相缝的布片(括号 = 格数)',
                    fontsize=7, color='#55524a', va='top')
            ax.plot([MARGIN, MARGIN + 50], [PAGE[1] - 5, PAGE[1] - 5], color='#1d1c19', lw=1); ax.text(MARGIN + 52, PAGE[1] - 4.3, '50 mm 校准', fontsize=7, va='center')
            for it, x, y, w, h in pg:
                p = it['p']; fid = p['col']
                if BAIJIA:
                    paint_baijia(ax, it, x, y, w, h, pieces, cells, Rectangle, Polygon)
                else:
                    gingham(ax, x, y, w, h, byid[fid], Rectangle)
                ax.add_patch(Rectangle((x, y), w, h, fc='none', ec='#1d1c19', lw=0.9))
                if False:
                    for j, row in enumerate(it['cols']):
                        for i, cid in enumerate(row):
                            cx0 = x + SEAM + i * CELL; cy0 = y + SEAM + (it['h'] - 1 - j) * CELL
                            bx0 = cx0 - (SEAM if i == 0 else 0); bx1 = cx0 + CELL + (SEAM if i == it['w'] - 1 else 0)
                            by0 = cy0 - (SEAM if j == it['h'] - 1 else 0); by1 = cy0 + CELL + (SEAM if j == 0 else 0)
                            ax.add_patch(Rectangle((bx0, by0), bx1 - bx0, by1 - by0, fc=hexof(cid), ec='none'))
                    ax.add_patch(Rectangle((x, y), w, h, fc='none', ec='#1d1c19', lw=0.9))
                ax.add_patch(Rectangle((x + SEAM, y + SEAM), w - 2 * SEAM, h - 2 * SEAM, fc='none', ec=ink(fid), lw=0.6, ls=(0, (3, 2))))
                for i in range(1, it['w']):
                    ax.plot([x + SEAM + i * CELL] * 2, [y + SEAM, y + h - SEAM], color=ink(fid), lw=0.35, alpha=0.4)
                for j in range(1, it['h']):
                    ax.plot([x + SEAM, x + w - SEAM], [y + SEAM + j * CELL] * 2, color=ink(fid), lw=0.35, alpha=0.4)
                title = f"#{p['id']}{it['tag']}{'★' if p.get('eye') else ''}"
                zname = {'face': '脸(红缎+黑框)', 'back': '后背(黑)', 'base': '底座(藏蓝)', 'cap': '伞盖 百家布', 'brim': '伞沿 百家布', 'body': '身体 百家布'}
                zones = sorted({zname[baijia.zone_of(fc, CELL)] for fc in (p['faces'][it['a']:it['b']] if p['kind'] == 'strip' else p['faces'])}) if BAIJIA else [byid[fid]['zh']]
                sub = f"{' + '.join(zones)} · {'围条 第' + str(p['row'] + 1) + '层' if p['kind'] == 'strip' else NAME[(1, p['sign'])].split()[0] + '平片'} · {it['w']}×{it['h']} 格"
                ax.text(x + w / 2, y + h / 2 - (3 if min(w, h) > 30 else 0), title, ha='center', va='center', fontsize=12 if min(w, h) > 30 else 8, weight='bold', color=ink(fid),
                        bbox=dict(boxstyle='round,pad=0.25', fc='white', ec='none', alpha=0.75))
                if min(w, h) > 30:
                    ax.text(x + w / 2, y + h / 2 + 5, sub, ha='center', va='center', fontsize=6.5, color=ink(fid))
                # neighbour labels: strips → top/bottom are neighbours per unit edge within this chunk; ends → chunk joins
                nb = p['nb']
                def runs_text(side, a=None, b=None):
                    rs = nb[side]
                    if a is not None:
                        rs = [[o, max(s, a) - a, min(e, b - 1) - a] for o, s, e in rs if e >= a and s < b]
                    return ' · '.join(f"{o if o else '?'}" + (f"({e - s + 1})" if e > s else '') for o, s, e in rs)
                if p['kind'] == 'strip':
                    top, bot = runs_text('top', it['a'], it['b']), runs_text('bottom', it['a'], it['b'])
                    left = f"接 #{p['id']}{chr(96 + it['ci'])}" if it['ci'] > 0 else runs_text('left').replace(str(p['id']), f"自己(#{p['id']}{'' if it['nchunks'] == 1 else chr(96 + it['nchunks'])})")
                    right = f"接 #{p['id']}{chr(98 + it['ci'])}" if it['ci'] < it['nchunks'] - 1 else runs_text('right').replace(str(p['id']), f"自己(#{p['id']}{'' if it['nchunks'] == 1 else 'a'})")
                else:
                    top, bot, left, right = runs_text('top'), runs_text('bottom'), runs_text('left'), runs_text('right')
                # cut-outs (eye windows, nose button) live on the front faces of a strip; the strip starts at its
                # leftmost front face, so a cut-out's position along the strip is its x on the face elevation
                if p['kind'] == 'strip':
                    fronts = [(i, fc) for i, fc in enumerate(p['faces']) if fc[0] == 2 and fc[1] == -1]
                    for co in cutouts:
                        if int(co['y'] // CELL) != p['row'] or not fronts:
                            continue
                        i0, f0 = fronts[0]
                        u = i0 * CELL + (co['x'] - f0[2] * CELL)
                        if not (it['a'] * CELL <= u < it['b'] * CELL):
                            continue
                        cx = x + SEAM + u - it['a'] * CELL; cy = y + SEAM + ((p['row'] + 1) * CELL - co['y'])
                        if co['shape'] == 'circle':
                            ax.add_patch(plt.Circle((cx, cy), co['w'] / 2, fc='white', ec='#c0342e', lw=0.9))
                        else:
                            ax.add_patch(Rectangle((cx - co['w'] / 2, cy - co['h'] / 2), co['w'], co['h'], fc='white', ec='#c0342e', lw=0.9))
                        ax.text(cx, cy, co['label'], ha='center', va='center', fontsize=5, color='#c0342e')
                for pad in pads:
                    fc = tuple(pad['face'])
                    if fc not in [tuple(f) for f in p['faces']]:
                        continue
                    if p['kind'] == 'strip':
                        i = [tuple(f) for f in p['faces']].index(fc)
                        if not (it['a'] <= i < it['b']):
                            continue
                        cx = x + SEAM + (i - it['a'] + 0.5) * CELL; cy = y + SEAM + 0.5 * CELL
                    else:
                        i, j = fc[2] - p['u0'], fc[4] - p['v0']
                        cx = x + SEAM + (i + 0.5) * CELL; cy = y + SEAM + (it['h'] - 1 - j + 0.5) * CELL
                    cy += pad.get('dy', 0)
                    ax.add_patch(Rectangle((cx - 7, cy - 4), 14, 8, fc='#f4c542', ec='#1d1c19', lw=0.5, alpha=0.9))
                    ax.text(cx, cy, pad['id'], ha='center', va='center', fontsize=5.5, weight='bold', color='#1d1c19')
                ax.text(x + w / 2, y + 1.1, top, ha='center', va='top', fontsize=5.6, color=ink(fid))
                ax.text(x + w / 2, y + h - 1.1, bot, ha='center', va='bottom', fontsize=5.6, color=ink(fid))
                ax.text(x + 1.1, y + h / 2, left, ha='left', va='center', fontsize=5.6, color=ink(fid), rotation=90)
                ax.text(x + w - 1.1, y + h / 2, right, ha='right', va='center', fontsize=5.6, color=ink(fid), rotation=90)
            pdf.savefig(fig); plt.close(fig)


def preview(cells, byid, out, views=None, cutouts=(), eye=None, pieces=None):
    try:
        import trimesh
        from trimesh.creation import box
        from trimesh.transformations import translation_matrix as TM
        from station_gen import render
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except Exception as e:                                           # noqa: BLE001
        print('preview skipped:', e); return
    # every exposed face as a 7×7 gingham of small quads (3 tones), so the preview shows the checks
    faces = exposed(cells)
    BAIJIA = STYLE == 'baijia' and pieces is not None
    N = 16 if BAIJIA else 7
    face_piece = {}
    if BAIJIA:
        for p in pieces:
            for k, fc in enumerate(p['faces']):
                face_piece[tuple(fc)] = (p, k)
    tri = {}                                                       # (fabric, tone) → (verts, faces)
    def add(key, quad, outward=None):
        if outward is not None and np.dot(np.cross(np.array(quad[1]) - np.array(quad[0]), np.array(quad[2]) - np.array(quad[0])), outward) < 0:
            quad = quad[::-1]
        v, f = tri.setdefault(key, ([], []))
        b = len(v); v.extend(quad); f.append([b, b + 1, b + 2]); f.append([b, b + 2, b + 3])
    for (axis, sign, x, y, z), fid in faces.items():
        c = face_corners(axis, sign, x, y, z)
        o = np.array(c[0], float); du = (np.array(c[1], float) - o) / N; dv = (np.array(c[3], float) - o) / N
        for i in range(N):
            for j in range(N):
                tone = 'dark' if (i % 2 and j % 2) else 'mid' if (i % 2 or j % 2) else 'light'
                if BAIJIA:
                    p, k = face_piece[(axis, sign, x, y, z)]
                    fid, tone = cloth_at((axis, sign, x, y, z), p, k, (i + 0.5) / N, (j + 0.5) / N, pieces, cells), 'x'
                q = [o + i * du + j * dv, o + (i + 1) * du + j * dv, o + (i + 1) * du + (j + 1) * dv, o + i * du + (j + 1) * dv]
                q = [np.array([p[0], p[2], p[1]]) for p in q]     # renderer frame: (x, depth, up)
                nrm = np.zeros(3); nrm[(0, 2, 1)[axis]] = sign     # the face's outward normal, renderer frame
                if np.dot(np.cross(q[1] - q[0], q[2] - q[0]), nrm) < 0:
                    q = q[::-1]                                   # the renderer culls by normal
                add((fid, tone), q)
    # eye windows / nose button on the face plane, so the preview shows where the face is
    face_z = eye['z'] if eye else 0
    for co in cutouts:
        cx, cy, w, h = co['x'] / CELL, co['y'] / CELL, co['w'] / CELL, co['h'] / CELL
        zf = face_z - 0.03
        if co['shape'] == 'circle':
            pts = [(cx + w / 2 * np.cos(t), cy + h / 2 * np.sin(t)) for t in np.linspace(0, 2 * np.pi, 13)[:-1]]
            for i in range(len(pts)):
                a, b = pts[i], pts[(i + 1) % len(pts)]
                add(('_nose', 'x'), [np.array([cx, zf, cy]), np.array([b[0], zf, b[1]]), np.array([a[0], zf, a[1]]), np.array([cx, zf, cy])], (0, -1, 0))
        else:
            add(('_eye', 'x'), [np.array([cx - w / 2, zf, cy - h / 2]), np.array([cx - w / 2, zf, cy + h / 2]), np.array([cx + w / 2, zf, cy + h / 2]), np.array([cx + w / 2, zf, cy - h / 2])], (0, -1, 0))
            pw, ph = w * 0.28, h * 0.42                                   # a lit pixel-pupil
            add(('_pupil', 'x'), [np.array([cx - pw / 2, zf - 0.01, cy - ph / 2]), np.array([cx - pw / 2, zf - 0.01, cy + ph / 2]), np.array([cx + pw / 2, zf - 0.01, cy + ph / 2]), np.array([cx + pw / 2, zf - 0.01, cy - ph / 2])], (0, -1, 0))
    meshes = []
    for (fid, tone), (v, f) in tri.items():
        if fid.startswith('_'):
            m = trimesh.Trimesh(vertices=np.array(v), faces=np.array(f), process=False)
            meshes.append((m, matplotlib.colors.to_rgb({'_eye': '#171a26', '_pupil': '#7fe3ff', '_nose': '#55524a'}[fid]), 1.0)); continue
        m = trimesh.Trimesh(vertices=np.array(v), faces=np.array(f), process=False)
        col = fid if tone == 'x' else (byid[fid][tone] if tone != 'mid' else byid[fid]['mid'])
        meshes.append((m, matplotlib.colors.to_rgb(col), 1.0))
    views = views or [('从前面(脸)看', 205, 18), ('从后面看', 35, 22)]
    fig, ax = plt.subplots(1, len(views), figsize=(6 * len(views), 6), facecolor='#f6f5f0')
    for a, (name, az, el) in zip(np.atleast_1d(ax), views):
        a.imshow(render(meshes, az, el)); a.axis('off'); a.set_title(name, fontsize=11)
    fig.savefig(f'{out}/preview.png', dpi=110, facecolor='#f6f5f0', bbox_inches='tight'); plt.close(fig)


if __name__ == '__main__':
    configure(*(sys.argv[3:8] + ['35', '7', 'blocks', '2', 'gingham'][len(sys.argv) - 3:]))
    main(sys.argv[1], sys.argv[2], os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'design', 'moony_v2.filmap.json'))
