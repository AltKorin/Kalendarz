"""Prawa „Zmień menu” z poziomu przyjęcia (uslugi.zapisz_menu_przyjecia) — zgłoszenie Marcina 09.12."""
import json
import secrets
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from hypothesis import given, settings as hsettings, strategies as st
from hypothesis.extra.django import TestCase as HTestCase

from przyjecia import uslugi
from przyjecia.models import Lokal, Menu, Przyjecie
from tests.conftest import czlonek
from tests.test_panel import menu_1, przyjecie


def zmienione(p, cena="199.00", danie="Pstrąg zamiast schabu"):
    d = uslugi.menu_przyjecia_do_edycji(p)
    d["cena_os"] = cena
    d["etapy"][0]["pozycje"].append({"nazwa": danie, "dla_gosci": True, "porcja": "150", "miara": "g"})
    return d


def stan(menu):
    return json.dumps(uslugi.menu_do_edycji(menu) | {"id": None, "nazwa": None}, sort_keys=True, default=str,
                      ensure_ascii=False)


class PrawaMenuPrzyjecia(HTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.glowne = menu_1()

    @hsettings(max_examples=30, deadline=None)
    @given(st.decimals(0, 2000, places=2), st.integers(1, 3))
    def test_glowne_nietkniete_jedna_kopia_cena_w_przyjeciu(self, cena, ile_zmian):
        p = przyjecie(self.glowne, klient=f"K{cena}-{ile_zmian}")
        sasiad = przyjecie(self.glowne, klient=f"S{cena}-{ile_zmian}")
        przed = stan(self.glowne)
        for i in range(ile_zmian):
            menu, bledy = uslugi.zapisz_menu_przyjecia(zmienione(p, str(cena), f"Danie {i}"), p)
            assert bledy == {}
        p.refresh_from_db()
        sasiad.refresh_from_db()
        assert stan(self.glowne) == przed
        assert sasiad.menu == self.glowne
        assert p.menu.dla_przyjecia and not p.menu.aktywne
        assert self.glowne.lokal.menu.filter(dla_przyjecia=True, przyjecia=p).count() == 1
        assert p.cena_os == cena
        assert p.menu not in uslugi.menu_do_wyboru(p.lokal, sasiad)
        assert p.menu not in uslugi.menu_do_wyboru(p.lokal)


@pytest.mark.django_db
def test_bledy_nic_nie_zapisuja():
    p = przyjecie(menu_1())
    ile, cena = Menu.objects.count(), p.cena_os
    d = zmienione(p)
    d["nazwa"], d["etapy"] = " ", []
    _, bledy = uslugi.zapisz_menu_przyjecia(d, p)
    p.refresh_from_db()
    assert {"nazwa", "etapy"} <= set(bledy)
    assert Menu.objects.count() == ile and p.cena_os == cena and not p.menu.dla_przyjecia


@pytest.mark.django_db
def test_kopia_znika_z_przyjeciem_i_przy_przepieciu(client):
    glowne = menu_1()
    client.force_login(czlonek(User.objects.create_user("m", password=secrets.token_urlsafe()), glowne.lokal))
    p = przyjecie(glowne)
    ok = client.post(f"/przyjecia/{p.pk}/menu/", json.dumps(zmienione(p)), content_type="application/json")
    assert ok.status_code == 302
    p.refresh_from_db()
    kopia = p.menu
    assert kopia.dla_przyjecia
    lista = client.get("/menu/", HTTP_X_INERTIA="true").json()["props"]["menu"]
    assert [m["id"] for m in lista] == [glowne.pk]
    assert client.get(f"/menu/{kopia.pk}/").status_code == 404
    # przepięcie z powrotem na menu główne w „Zmień” → kopia bez właściciela znika
    dane = {"data": "2026-11-22", "start": "14:00", "klient": p.klient, "rodzaj": "komunia", "doroslych": 38,
            "dzieci": 6, "menu": glowne.pk, "cena_os": str(p.cena_os), "status": "wstepna"}
    assert client.post(f"/przyjecia/{p.pk}/edycja/", json.dumps(dane), content_type="application/json").status_code == 302
    assert not Menu.objects.filter(pk=kopia.pk).exists()
    # usunięcie przyjęcia → jego kopia też znika, główne zostaje
    p.refresh_from_db()
    uslugi.zapisz_menu_przyjecia(zmienione(p), p)
    p.refresh_from_db()
    kopia = p.menu
    assert client.post(f"/przyjecia/{p.pk}/usun/").status_code == 302
    assert not Menu.objects.filter(pk=kopia.pk).exists() and Menu.objects.filter(pk=glowne.pk).exists()


@pytest.mark.django_db
def test_menu_przyjecia_tylko_we_wlasnym_lokalu(client):
    p = przyjecie(menu_1())
    obcy = Lokal.objects.create(nazwa="Inny lokal")
    client.force_login(czlonek(User.objects.create_user("x", password=secrets.token_urlsafe()), obcy))
    assert client.get(f"/przyjecia/{p.pk}/menu/").status_code == 404
    assert client.post(f"/przyjecia/{p.pk}/menu/", json.dumps(zmienione(p)),
                       content_type="application/json").status_code == 404
    assert Przyjecie.objects.get(pk=p.pk).menu.dla_przyjecia is False


@pytest.mark.django_db
def test_przyjecie_bez_menu_odsyla_do_edycji(client):
    m = menu_1()
    p = przyjecie(m)
    Przyjecie.objects.filter(pk=p.pk).update(menu=None, cena_os=Decimal(0))
    client.force_login(czlonek(User.objects.create_user("b", password=secrets.token_urlsafe()), m.lokal))
    odp = client.get(f"/przyjecia/{p.pk}/menu/")
    assert odp.status_code == 302 and odp.url.endswith(f"/przyjecia/{p.pk}/edycja/")


@pytest.mark.django_db
def test_jako_nowe_menu_kopiuje_wersje_przyjecia_i_niczego_nie_nadpisuje(client):
    glowne = menu_1()
    p = przyjecie(glowne)
    sasiad = przyjecie(glowne, klient="Nowakowie")
    uslugi.zapisz_menu_przyjecia(zmienione(p, cena="210.00"), p)
    p.refresh_from_db()
    kopia, przed_glowne, przed_kopia = p.menu, stan(glowne), stan(p.menu)
    client.force_login(czlonek(User.objects.create_user("e", password=secrets.token_urlsafe()), glowne.lokal))
    url = f"/przyjecia/{p.pk}/menu/jako-nowe/"
    assert client.post(url, json.dumps({"nazwa": "Menu 2 z pstrągiem"}), content_type="application/json").status_code == 302
    nowe = Menu.objects.get(nazwa="Menu 2 z pstrągiem")
    assert not nowe.dla_przyjecia and nowe.aktywne and nowe.cena_os == Decimal("210.00")
    assert "Pstrąg zamiast schabu" in stan(nowe)
    p.refresh_from_db()
    sasiad.refresh_from_db()
    assert p.menu == kopia and sasiad.menu == glowne
    assert stan(glowne) == przed_glowne and stan(kopia) == przed_kopia
    assert nowe in uslugi.menu_do_wyboru(glowne.lokal)
    # pusta albo zajęta nazwa → nic nie powstaje
    ile = Menu.objects.count()
    for zla in (" ", glowne.nazwa):
        client.post(url, json.dumps({"nazwa": zla}), content_type="application/json")
    assert Menu.objects.count() == ile
