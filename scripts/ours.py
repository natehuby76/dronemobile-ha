"""Mark this copy as ours: version, links and a note on top of the README. Safe to run again."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/natehuby76/dronemobile-ha"
START, END = "<!-- ours -->\n", "<!-- /ours -->\n\n"
NOTE = """> **This is a modified copy** of [bjhiltbrand/drone_mobile_home_assistant](https://github.com/bjhiltbrand/drone_mobile_home_assistant) (MIT License).
> It follows the original's releases by itself and adds:
> - texted two-factor codes work: the code answers the login that sent it
> - signing in again when DroneMobile asks for it
> - the options page opens on current Home Assistant versions
"""

manifest = ROOT / "custom_components/drone_mobile/manifest.json"
data = json.loads(manifest.read_text("utf-8"))
data.update(version=sys.argv[1], documentation=REPO, issue_tracker=f"{REPO}/issues", codeowners=["@natehuby76"])
manifest.write_text(json.dumps(data, indent=2) + "\n", "utf-8", newline="\n")

readme = ROOT / "README.md"
text = re.sub(re.escape(START) + ".*?" + re.escape(END), "", readme.read_text("utf-8"), flags=re.S)
readme.write_text(START + NOTE + END + text, "utf-8", newline="\n")
