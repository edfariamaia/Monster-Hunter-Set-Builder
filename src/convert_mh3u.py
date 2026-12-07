"""Convert the MH3U Database app's SQLite file (github.com/dbooga/MonsterHunter3UDatabase, MIT)
into the Set Builder game format (the same shape the MH2 and MHFU data use).

usage: python3 -I convert_mh3u.py <mh3u.sqlite> <out.json>
"""
import json, os, re, sqlite3, sys
from datetime import datetime, timezone

db = sqlite3.connect(sys.argv[1]); OUT = sys.argv[2]
db.row_factory = sqlite3.Row
Q = lambda s, *a: db.execute(s, a).fetchall()

def slug(n):
    n = n.lower().replace("'", '').replace('.', '').replace(',', '').replace('/', '-')
    return re.sub(r'\s+', '-', n.strip())

RANK = {'LR': 'LR', 'HR': 'HR', 'G': 'G'}
# ------------------------------------------------------------------ items
rows = Q("select * from items where type not in ('Weapon','Armor','Decoration') order by _id")
IDX = {}
items = []
for r in rows:
    IDX[r['_id']] = len(items)
    o = {'n': r['name'], 'j': r['jpn_name'] or '', 'r': r['rarity'] or 1, 's': r['sell'] or 0,
         'mx': r['carry_capacity'], 'wu': 'item/' + slug(r['name'])}
    if r['buy']:
        o['b'] = r['buy']
    if r['description']:
        o['d'] = r['description']
    items.append(o)
NAME = {r['_id']: r['name'] for r in Q("select _id,name from items")}

def add(iid, key, row):
    if iid in IDX:
        items[IDX[iid]].setdefault(key, []).append(row)

MON = {r['_id']: r for r in Q("select * from monsters")}
monurl = lambda m: 'monster/' + slug(MON[m]['name'])
LOC = {r['_id']: r['name'] for r in Q("select * from locations")}

# carves / breaks / captures
for r in Q("select * from hunting_rewards"):
    m = MON.get(r['monster_id'])
    if not m:
        continue
    cond = r['condition'] + (' (x%d)' % r['stack_size'] if (r['stack_size'] or 1) > 1 else '')
    pct = str(r['percentage']) if r['percentage'] else '?'   # 57 rows have 0: the source never filled in their chance
    add(r['item_id'], 'c', [m['name'] + (' (' + m['trait'] + ')' if m['trait'] else ''), monurl(m['_id']), RANK.get(r['rank'], r['rank']), cond, pct])
# Moga Woods hunts
for r in Q("select * from moga_woods_rewards"):
    m = MON.get(r['monster_id'])
    if not m:
        continue
    t = 'Moga Woods' + (' (' + r['time'] + ')' if r['time'] and r['time'] != 'Both' else '')
    if r['kill_percentage']:
        add(r['item_id'], 'c', [m['name'], monurl(m['_id']), 'Moga', t + ' · slay', str(r['kill_percentage'])])
    if r['capture_percentage']:
        add(r['item_id'], 'c', [m['name'], monurl(m['_id']), 'Moga', t + ' · capture', str(r['capture_percentage'])])
# quests
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mh3u_quest_fixes as QFIX                       # source corrections, shared with convert_quests.py
QUEST = QFIX.quests(Q("select * from quests"))
for r in QFIX.rewards(Q("select * from quest_rewards"), QUEST, {x['name']: x['_id'] for x in Q("select _id,name from items")}):
    q = QUEST.get(r['quest_id'])
    if not q:
        continue
    st = int(q['stars']) if str(q['stars']).isdigit() else 0
    hub = {'Village': 'Village', 'Port': 'Port', 'DLC': 'Event'}.get(q['hub'], q['hub'])
    if hub == 'Port' and st >= 6:      # Port G Rank is ★6-8 (Low ★1-2, High ★3-5)
        hub = 'Port G'
    rc = '%s · %s%% ×%s' % (r['reward_slot'], r['percentage'], r['stack_size'])
    url = 'quest/%s/%s/%s' % (q['hub'].lower(), q['stars'], slug(q['name']))
    add(r['item_id'], 'q', [hub, LOC.get(q['location_id'], ''), st, q['name'], '', rc, url])
