"""
test_pruefe_spec.py - Pruefungen fuer werkzeuge/pruefe_spec.py (Abgleich .spec <-> Repo)
Herstellerneutrales Schutz-Engineering-Tool | HSU Hamburg

Aufruf:  python test_pruefe_spec.py   oder   pytest test_pruefe_spec.py
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

HIER = Path(__file__).parent
_spec = importlib.util.spec_from_file_location("pruefe_spec", HIER / "werkzeuge" / "pruefe_spec.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)


def _spec_text(hidden, datas, excludes="[]"):
    return (f"a = Analysis(['run.py'],\n    datas={datas},\n    hiddenimports={hidden!r},\n"
            f"    hookspath=[],\n    excludes={excludes},\n)\n")


def test_module_aus_dem_repo():
    soll = P.programm_module()
    # Jedes Programm-Modul im Repo ist erfasst, Tests und app.py nicht
    erwartet = sorted(f.stem for f in HIER.glob("*.py")
                      if not f.stem.startswith("test_") and f.stem != "app")
    assert soll == erwartet
    for m in ("netz_schutzrollen", "netz_herkunft", "netz_gegenpruefung", "tab_netz", "utils", "ui"):
        assert m in soll, m
    assert not any(m.startswith("test_") for m in soll) and "app" not in soll
    print(f"Modulliste OK: {len(soll)} Programm-Module.")


def test_vollstaendige_spec():
    t = _spec_text(["streamlit", *P.programm_module()], "[('app.py', '.'), ('beispielnetze', 'beispielnetze')]",
                   "['pandapower']")
    e = P.pruefe(t)
    assert e["hidden_lesbar"] and e["fehlt_hidden"] == [] and e["fehlt_daten"] == []
    assert e["pandapower_ausgeschlossen"] and not e["pandapower_in_hidden"]
    print("Vollständige .spec OK.")


def test_luecken_werden_gefunden():
    t = _spec_text(["streamlit", "tab_netz", "netz_modell", "pandapower"],
                   "[('beispielnetze/industrie_10kV.json', 'beispielnetze')]")
    e = P.pruefe(t)
    assert "netz_gegenpruefung" in e["fehlt_hidden"] and "netz_modell" not in e["fehlt_hidden"]
    assert e["fehlt_daten"] == ["beispielnetze/industrie_10kV_noe.json",
                                "beispielnetze/industrie_10kV_ring.json"]
    assert not e["pandapower_ausgeschlossen"] and e["pandapower_in_hidden"]
    # Windows-Pfade, Einzeldateien
    einzeln = ", ".join(f"(r'C:\\x\\beispielnetze\\{n}', 'beispielnetze')"
                        for n in ("industrie_10kV.json", "industrie_10kV_noe.json", "industrie_10kV_ring.json"))
    assert P.pruefe(_spec_text([], f"[{einzeln}]"))["fehlt_daten"] == []
    print("Lücken OK: fehlende Module, Netze und pandapower werden gemeldet.")


def test_unlesbare_spec_wirft_nicht():
    for t in ("", "hiddenimports = mods + ['x']\ndatas = collect_data_files('beispielnetze')",
              "hiddenimports=[", "kaputt ]]] [[["):
        e = P.pruefe(t)
        assert not e["hidden_lesbar"]
    print("Unlesbare .spec OK: keine Ausnahme.")


if __name__ == "__main__":
    test_module_aus_dem_repo()
    test_vollstaendige_spec()
    test_luecken_werden_gefunden()
    test_unlesbare_spec_wirft_nicht()
    print("\nAlle Prüfungen bestanden.")
