"""Ejecución reproducible desde CSV hasta el resultado de priorización."""
import argparse
import json
import logging
from pathlib import Path
from centinela.config import cargar_config, parametros_temporales
from centinela.ingesta import cargar_todo
from centinela.calidad import limpiar
from centinela.integracion import construir_tablas, exportar
from centinela.features import generar_features
from centinela.scoring import generar_priorizacion, configuracion_scoring


def ejecutar(cfg):
    params = parametros_temporales(cfg)
    if params['corte'] is not None:
        configuracion_scoring(cfg)
    limpio, calidad = limpiar(cargar_todo(cfg['rutas']['datos_raw']))
    corte = params['corte']
    destino = Path(cfg['rutas']['datos_interim']) / (f'integracion_{corte}' if corte else 'integracion_completa')
    with construir_tablas(limpio, cfg) as (con, controles, conciliacion):
        exportar(con, destino, controles, conciliacion)
        calidad.to_csv(destino / 'reporte_calidad.csv', index=False)
        (destino / 'parametros.json').write_text(json.dumps(params, default=str, indent=2), encoding='utf-8')
    del limpio
    if corte is not None:
        generar_features(destino, params, float(cfg.get("features", {}).get("tolerancia_tecnica_cantidad", 1e-6)))
        salida = generar_priorizacion(destino, params, cfg)
        logging.info("Resultado de priorización: %s", salida)
    else:
        logging.info("Corte nulo: no se genera una nueva priorización")
    return destino


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=None)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
    print('Tablas guardadas en:', ejecutar(cargar_config(args.config)))


if __name__ == '__main__':
    main()
