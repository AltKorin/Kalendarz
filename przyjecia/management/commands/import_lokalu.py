"""JSON z eksport_lokalu → lokal firmy w tej instalacji (logika i prawa: przyjecia/przenosiny.py).

  manage.py import_lokalu plik.json --firma <uuid z Konta>
  manage.py import_lokalu - --firma <uuid> < plik.json
Domyślnie próba (transakcja wycofana) z licznikami; --zapisz zapisuje.
"""
import json
import sys

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from przyjecia.przenosiny import RODZAJE, importuj


class Proba(Exception):
    pass


class Command(BaseCommand):
    help = "Dołącz lokal z eksport_lokalu do lokalu firmy (bez --zapisz: tylko próba)."

    def add_arguments(self, parser):
        parser.add_argument("plik", help="ścieżka albo - (stdin)")
        parser.add_argument("--firma", required=True, help="uuid firmy z Konta sudomie")
        parser.add_argument("--zapisz", action="store_true", help="zapisz (bez tego: próba i wycofanie)")

    def handle(self, *args, plik, firma, zapisz, **opts):
        dane = json.load(sys.stdin if plik == "-" else open(plik, encoding="utf-8"))
        try:
            with transaction.atomic():
                lokal, wynik = importuj(dane, firma)
                self.stdout.write(f"{lokal.nazwa} (pk {lokal.pk}, firma {lokal.firma}) — ustawienia lokalu "
                                  + ("z pliku" if wynik["ustawienia"] else "bez zmian (zmieniane w tej instalacji)"))
                for rodzaj in RODZAJE:
                    dodane, pominiete = wynik[rodzaj]
                    self.stdout.write(f"  {rodzaj}: dodane {dodane}, już były {pominiete}, "
                                      f"razem {getattr(lokal, rodzaj).count()}")
                if not zapisz:
                    raise Proba
        except Proba:
            self.stdout.write("Próba — nic nie zapisano. Uruchom z --zapisz.")
        except ValueError as e:
            raise CommandError(str(e))
        else:
            self.stdout.write("Zapisano.")
