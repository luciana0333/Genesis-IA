"""
«Reemplazar SELECT * por SELECT 1» (bajo; usuaria, 7 dic., Cheque.PA_GeneraAsientoChequeRebotadoCaptaciones_Ins):
«IF NOT EXISTS (SELECT * FROM MovOpeVarias WHERE …)». El EXISTS solo verifica si hay filas y no lee columnas: no es el
SELECT * de siempre (alto), se recomienda SELECT 1. Procedimientos y Reportes (la usuaria lo pidió en ambos).
"""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_reportes import verificar_reporte

NUEVA = "SELECT_ESTRELLA_EN_EXISTS"
SIEMPRE = "SELECT_ESTRELLA_PROHIBIDO"


def _procedimiento(cuerpo):
    return f"ALTER PROCEDURE dbo.P @c VARCHAR(22) AS\nBEGIN\nSET NOCOUNT ON\n{cuerpo}\nEND"


def _reporte(cuerpo):
    return f"ALTER PROCEDURE dbo.PA_GDD_X_Sel @c VARCHAR(22) AS\nBEGIN\nSET NOCOUNT ON\n{cuerpo}\nEND"


MODULOS = (("Procedimientos", _procedimiento, verificar_procedimiento_normal), ("Reportes", _reporte, verificar_reporte))

EN_EXISTS = {
    "el caso real (NOT EXISTS)": "IF NOT EXISTS (SELECT * FROM MovOpeVarias WITH (NOLOCK) WHERE cNroDoc = @c) PRINT 'x'",
    "EXISTS": "IF EXISTS (SELECT * FROM dbo.T WITH (NOLOCK) WHERE c = @c) PRINT 'x'",
    "con espacios y saltos": "IF EXISTS (\n    SELECT *\n    FROM dbo.T WITH (NOLOCK)\n    WHERE c = @c\n) PRINT 'x'",
    "en el WHERE de una consulta": "SELECT c FROM dbo.A WITH (NOLOCK) WHERE EXISTS (SELECT * FROM dbo.B WITH (NOLOCK) WHERE B.c = A.c)",
    "con TOP": "IF EXISTS (SELECT TOP 1 * FROM dbo.T WITH (NOLOCK) WHERE c = @c) PRINT 'x'",
    "paréntesis dobles": "IF (EXISTS ((SELECT * FROM dbo.T WITH (NOLOCK) WHERE c = @c))) PRINT 'x'",
}

FUERA_DE_EXISTS = {
    "SELECT * normal": "SELECT * FROM dbo.T WITH (NOLOCK) WHERE c = @c",
    "subconsulta IN": "SELECT c FROM dbo.A WITH (NOLOCK) WHERE c IN (SELECT * FROM dbo.B WITH (NOLOCK))",
    "tabla derivada": "SELECT B.c FROM (SELECT * FROM dbo.T WITH (NOLOCK)) B",
    "EXISTS lejos del SELECT": "IF EXISTS (SELECT 1 FROM dbo.T WITH (NOLOCK) WHERE c = @c)\nSELECT * FROM dbo.U WITH (NOLOCK)",
}


class SelectEstrellaEnExistsTest(unittest.TestCase):
    def _reglas(self, sql, revisar):
        return [h.regla for h in revisar(sql)]

    def test_en_exists_va_en_bajo_y_no_en_alto(self):
        for caso, cuerpo in EN_EXISTS.items():
            for modulo, armar, revisar in MODULOS:
                with self.subTest(caso=caso, modulo=modulo):
                    hallazgos = revisar(armar(cuerpo))
                    reglas = [h.regla for h in hallazgos]
                    self.assertIn(NUEVA, reglas, cuerpo)
                    self.assertNotIn(SIEMPRE, reglas, cuerpo)
                    self.assertEqual([h.severidad.value for h in hallazgos if h.regla == NUEVA], ["bajo"])

    def test_fuera_de_exists_sigue_en_alto(self):
        for caso, cuerpo in FUERA_DE_EXISTS.items():
            for modulo, armar, revisar in MODULOS:
                with self.subTest(caso=caso, modulo=modulo):
                    reglas = self._reglas(armar(cuerpo), revisar)
                    self.assertIn(SIEMPRE, reglas, cuerpo)
                    self.assertNotIn(NUEVA, reglas, cuerpo)

    def test_select_1_no_se_marca(self):
        for modulo, armar, revisar in MODULOS:
            with self.subTest(modulo=modulo):
                reglas = self._reglas(armar("IF EXISTS (SELECT 1 FROM dbo.T WITH (NOLOCK) WHERE c = @c) PRINT 'x'"), revisar)
                self.assertNotIn(NUEVA, reglas)
                self.assertNotIn(SIEMPRE, reglas)

    def test_mensaje_de_la_usuaria(self):
        hallazgo = [h for h in verificar_procedimiento_normal(_procedimiento(EN_EXISTS["el caso real (NOT EXISTS)"]))
                    if h.regla == NUEVA][0]
        self.assertEqual(
            hallazgo.mensaje,
            "Se identificó el uso de SELECT * dentro de un EXISTS sobre la tabla MovOpeVarias. Se recomienda reemplazar "
            "SELECT * por SELECT 1 (ej.: IF NOT EXISTS (SELECT 1 FROM MovOpeVarias WHERE …)), ya que el EXISTS solo "
            "verifica si existen registros y no utiliza las columnas consultadas; de esta forma se mantiene la buena "
            "práctica de evitar el uso de SELECT *.")

    def test_varios_en_una_observacion(self):
        cuerpo = ("IF NOT EXISTS (SELECT * FROM MovOpeVarias WITH (NOLOCK) WHERE cNroDoc = @c) PRINT 'a'\n"
                  "CREATE TABLE #CTAS (c INT)\nIF EXISTS (SELECT * FROM #CTAS WHERE c = 1) PRINT 'b'")
        for modulo, armar, revisar in MODULOS:
            with self.subTest(modulo=modulo):
                hallazgos = [h for h in revisar(armar(cuerpo)) if h.regla == NUEVA]
                self.assertEqual(len(hallazgos), 1)
                self.assertTrue(hallazgos[0].mensaje.startswith(
                    "Se identificaron 2 usos de SELECT * dentro de EXISTS sobre las tablas MovOpeVarias y #CTAS. "
                    "Se recomienda reemplazar SELECT * por SELECT 1 en cada EXISTS"), hallazgos[0].mensaje)
                self.assertEqual(len(hallazgos[0].lineas), 2)


if __name__ == "__main__":
    unittest.main()
