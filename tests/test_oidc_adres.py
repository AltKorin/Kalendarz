"""Adres konfiguracji Konta bez ukośnika na końcu: authlib 1.10 odrzuca wersję z ukośnikiem (OpenProject #1069)."""
import os
import subprocess
import sys
from pathlib import Path


def test_adres_konfiguracji_konta_bez_ukosnika_na_koncu():
    # Osobny proces, bo adres powstaje raz, przy wczytaniu ustawień.
    wynik = subprocess.run(
        [sys.executable, "-c", "from config import settings; print(settings.OIDC_DISCOVERY_URL)"],
        cwd=Path(__file__).resolve().parent.parent,
        env={**os.environ, "OIDC_ISSUER": "https://konto.example/o/", "OIDC_DISCOVERY_URL": ""},
        capture_output=True, text=True, check=True,
    )
    assert wynik.stdout.strip() == "https://konto.example/o/.well-known/openid-configuration"
