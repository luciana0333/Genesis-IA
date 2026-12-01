"""Prueba real 215PSN2026_INSERT_HIST (usuaria, 30 nov.).

- RAISERROR con severidad 0 a 10 es un mensaje de avance (WITH NOWAIT), no un error: no se pide THROW.
- En un script de datos el WHILE se deja pasar: en scripts se revisa que estén completos y bien hechos.
"""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_scripts import verificar_script

CABECERA = "CREATE PROCEDURE dbo.PA_Prueba_Sel_Datos\nAS\nBEGIN\n"


def _raiserror(cuerpo: str) -> int:
    return sum(h.regla == "RAISERROR_USAR_THROW" for h in verificar_procedimiento_normal(CABECERA + cuerpo + "\nEND"))


class RaiserrorInformativoTest(unittest.TestCase):
    def test_mensajes_de_avance_no_se_marcan(self):
        for cuerpo in ("RAISERROR('SALTADO  %s  (YA CARGADO)', 0, 1, @cMes) WITH NOWAIT",
                       "RAISERROR(@cMsg, 0, 1) WITH NOWAIT",
                       "RAISERROR('TERMINADO. MESES OK: %d, CON ERROR: %d', 0, 1, @nOk, @nFalla) WITH NOWAIT",
                       "RAISERROR ('Aviso, con coma', 10, 1)"):
            with self.subTest(cuerpo=cuerpo):
                self.assertEqual(_raiserror(cuerpo), 0)

    def test_los_errores_se_siguen_marcando(self):
        for cuerpo in ("RAISERROR('Error grave', 16, 1)", "RAISERROR('Fin (x), con coma', 11, 1)",
                       "RAISERROR(@cMsg, @nSeveridad, 1)"):
            with self.subTest(cuerpo=cuerpo):
                self.assertEqual(_raiserror(cuerpo), 1)


class WhileEnScriptsTest(unittest.TestCase):
    def test_el_while_de_un_script_no_se_observa(self):
        script = ("DECLARE @dActual DATE = '2021-12-31'\nWHILE @dActual <= '2022-03-31'\nBEGIN\n"
                  "    EXEC DUN.PA_Proyeccion_Ins_ConsolidadoProyecciones @dActual\n"
                  "    SET @dActual = EOMONTH(DATEADD(MONTH, 1, @dActual))\nEND\n")
        self.assertNotIn("WHILE_PROHIBIDO", [h.regla for h in verificar_script(script)])

    def test_en_un_procedimiento_se_sigue_observando(self):
        reglas = [h.regla for h in verificar_procedimiento_normal(
            CABECERA + "DECLARE @n INT = 1\nWHILE @n < 3\nBEGIN\n SET @n += 1\nEND\nEND")]
        self.assertIn("WHILE_PROHIBIDO", reglas)


if __name__ == "__main__":
    unittest.main()
