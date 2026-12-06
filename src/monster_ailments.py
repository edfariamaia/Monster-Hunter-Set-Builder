"""Ailments each monster can give the hunter, for the monster pages of the wiki.

Source: the "Ailments" line of each monster's infobox on the Monster Hunter Wiki at Fandom
(https://monsterhunter.fandom.com, CC BY-SA), saved in monster_ailments.json as {monster: [page title, raw text]}.
That line covers every game, with notes such as {{GameLink|Gen4+}} or "(4th Gen)", so each ailment is kept for a
game only when its note allows that game and the ailment exists there (MHFU has no blights; Blastblight, Bleeding
and the like came later than MH3U).

Writes "ail": [[ailment, note or null]] into each monster of data/mhfu.json and data/mh3u.json.
Usage: python3 -I src/monster_ailments.py src/data [src/monster_ailments.json]
"""
import json
import os
import re
import sys

GEN = {'mhfu': 2, 'mh3u': 3, 'mh2': 2}
GAME_NAMES = {'mhfu': {'MHFU', 'MHF2', 'MHP2G', 'MH2', 'MHP2', 'GEN2'}, 'mh3u': {'MH3U', 'MH3', 'MH3G', 'MHP3', 'MHP3RD', 'GEN3'}}
# ailments that exist in each game (others the line lists come from later games)
EXISTS = {
    2: {'Poison', 'Paralysis', 'Sleep', 'Stun', 'Snowman', 'Soiled', 'Muddy', 'Defense Down', 'Confusion', 'Fatigue'},
    3: {'Poison', 'Paralysis', 'Sleep', 'Stun', 'Snowman', 'Soiled', 'Muddy', 'Defense Down', 'Fatigue',
        'Fireblight', 'Waterblight', 'Thunderblight', 'Iceblight', 'Dragonblight', 'Slimeblight'},
}
ALIAS = {'Faint': 'Stun', 'Dizziness': 'Stun', 'Mud': 'Muddy', 'Snowball': 'Snowman', 'Snowmanblight': 'Snowman',
         'Stench': 'Soiled', 'Bad Breath': 'Soiled', 'Defense down': 'Defense Down', 'Exhaust': 'Fatigue', 'Exhaustion': 'Fatigue',
         'Slime': 'Slimeblight', 'Blast': 'Blastblight'}


def gen_ok(note, game):
    """True when a note like 'Gen3+', '(4th Gen Onward)', '(3rd-4th Gen)', 'MH3' allows this game, False when it
    names only other games ('MHWI', 'Frontier Gen', 'MHGen'), None when it says nothing about games ('When underwater')."""
    g = GEN[game]
    s = note.replace('{{GameLink|', ' ').replace('{{Small|', ' ').replace('}}', ' ')
    found = ok = False
    for a, b in re.findall(r'(\d)(?:st|nd|rd|th)?\s*[-–~]\s*(\d)(?:st|nd|rd|th)?\s*Gen', s, re.I):
        found = True
        ok = ok or int(a) <= g <= int(b)
    s2 = re.sub(r'(\d)(?:st|nd|rd|th)?\s*[-–~]\s*(\d)(?:st|nd|rd|th)?\s*Gen', ' ', s, flags=re.I)
    for n, plus in re.findall(r'(\d)(?:st|nd|rd|th)?\s*Gen(?:eration)?\s*(onwards?|\+)?', s2, re.I):
        found = True
        ok = ok or int(n) == g or (bool(plus) and g >= int(n))
    for n, plus in re.findall(r'\bGen\s*(\d)\s*(\+)?', s2, re.I):
        found = True
        ok = ok or int(n) == g or (bool(plus) and g >= int(n))
    for gm in re.findall(r'\b(MH[A-Za-z0-9]*)', s2):
        found = True
        ok = ok or gm.upper() in GAME_NAMES.get(game, set())
    if re.search(r'Frontier|Online|Stories|Explore|Rise|World|Wilds', s2, re.I):
        found = True
    if re.search(r'\bHC\b|Apex|Frenzy|MHF-', s):   # Frontier's HC monsters, MH4's Apex and Frenzy forms
        return False
    return ok if found else None


def parse(raw, game):
    if not raw:
        return []
    out = []
    for part in re.split(r'<br\s*/?>|\n', raw):
        part = part.strip()
        m = re.search(r'\{\{(?:Ailment|Status|Ailments)\|([^}|]+)', part)
        if m:
            name = m.group(1).strip()
            rest = part[m.end():]
        else:
            m2 = re.match(r'([A-Z][A-Za-z ]+?)\s*(\(.*)?$', re.sub(r'\[\[|\]\]', '', part))
            if not m2:
                continue
            name, rest = m2.group(1).strip(), m2.group(2) or ''
        name = ALIAS.get(name, name)
        rest = re.sub(r'^\}\}', '', rest).strip()
        ok = gen_ok(rest, game) if rest else None
        if ok is False:
            continue
        if name not in EXISTS[GEN[game]]:
            continue
        # keep a note that is not about games, like "When underwater"
        note = re.sub(r'\{\{GameLink\|[^}]*\}\}', '', rest)
        note = re.sub(r'\{\{Small\|([^}]*)\}\}', r'\1', note)
        note = re.sub(r'\[\[(?:[^]|]*\|)?([^]]*)\]\]', r'\1', note)
        note = re.sub(r'\((?:[^)]*Gen[^)]*|MH3U |MH[A-Za-z0-9 ,/+]*)\)', '', note).replace('MH3U ', '').strip(' ()')
        if any(a == name for a, _ in out):
            continue
        out.append([name, note or None])
    return out


def main():
    folder = sys.argv[1]
    src = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'monster_ailments.json')
    raw = json.load(open(src, encoding='utf-8'))['monsters']
    for game in ('mhfu', 'mh3u'):
        path = os.path.join(folder, game + '.json')
        D = json.load(open(path, encoding='utf-8'))
        n = 0
        for m in D.get('monsters', []):
            r = raw.get(m['n'])
            ail = parse(r[1] if r else None, game)
            if ail:
                m['ail'] = ail
                n += 1
            else:
                m.pop('ail', None)
        json.dump(D, open(path, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
        print(f'{game}: {n} monsters with ailments')


if __name__ == '__main__':
    main()