ARENA = {r['_id']: r for r in Q("select * from arena_quests")}
for r in Q("select * from arena_rewards"):
    a = ARENA.get(r['arena_id'])
    if a:
        add(r['item_id'], 'q', ['Arena', LOC.get(a['location_id'], ''), 0, a['name'], '', 'Reward · %s%% ×%s' % (r['percentage'], r['stack_size']), 'quest/arena'])
# gathering
for r in Q("select * from gathering order by location_id, area"):
    add(r['item_id'], 'g', [LOC.get(r['location_id'], '?'), RANK.get(r['rank'], r['rank']), r['area'] if not str(r['area']).isdigit() else 'Area ' + str(r['area']), r['site'], ''])
# Argosy hunting fleet
for r in Q("select * from hunting_fleet"):
    add(r['item_id'], 'g', ['Argosy fleet: ' + r['location'], r['rank'] if r['rank'] in RANK else 'Fleet', '%s Lv%s' % (r['type'], r['level']), '×%s' % r['amount'], '%s%%' % r['percentage']])
# combinations
for r in Q("select * from combining"):
    if r['item_1_id'] in IDX and r['item_2_id'] in IDX:
        qty = str(r['amount_made_min']) if r['amount_made_min'] == r['amount_made_max'] else '%s–%s' % (r['amount_made_min'], r['amount_made_max'])
        add(r['created_item_id'], 'cf', [[IDX[r['item_1_id']], IDX[r['item_2_id']]], qty, r['percentage']])
for o in items:
    for k in ('c', 'q', 'g', 'cf'):
        if k in o:
            seen, out = set(), []
            for x in o[k]:
                s = json.dumps(x)
                if s not in seen:
                    seen.add(s); out.append(x)
            o[k] = out

# ------------------------------------------------------------------ materials
COMP = {}
for r in Q("select * from components"):
    COMP.setdefault(r['created_item_id'], {}).setdefault(r['type'], []).append((r['component_item_id'], r['quantity']))
def mats(lst):
    out = [[IDX[i], q] for i, q in lst or [] if i in IDX]
    return out or None

# ------------------------------------------------------------------ skills
TREE = {r['_id']: r['name'] for r in Q("select * from skill_trees")}
skills = {}
for r in Q("select * from skills"):
    t = TREE.get(r['skill_tree_id'])
    if t:
        skills.setdefault(t, []).append([r['required_skill_tree_points'], r['name'], r['description'] or ''])
for t in skills:
    skills[t].sort(key=lambda x: -x[0])
SKP = {}
for r in Q("select * from item_to_skill_tree"):
    if r['skill_tree_id'] in TREE:
        SKP.setdefault(r['item_id'], []).append([TREE[r['skill_tree_id']], r['point_value']])

# ------------------------------------------------------------------ weapons
CLASS = {'Great Sword': ('Great Sword', 'greatsword', 4.8), 'Long Sword': ('Longsword', 'longsword', 3.3),
         'Sword and Shield': ('Sword and Shield', 'sword', 1.4), 'Dual Blades': ('Dual Blades', 'dualblades', 1.4),
         'Hammer': ('Hammer', 'hammer', 5.2), 'Hunting Horn': ('Hunting Horn', 'huntinghorn', 5.2),
         'Lance': ('Lance', 'lance', 2.3), 'Gunlance': ('Gunlance', 'gunlance', 2.3),
         'Switch Axe': ('Switch Axe', 'switchaxe', 5.4), 'Light Bowgun': ('Light Bowgun', 'lightbowgun', 1.3),
         'Heavy Bowgun': ('Heavy Bowgun', 'heavybowgun', 1.5), 'Bow': ('Bow', 'bow', 1.2)}
ORDER = list(CLASS)
# the source writes Slime (Blast in later games) as SLM and Sleep as SLP; MH3U's English name is Slime
EL = {'FI': 'Fire', 'WA': 'Water', 'TH': 'Thunder', 'IC': 'Ice', 'DR': 'Dragon', 'PA': 'Paralysis', 'PO': 'Poison', 'SLP': 'Sleep', 'SLM': 'Slime'}
NOTE = {'W': 'white', 'R': 'red', 'B': 'blue', 'G': 'green', 'Y': 'yellow', 'P': 'purple', 'C': 'cyan', 'O': 'orange'}
AMMO = {'Normal': 'normal', 'Pierce': 'pierce', 'Pellet': 'pellet', 'Crag': 'crag', 'Clust': 'clust', 'Flaming': 'flame',
        'Water': 'water', 'Thunder': 'thunder', 'Freeze': 'freeze', 'Dragon': 'dragon', 'Poison': 'poison', 'Para': 'para',
        'Sleep': 'sleep', 'Recov': 'recover', 'Paint': 'paint', 'Tranq': 'tranq', 'Demon': 'demon', 'Armor': 'armor',
        'Slicing': 'slicing', 'Exhaust': 'exhaust', 'Slime': 'slime', 'Sub': 'sub',
        'WyvernFire': 'dragon'}   # the source's "WyvernFire" is Dragon S (checked against Kiranico and Fandom)
