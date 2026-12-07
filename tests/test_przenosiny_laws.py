"""Prawa przyjecia/przenosiny.py (docstring modułu)."""
import json
import uuid
from datetime import date, time
from decimal import Decimal

import pytest
from django.core.files.base import ContentFile
from django.core.management import call_command
from hypothesis import HealthCheck, given, settings, strategies as st
from hypothesis.extra.django import TestCase

from przyjecia.models import Etap, Lokal, Menu, Pozycja, Przyjecie, Rezerwacja, Stolik
from przyjecia.przenosiny import eksportuj, importuj

TEKST = st.text(st.characters(codec="utf-8", exclude_categories=("Cs", "Cc")), min_size=1, max_size=30)
KWOTA = st.decimals(0, 9999, places=2)


def lokal_z_danymi(firma=None, przyjec=2, nazwa="Sami Swoi", klient="Kowalski", cena=Decimal("120.00")):
    lokal = Lokal.objects.create(nazwa=nazwa, firma=firma, kolory={"glowny": "#123456"}, sala="Bankietowa")
    lokal.logo.save("logo.png", ContentFile(b"\x89PNG fake"), save=True)
    menu = Menu.objects.create(lokal=lokal, nazwa="Menu 1", cena_os=cena, cena_dziecko=None)
    etap = Etap.objects.create(menu=menu, po_min=-20, tytul="", dzial="sala", zadanie="Nakrycia")
    Pozycja.objects.create(etap=etap, nazwa="Rosół", porcja=Decimal("250.0"), miara="ml", kolejnosc=1)
    for i in range(przyjec):
        Przyjecie.objects.create(lokal=lokal, data=date(2026, 12, 1 + i), start=time(13), klient=f"{klient} {i}",
                                 menu=menu if i % 2 == 0 else None, cena_os=cena, doroslych=40, status="potwierdzona",
                                 umowa="wyslana", koniec=date(2026, 12, 3 + i) if i == 1 else None)
    s5 = Stolik.objects.create(lokal=lokal, numer="5", x=100, y=200, ksztalt="okragly")
    s6 = Stolik.objects.create(lokal=lokal, numer="T6")
    r = Rezerwacja.objects.create(lokal=lokal, data=date(2026, 12, 7), od=time(18), do=time(20), klient="Nowak", osoby=6)
    r.stoliki.set([s5, s6])
    return lokal


def przez_json(d):
    """Porównanie przez JSON (tak, jak plik przechodzi między serwerami); z logo liczy się treść, nie nazwa pliku."""
    d = json.loads(json.dumps(d))
    if d["logo"]:
        d["logo"].pop("nazwa")
    return d


class RoundTrip(TestCase):
    @settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(nazwa=TEKST, klient=TEKST, cena=KWOTA, przyjec=st.integers(0, 4))
    def test_eksport_import_eksport_bez_zmian(self, nazwa, klient, cena, przyjec):
        zrodlo = lokal_z_danymi(nazwa=nazwa, klient=klient, cena=cena, przyjec=przyjec)
        plik = json.loads(json.dumps(eksportuj(zrodlo)))
        cel, _ = importuj(plik, str(uuid.uuid4()))
        assert cel.pk != zrodlo.pk
        assert przez_json(eksportuj(cel)) == przez_json(plik)


@pytest.mark.django_db
def test_wypelnia_pusty_lokal_zalozony_przez_logowanie_razem_z_ustawieniami():
    firma = str(uuid.uuid4())
    pusty = Lokal.objects.create(nazwa="Polski System Sp. z o.o.", firma=firma)
    lokal, wynik = importuj(eksportuj(lokal_z_danymi()), firma)
    assert lokal.pk == pusty.pk and wynik["ustawienia"]
    lokal.refresh_from_db()
    assert lokal.nazwa == "Sami Swoi" and lokal.logo and lokal.sala == "Bankietowa"
    assert lokal.przyjecia.count() == 2 and lokal.rezerwacje.get().stoliki.count() == 2


@pytest.mark.django_db
def test_dolacza_do_lokalu_z_danymi_i_niczego_w_nim_nie_zmienia():
    """Sami Swoi 07.12: w celu klient zdążył wpisać własne menu, stoliki i rezerwację."""
    firma = str(uuid.uuid4())
    plik = eksportuj(lokal_z_danymi())
    cel = Lokal.objects.create(nazwa="Polski System Sp. z o.o.", firma=firma)
    cel.nazwa = "Moja nazwa"
    cel.save()  # ustawienia zmieniane w celu → zostają
    Menu.objects.create(lokal=cel, nazwa="Konsolacja", cena_os=Decimal("90"))
    Menu.objects.create(lokal=cel, nazwa="Menu 1", cena_os=Decimal("1"))  # ta sama nazwa co w pliku → zostaje
    Stolik.objects.create(lokal=cel, numer="5", miejsc=8)
    przed = przez_json(eksportuj(cel))
    lokal, wynik = importuj(plik, firma)
    po = przez_json(eksportuj(lokal))
    assert not wynik["ustawienia"] and po["lokal"] == przed["lokal"] and not po["logo"]
    assert all(m in po["menu"] for m in przed["menu"]) and all(s in po["stoliki"] for s in przed["stoliki"])
    assert wynik["menu"] == [0, 1] and wynik["stoliki"] == [1, 1] and wynik["przyjecia"] == [2, 0]
    assert lokal.przyjecia.get(menu__isnull=False).menu.cena_os == Decimal("1")  # przyjęcie wskazuje menu celu
    assert sorted(lokal.rezerwacje.get().stoliki.values_list("miejsc", flat=True)) == [4, 8]


@pytest.mark.django_db
def test_drugi_import_niczego_nie_dodaje():
    firma = str(uuid.uuid4())
    plik = eksportuj(lokal_z_danymi())
    lokal, _ = importuj(plik, firma)
    raz = przez_json(eksportuj(lokal))
    lokal, wynik = importuj(plik, firma)
    assert przez_json(eksportuj(lokal)) == raz
    assert all(wynik[k][0] == 0 for k in ("menu", "przyjecia", "stoliki", "rezerwacje"))


@pytest.mark.django_db
def test_blad_w_srodku_wycofuje_wszystko():
    dane = eksportuj(lokal_z_danymi())
    dane["rezerwacje"][0]["stoliki"] = ["nie-ma-takiego"]
    firma = str(uuid.uuid4())
    with pytest.raises(KeyError):
        importuj(dane, firma)
    assert not Lokal.objects.filter(firma=firma).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("wersja", [None, 0, 2, "1"])
def test_nieznana_wersja(wersja):
    dane = eksportuj(lokal_z_danymi()) | {"wersja": wersja}
    with pytest.raises(ValueError, match="wersja"):
        importuj(dane, str(uuid.uuid4()))


@pytest.mark.django_db
def test_komendy_proba_nic_nie_zapisuje_a_zapisz_zapisuje(tmp_path):
    lokal_z_danymi()
    plik = tmp_path / "lokal.json"
    call_command("eksport_lokalu", stdout=plik.open("w", encoding="utf-8"))
    firma = str(uuid.uuid4())
    call_command("import_lokalu", str(plik), firma=firma)
    assert not Lokal.objects.filter(firma=firma).exists()
    call_command("import_lokalu", str(plik), firma=firma, zapisz=True)
    assert Lokal.objects.get(firma=firma).przyjecia.count() == 2
