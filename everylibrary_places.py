#!/usr/bin/env python3
"""
everylibrary_places.py: find Google's own Maps entry for a library at posting time.

One Places API (New) text search for the library about to be posted. The place ID
is kept only when Google's address carries the roster's full postcode AND the
place looks like the same library (its name says "library" or shares a word with
the roster's name). Anything else, including a missing key, a quota error or a
network failure, returns no place and the post keeps the coordinate pin.

Only the place ID and the date checked are stored (data/google_places.json),
never Google's name or address. A definite "no match" is remembered so the same
library is not searched twice; an error is NOT remembered, so it is retried.

The key is a Maps Demo Key (100 lookups a day, no billing) in the Keychain as
google-maps-demo-key. everycarnegie uses the same key for its own daily batch.

Usage:
    python3 everylibrary_places.py "Wandsworth Town Library" SW18   # try one by name fragment
"""
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

PLACES = Path(__file__).parent / 'data' / 'google_places.json'
KEYCHAIN_SERVICE = 'google-maps-demo-key'
FILL_WORDS = {'library', 'libraries', 'the', 'and', 'of', 'community', 'centre', 'center',
              'hub', 'town', 'city', 'branch', 'st', 'saint'}


def words(text):
    return re.findall(r'[a-z0-9]+', (text or '').lower())


def squash_postcode(text):
    return re.sub(r'\s+', '', text or '').upper()


def looks_like_it(row_name, place_name):
    """The place is a library, or shares a distinctive word with the roster's name."""
    place = set(words(place_name))
    if place & {'library', 'libraries', 'bibliotheca', 'llyfrgell'}:
        return True
    return bool((set(words(row_name)) - FILL_WORDS) & place)


def matches(row, place):
    """True when Google's address has the roster's whole postcode and the name fits."""
    postcode = squash_postcode(row.get('postcode'))
    if len(postcode) < 5:
        return False
    found = squash_postcode(place.get('formattedAddress'))
    if postcode not in found:
        return False
    return looks_like_it(row.get('name'), (place.get('displayName') or {}).get('text'))


def query_for(row):
    parts = [row.get('name', '').strip(), (row.get('address') or '').strip(),
             (row.get('postcode') or '').strip()]
    return ', '.join(p for p in parts if p)


def search(query, key):
    req = urllib.request.Request(
        'https://places.googleapis.com/v1/places:searchText',
        data=json.dumps({'textQuery': query, 'regionCode': 'GB'}).encode(),
        headers={'Content-Type': 'application/json', 'X-Goog-Api-Key': key,
                 'X-Goog-FieldMask': 'places.id,places.formattedAddress,places.displayName'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r).get('places', [])


def load_store():
    try:
        return json.loads(PLACES.read_text())
    except (OSError, ValueError):
        return {}


def save_store(store):
    tmp = PLACES.with_name(PLACES.name + '.tmp')
    tmp.write_text(json.dumps(store, indent=1, sort_keys=True))
    os.replace(tmp, PLACES)


def api_key():
    out = subprocess.run(['security', 'find-generic-password', '-s', KEYCHAIN_SERVICE, '-w'],
                         capture_output=True, text=True, timeout=15)
    return out.stdout.strip() if out.returncode == 0 else ''


def place_id(row, lib_id):
    """The matched place ID for this library, or None. Never raises."""
    store = load_store()
    if lib_id in store:
        return store[lib_id].get('place_id')
    try:
        key = api_key()
        if not key:
            return None
        found = search(query_for(row), key)
    except Exception as e:                      # quota, key, network: retry next time
        print(f'places lookup skipped: {e}', file=sys.stderr)
        return None
    hit = next((p['id'] for p in found if matches(row, p)), None)
    store[lib_id] = {'place_id': hit, 'checked': date.today().isoformat()}
    try:
        save_store(store)
    except OSError as e:
        print(f'places cache not saved: {e}', file=sys.stderr)
    return hit


def pin_url(row):
    lat, lon = (row.get('lat') or '').strip(), (row.get('lon') or '').strip()
    return f'https://www.google.com/maps?q={lat},{lon}' if lat and lon else ''


def map_url(row, lib_id):
    """Google's entry for the library where matched, else the coordinate pin, else ''."""
    pid = place_id(row, lib_id)
    if pid:
        return 'https://www.google.com/maps/search/?' + urllib.parse.urlencode(
            {'api': 1, 'query': query_for(row), 'query_place_id': pid})
    return pin_url(row)


if __name__ == '__main__':
    # Read-only check: searches and reports, never touches the cache.
    import csv
    import random
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    with open(Path(__file__).parent / 'data' / 'uk_libraries_final.csv') as f:
        rows = list(csv.DictReader(f))
    random.Random(1).shuffle(rows)
    key = api_key()
    hits = 0
    for r in rows[:n]:
        found = search(query_for(r), key)
        ok = next((p for p in found if matches(r, p)), None)
        hits += bool(ok)
        top = found[0] if found else {}
        print('MATCH ' if ok else 'none  ', r['name'], '|', r['postcode'], '| top:',
              (top.get('displayName') or {}).get('text'), '|', top.get('formattedAddress'))
    print(f'{hits}/{n} matched')
