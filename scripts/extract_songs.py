
import json
import subprocess
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
BUNDLE = BASE_DIR / "js_bundles" / "maimai-D8GeV0O0.js"
OUTPUT = BASE_DIR / "data" / "maimai-songs.json"

# Use Node.js to extract the exported song object.
node_script = r"""
const fs = require("fs");
const vm = require("vm");

const source = fs.readFileSync(process.argv[1], "utf8");

// Convert the ESM export into a CommonJS-compatible assignment.
// The bundle's final export is: export { e as n, t };
const transformed = source.replace(
    /export\s*\{\s*e\s+as\s+n\s*,\s*t\s*\}\s*;?\s*$/,
    "globalThis.__songs = e;"
);

if (transformed === source) {
    throw new Error("Could not locate the expected export declaration.");
}

const context = {};
vm.createContext(context);
vm.runInContext(transformed, context);

if (!context.__songs) {
    throw new Error("Song data was not exported.");
}

process.stdout.write(JSON.stringify(context.__songs));
"""

result = subprocess.run(
    ["node", "-e", node_script, str(BUNDLE)],
    capture_output=True,
    text=True,
    check=True
)

songs = json.loads(result.stdout)

OUTPUT.write_text(
    json.dumps(songs, ensure_ascii=False, indent=2),
    encoding="utf-8"
)

print(f"Extracted {len(songs)} songs")
print(f"Saved to: {OUTPUT}")

song = songs.get("11820")

if song:
    print("\nVerification: 11820")
    print(json.dumps(song, ensure_ascii=False, indent=2))
else:
    print("\nWarning: Song 11820 not found.")
