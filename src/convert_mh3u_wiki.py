"""Add what the Wiki needs to src/data/mh3u.json, from the MH3U Database app's SQLite file
(github.com/dbooga/MonsterHunter3UDatabase, MIT) and two small files written for this site:
  - mh3u_monster_info.json: each monster's class, crown sizes and locales (monsterhunterwiki.org, CC BY-SA);
  - mh3u_monster_images.json (optional): the Fandom render chosen for each monster.
It writes:
  - `monsters`: every monster with hitzones (by state), breakable parts, drops by rank, Moga Woods rewards and quests;
  - `itemIcons` + each item's `ic`: the game's item icons;
  - `combos`: the Combination List;
  - `skillInfo`: each skill tree's skills with the game's own description;
  - `moga`, `fleet`, `arena`: Moga Woods, the Argosy hunting fleet and the arena quests.
Weapons, armor and the rest of each item stay exactly as convert_mh3u.py made them; item references reuse its
item order (items that are not weapons, armor or decorations, by database id), checked by name.

usage: python3 -I convert_mh3u_wiki.py <MonsterHunter3UDatabase/assets> <src/data/mh3u.json> <mh3u_monster_info.json> [mh3u_monster_images.json]
"""
import base64, io, json, os, re, sqlite3, sys
from PIL import Image

ASSETS, DATA, INFO = sys.argv[1], sys.argv[2], sys.argv[3]
IMAGES = sys.argv[4] if len(sys.argv) > 4 else None
db = sqlite3.connect(os.path.join(ASSETS, 'mh3u.sqlite'))
db.row_factory = sqlite3.Row
Q = lambda s, *a: db.execute(s, a).fetchall()
data = json.load(open(DATA, encoding='utf-8'))
items = data['items']
info = json.load(open(INFO, encoding='utf-8'))['monsters']
images = json.load(open(IMAGES, encoding='utf-8')) if IMAGES else {}

# ---- item index, the same order as convert_mh3u.py
IDX = {}
for k, r in enumerate(Q("select _id,name from items where type not in ('Weapon','Armor','Decoration') order by _id")):
    if k >= len(items) or items[k]['n'] != r['name']:
        sys.exit('item list does not match the data file at %d (%r): rerun convert_mh3u.py first' % (k, r['name']))
    IDX[r['_id']] = k
# item category for the wiki's Type filter, from the database's item type
TYPE_KIND = {'Consumable': 'cons', 'Supply': 'cons', 'Tool': 'tool', 'Ammo': 'ammo', 'Coating': 'ammo', 'Flesh': 'mon', 'Sac/Fluid': 'mon',
             'Bone': 'bone', 'Ore': 'ore', 'Plant': 'plant', 'Bug': 'bug', 'Bait': 'bug', 'Fish': 'fish', 'Meat': 'meat',
             'Coin/Ticket': 'coin', 'Account': 'sell', 'Commodity': 'sell', 'Monetary': 'sell', 'Fertilizer': 'farm', 'Hunting Fleet': 'farm'}
for r in Q("select _id,type from items"):
    if r['_id'] in IDX:
        items[IDX[r['_id']]]['k'] = TYPE_KIND.get(r['type'], 'other')

def png_uri(path, size=None):
    im = Image.open(path).convert('RGBA')
    if size and max(im.size) > size:
        im.thumbnail((size, size), Image.LANCZOS)
    im = im.quantize(colors=64, method=Image.Quantize.FASTOCTREE)   # small palette PNG: icons stay sharp, the page stays light
    buf = io.BytesIO(); im.save(buf, 'PNG', optimize=True)
    return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()

# ---- item icons: the app's icon files are already in the game's colours (e.g. "Herb-Green.png")
ICON_DIR = os.path.join(ASSETS, 'icons_items')
icon_uris, icon_key = {}, {}
for r in Q("select _id,icon_name from items where icon_name is not null and icon_name != ''"):
    if r['_id'] not in IDX:
        continue
    f = r['icon_name']
    if f not in icon_key:
        p = os.path.join(ICON_DIR, f)
        if not os.path.exists(p):
            continue
        icon_key[f] = str(len(icon_key))
        icon_uris[icon_key[f]] = png_uri(p, 32)
    items[IDX[r['_id']]]['ic'] = icon_key[f]
