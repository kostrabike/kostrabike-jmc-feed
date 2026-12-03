import os
import re
import urllib.request
import xml.etree.ElementTree as ET

# ====== NASTAVENIE ======
SOURCE_FEED_URL = "https://www.jmctrading.sk/inet/xml/zbozi.xml"
OUTPUT_FILE = "docs/clean_feed.xml"
BRAND_FILTER = "rozzo"  # nechá iba produkty, ktoré majú toto slovo v CATEGORYTEXT
# ========================

# Český názov vo feede -> slovenský názov parametra
COMPONENT_MAP = {
    "Rám": "Rám",
    "Vidlice": "Vidlica",
    "Tlumič": "Tlmič",
    "Hlavové složení": "Hlavové zloženie",
    "Přehazovačka": "Prehadzovačka",
    "Přesmykač": "Prešmykač",
    "Řazení": "Radenie",
    "Brzdy": "Brzdy",
    "Kotouče": "Kotúče",
    "Kliky": "Kľuky",
    "Středové složení": "Stredové zloženie",
    "Řidítka": "Riadidlá",
    "Představec": "Predstavec",
    "Sedlovka": "Sedlovka",
    "Sedlo": "Sedlo",
    "Řetěz": "Reťaz",
    "Kazeta": "Kazeta",
    "Výplety": "Kolesá",
    "Ráfky": "Ráfiky",
    "Náboje": "Náboje",
    "Pláště": "Plášte",
    "Hmotnost": "Hmotnosť",
    "Motor": "Motor",
    "Baterie": "Batéria",
    "Displej": "Displej",
}

SADY = {
    "tiagra": "Shimano Tiagra",
    "105": "Shimano 105",
    "ultegra": "Shimano Ultegra",
    "dura-ace": "Shimano Dura-Ace",
    "sora": "Shimano Sora",
    "claris": "Shimano Claris",
    "grx": "Shimano GRX",
    "deore": "Shimano Deore",
    "slx": "Shimano SLX",
    "xtr": "Shimano XTR",
    "xt": "Shimano XT",
    "cues": "Shimano CUES",
    "eagle": "SRAM Eagle",
    "apex": "SRAM Apex",
    "rival": "SRAM Rival",
    "force": "SRAM Force",
}

keys_pattern = "|".join(re.escape(k) for k in COMPONENT_MAP)
REGEX = re.compile(rf"({keys_pattern}):\s*(.*?)(?=(?:{keys_pattern}):|$)", re.DOTALL)


def parse_description(text):
    params = {}
    for cz_key, value in REGEX.findall(text or ""):
        params[COMPONENT_MAP[cz_key]] = " ".join(value.split())
    return params


def extract_filters(name, params):
    f = {}
    ram = params.get("Rám", "").lower()
    if "karbon" in ram or "carbon" in ram:
        f["Materiál rámu"] = "Karbón"
    elif re.search(r"\b(alu|alloy|hliník|hlinik)", ram):
        f["Materiál rámu"] = "Hliník"
    elif "ocel" in ram or "oceľ" in ram or "steel" in ram:
        f["Materiál rámu"] = "Oceľ"

    haystack = " ".join([name, params.get("Přehazovačka", ""), params.get("Prehadzovačka", ""),
                         params.get("Radenie", "")]).lower()
    for key, label in SADY.items():
        if re.search(rf"(?<![\w-]){re.escape(key)}(?![\w-])", haystack):
            f["Sada komponentov"] = label
            break

    m = re.search(r"(\d{3})\s*mm", name.lower())
    if m:
        f["Veľkosť rámu"] = f"{m.group(1)} mm"
    return f


def build_html(name, params, filters):
    rows = "".join(
        f"<tr><td style='padding:6px 12px;border-bottom:1px solid #eee;'><strong>{k}</strong></td>"
        f"<td style='padding:6px 12px;border-bottom:1px solid #eee;'>{v}</td></tr>"
        for k, v in params.items()
    )
    sada = filters.get("Sada komponentov", "overenými komponentmi")
    intro = (f"<p>Hľadáš stroj, ktorý ťa podrží v každom stúpaní a dá ti čistý <strong>flow</strong> na asfalte? "
             f"<strong>{name}</strong> stojí na sade <strong>{sada}</strong>. "
             f"Ty sa sústreď na jazdu, o zvyšok sa postará bike.</p>")
    return (intro + "<h3>Technická špecifikácia</h3>"
            f"<table style='width:100%;border-collapse:collapse;'><tbody>{rows}</tbody></table>")


def filter_brand(root, brand):
    """Odstráni všetky SHOPITEM, ktoré nemajú značku v CATEGORYTEXT."""
    removed = 0
    for parent in list(root.iter()):
        for item in list(parent.findall("SHOPITEM")):
            category = (item.findtext("CATEGORYTEXT") or "").lower()
            if brand.lower() not in category:
                parent.remove(item)
                removed += 1
    return removed


def main():
    req = urllib.request.Request(SOURCE_FEED_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()

    root = ET.fromstring(data)

    # --- FILTER: iba značka z BRAND_FILTER ---
    total_before = len(list(root.iter("SHOPITEM")))
    removed = filter_brand(root, BRAND_FILTER)
    total_after = len(list(root.iter("SHOPITEM")))
    print(f"Filter '{BRAND_FILTER}': {total_before} -> {total_after} produktov (odstránených {removed})")

    # poistka: prázdny feed radšej nepublikuj, nech workflow spadne a ostane posledný funkčný feed
    if total_after == 0:
        raise SystemExit(f"Po filtri '{BRAND_FILTER}' nezostal žiadny produkt, feed sa neprepíše.")

    done = skipped = 0

    for item in root.iter("SHOPITEM"):
        desc_el = item.find("DESCRIPTION")
        prod_el = item.find("PRODUCT")
        desc = desc_el.text if desc_el is not None and desc_el.text else ""
        name = prod_el.text if prod_el is not None and prod_el.text else ""

        params = parse_description(desc)
        if not params:
            skipped += 1
            continue

        filters = extract_filters(name, params)
        desc_el.text = build_html(name, params, filters)

        for k, v in {**params, **filters}.items():
            p = ET.SubElement(item, "PARAM")
            ET.SubElement(p, "PARAM_NAME").text = k
            ET.SubElement(p, "VAL").text = v
        done += 1

    os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    tree.write(OUTPUT_FILE, encoding="utf-8", xml_declaration=True)
    print(f"Hotovo. Spracovaných: {done}, preskočených (bez parametrov): {skipped}")


if __name__ == "__main__":
    main()
