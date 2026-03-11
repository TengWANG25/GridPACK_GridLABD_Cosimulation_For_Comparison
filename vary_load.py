import re
from pathlib import Path

glm_path = Path("IEEE_8500node.glm")
text = glm_path.read_text(errors="ignore")

# --- Load profile multipliers (single-run visible within 60s) ---
# time(s), multiplier
profile = [
    (0,   1.00),
    (10,  1.05),
    (20,  0.95),
    (30,  1.08),
    (40,  1.00),
]

# Helper: parse simple complex strings like "1945+487.5j" or "1945-487.5j"
def parse_complex_str(s):
    s = s.strip().rstrip(";").replace(" ", "")
    # remove quotes if any
    s = s.strip('"').strip("'")
    # GridLAB-D style uses j
    try:
        return complex(s.replace("j", "j"))
    except Exception:
        return None

# Find triplex_node objects and their names / power_1 / power_12
obj_pat = re.compile(r'object\s+triplex_node\s*\{(.*?)\}', re.S)
name_pat = re.compile(r'\bname\s+"?([^";]+)"?\s*;')
p1_pat = re.compile(r'\bpower_1\s+([^;]+);')
p12_pat = re.compile(r'\bpower_12\s+([^;]+);')

players_to_append = []
count = 0

for m in obj_pat.finditer(text):
    block = m.group(1)

    name_m = name_pat.search(block)
    if not name_m:
        continue
    name = name_m.group(1).strip()

    for prop, pat in [("power_1", p1_pat), ("power_12", p12_pat)]:
        pm = pat.search(block)
        if not pm:
            continue

        base_str = pm.group(1).strip()
        base_c = parse_complex_str(base_str)
        if base_c is None:
            # skip expressions / unsupported formats
            continue

        # Skip zero loads
        if abs(base_c) < 1e-9:
            continue

        # Create a player file for this object/property
        safe_name = re.sub(r'[^A-Za-z0-9_]+', '_', name)
        player_file = f"players/{safe_name}_{prop}.player"
        Path("players").mkdir(exist_ok=True)

        with open(player_file, "w") as f:
            # first line absolute time, later lines relative
            t0, m0 = profile[0]
            c0 = base_c * m0
            f.write(f"2000-09-01 12:00:00,{c0.real:.6f}{c0.imag:+.6f}j\n")
            prev_t = t0
            for t, mult in profile[1:]:
                dt = t - prev_t
                c = base_c * mult
                f.write(f"+{dt}s,{c.real:.6f}{c.imag:+.6f}j\n")
                prev_t = t

        players_to_append.append(f'''
object player {{
    parent "{name}";
    property {prop};
    file "{player_file}";
}}
''')
        count += 1

# Append players at end of GLM
patched = text + "\n\n// ==== Auto-generated players for varying triplex loads ====\n" + "".join(players_to_append)
out_path = Path("IEEE_8500node_allvary.glm")
out_path.write_text(patched)

print(f"Generated {count} player bindings.")
print(f"Patched GLM written to: {out_path}")
print("Player files stored in ./players/")