data['itemIcons'] = icon_uris

# ---- ranks: Village 1-5 Low, 6-9 High; Port and Event 1-3 Low, 4-6 High, 7-8 G
def qrank(hub, st):
    if hub == 'Village':
        return 'LR' if st <= 5 else 'HR'
    # Port and Event quests: Low Rank ★1-2, High Rank ★3-5, G Rank ★6-8 (monsterhunterwiki.org's quest lists; the rewards agree:
    # ★3 quests give '+' materials, ★6 quests give Cortex/Shard). The Village is Low Rank ★1-5 and High Rank ★6-9.
    return 'LR' if st <= 2 else 'HR' if st <= 5 else 'G'
HUB = {'Village': 'Village', 'Port': 'Port', 'DLC': 'Event'}
LOC = {r['_id']: r['name'] for r in Q("select * from locations")}

# ---- hitzones: header rows (all values -1) start a state, e.g. "(With Mud)"; a part written "Head (Enraged)" next
# to "Head (Normal)" is a state of that part. Each state is a full table.
STATE_WORDS = {'Normal', 'Enraged', 'Broken', 'Glowing', 'Fished'}
def section_label(s):
    s = s.strip()
    if s.startswith('(') and s.endswith(')'):
        s = s[1:-1]
    s = s.replace('Low, High-Rank', 'Low/High Rank').replace('Low, High (', 'Low/High Rank, ').replace('G-Rank', 'G Rank')
    return s.rstrip(')') if s.count('(') < s.count(')') else s
def hitzone_states(rows):
    sections, cur = [], None
    for r in rows:
        vals = [r[k] for k in ('cut', 'impact', 'shot', 'fire', 'water', 'thunder', 'ice', 'dragon', 'ko')]
        if all(v == -1 for v in vals):
            cur = [section_label(r['body_part']), []]; sections.append(cur); continue
        if cur is None:
            cur = [None, []]; sections.append(cur)
        cur[1].append([r['body_part'].replace('Bely/', 'Belly/')] + [max(0, v) for v in vals])
    sections = [s for s in sections if s[1]]
    out = []
    for label, parts in sections:
        base = {}
        for p in parts:
            m = re.match(r'^(.*?) \(([^)]+)\)$', p[0])
            if m:
                base.setdefault(m.group(1), []).append(m.group(2))
        variant = {b: v for b, v in base.items() if len(v) > 1 and (set(v) <= STATE_WORDS)}
        alts = []
        for v in variant.values():
            for x in v:
                if x not in ('Normal', 'Glowing') and x not in alts:
                    alts.append(x)
        def table(state):
            t = []
            for p in parts:
                m = re.match(r'^(.*?) \(([^)]+)\)$', p[0])
                if m and m.group(1) in variant:
                    want = state if state in variant[m.group(1)] else ('Normal' if 'Normal' in variant[m.group(1)] else 'Glowing')
                    if m.group(2) != want:
                        continue
                    t.append([m.group(1)] + p[1:])
                else:
                    t.append(p)
            return t
        if not alts:
            out.append([label or 'Normal', parts])
            continue
        def name(st):
            if st == 'Broken':
                bs = [b for b, v in variant.items() if 'Broken' in v]
                return (bs[0] + ' broken') if len(bs) == 1 else 'Broken'
            return {'Fished': 'Fished out'}.get(st, st)
        first = 'Normal' if any('Normal' in v for v in variant.values()) else 'Glowing'
        for st in [first] + alts:
            out.append([(label + ', ' if label else '') + name(st), table(st)])
    # a single unnamed state is just "the" table
    return out

# ---- monsters
MONS = Q("select * from monsters order by _id")
by_name = {}
for m in MONS:
    by_name.setdefault(m['name'], []).append(m)
DMG = {}
for r in Q("select * from monster_damage order by _id"):
    DMG.setdefault(r['monster_id'], []).append(r)