COAT = {'Power': 'power', 'C.Range': 'close range', 'Poison': 'poison', 'Para': 'para', 'Sleep': 'sleep', 'Exhaust': 'exhaust', 'Slime': 'slime', 'Paint': 'paint'}

def elements(code):
    """'FI140, IC250' -> [('Fire', 140), ('Ice', 250)]; unknown codes stop the build"""
    out = []
    for part in (code or '').split(','):
        m = re.match(r'([A-Z]{2,3})(\d+)$', part.strip())
        if part.strip():
            if not m or m.group(1) not in EL:
                raise SystemExit('unknown element code %r' % code)
            out.append((EL[m.group(1)], int(m.group(2))))
    return out
def sharp(s):
    if not s:
        return None
    parts = s.split()
    def cum(p):
        t, out = 0, []
        for v in p.split('.'):
            if v.strip().isdigit():
                t += int(v); out.append(t)
        return out
    return [cum(parts[0]), cum(parts[1] if len(parts) > 1 else parts[0])]

W = Q("select w.*, i.name, i.rarity from weapons w join items i on i._id=w._id")
W.sort(key=lambda r: (ORDER.index(r['wtype']), r['_id']))
WIDX = {r['_id']: k for k, r in enumerate(W)}
weapons = []
for r in W:
    cls, kslug, mult = CLASS[r['wtype']]
    s = {'atk': r['attack'], 'dmg': round((r['attack'] or 0) / mult), 'sl': r['num_slots'] or 0, 'aff': r['affinity'] or 0}
    if r['defense']:
        s['def'] = r['defense']
    e = elements(r['elemental_attack'])
    if e:
        s['el'], s['ev'] = e[0]
    if len(e) > 1:
        s['el2'], s['ev2'] = e[1]                         # dual-element Dual Blades
    aw = elements(r['awakened_elemental_attack'])
    if aw and not e:
        s['el'], s['ev'], s['awk'] = aw[0][0], aw[0][1], 1      # only with the Awaken skill
    sh = sharp(r['sharpness'])
    if sh:
        s['sh'] = sh
    if r['horn_notes']:
        s['notes'] = [NOTE.get(c, c) for c in r['horn_notes']]
    if r['shelling_type']:
        s['shell'] = r['shelling_type'].replace(' ', ' Lv')
    if r['phial']:
        s['phial'] = r['phial']
    if r['wtype'].endswith('Bowgun'):
        s['reload'], s['recoil'] = r['reload_speed'], r['recoil']
        if r['deviation'] and r['deviation'] != 'None':
            s['dev'] = r['deviation']
        if r['rapid_fire']:
            s['rapid'] = r['rapid_fire'].strip('|').replace('|', ', ')
        am = {}
        for tok in (r['ammo'] or '').split('|'):
            m = re.match(r'([A-Za-z]+?)(\d?)\s+(\d+)', tok.strip())
            if not m:
                continue
            if m.group(1) not in AMMO:
                raise SystemExit('unknown ammo %r' % tok)
            key = AMMO[m.group(1)]; lv = int(m.group(2) or 1)
            arr = am.setdefault(key, [])
            while len(arr) < lv:
                arr.append('-')
            arr[lv - 1] = int(m.group(3))
        s['ammo'] = am
    if r['wtype'] == 'Bow':
        s['charge'] = [c.replace(' L', ' ') for c in (r['charges'] or '').split('|') if c]
        coats = []
        for tok in (r['coatings'] or '').split('|'):
            m = re.match(r'(.+?)\s+(\d+)', tok.strip())
            if m and int(m.group(2)) > 0:
                coats.append(COAT.get(m.group(1), m.group(1).lower()))
        s['coat'] = coats
    comp = COMP.get(r['_id'], {})
    imp = comp.get('Improve') or []
    parents = [i for i, q in imp if i in WIDX]
    frm = WIDX[parents[0]] if parents else None
    create = comp.get('Create') or comp.get('Create A')
    o = {'c': cls, 'n': r['name'], 'j': '', 'r': r['rarity'] or 1,
         'p': (r['upgrade_cost'] if frm is not None else r['creation_cost']) or r['creation_cost'] or 0,
         'f': mats(create), 'u': mats([(i, q) for i, q in imp if i not in WIDX]), 'from': frm, 's': s,
         'wu': 'weapon/%s/%s' % (kslug, slug(r['name']))}
    if create and frm is not None and r['creation_cost']:
        o['fp'] = r['creation_cost']
    if comp.get('Create B'):
        o['fa'] = mats(comp['Create B'])
    if len(parents) > 1:
        o['from2'] = [WIDX[i] for i in parents[1:]]
    weapons.append(o)

