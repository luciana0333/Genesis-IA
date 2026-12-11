# -*- coding: utf-8 -*-
"""NOLOCK no se sugiere en una tabla que ya lleva una sugerencia de bloqueo (usuaria, 10 dic., PRB10
Logistica.PA_SiniestroCab_Ins_Siniestro): juntos dan error en SQL Server (1047). Al retirarla, vuelve a salir."""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal

_PA = """CREATE PROCEDURE Logistica.PA_SiniestroCab_Sel_Numero
(
 @nPeriodo INT
)
AS
BEGIN
 {}
END"""


def _reglas(consulta):
    return [h.regla for h in verificar_procedimiento_normal(_PA.format(consulta))
            if h.regla in ("NOLOCK_POR_EVALUAR", "CONSULTA_SIN_NOLOCK", "HINT_BLOQUEO_PROHIBIDO")]


def _tablas(consulta):
    return [h.mensaje for h in verificar_procedimiento_normal(_PA.format(consulta)) if h.regla == "NOLOCK_POR_EVALUAR"]


class NolockConBloqueo(unittest.TestCase):

    def test_con_bloqueo_solo_sale_la_alta(self):
        for pista in ("WITH(UPDLOCK, HOLDLOCK)", "WITH (updlock)", "WITH (HOLDLOCK)", "(UPDLOCK)", "WITH (XLOCK)",
                      "WITH (SERIALIZABLE)", "WITH (REPEATABLEREAD)", "WITH (TABLOCK)", "WITH (TABLOCKX)",
                      "WITH (PAGLOCK)", "WITH (ROWLOCK)", "WITH (READPAST)", "WITH (NOWAIT, UPDLOCK)",
                      "WITH (\n  UPDLOCK,\n  HOLDLOCK)"):
            for alias in ("", " A", " AS A"):
                with self.subTest(pista=pista, alias=alias):
                    reglas = _reglas(f"SELECT COUNT(nId) FROM LOGISTICA.SiniestroCab{alias} {pista};")
                    self.assertNotIn("NOLOCK_POR_EVALUAR", reglas)
                    self.assertIn("HINT_BLOQUEO_PROHIBIDO", reglas)

    def test_en_un_join_y_en_una_tabla_de_constantes(self):
        self.assertNotIn("NOLOCK_POR_EVALUAR", _reglas(
            "SELECT B.nId FROM dbo.Mov A WITH(NOLOCK) INNER JOIN dbo.MovCap B WITH(UPDLOCK) ON A.nId = B.nId;"))
        self.assertNotIn("CONSULTA_SIN_NOLOCK", _reglas("SELECT nConsCod FROM dbo.Constante WITH(UPDLOCK);"))

    def test_se_sigue_sugiriendo(self):
        for consulta in (
            "SELECT COUNT(nId) FROM LOGISTICA.SiniestroCab A;",  # ya se retiraron
            "SELECT COUNT(nId) FROM LOGISTICA.SiniestroCab A WITH (NOWAIT);",  # NOWAIT sí se combina con NOLOCK
            "SELECT COUNT(nId) FROM LOGISTICA.SiniestroCab A WITH (INDEX(UPDLOCK));",  # nombre de un índice
            "SELECT COUNT(nId) FROM LOGISTICA.SiniestroCab A WHERE (UPDLOCK = 1);",  # nombre de una columna
        ):
            with self.subTest(consulta=consulta):
                self.assertIn("NOLOCK_POR_EVALUAR", _reglas(consulta))

    def test_las_demas_tablas_de_la_consulta(self):
        mensajes = _tablas("SELECT B.nId FROM dbo.Mov A WITH(UPDLOCK) INNER JOIN dbo.MovCap B ON A.nId = B.nId;")
        self.assertEqual(len(mensajes), 1)
        self.assertIn("dbo.MovCap", mensajes[0])
        self.assertNotIn("dbo.Mov ", mensajes[0])


if __name__ == "__main__":
    unittest.main()
