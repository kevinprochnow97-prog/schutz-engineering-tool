"""
werkzeuge/pruefe_spec.py - Prueft die PyInstaller-.spec gegen den Stand des Repos
Herstellerneutrales Schutz-Engineering-Tool | HSU Hamburg

Warum: Die .spec liegt nicht im Repo (Hauptordner 15files). Jedes neue Modul muss dort
von Hand in hiddenimports eingetragen werden, sonst fehlt es in der exe (der Import-Scanner
von streamlit-desktop-app/PyInstaller sieht die Tabs nicht zuverlaessig). Das Skript nimmt
diese Fleissarbeit ab und findet Luecken, bevor ein Build fehlschlaegt.

Aufruf (im Repo-Ordner):
    python werkzeuge\\pruefe_spec.py ..\\<Name>.spec

Prueft:
  1. hiddenimports: alle Programm-Module des Repos (tab_*, calc_*, konstanten_*, netz_*,
     utils, ui) stehen drin. Tests und werkzeuge/ gehoeren nicht hinein. app.py fehlt
     bewusst: Streamlit startet es als Skript (es steht in datas), es wird nicht importiert.
  2. datas: jedes Beispielnetz (*.json in beispielnetze/), entweder ueber den ganzen Ordner
     oder einzeln. Der Netz-Tab laedt alle drei (Referenz, Ring, Erdfehler NOE).
  3. excludes: pandapower steht drin. netz_gegenpruefung importiert pandapower optional;
     ohne den Ausschluss packt PyInstaller es samt scipy mit ein, sobald es lokal
     installiert ist (Entscheidung 30.11.2026: pandapower nicht in der exe).

Gibt am Ende die vollstaendige hiddenimports-Liste zum Einfuegen aus. Aendert die .spec nicht.
Exit-Code 0 = alles da, 1 = etwas fehlt.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PRAEFIXE = ("tab_", "calc_", "konstanten_", "netz_")
EINZELN = ("utils", "ui")
NICHT_IN_EXE = ("pandapower",)


def programm_module(repo: Path = REPO) -> list:
    """Alle Module, die zur App gehoeren (ohne Tests und Werkzeuge), sortiert."""
    namen = []
    for f in repo.glob("*.py"):
        n = f.stem
        if n.startswith("test_"):
            continue
        if n in EINZELN or n.startswith(PRAEFIXE):
            namen.append(n)
    return sorted(namen)


def _liste_aus_spec(text: str, name: str) -> list | None:
    """Liest eine Liste wie hiddenimports=[...] aus dem .spec-Text. None, wenn nicht gefunden."""
    m = re.search(rf"\b{name}\s*=\s*\[", text)
    if not m:
        return None
    start = m.end() - 1
    tiefe = 0
    for i in range(start, len(text)):
        if text[i] == "[":
            tiefe += 1
        elif text[i] == "]":
            tiefe -= 1
            if tiefe == 0:
                try:
                    return ast.literal_eval(text[start:i + 1])
                except (ValueError, SyntaxError):
                    return None       # z. B. Variablen oder Funktionsaufrufe in der Liste
    return None


def pruefe(spec_text: str, repo: Path = REPO) -> dict:
    """Ergebnis als Dict: fehlende Module, Daten, Ausschluss. Wirft nicht."""
    hidden = _liste_aus_spec(spec_text, "hiddenimports")
    datas = _liste_aus_spec(spec_text, "datas")
    excl = _liste_aus_spec(spec_text, "excludes")
    soll = programm_module(repo)
    erg = {
        "soll": soll,
        "hidden_lesbar": hidden is not None,
        "fehlt_hidden": [] if hidden is None else [m for m in soll if m not in hidden],
        "ueberzaehlig": [] if hidden is None else
                        [m for m in hidden if isinstance(m, str) and m.startswith(PRAEFIXE)
                         and m not in soll],
        "datas_lesbar": datas is not None,
        "fehlt_daten": [],
        "pandapower_ausgeschlossen": excl is not None and all(x in excl for x in NICHT_IN_EXE),
        "pandapower_in_hidden": hidden is not None and any(
            isinstance(m, str) and m.split(".")[0] in NICHT_IN_EXE for m in hidden),
    }
    netze = sorted(f.name for f in (repo / "beispielnetze").glob("*.json"))
    if datas is None:
        # nicht literal lesbar (z. B. collect_data_files): wenigstens im Text suchen
        ordner = re.search(r"['\"][^'\"]*beispielnetze[/\\]*['\"]", spec_text) is not None
        erg["fehlt_daten"] = [] if ordner else [n for n in netze if n not in spec_text]
    else:
        quellen = [str(d[0] if isinstance(d, (tuple, list)) and d else d).replace("\\", "/").rstrip("/")
                   for d in datas]
        ordner = any(q.split("/")[-1] == "beispielnetze" for q in quellen)
        if not ordner:
            erg["fehlt_daten"] = [n for n in netze
                                  if not any(q.split("/")[-1] in (n, "*.json") and "beispielnetze" in q
                                             for q in quellen)]
    erg["fehlt_daten"] = [f"beispielnetze/{n}" for n in erg["fehlt_daten"]]
    return erg


def _ausgabe(erg: dict) -> int:
    ok = True
    print("── 1. hiddenimports ──")
    if not erg["hidden_lesbar"]:
        ok = False
        print("  Liste nicht lesbar (fehlt oder enthält Variablen). Bitte den Block unten verwenden.")
    elif erg["fehlt_hidden"]:
        ok = False
        print("  Es fehlen:", ", ".join(erg["fehlt_hidden"]))
    else:
        print("  Vollständig.")
    if erg["ueberzaehlig"]:
        print("  Hinweis, nicht mehr im Repo:", ", ".join(erg["ueberzaehlig"]))
    if erg["pandapower_in_hidden"]:
        ok = False
        print("  pandapower steht in hiddenimports, bitte entfernen.")

    print("── 2. datas ──")
    if not erg["fehlt_daten"]:
        print("  Alle Beispielnetze sind eingebunden.")
    else:
        ok = False
        print("  Es fehlen:", ", ".join(erg["fehlt_daten"]))
        print("  Am einfachsten den ganzen Ordner in datas aufnehmen:  ('beispielnetze', 'beispielnetze')")

    print("── 3. excludes ──")
    if erg["pandapower_ausgeschlossen"]:
        print("  pandapower ist ausgeschlossen.")
    else:
        ok = False
        print("  pandapower fehlt in excludes. Ergänzen:  excludes=['pandapower']")

    print("\n── Block zum Einfügen (ersetzt die bisherige hiddenimports-Liste) ──")
    zeilen = ",\n".join(f"        '{m}'" for m in erg["soll"])
    print(f"    hiddenimports=[\n{zeilen},\n    ],")
    print("\nErgebnis:", "alles da" if ok else "bitte ergänzen (siehe oben)")
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    pfad = Path(sys.argv[1])
    if not pfad.is_file():
        print(f"Datei nicht gefunden: {pfad}")
        sys.exit(2)
    sys.exit(_ausgabe(pruefe(pfad.read_text(encoding="utf-8", errors="replace"))))
