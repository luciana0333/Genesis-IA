# -*- coding: utf-8 -*-
"""Fecha convertida a texto en el filtro: se recomienda un rango de fechas (usuaria, 11 dic., PRB11 PA_CreaAnexo05 L2193 y
PA_CreaAnexo05Det2 L50: «LEFT(CONVERT(VARCHAR(8), r.dFecha, 112), 6) = @anho + @mes»). Antes no se veía porque
ScriptDom lee LEFT(...) aparte; el CONVERT solo daba una recomendación general."""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)
BASE = ("CREATE PROCEDURE dbo.PA_Prueba_Sel_Uno @cAnio VARCHAR(4), @cMes VARCHAR(2), @dFecha DATE\nAS\nBEGIN\n"
        "SELECT r.cCodCta FROM dbo.RiesgosCreditosNoDesembolsados r WITH (NOLOCK)\nWHERE {}\nEND")


def _funcion(condicion):
    return [h for h in validar_estructura(BASE.format(condicion)) if h.regla == "FUNCION_SOBRE_COLUMNA"]


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class FechaComoTextoEnFiltro(unittest.TestCase):
    def test_se_recomienda_el_rango(self):
        casos = {
            "LEFT(CONVERT(VARCHAR(8), r.dFecha, 112), 6) = @cAnio + @cMes":
                "r.dFecha >= @dInicioMes AND r.dFecha < DATEADD(MONTH, 1, @dInicioMes)",
            "CONVERT(VARCHAR(8), r.dFecha, 112) = '20261130'": "r.dFecha >= @dFecha AND r.dFecha < DATEADD(DAY, 1, @dFecha)",
            "LEFT(CONVERT(CHAR(8), r.dFecha, 112), 4) = @cAnio":
                "r.dFecha >= @dInicioAnio AND r.dFecha < DATEADD(YEAR, 1, @dInicioAnio)",
            "SUBSTRING(CONVERT(VARCHAR(8), r.dFecha, 112), 1, 6) = '202611'": "DATEADD(MONTH, 1, @dInicioMes)",
            "@cAnio + @cMes = LEFT(CONVERT(VARCHAR(8), r.dFecha, 112), 6)": "DATEADD(MONTH, 1, @dInicioMes)",
            "FORMAT(r.dFecha, 'yyyyMM') = '202611'": "r.dFecha >= @dDesde AND r.dFecha < @dHasta",
            "CAST(r.dFecha AS VARCHAR(10)) = '2026-11-30'": "r.dFecha >= @dDesde AND r.dFecha < @dHasta",
            "CONVERT(VARCHAR(10), r.dFecha, 103) = '30/11/2026'": "r.dFecha >= @dDesde AND r.dFecha < @dHasta",
        }
        for condicion, ejemplo in casos.items():
            with self.subTest(condicion):
                [hallazgo] = _funcion(condicion)
                self.assertEqual(hallazgo.severidad.value, "bajo")
                self.assertIn("convierte la fecha r.dFecha a texto", hallazgo.mensaje)
                self.assertIn("Se recomienda filtrar por un rango de fechas (ej.: ", hallazgo.mensaje)
                self.assertIn(ejemplo, hallazgo.mensaje)

    def test_un_monto_no_es_fecha(self):
        # Estilo 1 también es de números: sigue como función sobre la columna, sin hablar de fechas (como antes).
        [hallazgo] = _funcion("CONVERT(VARCHAR(20), r.nCapital, 1) = '1,000.00'")
        self.assertNotIn("fecha", hallazgo.mensaje)

    def test_no_se_marca(self):
        for condicion in (
            "CAST(r.dFecha AS DATE) = @dFecha",                           # SQL Server sí usa el índice
            "LEFT(CONVERT(VARCHAR(8), @dFecha, 112), 6) = @cAnio + @cMes",  # es una variable, no una columna
            "r.dFecha >= @dFecha AND r.dFecha < DATEADD(DAY, 1, @dFecha)",  # ya es un rango
        ):
            with self.subTest(condicion):
                self.assertEqual(_funcion(condicion), [])

    def test_en_una_temporal_no_se_marca(self):
        texto = ("CREATE TABLE #R (dFecha DATE)\nSELECT dFecha FROM #R WHERE "
                 "LEFT(CONVERT(VARCHAR(8), dFecha, 112), 6) = '202611'")
        self.assertEqual([h for h in validar_estructura(texto) if h.regla == "FUNCION_SOBRE_COLUMNA"], [])


if __name__ == "__main__":
    unittest.main()
