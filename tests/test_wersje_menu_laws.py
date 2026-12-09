"""Prawa wersji menu (uslugi: dopisz_wersje, przywroc_wersje_*) — „można się cofać i rzeczy nie przepadają”."""
import json
import secrets
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from hypothesis import given, settings as hsettings, strategies as st
from hypothesis.extra.django import TestCase as HTestCase

from przyjecia import uslugi
from przyjecia.models import Lokal, Menu, WersjaMenu
from tests.conftest import czlonek
from tests.test_panel import menu_1, przyjecie

BEZ_NAZWY = {"nazwa": None, "aktywne": None}


def tresc(dane):
    return dane | BEZ_NAZWY


def z_daniem(dane, cena, danie):
    d = json.loads(json.dumps(dane))
    d["cena_os"] = str(cena)
    d["etapy"][0]["pozycje"].append({"nazwa": danie, "dla_gosci": True, "porcja": "100", "miara": "g"})
    return d


class PrawaWersji(HTestCase):
    @hsettings(max_examples=25, deadline=None)
    @given(st.lists(st.tuples(st.decimals(0, 900, places=2), st.sampled_from(["Pstrąg", "Rosół", "Sernik"])),
                    min_size=1, max_size=4), st.data())
    def test_przywrocenie_dowolnej_wersji_daje_jej_tresc_i_nic_nie_znika(self, zmiany, data):
        menu = menu_1(Lokal.objects.create(nazwa=f"L{secrets.token_hex(4)}"))
        for cena, danie in zmiany:
            uslugi.zapisz_menu(z_daniem(uslugi.stan_menu(menu), cena, danie), menu.lokal, menu)
        wersje = list(menu.wersje.all())
        assert len(wersje) == 1 + len(zmiany)  # każda zmiana = wersja (każda dokłada danie, więc różni się)
        cel = data.draw(st.sampled_from(wersje))
        _, bledy = uslugi.przywroc_wersje_menu(cel, menu)
        assert bledy == {}
        menu.refresh_from_db()
        assert tresc(uslugi.stan_menu(menu)) == tresc(cel.dane)
        po = list(menu.wersje.all())
        assert [w.pk for w in po[:len(wersje)]] == [w.pk for w in wersje]  # stare wersje nietknięte
        assert all(w.dane == s.dane for w, s in zip(po, wersje))
        assert len(po) in (len(wersje), len(wersje) + 1)  # przywrócenie bieżącej treści nie mnoży wersji


@pytest.mark.django_db
def test_zapis_bez_zmian_nie_mnozy_wersji_i_wersji_nie_da_sie_zmienic():
    m = menu_1()
    uslugi.zapisz_menu(uslugi.stan_menu(m), m.lokal, m)
    assert m.wersje.count() == 1
    w = m.wersje.get()
    w.opis = "podmiana"
    with pytest.raises(PermissionError):
        w.save()
    with pytest.raises(PermissionError):
        w.delete()


@pytest.mark.django_db
def test_przyjecie_wraca_do_menu_glownego_a_wersje_przezywaja_usuniecie_kopii():
    glowne = menu_1()
    p = przyjecie(glowne, cena_os=Decimal("240.00"))
    przed_glowne = uslugi.stan_menu(glowne)
    d = uslugi.menu_przyjecia_do_edycji(p)
    uslugi.zapisz_menu_przyjecia(z_daniem(d, "199.00", "Pstrąg"), p)
    p.refresh_from_db()
    start, zmiana = p.wersje_menu.all()
    assert start.opis.startswith("Kopia z") and tresc(start.dane) == tresc(przed_glowne | {"cena_os": "240.00"})
    assert "+ Pstrąg (100 g)" in uslugi.zmiany(start.dane, zmiana.dane)
    assert "Cena za osobę: 240.00 → 199.00 zł" in uslugi.zmiany(start.dane, zmiana.dane)
    # przepięcie na menu główne kasuje kopię, ale nie wersje
    p.menu, p.cena_os = glowne, glowne.cena_os
    p.save()
    uslugi.sprzataj_menu_przyjec(p.lokal)
    assert WersjaMenu.objects.filter(pk__in=[start.pk, zmiana.pk], menu__isnull=True).count() == 2
    assert len(uslugi.wersje_przyjecia(p)) == 2
    # przywrócenie wersji ze zmianą robi nową kopię z tą treścią i ceną
    _, bledy = uslugi.przywroc_wersje_przyjecia(zmiana, p)
    p.refresh_from_db()
    assert bledy == {} and p.menu.dla_przyjecia and p.cena_os == Decimal("199.00")
    assert tresc(uslugi.stan_menu(p.menu)) == tresc(zmiana.dane)
    assert uslugi.stan_menu(glowne) == przed_glowne
    assert uslugi.wersje_przyjecia(p)[0]["aktualna"]


@pytest.mark.django_db
def test_przywracanie_tylko_wlasnych_wersji(client):
    glowne = menu_1()
    p, inne = przyjecie(glowne), przyjecie(glowne, klient="Nowakowie")
    uslugi.zapisz_menu_przyjecia(z_daniem(uslugi.menu_przyjecia_do_edycji(inne), "1", "X"), inne)
    cudza = inne.wersje_menu.last()
    client.force_login(czlonek(User.objects.create_user("m", password=secrets.token_urlsafe()), glowne.lokal))
    assert client.post(f"/przyjecia/{p.pk}/menu/wersje/{cudza.pk}/przywroc/").status_code == 404
    assert client.post(f"/menu/{glowne.pk}/wersje/{cudza.pk}/przywroc/").status_code == 404
    obcy = Lokal.objects.create(nazwa="Obcy")
    client.force_login(czlonek(User.objects.create_user("o", password=secrets.token_urlsafe()), obcy))
    wersja_glownego = glowne.wersje.first()
    assert client.post(f"/menu/{glowne.pk}/wersje/{wersja_glownego.pk}/przywroc/").status_code == 404
    assert client.get(f"/przyjecia/{p.pk}/").status_code == 404


@pytest.mark.django_db
def test_widoki_wersji_i_przywracanie_z_panelu(client):
    glowne = menu_1()
    u = czlonek(User.objects.create_user("k", password=secrets.token_urlsafe()), glowne.lokal)
    client.force_login(u)
    uslugi.zapisz_menu(z_daniem(uslugi.stan_menu(glowne), "300", "Danie testowe Z9"), glowne.lokal, glowne, autor=u)
    props = client.get(f"/menu/{glowne.pk}/", HTTP_X_INERTIA="true").json()["props"]
    assert [w["aktualna"] for w in props["wersje"]] == [True, False]
    assert props["wersje"][0]["autor"] == "k" and "+ Danie testowe Z9 (100 g)" in props["wersje"][0]["zmiany"]
    stara = props["wersje"][1]["id"]
    assert client.post(f"/menu/{glowne.pk}/wersje/{stara}/przywroc/").status_code == 302
    glowne.refresh_from_db()
    assert "Danie testowe Z9" not in json.dumps(uslugi.stan_menu(glowne), ensure_ascii=False)
    assert glowne.wersje.count() == 3 and Menu.objects.filter(pk=glowne.pk, nazwa=glowne.nazwa).exists()