ICONS = os.path.join(ASSETS, 'icons_monster')

def cond_label(c, stack):
    c = {'Body': 'Body carve', 'Tail': 'Tail carve', 'Shiny Drop': 'Shiny drop', 'Capture': 'Capture'}.get(c, c)
    return c
quests = {r['_id']: r for r in Q("select * from quests")}
appear = {}
for r in Q("select * from monster_to_quest"):
    appear.setdefault(r['monster_id'], []).append((r['quest_id'], r['unstable'] == 'yes'))
moga = {}
# Moga Woods corrections, checked against MH3G@Wiki (https://w.atwiki.jp/mh3g/pages/63.html), where each monster's
# chances, "nothing" included, add up to 100%: database row id -> fixed fields
MOGA_FIX = {
    6: {'kill_percentage': 5},                            # Giant Aptonoth: Giant Skull 5% (95% Super-sized Dung)
    72: {'kill_percentage': 30, 'capture_percentage': 30},  # Black Diablos: Wyverngold 30% / 30%
    47: {'capture_percentage': 35},                      # Steel Uragaan: Glittering Scale capture 35%
    11: {'time': 'Both'},                                # Giggi: Fish Finder day and night
}
for r in Q("select * from moga_woods_rewards order by _id"):
    r = dict(r)
    r.update(MOGA_FIX.get(r['_id'], {}))
    moga.setdefault(r['monster_id'], []).append(r)
# Giggi at night gives Platinum Needle (15%) where it gives Gold Needle by day
_pn = Q("select _id from items where name='Platinum Needle'")[0]['_id']
_gg = Q("select _id from monsters where name='Giggi'")[0]['_id']
moga.setdefault(_gg, []).append({'_id': None, 'monster_id': _gg, 'time': 'Night', 'item_id': _pn, 'commodity_stars': None,
                                 'kill_percentage': 15, 'capture_percentage': None})

def goal_targets(goal):
    return re.findall(r'\[([^\]]+)\]', goal or '')

