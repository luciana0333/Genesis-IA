"""CREATE SCHEMA dentro de BEGIN TRY / BEGIN TRANSACTION (usuaria, 8 dic., PRB05 102PSN2026_SCHEMA.sql).

SQL Server exige que CREATE SCHEMA sea la única instrucción de su lote (comprobado en SQLEXPRESS: error 156). No es
crítico: una sola observación media que recomienda separarlo con GO, en vez de dos errores de sintaxis.
"""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura
from app.analizadores.validador_en_modulos import validar_para_modulo

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.leer("SELECT 1") is not None

REAL = """BEGIN TRY
	BEGIN TRANSACTION OPERACION
		CREATE SCHEMA Conciliacion
	COMMIT TRANSACTION OPERACION
	SELECT 'OK'
END TRY
BEGIN CATCH
	IF XACT_STATE()<>0
		ROLLBACK TRANSACTION OPERACION
END CATCH"""


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no disponible")
class CreateSchemaEnBloqueTest(unittest.TestCase):
    def test_caso_real_una_sola_observacion_media(self):
        hallazgos = validar_estructura(REAL)
        self.assertEqual([h.regla for h in hallazgos], ["CREATE_SCHEMA_EN_BLOQUE"])
        self.assertEqual(hallazgos[0].severidad.value, "medio")
        self.assertEqual(hallazgos[0].linea, 3)
        self.assertIn("finalizarlo con GO", hallazgos[0].mensaje)

    def test_se_ve_en_el_modulo_de_tablas(self):
        resultado = validar_para_modulo("tabla_estructura", REAL)
        self.assertEqual([h.regla for h in resultado["hallazgos"]], ["CREATE_SCHEMA_EN_BLOQUE"])

    def test_solo_en_su_lote_no_se_observa(self):
        self.assertEqual(validar_estructura("CREATE SCHEMA Conciliacion\nGO\nSELECT 1"), [])

    def test_despues_de_go_no_se_observa(self):
        self.assertEqual(validar_estructura("SELECT 1\nGO\nCREATE SCHEMA Conciliacion\nGO"), [])

    def test_con_exec_no_se_observa(self):
        sql = "BEGIN TRY\n BEGIN TRANSACTION\n EXEC('CREATE SCHEMA Conciliacion')\n COMMIT\nEND TRY\nBEGIN CATCH\n ROLLBACK\nEND CATCH"
        self.assertEqual(validar_estructura(sql), [])

    def test_otro_error_de_sintaxis_se_conserva(self):
        # En otro lote (tras GO): en el mismo lote SQL Server y ScriptDom ya no leen más allá del primer error.
        sql = REAL + "\nGO\nSELECT FROM WHERE"
        reglas = [h.regla for h in validar_estructura(sql)]
        self.assertIn("CREATE_SCHEMA_EN_BLOQUE", reglas)
        self.assertIn("ERROR_SINTAXIS", reglas)

    def test_comentado_no_cuenta(self):
        sql = "BEGIN TRY\n -- CREATE SCHEMA Conciliacion\n SELECT 1\nEND TRY\nBEGIN CATCH\n SELECT 2\nEND CATCH"
        self.assertEqual(validar_estructura(sql), [])


if __name__ == "__main__":
    unittest.main()