# ------------------------------------------------------------------ armor
SLOT = {'Head': ('Headgear', 'head'), 'Body': ('Torso', 'chest'), 'Arms': ('Arms', 'arms'), 'Waist': ('Waist', 'waist'), 'Legs': ('Legs', 'legs')}
A = Q("select a.*, i.name, i.rarity, i.buy, i.armor_dupe_name_fix as fix from armor a join items i on i._id=a._id order by a._id")
armor = []
# an armor piece's rank = the highest of its materials' lowest ranks (LR < HR < G), from carves and gathering
ORDR = {'LR': 0, 'HR': 1, 'G': 2}
ITEM_RANK = {}
for t in ('hunting_rewards', 'gathering'):
    for r in Q("select item_id, rank from %s" % t):
        if r['rank'] in ORDR:
            ITEM_RANK[r['item_id']] = min(ITEM_RANK.get(r['item_id'], 9), ORDR[r['rank']])
def rank_of(aid):
    rs = [ITEM_RANK[i] for i, q in COMP.get(aid, {}).get('Create') or [] if i in ITEM_RANK]
    return ['LR', 'HR', 'G'][max(rs)] if rs else None
for r in A:
    c, ks = SLOT.get(r['slot'], (r['slot'], r['slot'].lower()))
    comp = COMP.get(r['_id'], {})
    ht = r['hunter_type']
    o = {'c': c, 'n': r['name'], 'j': '', 'r': r['rarity'] or 1, 'p': r['buy'] or 0,
         'f': mats(comp.get('Create')), 'lv': None, 'ul': None,
         'sex': r['gender'] if r['gender'] in ('Male', 'Female') else None,
         'hc': {'Blade': 'Blademaster', 'Blademaster': 'Blademaster', 'Gunner': 'Gunner'}.get(ht), 'from': None,   # the database writes 'Blade'
         'def': [r['defense'] or 0], 'dmax': r['max_defense'], 'sl': [r['num_slots'] or 0],
         'res': [r['fire_res'] or 0, r['water_res'] or 0, r['thunder_res'] or 0, r['ice_res'] or 0, r['dragon_res'] or 0],
         'sk': SKP.get(r['_id'], []), 'rk': rank_of(r['_id']),
         'wu': 'armor/%s/%s' % (ks, slug(r['fix'] or r['name']))}
    armor.append(o)

# ------------------------------------------------------------------ decorations
decos = []
for r in Q("select d.*, i.name, i.rarity, i.buy, i.jpn_name from decorations d join items i on i._id=d._id order by d._id"):
    comp = COMP.get(r['_id'], {})
    decos.append({'n': r['name'], 'j': r['jpn_name'] or '', 'r': r['rarity'] or 1, 'p': r['buy'] or 0, 'sl': r['num_slots'] or 1,
                  'sk': [[t, ('+' if v > 0 else '') + str(v)] for t, v in SKP.get(r['_id'], [])],
                  'f': mats(comp.get('Create') or comp.get('Create A')), 'fa': mats(comp.get('Create B')),
                  'wu': 'item/' + slug(r['name'])})

# ---- corrections: values the source has wrong, checked against Kiranico and mhkita.com
def fix_weapon(name, **kw):
    for w in weapons:
        if w['n'] == name:
            w['s'].update(kw)
            if 'atk' in kw:
                w['s']['dmg'] = round(kw['atk'] / CLASS[[k for k, v in CLASS.items() if v[0] == w['c']][0]][2])
