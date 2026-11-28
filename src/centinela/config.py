"""Lectura de la configuración del proyecto (config/config.yaml)."""
from __future__ import annotations

from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[2]


def cargar_config(ruta: Path | str | None = None) -> dict:
    """Lee el YAML de configuración. Las rutas relativas se resuelven desde la raíz del repo."""
    ruta = Path(ruta) if ruta else RAIZ / "config" / "config.yaml"
    with open(ruta, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["rutas"] = {k: RAIZ / v for k, v in cfg["rutas"].items()}
    return cfg


def parametros_temporales(cfg: dict) -> dict:
    """Valida fechas ISO; None en corte solo permite diagnóstico completo."""
    from datetime import date

    def fecha(v):
        return date.fromisoformat(str(v))

    corte = cfg['fecha_corte']
    p = cfg['poblacion']
    out = {'corte': fecha(corte) if corte is not None else None,
           **{k: fecha(p[k]) for k in ('inicio_historico', 'inicio_objetivo', 'fin_objetivo')}}
    if not out['inicio_historico'] <= out['inicio_objetivo'] <= out['fin_objetivo']:
        raise ValueError('Periodos de población inconsistentes')
    if out['corte'] is not None and out['fin_objetivo'] > out['corte']:
        raise ValueError('fin_objetivo no puede superar fecha_corte')
    return out
