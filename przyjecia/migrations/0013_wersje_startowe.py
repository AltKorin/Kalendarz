"""Wersja startowa dla każdego istniejącego menu — żeby pierwsza zmiana po wdrożeniu też dała się cofnąć.
Format `dane` = uslugi.stan_menu (zamrożony tutaj, bo migracja nie może importować bieżącego kodu)."""
from django.db import migrations


def stan(menu):
    return {"nazwa": menu.nazwa, "cena_os": str(menu.cena_os),
            "cena_dziecko": "" if menu.cena_dziecko is None else str(menu.cena_dziecko), "aktywne": menu.aktywne,
            "etapy": [{"po_min": e.po_min, "tytul": e.tytul, "dzial": e.dzial, "zadanie": e.zadanie,
                       "pozycje": [{"nazwa": p.nazwa, "dla_gosci": p.dla_gosci,
                                    "porcja": "" if p.porcja is None else str(p.porcja), "miara": p.miara}
                                   for p in e.pozycje.order_by("kolejnosc", "id")]}
                      for e in menu.etapy.order_by("po_min", "id")]}


def wersje_startowe(apps, schema_editor):
    Menu, WersjaMenu = apps.get_model("przyjecia", "Menu"), apps.get_model("przyjecia", "WersjaMenu")
    for menu in Menu.objects.filter(wersje__isnull=True):
        WersjaMenu.objects.create(lokal_id=menu.lokal_id, menu=menu, dane=stan(menu),
                                  przyjecie=menu.przyjecia.first() if menu.dla_przyjecia else None,
                                  opis="Stan przed włączeniem wersji")


class Migration(migrations.Migration):
    dependencies = [("przyjecia", "0012_wersje_menu")]
    operations = [migrations.RunPython(wersje_startowe, migrations.RunPython.noop)]