fix_weapon('Night Owl', atk=260)
# elements where Kiranico and Fandom agree against the source (the source repeats Rusted Lance's attack as its element,
# and gives Despot's Phlogiston no element)
fix_weapon('Rusted Lance', el='Dragon', ev=100, awk=1)
fix_weapon("Despot's Phlogiston", el='Thunder', ev=170)
for a in armor:
    if a['n'] == 'Lagiacrus Vest' and a['f']:
        a['f'] = [[i, 1 if items[i]['n'] == 'Lightcrystal' else q] for i, q in a['f']]
# armor values where Kiranico and Fandom agree against the source, or where the source
# is the odd one out in its own set and Kiranico matches the rest of the set
ARMOR_FIX = {
    'Gobul Helm': {'mat': {'Monster Bone M': 5}}, 'Gobul Cap': {'mat': {'Monster Bone M': 5}},
    'Lagiacrus Mail': {'mat': {'Lightcrystal': 1}},
    'Diablos Mail': {'mat': {'Diablos Shell': 3}}, 'Diablos Vest': {'mat': {'Diablos Shell': 3}},
    'Bnahabra Gloves': {'mat': {'Bnahabra Spine': 2}}, 'Bnahabra Sleeves': {'mat': {'Bnahabra Spine': 2}},
    'Lagiacrus Faulds': {'mat': {'Isisium': 2}}, 'Lagiacrus Coat': {'mat': {'Isisium': 2}},
    'Rhenoplos Coil': {'sk': {'Mud/Snow': 3}},
    'Duramboros Faulds': {'dmax': 102}, 'Diablos Coil': {'dmax': 102}, 'Uragaan Faulds': {'dmax': 102},
    'Agnaktor Faulds': {'dmax': 102}, 'Helios Coil': {'dmax': 102}, 'Selene Coil': {'dmax': 102},
    'Uragaan Greaves': {'res': [2, -4, 1, -1, -2]}, 'Uragaan Leggings': {'res': [3, -3, 2, 0, -1]},
    'Qurupeco Mail S': {'p': 7200}, 'Vangis Vest': {'dmax': 63}, 'Helios Vest X': {'dmax': 65},
    'Gobul Mail X': {'res': [-3, 4, -5, 0, 1]}, 'Gobul Vest X': {'res': [-2, 5, -4, 1, 2]},
    'Rhopessa Manus': {'def': 23}, 'Rhopessa Alae X': {'dmax': 63}, 'Miralis Sheath': {'def': 59},
    'Barroth Vambraces Z': {'res': [-4, 2, -2, 3, 0]}, 'Gigginox Vambraces Z': {'res': [0, -6, 4, 2, -1]},
    'Gigginox Guards Z': {'res': [1, -5, 5, 3, 0]}, 'Rath Heart Greaves Z': {'res': [4, 0, -2, 0, -5]},
    'Diablos Leggings U': {'dmax': 63}, 'Artian Leggings X': {'def': 46}, "Hunter's Helm S": {'def': 24},
    # decoration slots where the MH3G@Wiki series pages and Fandom agree against the source
    'Arzuros Helm S': {'sl': 0}, 'Qurupeco Cap X': {'sl': 0}, 'Qurupeco Helm Z': {'sl': 1},
}
for a in armor:
    if a['n'] == 'Golden Luneoil':   # typo in the source
        a['n'], a['wu'] = 'Golden Lunecoil', 'armor/waist/golden-lunecoil'
    fx = ARMOR_FIX.get(a['n'])
    if not fx:
        continue
    for k, v in fx.items():
        if k == 'mat':
            a['f'] = [[i, v.get(items[i]['n'], q)] for i, q in a['f']]
        elif k == 'sk':
            a['sk'] = [[t, v.get(t, p)] for t, p in a['sk']]
        elif k == 'def':
            a['def'] = [v]
        elif k == 'sl':
            a['sl'] = [v] * len(a['sl'])
        else:
            a[k] = v
data = {'items': items, 'weapons': weapons, 'armor': armor, 'decos': decos, 'skills': skills,
        'meta': {'source': 'https://github.com/dbooga/MonsterHunter3UDatabase', 'extracted': datetime.now(timezone.utc).isoformat()}}
json.dump(data, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print({k: len(v) for k, v in data.items() if isinstance(v, (list, dict))})
