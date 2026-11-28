import unittest

from app.analizadores.scriptdom import validar_estructura


class TestDivisorConCeroANull(unittest.TestCase):
    """Caso de la usuaria (28 nov.): el divisor ya convierte el 0 en NULL por dentro, así que no falla."""

    def _marcado(self, expresion):
        sql = f"CREATE PROCEDURE dbo.PA_Prueba_Sel_X AS\nBEGIN\n  SELECT {expresion} AS nPor FROM #T\nEND"
        return any(h.regla == "DIVISION_SIN_NULLIF" for h in validar_estructura(sql) or [])

    def test_protegido_por_dentro_no_se_marca(self):
        for expresion in ("SUM(nMora) / SUM(IIF(nSaldo = 0, NULL, nSaldo))",
                          "SUM(nMora) / SUM(IIF(nSaldo <> 0, nSaldo, NULL))",
                          "SUM(nMora) / SUM(CASE WHEN nSaldo = 0 THEN NULL ELSE nSaldo END)",
                          "SUM(nMora) / SUM(CASE WHEN nSaldo <> 0 THEN nSaldo END)",
                          "SUM(nMora) / SUM(NULLIF(nSaldo, 0))"):
            with self.subTest(expresion=expresion):
                self.assertFalse(self._marcado(expresion))

    def test_sin_proteccion_se_sigue_marcando(self):
        for expresion in ("SUM(nMora) / SUM(nSaldo)",
                          "SUM(nMora) / SUM(IIF(nSaldo = 0, 1, nSaldo)) + SUM(nMora) / SUM(IIF(nTipo = 1, NULL, nSaldo))"):
            with self.subTest(expresion=expresion):
                self.assertTrue(self._marcado(expresion))
