#!/bin/sh
# Build "Deadline display pack X.Y.zip": the app and a READ ME, for installing by copying the app's folder into
# Home Assistant's "addons" share. Run it from anywhere:   sh tools/make_pack.sh
#
# The pack is written to out/, which git ignores. Before it builds anything it checks that the version numbers
# agree, that Home Assistant can read the settings files, that the READ ME is for this version, and that the
# display's file is still the one displays are running (display software 1.10.1). If the display's file is changed
# on purpose, every display has to be loaded again: say so in the READ ME, and put the file's new sha256 here.
set -e
cd "$(dirname "$0")/.."
DISPLAY_FILE_SHA256=9507286af4ce8e496cc1f3c3220c0f250ddcb9f3d51fb9cb3fa882ce281f4443
B=deadline_board
V=$(sed -n 's/^version: "\(.*\)"$/\1/p' $B/config.yaml)
[ -n "$V" ] || { echo "no version in $B/config.yaml"; exit 1; }
PACK=${V%.0}                                      # 1.10.0 is pack 1.10
grep -q "^VERSION = \"$V\"" $B/app/board.py || { echo "VERSION in board.py is not $V"; exit 1; }
[ "$(grep -m1 '^## ' $B/CHANGELOG.md | cut -d' ' -f2)" = "$V" ] || { echo "the first entry of CHANGELOG.md is not $V"; exit 1; }
cmp -s $B/DOCS.md $B/README.md || { echo "DOCS.md and README.md of the app differ"; exit 1; }
[ "$(sha256sum $B/app/display/reterminal-e1002.yaml | cut -d' ' -f1)" = "$DISPLAY_FILE_SHA256" ] \
  || { echo "the display's file has changed: see the note at the top of this script"; exit 1; }
head -1 tools/READ_ME_FIRST.txt | grep -q "^DEADLINE DISPLAY PACK $PACK\$" \
  || { echo "tools/READ_ME_FIRST.txt is not written for pack $PACK"; exit 1; }
python3 -I -c "import json; [json.load(open('$B/app/' + f)) for f in ('starter.json', 'starter.barebones.json')]"
python3 -I -m py_compile $B/app/board.py $B/app/workbook.py $B/app/colours.py
# every YAML file Home Assistant reads must parse, and every setting must have a name and a description
python3 - <<'PY'
import sys, yaml
base = "deadline_board/"
config = yaml.safe_load(open(base + "config.yaml", encoding="utf-8"))
words = yaml.safe_load(open(base + "translations/en.yaml", encoding="utf-8"))
yaml.safe_load(open("repository.yaml", encoding="utf-8"))
if set(words["configuration"]) != set(config["schema"]) or not set(config["options"]) <= set(config["schema"]):
    sys.exit("the settings and their wording do not match")
for key, entry in words["configuration"].items():
    if set(entry) != {"name", "description"} or not all(isinstance(v, str) and v.strip() for v in entry.values()):
        sys.exit("the wording of %s is incomplete" % key)
print("settings files read correctly:", len(config["schema"]), "settings")
PY
P="out/pack/Deadline display pack"
rm -rf out/pack && mkdir -p "$P"
cp -r $B "$P/deadline_board"
find out/pack -name '__pycache__' -prune -exec rm -rf {} +
cp tools/READ_ME_FIRST.txt "$P/READ ME FIRST.txt"
ZIP="Deadline display pack $PACK.zip"
(cd out/pack && rm -f "../$ZIP" && zip -q -r -X "../$ZIP" "Deadline display pack")
rm -rf out/pack
unzip -l "out/$ZIP" | tail -24
echo "built out/$ZIP for version $V"
