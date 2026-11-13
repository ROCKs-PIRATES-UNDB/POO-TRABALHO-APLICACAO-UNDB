from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.core.tempo import RelogioFixo, RelogioSistema, exigir_com_fuso, tem_fuso

UTC_3 = timezone(timedelta(hours=-3))


def test_relogio_sistema_devolve_instante_com_fuso():
    assert tem_fuso(RelogioSistema().agora())


def test_relogio_fixo_e_controlavel():
    inicio = datetime(2026, 11, 13, 12, 0, tzinfo=timezone.utc)
    relogio = RelogioFixo(inicio)
    assert relogio.agora() == inicio
    relogio.avancar(timedelta(minutes=25))
    assert relogio.agora() == inicio + timedelta(minutes=25)


def test_relogio_fixo_recusa_instante_ingenuo():
    with pytest.raises(ValueError):
        RelogioFixo(datetime(2026, 11, 13, 12, 0))


def test_exigir_com_fuso_normaliza_para_utc():
    local = datetime(2026, 11, 6, 13, 0, tzinfo=UTC_3)
    convertido = exigir_com_fuso(local)
    assert convertido == local
    assert convertido.utcoffset() == timedelta(0)
    assert convertido.hour == 16


def test_exigir_com_fuso_recusa_data_ingenua_como_a_do_defeito_b02():
    with pytest.raises(ValueError, match="chegada_em"):
        exigir_com_fuso(datetime.fromisoformat("2026-11-06T13:00:00"), "chegada_em")
