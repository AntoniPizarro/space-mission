import json
import re
from html import unescape
from pathlib import Path
from urllib.request import urlopen


SOURCE = "https://ssd.jpl.nasa.gov/sats/elem/"
OUTPUT = Path(__file__).resolve().parents[1] / "service" / "celestial_catalog.json"


def main():
    with urlopen(SOURCE, timeout=30) as response:
        page = response.read().decode()
    table = re.search(r'<table id="sat_elem".*?</table>', page, re.S).group()
    moons = {}
    for row in re.findall(r"<tr[^>]*>\s*<td.*?</tr>", table, re.S):
        cells = [unescape(re.sub(r"<[^>]*>", "", value)).strip()
                 for value in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        _, planet, name, code, _, frame, epoch = cells[:7]
        elements = cells[7:18]
        moons[code] = [planet, name, frame, epoch, *[float(x) if x not in ("", "-") else None for x in elements]]
    if len(moons) < 400:
        raise ValueError(f"Importación lunar incompleta: {len(moons)} filas")
    OUTPUT.write_text(json.dumps(moons, ensure_ascii=False, indent=None) + "\n", encoding="utf-8")
    print(f"{len(moons)} satélites; marcos: {sorted({row[2] for row in moons.values()})}")


if __name__ == "__main__":
    main()
