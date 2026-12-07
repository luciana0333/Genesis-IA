"""
«Comparación de columna numérica con texto» en tabla desde 4 comparaciones (usuaria, 7 dic., caso real
Cheque.PA_GeneraAsientoChequeRebotadoCaptaciones_Ins con 5): Columna | Tipo | Se compara con. La misma columna con varios
textos va en una fila ('99', '100'). Procedimientos y Reportes. Con menos de 4, la lista de siempre (sin grupos).
"""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_reportes import verificar_reporte

REGLA = "COLUMNA_NUMERICA_CON_TEXTO"

CUERPO_5 = ("CREATE TABLE #CTAS (INDICE INT, CCTACOD VARCHAR(18) COLLATE SQL_Latin1_General_CP1_CI_AS)\n"
            "SELECT A.cNroDoc FROM dbo.DOCREC A WITH(NOLOCK) WHERE A.cNroDoc = @c AND nProducto = '232'\n"
            "SELECT nConsSisValor FROM dbo.CONSTSISTEMA WITH(NOLOCK) WHERE nConsSisCod = '4055'\n"
            "SELECT CCTACOD FROM #CTAS WHERE INDICE = '99'\n"
            "SELECT CCTACOD FROM #CTAS WHERE INDICE = '100'\n"
            "SELECT dc.cNroDoc FROM dbo.docrec dc WITH(NOLOCK) WHERE dc.nEstado = '4' AND dc.cNroDoc = @c")


def _procedimiento(cuerpo):
    return f"ALTER PROCEDURE dbo.P @c VARCHAR(22) AS\nBEGIN\nSET NOCOUNT ON\n{cuerpo}\nEND"


def _reporte(cuerpo):
    return f"ALTER PROCEDURE dbo.PA_GDD_X_Sel @c VARCHAR(22) AS\nBEGIN\nSET NOCOUNT ON\n{cuerpo}\nEND"


MODULOS = (("Procedimientos", _procedimiento, verificar_procedimiento_normal), ("Reportes", _reporte, verificar_reporte))


def _hallazgo(sql, revisar):
    return [h for h in revisar(sql) if h.regla == REGLA][0]


class NumeroConTextoEnTablaTest(unittest.TestCase):
    def test_desde_4_comparaciones_va_en_tabla(self):
        for modulo, armar, revisar in MODULOS:
            with self.subTest(modulo=modulo):
                hallazgo = _hallazgo(armar(CUERPO_5), revisar)
                filas = [(g["nombre"], g["tipo"], g["valores"]) for g in hallazgo.grupos]
                self.assertEqual(filas, [
                    ("nProducto", "Numérico según su prefijo", ["'232'"]),
                    ("nConsSisCod", "Numérico según su prefijo", ["'4055'"]),
                    ("INDICE", "INT (#CTAS)", ["'99'", "'100'"]),  # la misma columna, en una fila
                    ("dc.nEstado", "Numérico según su prefijo", ["'4'"]),
                ])
                self.assertEqual(len(hallazgo.grupos[2]["lineas"]), 2)
                # El mensaje (para copiar y para el informe) no cambia.
                self.assertTrue(hallazgo.mensaje.startswith(
                    "Se identificaron las siguientes columnas numéricas comparadas con texto:"))

    def test_con_menos_de_4_sigue_la_lista(self):
        cuerpo = ("SELECT A.cNroDoc FROM dbo.DOCREC A WITH(NOLOCK) WHERE A.cNroDoc = @c AND nProducto = '232'\n"
                  "SELECT nConsSisValor FROM dbo.CONSTSISTEMA WITH(NOLOCK) WHERE nConsSisCod = '4055'\n"
                  "SELECT dc.cNroDoc FROM dbo.docrec dc WITH(NOLOCK) WHERE dc.nEstado = '4' AND dc.cNroDoc = @c")
        for modulo, armar, revisar in MODULOS:
            with self.subTest(modulo=modulo):
                self.assertIsNone(getattr(_hallazgo(armar(cuerpo), revisar), "grupos", None))

    def test_un_solo_caso_sin_tabla(self):
        hallazgo = _hallazgo(_procedimiento(
            "SELECT nConsSisValor FROM dbo.CONSTSISTEMA WITH(NOLOCK) WHERE nConsSisCod = '4055'"), verificar_procedimiento_normal)
        self.assertIsNone(getattr(hallazgo, "grupos", None))


if __name__ == "__main__":
    unittest.main()