out, missing_icon = [], []
for nm, group in by_name.items():
    m0 = group[0]
    large = m0['class'] == 'Boss'
    ids = [m['_id'] for m in group]
    o = {'id': m0['_id'], 'n': nm, 'j': '', 't': (info.get(nm) or {}).get('c', 'Large monster' if large else 'Small monster'),
         'slug': re.sub(r'\s+', '-', nm.lower().replace("'", ''))}
    if not large:
        o['sm'] = 1
    ip = os.path.join(ICONS, m0['icon_name'] or '')
    if m0['icon_name'] and os.path.exists(ip):
        o['ic'] = png_uri(ip, 56)
    else:
        missing_icon.append(nm)
    inf = info.get(nm) or {}
    if inf.get('cr'):
        o['crc'] = inf['cr']            # crown sizes in cm: [small gold, average, silver, large gold]
    if inf.get('loc'):
        o['loc'] = inf['loc']
    # hitzones (first variant of the name that has any)
    hid = next((i for i in ids if i in DMG), None)
    if hid:
        states = hitzone_states(DMG[hid])
        o['hz'] = states[0][1]
        if len(states) > 1:
            o['hzs'] = states
    # drops by rank; small-monster variants ("Large", "Blue"...) are labelled
    dr, breaks, tail = {}, [], False
    for m in group:
        tag = (m['trait'] + ' ') if m['trait'] else ''
        for r in Q("select * from hunting_rewards where monster_id=? order by _id", m['_id']):
            if r['item_id'] not in IDX:
                continue
            c = r['condition']
            if c.startswith('Break '):
                b = c[6:]
                if b not in breaks:
                    breaks.append(b)
            if c == 'Tail':
                tail = True
            src = tag + cond_label(c, r['stack_size'])
            lst = dr.setdefault(r['rank'], {})
            lst.setdefault(src, []).append([IDX[r['item_id']], r['percentage'] or 0, r['stack_size'] or 1])
    if dr:
        o['dr'] = {rk: [[s, sorted(v, key=lambda x: -x[1])] for s, v in dr[rk].items()] for rk in ('LR', 'HR', 'G') if rk in dr}
    br = [[b, None, None, 0, None] for b in breaks if not (tail and b == 'Tail')]   # a tail that also breaks is listed once, as cut off
    if tail:
        br.append(['Tail', None, 'cut', 0, None])
    if br:
        o['br'] = br
    # Moga Woods: [time, commodity stars, item, slay %, capture %, 'Giant' when only the giant one gives it]
    mg = []
    for m in group:
        for r in moga.get(m['_id'], []):
            if r['item_id'] in IDX:
                row = [r['time'] or 'Both', r['commodity_stars'], IDX[r['item_id']], r['kill_percentage'], r['capture_percentage']]
                if m['trait'] in ('Large', 'Giant'):
                    row.append('Giant')     # only the giant one (Giant Aptonoth, Kelbi, Bnahabra) gives it
                mg.append(row)
    if mg:
        o['moga'] = mg
    # quests: [hub, stars, name, location, null x5, quest id, is target, qty, rank, goal, intruder]
    qs, seen = [], set()
    for m in group:
        for qid, unstable in appear.get(m['_id'], []):
            q = quests.get(qid)
            if not q or qid in seen:
                continue
            seen.add(qid)
            st = int(q['stars']) if str(q['stars']).isdigit() else 0
            hub = HUB.get(q['hub'], q['hub'])
            tgt = nm in goal_targets(q['goal']) or 'all large' in (q['goal'] or '').lower()
            row = [hub, st, q['name'], LOC.get(q['location_id'], ''), None, None, None, None, None, qid, 1 if tgt else 0, 1,
                   qrank(q['hub'], st), q['goal'] or '']
            if unstable:
                row.append(1)
            qs.append(row)
    if qs:
        o['q'] = qs
    rks = {k for k in dr} | {q[12] for q in qs}
    o['rk'] = [r for r in ('LR', 'HR', 'G') if r in rks]
    im = images.get(nm)
    if im:
        o['img'] = im
    out.append(o)
out.sort(key=lambda o: (o.get('sm', 0), o['n']))
data['monsters'] = out

# ---- combinations: [number, [ingredients], result, base %, [[amount, chance]], flag]
combos = []
for r in Q("select * from combining order by _id"):
    if not (r['item_1_id'] in IDX and r['item_2_id'] in IDX and r['created_item_id'] in IDX):
        continue
    res = items[IDX[r['created_item_id']]]['n']
    lo, hi = r['amount_made_min'], r['amount_made_max']
    qty = [[lo, 100]] if lo == hi else [[lo, 0], [hi, 0]]
    flag = 'b' if re.search(r'Bomb', res) else 't' if re.search(r'Trap$', res) else ''   # what Bombardier / Trap Master make 100%
    combos.append([len(combos) + 1, [IDX[r['item_1_id']], IDX[r['item_2_id']]], IDX[r['created_item_id']], r['percentage'], qty, flag])
data['combos'] = combos
data.pop('comboBooks', None)

# ---- skills: the game's own description of each skill
TREE = {r['_id']: r['name'] for r in Q("select * from skill_trees")}
sinfo = {}
for r in Q("select * from skills order by skill_tree_id, required_skill_tree_points desc"):
    t = TREE.get(r['skill_tree_id'])
    if t in data['skills']:
        sinfo.setdefault(t, [t, '', {}])[2][r['name']] = r['description'] or ''
data['skillInfo'] = sinfo

