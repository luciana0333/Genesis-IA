"""Validador SQL Server en la pestaña «Script de datos» (usuaria, 8 dic., PRB05): solo lo puntual que hace fallar el
script (sintaxis, «;» que falta, INSERT con columnas y valores distintos…). Sin TOP sin ORDER BY, UNION sin ALL, etc."""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM
from app.analizadores.validador_en_modulos import validar_para_modulo

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.leer("SELECT 1") is not None


def _reglas(tipo, sql):
    return sorted(h.regla for h in validar_para_modulo(tipo, sql)["hallazgos"])


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class ValidadorEnScriptsTest(unittest.TestCase):
    def test_insert_con_columnas_distintas_se_ve(self):
        sql = "INSERT INTO dbo.Parametro (nId, cNombre, nValor) VALUES (1, 'A')"
        self.assertEqual(_reglas("script", sql), ["INSERT_COLUMNAS_NO_COINCIDEN"])

    def test_error_de_sintaxis_se_ve(self):
        self.assertEqual(_reglas("script", "UPDATE dbo.C SET n = (1 WHERE i = 1"), ["ERROR_SINTAXIS"])

    def test_punto_y_coma_antes_de_throw_se_ve(self):
        sql = ("BEGIN TRY\n  UPDATE dbo.C SET n = 1 WHERE i = 1\nEND TRY\nBEGIN CATCH\n"
               "  SELECT ERROR_MESSAGE()\n  THROW\nEND CATCH")
        self.assertTrue(set(_reglas("script", sql)) & {"PUNTO_Y_COMA_FALTANTE", "THROW_TOMADO_COMO_ALIAS"})

    def test_rollback_sin_validar_se_ve(self):
        # Algo después del COMMIT: si eso falla, la transacción ya está cerrada y el ROLLBACK da otro error.
        # (Con BEGIN TRAN primero y COMMIT al final del TRY no se observa: ya estaba así.)
        sql = ("BEGIN TRY\n  BEGIN TRAN\n  UPDATE dbo.C SET n = 1 WHERE i = 1;\n  COMMIT\n  SELECT 'OK';\nEND TRY\n"
               "BEGIN CATCH\n  ROLLBACK;\n  THROW;\nEND CATCH")
        self.assertEqual(_reglas("script", sql), ["ROLLBACK_SIN_VALIDAR"])
        validado = sql.replace("  ROLLBACK;", "  IF @@TRANCOUNT > 0 ROLLBACK;")
        self.assertEqual(_reglas("script", validado), [])

    def test_filas_de_values_con_distinta_cantidad(self):
        """9 dic.: sin lista de columnas, cada fila debe traer la misma cantidad que la primera (error 10709)."""
        sql = "INSERT INTO dbo.Producto\nVALUES (1, 'Ahorro', 1),\n       (2, 'Credito');"
        hallazgos = validar_para_modulo("script", sql)["hallazgos"]
        self.assertEqual([h.regla for h in hallazgos], ["VALUES_FILAS_DISTINTAS"])
        self.assertEqual(hallazgos[0].linea, 3)
        self.assertEqual(hallazgos[0].severidad.value, "alto")  # alto, no crítico (usuaria, 9 dic.)
        self.assertIn("primera fila de VALUES envía 3 valores, pero otra fila envía 2 valores", hallazgos[0].mensaje)
        self.assertIn("error 10709", hallazgos[0].mensaje)
        # También en Procedimientos.
        self.assertIn("VALUES_FILAS_DISTINTAS", _reglas("procedimiento_normal", sql))

    def test_filas_iguales_o_con_columnas_no_es_esta_regla(self):
        casos = {
            "todas iguales": "INSERT INTO dbo.Producto VALUES (1, 'Ahorro', 1), (2, 'Credito', 1);",
            "una sola fila": "INSERT INTO dbo.Producto VALUES (1, 'Ahorro');",
            "valores con funciones y comas dentro": "INSERT INTO dbo.P VALUES (1, CONCAT('a', ',', 'b')), (2, LEFT('x,y', 1));",
            "temporal": "CREATE TABLE #P (n INT, c VARCHAR(5) COLLATE SQL_Latin1_General_CP1_CI_AS)\n"
                        "INSERT INTO #P VALUES (1, 'a'), (2, 'b');",
        }
        for caso, sql in casos.items():
            with self.subTest(caso=caso):
                self.assertNotIn("VALUES_FILAS_DISTINTAS", _reglas("script", sql))
        # Con lista de columnas lo marca la regla de siempre (una sola tarjeta, no dos).
        con_columnas = "INSERT INTO dbo.P (n, c, b) VALUES (1, 'a', 1), (2, 'b');"
        self.assertEqual(_reglas("script", con_columnas), ["INSERT_COLUMNAS_NO_COINCIDEN"])

    def test_transaccion_fuera_del_try_se_ve(self):
        """9 dic.: BEGIN TRAN sin TRY ni XACT_ABORT: si falla una instrucción, el script sigue y hace COMMIT a medias."""
        sql = ("BEGIN TRAN\nINSERT INTO dbo.P (n) VALUES (1);\nINSERT INTO dbo.P (n) VALUES (2);\nCOMMIT")
        self.assertEqual(_reglas("script", sql), ["TRANSACCION_SIN_TRY"])
        protegidos = {
            "dentro del TRY": "BEGIN TRY\n  BEGIN TRAN\n  INSERT INTO dbo.P (n) VALUES (1);\n  COMMIT\nEND TRY\n"
                              "BEGIN CATCH\n  IF @@TRANCOUNT > 0 ROLLBACK;\n  THROW;\nEND CATCH",
            "con XACT_ABORT": "SET XACT_ABORT ON;\n" + sql,
        }
        for caso, protegido in protegidos.items():
            with self.subTest(caso=caso):
                self.assertNotIn("TRANSACCION_SIN_TRY", _reglas("script", protegido))

    def test_sugerencias_no_se_ven_en_scripts_pero_si_en_procedimientos(self):
        sql = ("SELECT TOP 1 nId FROM dbo.C WITH (NOLOCK)\n"
               "SELECT nId FROM dbo.A WITH (NOLOCK) UNION SELECT nId FROM dbo.B WITH (NOLOCK)")
        self.assertEqual(_reglas("script", sql), [])
        self.assertTrue(_reglas("procedimiento_normal", sql))


if __name__ == "__main__":
    unittest.main()
