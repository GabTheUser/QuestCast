"""Checks that every tr("...") text in the PC app has a Russian translation, and that the
{placeholders} match.   python devtools/check_translations.py"""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from questcast.i18n import RU  # noqa: E402

# Strings passed to tr() through a variable (button tuples, error tables).
INDIRECT = ["Left eye", "Right eye", "Both", "Smooth\n6 Mbit/s · 30 fps", "Balanced\n12 Mbit/s · 60 fps",
            "Sharp\n24 Mbit/s · 60 fps", "Zoom (field of view)", "Correction strength", "Fisheye ↔ flat",
            "Eye rotation (tilt)",
            "That code isn't right. Check the code shown in the headset.",
            "This headset is already streaming to another PC."]

problems = []
used = set(INDIRECT)
for f in sorted((ROOT / "questcast").glob("*.py")):
    for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "tr" and node.args \
                and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            used.add(node.args[0].value)
for text in sorted(used):
    if text not in RU:
        problems.append(f"missing: {text!r}")
    elif set(re.findall(r"{(\w+)}", text)) != set(re.findall(r"{(\w+)}", RU[text])):
        problems.append(f"placeholders differ: {text!r}")
for key in sorted(set(RU) - used):
    problems.append(f"unused translation: {key!r}")
print("\n".join(problems) or f"OK: {len(used)} strings, all translated")
sys.exit(1 if any(p.startswith(("missing", "placeholders")) for p in problems) else 0)
