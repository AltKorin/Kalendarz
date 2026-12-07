"""Przeprowadzka lokalu między instalacjami Kalendarza (np. samiswoi.sudomie.pl → kalendarz.sudomie.pl).

eksportuj(lokal) → słownik JSON (ustawienia, logo, menu z etapami i pozycjami, przyjęcia, stoliki, rezerwacje);
importuj(dane, firma) → (lokal tej firmy w docelowej bazie, licznik dodanych/pominiętych).

Prawa (tests/test_przenosiny_laws.py):
- round-trip: eksportuj(importuj(eksportuj(x))) == eksportuj(x) — nic nie ginie i nic się nie zmienia (wyjątek: nazwa
  pliku logo, gdy magazyn ma już plik o tej nazwie — treść logo ta sama),
- import wszystko albo nic (transakcja): błąd w środku = docelowa baza bez zmian,
- import dołącza: dodaje tylko to, czego w lokalu firmy jeszcze nie ma (menu po nazwie, przyjęcie po dacie+godzinie+
  kliencie, stolik po numerze, rezerwacja po dacie+godzinie+kliencie); istniejących rekordów nie zmienia ani nie usuwa,
- idempotentny: drugi import tego samego pliku niczego nie dodaje,
- ustawienia lokalu (nazwa, logo, kolory…) z pliku tylko, gdy w celu nikt ich nie zmieniał (historia = samo
  utworzenie, np. lokal założony przy logowaniu przez Konto); inaczej zostają ustawienia celu,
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


RODZAJE = ("menu", "przyjecia", "stoliki", "rezerwacje")


def _bez(d, *klucze):
    return {k: v for k, v in d.items() if k not in klucze}


@transaction.atomic
def importuj(dane, firma):
    if dane.get("wersja") != WERSJA:
        raise ValueError(f"Nieznana wersja pliku: {dane.get('wersja')!r} (obsługiwana: {WERSJA}).")
    lokal = Lokal.objects.filter(firma=firma).first() if firma else None
    wynik = {"ustawienia": lokal is None or lokal.history.count() <= 1} | {k: [0, 0] for k in RODZAJE}
    lokal = lokal or Lokal(firma=firma or None)
    if wynik["ustawienia"]:
        _ustaw(lokal, dane["lokal"])
        if dane.get("logo"):
            lokal.logo.save(dane["logo"]["nazwa"], ContentFile(base64.b64decode(dane["logo"]["dane"])), save=False)
        _zapisz(lokal, {"utworzono": dane["lokal"]["utworzono"]} if "utworzono" in dane["lokal"] else {})

    def dolacz(rodzaj, istniejacy, utworz):
        wynik[rodzaj][istniejacy is not None] += 1
        return istniejacy if istniejacy is not None else utworz()

    def nowe_menu(m):
        menu = _zapisz(Menu(lokal=lokal), _bez(m, "etapy"))
        for e in m["etapy"]:
            etap = _zapisz(Etap(menu=menu), _bez(e, "pozycje"))
            for p in e["pozycje"]:
                _zapisz(Pozycja(etap=etap), p)
        return menu

    menu = {m["nazwa"]: dolacz("menu", lokal.menu.filter(nazwa=m["nazwa"]).first(), lambda m=m: nowe_menu(m))
            for m in dane["menu"]}
    for p in dane["przyjecia"]:
        dolacz("przyjecia", lokal.przyjecia.filter(data=p["data"], start=p["start"], klient=p["klient"]).first(),
               lambda p=p: _zapisz(Przyjecie(lokal=lokal, menu=menu.get(p["menu"])), _bez(p, "menu")))
    stoliki = {s["numer"]: dolacz("stoliki", lokal.stoliki.filter(numer=s["numer"]).first(),
                                  lambda s=s: _zapisz(Stolik(lokal=lokal), s)) for s in dane["stoliki"]}

    def nowa_rezerwacja(r):
        rez = _zapisz(Rezerwacja(lokal=lokal), _bez(r, "stoliki"))
        rez.stoliki.set([stoliki[n] for n in r["stoliki"]])
        return rez

    for r in dane["rezerwacje"]:
        dolacz("rezerwacje", lokal.rezerwacje.filter(data=r["data"], od=r["od"], klient=r["klient"]).first(),
               lambda r=r: nowa_rezerwacja(r))
    return lokal, wynik
