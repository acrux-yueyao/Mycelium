#!/usr/bin/env python3
"""
Pixel Moony — a mosaic plush drawn by hand on a coarse grid, sized around the main board.

Not the 492-cube kit model coarsened (that comes out lumpy): the shape is redrawn cell by cell so every
layer is a clean, symmetric block — mushroom cap, wide brim, square body, a base with two feet — and the
body cavity is sized for the electronics core. One cell = CELL mm of gingham; the pieces are then cut by
the patchwork pipeline (one wrap-around strip per row + flat step pieces, every side labelled).

Layers are ASCII art, front row first (z = 0 is the face), x left→right. Legend: . empty  r rose
l lilac  s sky  m moss.

Usage: python3 hardware/plush/pixel_moony.py <out_dir>
Writes pixel.vox.json · patchwork.pdf · patchwork.json · preview.png
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import patchwork                                                  # noqa: E402
from kit_cubes import load_filaments                              # noqa: E402

CELL, SEAM = 32.0, 7.0
BOARD = (56, 68, 10)                                               # main board w × h × thickness, mm
CORE = (74, 86, 40)                                                # printed inner core around it (OLEDs, speaker, battery)
EYE_W, EYE_H, EYE_GAP = 26, 20, 40                                 # OLED windows and their centre spacing
NOSE_D = 12                                                        # ToF window at the nose

LAYERS = [                                                         # y = 0 is the bottom
    ['.......', '..r.r..', '..rrr..', '..rrr..', '..rrr..', '.......'],        # 0 base + two feet
    ['.......', '.......', '..lll..', '..lll..', '..lll..', '.......'],        # 1 body · nose row
    ['.......', '.......', '..lll..', '..lll..', '..lll..', '.......'],        # 2 body · eye row
    ['.......', '.......', '..lll..', '..lll..', '..lll..', '.......'],        # 3 body · forehead
    ['.sssss.', 'sssssss', 'sssssss', 'sssssss', 'sssssss', '.sssss.'],        # 4 brim
    ['..mmm..', '.mmmmm.', '.mmmmm.', '.mmmmm.', '.mmmmm.', '..mmm..'],        # 5 cap
    ['.......', '..mmm..', '..mmm..', '..mmm..', '..mmm..', '.......'],        # 6 cap top
    ['.......', '.......', '...m...', '...m...', '.......', '.......'],        # 7 tuft
]
KIT = {'r': 'rouge-snow', 'l': 'lavender', 's': 'serene', 'm': 'deep-green'}  # kit colour → patchwork maps it to a gingham
FACE_X0, FACE_X1, FACE_Z = 2, 4, 2                                 # the body's front faces (cells) and their plane
EYE_ROW, NOSE_ROW = 2, 1                                           # eyes a full row below the brim, so the brim never shades them


def voxels():
    hexof = {f['id']: f['hex'] for f in load_filaments()}
    vox = []
    for y, rows in enumerate(LAYERS):
        for z, row in enumerate(rows):
            for x, ch in enumerate(row):
                if ch != '.':
                    vox.append([x, y, z, hexof[KIT[ch]]])
    return vox


def features():
    """eye windows, nose button and the 12 touch pads, in mm on the face elevation / as cell faces"""
    cx = (FACE_X0 + FACE_X1 + 1) / 2 * CELL                        # face centre line
    ey = (EYE_ROW + 0.5) * CELL
    ny = (NOSE_ROW + 0.62) * CELL
    cutouts = [{'shape': 'rect', 'x': cx - EYE_GAP / 2, 'y': ey, 'w': EYE_W, 'h': EYE_H, 'label': '左眼'},
               {'shape': 'rect', 'x': cx + EYE_GAP / 2, 'y': ey, 'w': EYE_W, 'h': EYE_H, 'label': '右眼'},
               {'shape': 'circle', 'x': cx, 'y': ny, 'w': NOSE_D, 'h': NOSE_D, 'label': 'ToF'}]
    pads = [{'id': 'E0', 'zh': '头顶', 'face': (1, 1, 3, 6, 1)},
            {'id': 'E1', 'zh': '伞盖左', 'face': (0, -1, 1, 5, 2)},
            {'id': 'E2', 'zh': '伞盖右', 'face': (0, 1, 5, 5, 2)},
            {'id': 'E3', 'zh': '左脸颊', 'face': (2, -1, 2, 1, 2)},
            {'id': 'E4', 'zh': '右脸颊', 'face': (2, -1, 4, 1, 2)},
            {'id': 'E5', 'zh': '额头', 'face': (2, -1, 3, 3, 2)},
            {'id': 'E6', 'zh': '左侧身', 'face': (0, -1, 2, 2, 3)},
            {'id': 'E7', 'zh': '右侧身', 'face': (0, 1, 4, 2, 3)},
            {'id': 'E8', 'zh': '后背', 'face': (2, 1, 3, 2, 4)},
            {'id': 'E9', 'zh': '底', 'face': (1, -1, 3, 0, 3)},
            {'id': 'E10', 'zh': '鼻尖', 'face': (2, -1, 3, 1, 2), 'dy': 9},
            {'id': 'E11', 'zh': '后脑勺', 'face': (2, 1, 3, 5, 5)}]
    return cutouts, pads, cx, ey, ny


def core_box():
    """where the core sits: eyes centred on the eye row; the core then rests on the base layer"""
    cx = (FACE_X0 + FACE_X1 + 1) / 2 * CELL
    top = (EYE_ROW + 0.5) * CELL + 40                              # eye centres are 40 mm below the core top
    return {'x0': cx - CORE[0] / 2, 'x1': cx + CORE[0] / 2, 'y0': top - CORE[1], 'y1': top,
            'z0': FACE_Z * CELL, 'z1': FACE_Z * CELL + CORE[2]}


def assembly_page(pdf, plt, Rectangle, ctx):
    """front + side elevations with the core, eye/nose windows and the pad → piece map"""
    cells, dims, byid, fp, gingham = ctx['cells'], ctx['dims'], ctx['byid'], ctx['face_piece'], ctx['gingham']
    cutouts, pads, cx, ey, ny = features()
    core = core_box()
    W, H, D = dims
    fig = plt.figure(figsize=(11.69, 8.27), facecolor='#f6f5f0')
    fig.text(0.05, 0.94, '装配图 · 内芯在哪、眼洞鼻洞在哪、12 片铜箔缝在哪块布上', fontsize=14, weight='bold')
    for k, (title, ua, flip) in enumerate([('正面(从脸看)', 0, False), ('侧面(从左看)', 2, True)]):
        ax = fig.add_axes([0.05 + k * 0.33, 0.12, 0.3, 0.76]); ax.set_aspect('equal'); ax.axis('off')
        # silhouette: nearest exposed cell per (u, y)
        seen = {}
        for (x, y, z), col in sorted(cells.items(), key=lambda kv: kv[0][2] if ua == 0 else kv[0][0]):
            u = x if ua == 0 else z
            seen.setdefault((u, y), col)
        tint = {'face': '#d9736f', 'back': '#3a3936', 'base': '#5a6b9c', 'cap': '#bfe0c8', 'brim': '#f3dfa6', 'body': '#f0c3cf'}
        for (u, y), col in seen.items():
            uu = (dims[ua] - 1 - u) if flip else u
            if ctx.get('style') == 'baijia':
                zn = 'face' if (ua == 0 and 1 <= y <= 3 and not flip) else {0: 'base', 4: 'brim'}.get(y, 'body' if y < 4 else 'cap')
                ax.add_patch(Rectangle((uu * CELL, y * CELL), CELL, CELL, fc=tint[zn], ec='none'))
            else:
                gingham(ax, uu * CELL, y * CELL, CELL, CELL, byid[col], Rectangle)
            ax.add_patch(Rectangle((uu * CELL, y * CELL), CELL, CELL, fc='none', ec='#1d1c19', lw=0.5))
        if ua == 0:
            ax.add_patch(Rectangle((core['x0'], core['y0']), CORE[0], CORE[1], fc='white', ec='#c0342e', lw=1.2, alpha=0.85))
            bx = cx - BOARD[0] / 2; by = core['y1'] - 6 - BOARD[1]
            ax.add_patch(Rectangle((bx, by), BOARD[0], BOARD[1], fc='#e9f0e9', ec='#3d8a6a', lw=1, ls='--'))
            ax.text(cx, by + 6, f'主板 {BOARD[0]}×{BOARD[1]}', ha='center', fontsize=7, color='#3d8a6a')
            for co in cutouts:
                if co['shape'] == 'circle':
                    ax.add_patch(plt.Circle((co['x'], co['y']), co['w'] / 2, fc='#fff3f3', ec='#c0342e', lw=1))
                else:
                    ax.add_patch(Rectangle((co['x'] - co['w'] / 2, co['y'] - co['h'] / 2), co['w'], co['h'], fc='#fff3f3', ec='#c0342e', lw=1))
            ax.text(cx, core['y0'] + 8, f'内芯 {CORE[0]}×{CORE[1]}×{CORE[2]}', ha='center', fontsize=7.5, color='#c0342e')
            ax.annotate('', (core['x0'], -12), (core['x1'], -12), arrowprops=dict(arrowstyle='<->', lw=0.7))
            ax.text(cx, -22, f'身体内腔 {3 * CELL:.0f} 宽,内芯 {CORE[0]} 宽 → 每边 {(3 * CELL - CORE[0]) / 2:.0f} mm 填棉', ha='center', fontsize=7)
        else:
            zz0 = (D - 1 - FACE_Z) * CELL + CELL - CORE[2] if flip else core['z0']
            ax.add_patch(Rectangle((zz0, core['y0']), CORE[2], CORE[1], fc='white', ec='#c0342e', lw=1.2, alpha=0.85))
            ax.text(zz0 + CORE[2] / 2, core['y0'] + CORE[1] / 2, '内芯\n(贴着脸)', ha='center', va='center', fontsize=7.5, color='#c0342e')
            ax.text((D - FACE_Z) * CELL + 4 if flip else FACE_Z * CELL - 4, ey, '脸 →' if flip else '← 脸', fontsize=8, ha='left' if flip else 'right', va='center')
        ax.set_xlim(-10, dims[ua] * CELL + 10); ax.set_ylim(-30, H * CELL + 10)
        ax.set_title(title, fontsize=10)
    # pad table
    ax = fig.add_axes([0.70, 0.12, 0.28, 0.76]); ax.axis('off'); ax.set_xlim(0, 1); ax.set_ylim(0, 1)
    ax.text(0, 0.98, '铜箔触摸片(缝在布片内侧)', fontsize=10, weight='bold', va='top')
    yy = 0.92
    for pad in pads:
        p = fp.get(tuple(pad['face']))
        ax.add_patch(Rectangle((0, yy - 0.012), 0.11, 0.03, fc='#f4c542', ec='#1d1c19', lw=0.5))
        ax.text(0.055, yy + 0.003, pad['id'], ha='center', va='center', fontsize=7.5, weight='bold')
        ax.text(0.14, yy + 0.003, f"{pad['zh']:5s} → 布片 #{p['id'] if p else '?'}{'★' if p and p.get('eye') else ''}", va='center', fontsize=8.5)
        yy -= 0.05
    ax.text(0, yy - 0.02, '裁片图上黄色小标签就是铜箔位置。\n铜箔约 25×25 mm,引线沿布片内侧\n走到内芯的 12 个触摸焊盘。', fontsize=8, va='top', color='#33312b')
    ax.text(0, 0.1, f'眼洞 {EYE_W}×{EYE_H} mm ×2,中心距 {EYE_GAP};\n鼻孔 ⌀{NOSE_D}(ToF 测距窗,盖透明片);\n底片上开 80 mm 拉链,内芯整个可取出。', fontsize=8, va='top', color='#33312b')
    pdf.savefig(fig, facecolor='#f6f5f0'); plt.close(fig)


def main(out, style='baijia'):
    os.makedirs(out, exist_ok=True)
    cutouts, pads, *_ = features()
    dims = [len(LAYERS[0][0]), len(LAYERS), len(LAYERS[0])]
    design = {
        'title': '像素 Moony · 格子布版' if style == 'gingham' else '百家衣 Moony',
        'short': '像素 Moony' if style == 'gingham' else '百家衣 Moony',
        'subtitle': 'Pixel Moony — a mosaic plush drawn on a coarse grid, sized around the board',
        'notes': ['外形是重新画的:伞盖 · 伞沿 · 方身体 · 带两只脚的底座,每一层都是整齐的方块,不是方块套件直接缩的。',
                  f'身体内腔 {3 * CELL:.0f} × {3 * CELL:.0f} mm,内芯 {CORE[0]} × {CORE[1]} × {CORE[2]} 装主板 {BOARD[0]} × {BOARD[1]};眼睛在第 {EYE_ROW + 1} 层正面,鼻子(ToF)在第 {NOSE_ROW + 1} 层。',
                  '围条 = 身体某一层所有竖着的面连成的一圈:布在凸角处直接折过去,不用剪开;一圈缝合处只在首尾相接的地方。',
                  '平片 = 台阶的上面 / 下面。每块的四边都写着和它相缝的编号(括号里是格数),按编号对上缝。',
                  '标 ★ 的围条是脸:裁片上红框 = 眼洞(26 × 20 mm ×2)和鼻孔(⌀12),黄标签 = 铜箔位置;装配图在下一页。',
                  '格子布:伞盖苔绿、伞沿天蓝、身体丁香紫、底座和脚玫瑰粉 — 5 mm 小方格棉布(gingham),买现成的就行。'],
        'pads_note': '12 片铜箔:头顶 · 伞盖左右 · 脸颊左右 · 额头 · 侧身左右 · 后背 · 底 · 鼻尖 · 后脑勺 — 位置和布片编号见装配图。',
        'views': [('从前面(脸)看', 205, 16), ('斜前方', 235, 20), ('从后面看', 40, 22)],
    }
    if style == 'baijia':
        design['subtitle'] = 'Baijiayi Moony — the pixel silhouette, dressed in a hundred families\' cloth'
        design['notes'] = ['外轮廓还是像素 Moony(伞盖 · 伞沿 · 方身体 · 带脚的底座);布面不再一格一块,而是先拼好一大块「百家布」再剪裁片,拼法照民国百家衣的六角三菱。',
                           f'身体内腔 {3 * CELL:.0f} × {3 * CELL:.0f} mm,内芯 {CORE[0]} × {CORE[1]} × {CORE[2]} 装主板 {BOARD[0]} × {BOARD[1]};眼睛在第 {EYE_ROW + 1} 层正面的红缎脸板上,鼻子(ToF)在第 {NOSE_ROW + 1} 层。',
                           '六角三菱 = 三片 60° 菱形拼一个假立体小方块(顶浅、左中、右深),每片菱形一种布 —— 上海纺织服饰博物馆的民国百家衣、北服的百衲童裤都是这种拼法。',
                           '围条 = 一层所有竖面连成的一圈,平片 = 台阶面;台阶的棱上夹黑滚边(像百家衣领襟的黑边),裁片上画成黑色窄条。',
                           '脸:整块红缎(前襟红)加 8 mm 黑框,红框 = 眼洞 26 × 20 ×2 和鼻孔 ⌀12;后背整块黑缎(后背黑);底座和脚藏蓝缎(蓝 =「拦」)。',
                           '布从哪来:每片菱形可以是一个人给的一块布;哪一片是谁的,记在布谱上。']
        design['steps'] = []
    vox = {'vox': voxels(), 'eye': {'x0': FACE_X0, 'x1': FACE_X1, 'y0': EYE_ROW, 'y1': EYE_ROW, 'z': FACE_Z},
           'cutouts': cutouts, 'pads': [dict(p, face=list(p['face'])) for p in pads], 'design': design, 'dims': dims}
    vp = os.path.join(out, 'pixel.vox.json')
    json.dump(vox, open(vp, 'w'), ensure_ascii=False)
    patchwork.configure(CELL, SEAM, 'blocks', 1, style)
    patchwork.main(vp, out, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'design', 'moony_v2.filmap.json'), extra=assembly_page)
    c = core_box()
    print(f'core x {c["x0"]:.0f}–{c["x1"]:.0f}  y {c["y0"]:.0f}–{c["y1"]:.0f}  z {c["z0"]:.0f}–{c["z1"]:.0f} mm; '
          f'cavity x {FACE_X0 * CELL:.0f}–{(FACE_X1 + 1) * CELL:.0f}  z {FACE_Z * CELL:.0f}–{(FACE_Z + 3) * CELL:.0f}  base top {CELL:.0f}  brim from {4 * CELL:.0f}')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'out', sys.argv[2] if len(sys.argv) > 2 else 'baijia')