# ---- the Canteen (mh3u_canteen.json, written from the Fandom canteen page), next to this script
CT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mh3u_canteen.json')
if os.path.exists(CT):
    ct = json.load(open(CT, encoding='utf-8')); ct.pop('_source', None)
    # The Canteen's own ingredient icons (mh3u_canteen_icons/<ingredient>.png, cut from in-game screenshots).
    # Each type shows the icon of one of its ingredients; types with no Canteen icon yet use one of the game's item icons.
    ING_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mh3u_canteen_icons')
    ct['ingIc'] = {f[:-4]: png_uri(os.path.join(ING_DIR, f)) for f in sorted(os.listdir(ING_DIR)) if f.endswith('.png')} if os.path.isdir(ING_DIR) else {}
    CAT_OWN = {'Meat': 'Thorny Meat', 'Fish': 'Scalefish', 'Grain': 'Crustbread', 'Vegetable': 'Cudgel Onion', 'Dairy': 'Mossy Cheese'}
    CAT_ICON = {'Meat': 'Meat-Red', 'Fish': 'Fish-Orange', 'Grain': 'Seed-Yellow', 'Vegetable': 'Herb-Green', 'Dairy': 'Liquid-White', 'Drink': 'Bottle-Yellow'}
    ct['catIc'] = {c: ct['ingIc'].get(CAT_OWN.get(c)) or png_uri(os.path.join(ICON_DIR, CAT_ICON[c] + '.png'), 32) for c in ct['cats'] if c in CAT_ICON}
    data['canteen'] = ct

# ---- Moga Woods, Argosy, Arena
data['moga'] = [[o['n'], o['moga']] for o in out if o.get('moga')]
fleet = []
for r in Q("select * from hunting_fleet order by _id"):
    if r['item_id'] in IDX:
        fleet.append([r['type'], r['level'], r['location'], r['rank'] if r['rank'] in ('LR', 'HR', 'G') else '', IDX[r['item_id']], r['amount'], r['percentage']])
data['fleet'] = fleet
arena = []
mon_name = {m['_id']: m['name'] for m in MONS}
amon = {}
for r in Q("select * from monster_to_arena"):
    amon.setdefault(r['arena_id'], []).append(mon_name.get(r['monster_id']))
for a in Q("select * from arena_quests order by _id"):
    rw = [[IDX[r['item_id']], r['percentage'], r['stack_size']] for r in Q("select * from arena_rewards where arena_id=? order by _id", a['_id']) if r['item_id'] in IDX]
    arena.append([a['name'], a['goal'], LOC.get(a['location_id'], ''), a['reward'], a['num_participants'], [a['time_s'], a['time_a'], a['time_b']], rw, [x for x in amon.get(a['_id'], []) if x]])
data['arena'] = arena


# ---- each breakable part's hitzone rows (src/break_hitzones.json lists the ones whose names differ)
def link_breaks(monsters, game):
    bh = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'break_hitzones.json'), encoding='utf-8'))[game]
    key = lambda s: re.sub(r'[^a-z0-9]', '', s.lower())
    for m in monsters:
        if not m.get('br'):
            continue
        rows = []
        for st in ([h[1] for h in m['hzs']] if m.get('hzs') else [m.get('hz') or []]):
            for r in st:
                if r[0] not in rows:
                    rows.append(r[0])
        over = bh.get(m['n'], {})
        for b in m['br']:
            if b[0] in over:
                got = over[b[0]]
                bad = [x for x in got if x not in rows]
                if bad:
                    raise SystemExit('%s: break %s points at missing hitzone %s' % (m['n'], b[0], bad))
            else:
                k = key(b[0])
                got = [r for r in rows if key(r) in (k, k.rstrip('s'), k + 's') or r.lower().startswith((b[0].lower() + '-', b[0].lower() + ' ('))]
            b[5:] = [got]
        unmatched = [b[0] for b in m['br'] if not b[5]]
        if unmatched:
            print('no hitzone row for', m['n'], unmatched)
link_breaks(data['monsters'], 'mh3u')
# ---- Moga Farm (mh3u_farm.json, next to this script): item names become item indexes
FARM = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mh3u_farm.json'), encoding='utf-8'))
INAME = {it['n']: k for k, it in enumerate(data['items'])}
def iref(n):
    if n not in INAME:
        raise SystemExit('farm: unknown item %r' % n)
    return INAME[n]
