import unittest

from app.analizadores.scriptdom import validar_estructura


def _reglas(sql):
    return [h.regla for h in validar_estructura(sql) or []]


class TestLoQueUnaFuncionNoPuedeTener(unittest.TestCase):
    """SQL Server no deja crear la función (probado en el SQLEXPRESS de la usuaria, 29 nov.): error 443 y 2772."""

    def test_transaccion_completa_igual_no_se_puede(self):
        sql = ("CREATE FUNCTION dbo.FN_X (@a INT)\nRETURNS INT\nAS\nBEGIN\n    BEGIN TRY\n        BEGIN TRAN;\n"
               "        COMMIT;\n    END TRY\n    BEGIN CATCH\n        ROLLBACK;\n    END CATCH\n    RETURN @a;\nEND")
        hallazgos = [h for h in validar_estructura(sql) if h.regla == "FUNCION_CON_TRANSACCION"]
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0].severidad.value, "critico")
        self.assertEqual(hallazgos[0].lineas, [5, 6, 7, 10])
        self.assertIn("error 443", hallazgos[0].mensaje)
        # Lo de «transacción fuera del TRY» no se suma: el problema real es que no se puede crear.
        self.assertNotIn("TRANSACCION_SIN_TRY", _reglas(sql))

    def test_temporal_en_funcion(self):
        sql = ("CREATE FUNCTION dbo.FN_X (@a INT)\nRETURNS INT\nAS\nBEGIN\n  DECLARE @n INT\n"
               "  SELECT @n = COUNT(*) FROM #T WHERE nId = @a\n  RETURN @n\nEND")
        self.assertIn("FUNCION_CON_TEMPORAL", _reglas(sql))

    def test_variable_de_tabla_si_se_permite(self):
        sql = ("ALTER FUNCTION dbo.FN_X (@a INT)\nRETURNS INT\nAS\nBEGIN\n  DECLARE @T TABLE (nId INT)\n  DECLARE @n INT\n"
               "  SELECT @n = COUNT(*) FROM @T WHERE nId = @a\n  RETURN @n\nEND")
        self.assertFalse({"FUNCION_CON_TEMPORAL", "FUNCION_CON_TRANSACCION"} & set(_reglas(sql)))

    def test_en_un_procedimiento_no_aplica(self):
        sql = ("CREATE PROCEDURE dbo.PA_X AS\nBEGIN\n  BEGIN TRY\n    BEGIN TRAN\n    SELECT 1 FROM #T\n    COMMIT\n"
               "  END TRY\n  BEGIN CATCH\n    IF @@TRANCOUNT > 0 ROLLBACK\n  END CATCH\nEND")
        self.assertFalse({"FUNCION_CON_TEMPORAL", "FUNCION_CON_TRANSACCION"} & set(_reglas(sql)))


if __name__ == "__main__":
    unittest.main()
