"""Błędy serwera (500) muszą trafiać do logów: `docker compose logs app`."""
import logging

import pytest


@pytest.mark.parametrize("nazwa", ["django", "django.request", "django.security"])
def test_dzienniki_django_sa_wlaczone(nazwa):
    assert not logging.getLogger(nazwa).disabled
