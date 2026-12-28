# play/build.py
"""
Put the game's page together: play/template.html, its first level, and the whole
neighborhood for the last screen, as page/drawing.json has it. Writes play/index.html,
one file that asks nothing of any other site.

The page is online at https://ulyssegagne.com/cap-rouge/essayer/: its copy is in the
repository of ulyssegagne.com, in public/cap-rouge/essayer/.

Run from the repository's folder: python play/build.py
"""

import json


def main():
    with open("play/level-1.json", encoding="utf-8") as f:
        level = json.load(f)
    level.pop("about")
    with open("page/drawing.json", encoding="utf-8") as f:
        drawing = json.load(f)
    with open("play/template.html", encoding="utf-8") as f:
        page = f.read()

    for name, value in {
        "LEVEL": json.dumps(level, ensure_ascii=False, separators=(",", ":")),
        "FRAME": json.dumps(drawing["frame"]),
        "WATER": drawing["river"],
        "TOWN": drawing["route"] + drawing["third_streets"] + drawing["dead_ends"],
    }.items():
        page = page.replace(f"%%{name}%%", value)
    assert "%%" not in page
    with open("play/index.html", "w", encoding="utf-8") as f:
        f.write(page)
    print(f"play/index.html: {len(page.encode()) / 1024:.0f} KB")


if __name__ == "__main__":
    main()
