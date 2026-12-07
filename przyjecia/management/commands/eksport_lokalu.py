"""Lokal → JSON na stdout (przeprowadzka między instalacjami; logika i prawa: przyjecia/przenosiny.py).

  manage.py eksport_lokalu            # jedyny lokal (nie demo) w instalacji
  manage.py eksport_lokalu --lokal 3  # wskazany lokal
"""
import json

from django.core.management.base import BaseCommand, CommandError

from przyjecia.models import Lokal
from przyjecia.przenosiny import eksportuj


class Command(BaseCommand):
    help = "Wypisz lokal z danymi jako JSON (do import_lokalu w innej instalacji)."

    def add_arguments(self, parser):
        parser.add_argument("--lokal", type=int, help="pk lokalu; puste = jedyny lokal poza demo")

    def handle(self, *args, lokal=None, **opts):
        qs = Lokal.objects.filter(demo_do__isnull=True)
        lokale = list(qs.filter(pk=lokal) if lokal else qs[:2])
        if len(lokale) != 1:
            raise CommandError("Wskaż lokal: --lokal <pk> (" + ", ".join(f"{l.pk} {l.nazwa}" for l in qs) + ")")
        self.stdout.write(json.dumps(eksportuj(lokale[0]), ensure_ascii=False, indent=1))
