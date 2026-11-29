"""Copy the Studio look (kit.css and kit.js beside this file) into every Studio page.

Each page holds its own copy between <!-- studio-theme:start --> and <!-- studio-theme:end -->, so the pages need nothing
new from the server. Edit kit.css or kit.js, then run:

    .venv/bin/python -I review/theme/apply.py

The Video Review editor (review/editor.html) has the same colours written out in full, with its timeline's own;
change it by hand to match. The Asset Library page can also be built as a stand-alone page to share, so it gets
these colours only when Video Review serves it (they apply under [data-studio], which its page sets in local mode)
and the shared copy keeps its own look.
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
PAGES = ["review/studio.html", "review/library.html", "grade/page.html", "radar/page.html"]
SCOPED = ["assets/browser/page.html"]
START, END = "<!-- studio-theme:start -->", "<!-- studio-theme:end -->"
FONTS = ('<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500'
         '&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap">')
SPLIT = "/* --- components --- */"


def block(scoped):
    css = (HERE / "kit.css").read_text().strip()
    if scoped:
        tokens, comps = css.split(SPLIT, 1)
        css = tokens.replace(":root", ":root[data-studio]") + SPLIT + comps
    js = (HERE / "kit.js").read_text().strip()
    return (f"{START}\n<!-- copied from review/theme/ by review/theme/apply.py: change kit.css or kit.js there, then run it -->\n"
            f"<script>\n{js}\n</script>\n{FONTS}\n<style>\n{css}\n</style>\n{END}")


def main():
    for rel, scoped in [(p, False) for p in PAGES] + [(p, True) for p in SCOPED]:
        f = ROOT / rel
        text = f.read_text()
        new = block(scoped)
        if START in text and END in text:
            a, b = text.index(START), text.index(END) + len(END)
            out = text[:a] + new + text[b:]
        else:
            i = text.index("<style>")
            out = text[:i] + new + "\n" + text[i:]
        if out != text:
            f.write_text(out)
            print("updated", rel)
        else:
            print("already current", rel)


if __name__ == "__main__":
    main()