data['farm'] = {
    'cycles': FARM['cycles'], 'felynes': FARM['felynes'],
    'fac': [{'n': f['n'], 'ic': iref(f['ic']),
             'lv': [{'pts': l['pts'], 'mats': [[iref(m), q] for m, q in l['mats']], 'unlock': l['unlock']} for l in f['levels']],
             'crops': [[iref(c[0]), c[1], iref(c[2]) if c[2] else None, c[3]] for c in f['crops']],
             'fert': [iref(x) for x in f['fert']]} for f in FARM['facilities']],
    'fert': {str(iref(k)): v for k, v in FARM['fertilizers'].items()}}
print('farm:', ', '.join('%s %d crops' % (f['n'], len(f['crops'])) for f in data['farm']['fac']))
# ---- status effectiveness ratings (stars) from mh3u_monster_status.json, next to this script
STF = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mh3u_monster_status.json'), encoding='utf-8'))
ST, STN = STF['monsters'], STF.get('numbers', {})
for m in data['monsters']:
    if m['n'] in ST:
        m['str'] = ST[m['n']]
    if m['n'] in STN:
        m['stn'] = STN[m['n']]
# poison damage is a TOTAL (all ticks together). The MH3G@Wiki monster pages leave it blank ("-/秒") for most
# monsters, so it is filled from mh3g.trigwiki.jp (状態異常耐性 tables, "150ダメージ"), and for Lagiacrus and Gobul
# from MH3@Wiki (w.atwiki.jp/mh3wii, same thresholds as MH3U). Zinogre's "5/秒" on MH3G@Wiki is replaced by trigwiki's 200.
POISON_DMG = {'Agnaktor': 150, 'Arzuros': 150, 'Baleful Gigginox': 225, 'Barioth': 150, 'Barroth': 200,
    'Black Diablos': 250, 'Crimson Qurupeco': 150, 'Deviljho': 450, 'Diablos': 250, 'Duramboros': 400,
    'Gigginox': 75, 'Glacial Agnaktor': 150, 'Great Baggi': 75, 'Great Jaggi': 75, 'Great Wroggi': 100,
    'Green Nargacuga': 150, 'Jade Barroth': 200, 'Lagombi': 150, 'Nargacuga': 150, 'Nibelsnarf': 150,
    'Purple Ludroth': 100, 'Qurupeco': 150, 'Rathalos': 150, 'Rathian': 150, 'Royal Ludroth': 150,
    'Rust Duramboros': 400, 'Sand Barioth': 150, 'Steel Uragaan': 300, 'Uragaan': 300, 'Volvidon': 150,
    'Zinogre': 200, 'Lagiacrus': 150, 'Gobul': 150,
    'Stygian Zinogre': None}   # MH3G@Wiki "5/秒" is per second, not a total, and no source gives the total
POISON_TIME = {'Lagiacrus': 60, 'Gobul': 60, 'Rathalos': 60}   # MH3@Wiki "効果継続時間"
for m in data['monsters']:
    p = (m.get('stn') or {}).get('Poison')
    if isinstance(p, list):
        if m['n'] in POISON_DMG: p[5] = POISON_DMG[m['n']]
        if m['n'] in POISON_TIME and p[4] is None: p[4] = POISON_TIME[m['n']]
print('status ratings for', sum(1 for m in data['monsters'] if m.get('str')), 'monsters')
open(DATA, 'w', encoding='utf-8').write(json.dumps(data, ensure_ascii=False, separators=(',', ':')))
print('%d monsters (%d large), %d with hitzone states, %d with crowns, %d with images; no icon: %s' % (
    len(out), sum(1 for o in out if not o.get('sm')), sum(1 for o in out if o.get('hzs')), sum(1 for o in out if o.get('crc')),
    sum(1 for o in out if o.get('img')), ', '.join(missing_icon) or 'none'))
print('%d items with icons (%d icons), %d combos (%d bombs, %d traps), %d skill trees with text, moga %d, fleet %d, arena %d' % (
    sum(1 for i in items if i.get('ic')), len(icon_uris), len(combos), sum(1 for c in combos if c[5] == 'b'), sum(1 for c in combos if c[5] == 't'),
    len(sinfo), len(data['moga']), len(fleet), len(arena)))
