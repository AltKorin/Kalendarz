"""Przeprowadzka lokalu między instalacjami Kalendarza (np. samiswoi.sudomie.pl → kalendarz.sudomie.pl).

eksportuj(lokal) → słownik JSON (ustawienia, logo, menu z etapami i pozycjami, przyjęcia, stoliki, rezerwacje);
importuj(dane, firma) → lokal tej firmy w docelowej bazie.

Prawa (tests/test_przenosiny_laws.py):
- round-trip: eksportuj(importuj(eksportuj(x))) == eksportuj(x) — nic nie ginie i nic się nie zmienia (wyjątek: nazwa
  pliku logo, gdy magazyn ma już plik o tej nazwie — treść logo ta sama),
- import wszystko albo nic (transakcja): błąd w środku = docelowa baza bez zmian,
- import tylko do lokalu bez danych: lokal firmy z choć jednym menu/przyjęciem/stolikiem/rezerwacją = ValueError
  (drugie uruchomienie nie dubluje danych); pusty lokal, który założyło logowanie przez Konto, zostaje i jest wypełniany,
- nieznana wersja pliku = ValueError.

Nie przenosimy: kont i członkostw (w docelowej instalacji nadaje je logowanie przez Konto), akceptacji regulaminu
(lokal akceptuje go w nowej instalacji) ani historii zmian (zostaje w kopii bazy źródłowej).
"""
import base64

from django.core.files.base import ContentFile
from django.db import transaction

from przyjecia.models import Etap, Lokal, Menu, Pozycja, Przyjecie, Rezerwacja, Stolik

WERSJA = 1
POMIN_LOKALU = ("firma", "demo_do", "logo")


def _pola(obj, pomin=()):
    return {f.name: None if f.value_from_object(obj) is None else f.value_to_string(obj)
            for f in obj._meta.concrete_fields if not f.primary_key and not f.is_relation and f.name not in pomin}


def _ustaw(obj, pola):
    for nazwa, wartosc in pola.items():
        setattr(obj, nazwa, obj._meta.get_field(nazwa).to_python(wartosc))
    return obj


def _zapisz(obj, pola):
    """Zapis z polami; `utworzono` (auto_now_add) przywracamy osobno, bo save() je nadpisuje."""
    _ustaw(obj, pola).save()
    if "utworzono" in pola:
        _ustaw(obj, {"utworzono": pola["utworzono"]})
        type(obj).objects.filter(pk=obj.pk).update(utworzono=obj.utworzono)
    return obj


def eksportuj(lokal):
    logo = None
    if lokal.logo:
        with lokal.logo.open("rb") as f:
            logo = {"nazwa": lokal.logo.name.rsplit("/", 1)[-1], "dane": base64.b64encode(f.read()).decode()}
    return {
        "wersja": WERSJA,
        "lokal": _pola(lokal, POMIN_LOKALU),
        "logo": logo,
        "menu": [{**_pola(m), "etapy": [{**_pola(e), "pozycje": [_pola(p) for p in e.pozycje.order_by("kolejnosc", "id")]}
                                         for e in m.etapy.order_by("po_min", "id")]}
                 for m in lokal.menu.order_by("nazwa")],
        "przyjecia": [{**_pola(p), "menu": p.menu.nazwa if p.menu else None} for p in lokal.przyjecia.order_by("id")],
        "stoliki": [_pola(s) for s in lokal.stoliki.order_by("numer")],
        "rezerwacje": [{**_pola(r), "stoliki": sorted(r.stoliki.values_list("numer", flat=True))}
                       for r in lokal.rezerwacje.order_by("id")],
    }


def ma_dane(lokal):
    return any(qs.exists() for qs in (lokal.menu, lokal.przyjecia, lokal.stoliki, lokal.rezerwacje))


@transaction.atomic
def importuj(dane, firma):
    if dane.get("wersja") != WERSJA:
        raise ValueError(f"Nieznana wersja pliku: {dane.get('wersja')!r} (obsługiwana: {WERSJA}).")
    lokal = Lokal.objects.filter(firma=firma).first() if firma else None
    if lokal and ma_dane(lokal):
        raise ValueError(f"Lokal „{lokal.nazwa}” (firma {firma}) ma już dane — import tylko do pustego lokalu.")
    lokal = _ustaw(lokal or Lokal(firma=firma or None), dane["lokal"])
    if dane.get("logo"):
        lokal.logo.save(dane["logo"]["nazwa"], ContentFile(base64.b64decode(dane["logo"]["dane"])), save=False)
    _zapisz(lokal, {"utworzono": dane["lokal"]["utworzono"]} if "utworzono" in dane["lokal"] else {})

    menu = {}
    for m in dane["menu"]:
        menu[m["nazwa"]] = _zapisz(Menu(lokal=lokal), {k: v for k, v in m.items() if k != "etapy"})
        for e in m["etapy"]:
            etap = _zapisz(Etap(menu=menu[m["nazwa"]]), {k: v for k, v in e.items() if k != "pozycje"})
            for p in e["pozycje"]:
                _zapisz(Pozycja(etap=etap), p)
    for p in dane["przyjecia"]:
        _zapisz(Przyjecie(lokal=lokal, menu=menu.get(p["menu"])), {k: v for k, v in p.items() if k != "menu"})
    stoliki = {s["numer"]: _zapisz(Stolik(lokal=lokal), s) for s in dane["stoliki"]}
    for r in dane["rezerwacje"]:
        _zapisz(Rezerwacja(lokal=lokal), {k: v for k, v in r.items() if k != "stoliki"}) \
            .stoliki.set([stoliki[n] for n in r["stoliki"]])
    return lokal
