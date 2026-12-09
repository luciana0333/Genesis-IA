"""TIPO_DISTINTO_ENTRE_TEMPORALES: la línea de la tarjeta es la de una tabla que se nombra (usuaria, 8 dic.).

Caso real PRB05 Conciliacion.PA_PagosTramas_Ins: cNumeroPoliza VARCHAR(185) en #MovimientoPago (L67) y #PagosTramas
(L78), VARCHAR(20) en #PagosTramasDetalle (L99). #MovimientoPago no se cruza con #PagosTramasDetalle, así que el
texto no la nombra, pero la tarjeta decía L67.
"""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal

SQL = """CREATE PROCEDURE dbo.PA_X AS
BEGIN
SET NOCOUNT ON;
CREATE TABLE #MovimientoPago (cNumeroPoliza VARCHAR(185), nMonto MONEY)
CREATE TABLE #PagosTramas (cNumeroPoliza VARCHAR(185), nMonto MONEY)
CREATE TABLE #PagosTramasDetalle (cNumeroPoliza VARCHAR(20), nMonto MONEY)
INSERT INTO #PagosTramas (cNumeroPoliza, nMonto) SELECT cNumeroPoliza, nMonto FROM #MovimientoPago
INSERT INTO #PagosTramasDetalle (cNumeroPoliza, nMonto) SELECT cNumeroPoliza, nMonto FROM #PagosTramas
SELECT * FROM #PagosTramasDetalle
END"""


def _tipo_distinto(sql):
    return [h for h in verificar_procedimiento_normal(sql) if h.regla == "TIPO_DISTINTO_ENTRE_TEMPORALES"]


class LineaDeLaTarjetaTest(unittest.TestCase):
    def test_la_linea_es_de_una_tabla_nombrada(self):
        hallazgo = _tipo_distinto(SQL)[0]
        self.assertEqual(hallazgo.linea, 5)  # #PagosTramas, no #MovimientoPago (L4)
        self.assertNotIn("#MovimientoPago", hallazgo.mensaje)

    def test_si_todas_se_nombran_sigue_siendo_la_primera(self):
        sql = SQL.replace("FROM #MovimientoPago", "FROM #MovimientoPago m JOIN #PagosTramasDetalle d ON 1 = 1")
        self.assertEqual(_tipo_distinto(sql)[0].linea, 4)
