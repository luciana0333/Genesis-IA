"""
ROLLBACK_CON_TRANCOUNT_MAYOR_A_1 (alto, usuaria 1 dic., [CAPTACIONES].[PA_INSERCTSSUELDOS]): «IF @@TRANCOUNT > 1» antes
del ROLLBACK en el CATCH, con una sola transacción abierta, nunca se cumple. Probado en su SQLEXPRESS: la transacción
queda abierta, el error real se pierde (sale el 266) y @RETORNO queda en NULL.
Solo cuando de verdad no puede cumplirse: no con transacciones anidadas ni con SAVE TRANSACTION.
"""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)
REGLA = "ROLLBACK_CON_TRANCOUNT_MAYOR_A_1"

PA = """CREATE PROCEDURE dbo.PA_Prueba_Upd (@pnId INT, @pnRetorno INT OUTPUT)
AS
BEGIN
  BEGIN TRY
{tran}
      UPDATE dbo.CAP_CTS_SUELDOS SET nMontoRem = 1 WHERE nId = @pnId
{commit}
  END TRY
  BEGIN CATCH
{catch}
  END CATCH
END"""

UNA = "    BEGIN TRANSACTION"
COMMIT = "    COMMIT TRANSACTION"

SE_MARCA = {
    "> 1 (el caso real)": (UNA, COMMIT, "    IF @@TRANCOUNT > 1\n    BEGIN\n      ROLLBACK TRANSACTION;\n      SET @pnRetorno = -1;\n    END"),
    ">= 2": (UNA, COMMIT, "    IF @@TRANCOUNT >= 2 ROLLBACK"),
    "al revés 1 < @@TRANCOUNT": (UNA, COMMIT, "    IF 1 < @@TRANCOUNT ROLLBACK"),
    "entre paréntesis": (UNA, COMMIT, "    IF (@@TRANCOUNT > 1) ROLLBACK TRANSACTION"),
    "minúsculas": (UNA, COMMIT, "    if @@trancount > 1 rollback"),
    "transacción con nombre": ("    BEGIN TRANSACTION Operacion", "    COMMIT TRANSACTION Operacion",
                               "    IF @@TRANCOUNT > 1 ROLLBACK TRANSACTION Operacion"),
    "dos transacciones seguidas (cada una de un nivel)": (
        UNA + "\n      UPDATE dbo.T SET a = 1 WHERE b = 1\n" + COMMIT + "\n" + UNA, COMMIT,
        "    IF @@TRANCOUNT > 1 ROLLBACK"),
}

NO_SE_MARCA = {
    "> 0 (lo correcto)": (UNA, COMMIT, "    IF @@TRANCOUNT > 0 ROLLBACK"),
    "XACT_STATE() <> 0": (UNA, COMMIT, "    IF XACT_STATE() <> 0 ROLLBACK"),
    "= 1": (UNA, COMMIT, "    IF @@TRANCOUNT = 1 ROLLBACK"),
    ">= 1": (UNA, COMMIT, "    IF @@TRANCOUNT >= 1 ROLLBACK"),
    "> 1 pero hace COMMIT, no ROLLBACK": (UNA, COMMIT, "    IF @@TRANCOUNT > 1 COMMIT"),
    "transacciones anidadas (dos niveles)": (UNA + "\n" + UNA, COMMIT + "\n" + COMMIT, "    IF @@TRANCOUNT > 1 ROLLBACK"),
    "con SAVE TRANSACTION": (UNA + "\n    SAVE TRANSACTION Punto", COMMIT, "    IF @@TRANCOUNT > 1 ROLLBACK TRANSACTION Punto"),
    "comparado con una variable": (UNA, COMMIT, "    IF @@TRANCOUNT > @pnId ROLLBACK"),
}


@unittest.skipUnless(HAY_SCRIPTDOM, "Requiere ScriptDom (SSMS)")
class RollbackConTrancountMayorA1Test(unittest.TestCase):
    def _reglas(self, tran, commit, catch):
        sql = PA.format(tran=tran, commit=commit, catch=catch)
        return [h for h in validar_estructura(sql) if h.regla == REGLA]

    def test_se_marca_alto(self):
        for caso, partes in SE_MARCA.items():
            with self.subTest(caso=caso):
                hallazgos = self._reglas(*partes)
                self.assertEqual(len(hallazgos), 1)
                self.assertEqual(hallazgos[0].severidad.value, "alto")
                self.assertIn("IF @@TRANCOUNT > 0", hallazgos[0].mensaje)

    def test_no_se_marca(self):
        for caso, partes in NO_SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertEqual(self._reglas(*partes), [])

    def test_no_repite_rollback_sin_validar(self):
        sql = PA.format(tran=UNA, commit=COMMIT, catch="    IF @@TRANCOUNT > 1 ROLLBACK")
        self.assertNotIn("ROLLBACK_SIN_VALIDAR", [h.regla for h in validar_estructura(sql)])
