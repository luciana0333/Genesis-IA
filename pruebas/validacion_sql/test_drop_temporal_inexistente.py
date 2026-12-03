"""
DROP_TEMPORAL_INEXISTENTE (bajo, usuaria 2 dic., CANALES.PA_NET_CCEExtArchivoRecep): «DROP TABLE IF EXISTS #TmpRegistros»
cuando la temporal es #TmpRegistro. Con IF EXISTS no da error: no borra nada y nadie se entera. Se mira el script entero:
una temporal creada antes de un GO sigue existiendo después.
"""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)
REGLA = "DROP_TEMPORAL_INEXISTENTE"

SE_MARCA = {
    "le sobra la s (el caso real)": "CREATE TABLE #TmpRegistro (ID INT)\nINSERT INTO #TmpRegistro (ID) VALUES (1)\n"
                                    "DROP TABLE IF EXISTS #TmpRegistros",
    "sin IF EXISTS": "CREATE TABLE #Cuentas (c INT)\nSELECT c FROM #Cuentas\nDROP TABLE #Cuenta",
    "nombre totalmente distinto": "CREATE TABLE #A (c INT)\nSELECT c FROM #A\nDROP TABLE IF EXISTS #Movimientos",
}

NO_SE_MARCA = {
    "se crea y se borra": "CREATE TABLE #TmpRegistro (ID INT)\nDROP TABLE IF EXISTS #TmpRegistro",
    "DROP al inicio y CREATE después": "DROP TABLE IF EXISTS #T\nCREATE TABLE #T (ID INT)\nSELECT ID FROM #T",
    "IF OBJECT_ID antes del CREATE": "IF OBJECT_ID('tempdb..#T') IS NOT NULL DROP TABLE #T\nCREATE TABLE #T (ID INT)",
    "SELECT INTO": "SELECT 1 AS n INTO #T\nDROP TABLE IF EXISTS #T",
    "temporal creada por quien llama (se usa aquí)": "INSERT INTO #CUENTAS_SALDO_RETIRO_CTS (c) VALUES (1)\n"
                                                    "DROP TABLE IF EXISTS #CUENTAS_SALDO_RETIRO_CTS",
    "creada antes de un GO y borrada después": "CREATE TABLE #T (ID INT)\nGO\nSELECT ID FROM #T\nGO\nDROP TABLE #T",
    "con corchetes": "CREATE TABLE [#T] (ID INT)\nDROP TABLE IF EXISTS #T",
    "temporal global": "CREATE TABLE ##G (ID INT)\nDROP TABLE IF EXISTS ##G",
    "tabla física": "DROP TABLE IF EXISTS dbo.TablaFisica",
    "varias en un DROP": "CREATE TABLE #A (c INT)\nCREATE TABLE #B (c INT)\nDROP TABLE IF EXISTS #A, #B",
}


@unittest.skipUnless(HAY_SCRIPTDOM, "Requiere ScriptDom (SSMS)")
class DropTemporalInexistenteTest(unittest.TestCase):
    def _hallazgos(self, sql):
        return [h for h in validar_estructura(sql) if h.regla == REGLA]

    def test_se_marca_bajo(self):
        for caso, sql in SE_MARCA.items():
            with self.subTest(caso=caso):
                hallazgos = self._hallazgos(sql)
                self.assertEqual(len(hallazgos), 1, sql)
                self.assertEqual(hallazgos[0].severidad.value, "bajo")

    def test_no_se_marca(self):
        for caso, sql in NO_SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertEqual(self._hallazgos(sql), [], sql)

    def test_propone_el_nombre_parecido(self):
        mensaje = self._hallazgos(SE_MARCA["le sobra la s (el caso real)"])[0].mensaje
        # Texto de la usuaria (2 dic.).
        self.assertEqual(mensaje,
                         "Se identificó que se intenta eliminar la tabla temporal #TmpRegistros, pero esta no se crea ni "
                         "se utiliza dentro del procedimiento; la tabla utilizada es #TmpRegistro. Se recomienda corregir "
                         "el nombre a #TmpRegistro, ya que el DROP TABLE intenta eliminar una tabla temporal que no "
                         "corresponde a la utilizada en el procedimiento.")

    def test_sin_nombre_parecido_pide_validar(self):
        mensaje = self._hallazgos(SE_MARCA["nombre totalmente distinto"])[0].mensaje
        self.assertEqual(mensaje,
                         "Se identificó que se intenta eliminar la tabla temporal #Movimientos, pero esta no se crea ni "
                         "se utiliza dentro del procedimiento. Se recomienda validar el nombre de la tabla temporal o "
                         "retirar el DROP TABLE, ya que intenta eliminar una tabla temporal que no se utiliza en el "
                         "procedimiento.")

    def test_sin_validar_avisa_el_error_3701(self):
        sin_validar = "CREATE TABLE #A (c INT)\nSELECT c FROM #A\nDROP TABLE #Movimientos"
        self.assertIn("como no valida que exista, falla con el error 3701", self._hallazgos(sin_validar)[0].mensaje)
        protegido = "CREATE TABLE #A (c INT)\nSELECT c FROM #A\nIF OBJECT_ID('tempdb..#X') IS NOT NULL DROP TABLE #X"
        self.assertNotIn("3701", self._hallazgos(protegido)[0].mensaje)

    def test_varias_en_un_mensaje(self):
        sql = ("CREATE TABLE #A (c INT)\nSELECT c FROM #A\n"
               "IF OBJECT_ID('tempdb..#CTS') IS NOT NULL DROP TABLE #CTS\n"
               "IF OBJECT_ID('tempdb..#DEPOSITOS') IS NOT NULL DROP TABLE #DEPOSITOS")
        hallazgos = self._hallazgos(sql)
        self.assertEqual(len(hallazgos), 1)
        self.assertTrue(hallazgos[0].mensaje.startswith(
            "Se identificó que se intenta eliminar las tablas temporales #CTS y #DEPOSITOS, pero estas no se crean ni "
            "se utilizan dentro del procedimiento."), hallazgos[0].mensaje)
