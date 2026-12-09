"""Falsos positivos de la carpeta PRB04 de Bitbucket (PA_MovLav_PreCierreEjecutaNew; usuaria, 8 dic.).

A: temporal creada con esquema delante (CREATE TABLE [dbo].[#Lavado]): SQL Server ignora el esquema y crea #Lavado.
C: BEGIN TRAN como primera instrucción del TRY y COMMIT como última: el ROLLBACK del CATCH no puede fallar.
Cada caso trae su contraparte: lo que sí es un error se sigue marcando.
"""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)


def _tipos(codigo):
    return [h.regla for h in validar_estructura(codigo) or []]


def _reglas(codigo):
    return [h.regla for h in verificar_procedimiento_normal(codigo)]


def _pa_con_lavado(creacion):
    return ("CREATE PROCEDURE dbo.PA_Lavado_Ins AS BEGIN\nSET NOCOUNT ON;\n"
            f"{creacion}\n"
            "INSERT INTO #Lavado (cCodigo) SELECT c.cCodigo FROM dbo.Cliente c WITH (NOLOCK) ORDER BY c.cCodigo;\n"
            "SELECT l.nFila, l.cCodigo FROM #Lavado l;\nEND")


class TestTemporalConEsquema(unittest.TestCase):
    def test_creada_con_dbo_y_corchetes_no_es_sin_crear(self):
        codigo = _pa_con_lavado("CREATE TABLE [dbo].[#Lavado] ([nFila] INT IDENTITY(1,1), [cCodigo] VARCHAR(20));")
        self.assertFalse({"TEMPORAL_SIN_CREAR", "TEMPORAL_SIN_CREAR_VALIDAR"} & set(_reglas(codigo)))

    def test_creada_con_dbo_sin_corchetes_no_es_sin_crear(self):
        codigo = _pa_con_lavado("CREATE TABLE dbo.#Lavado (nFila INT IDENTITY(1,1), cCodigo VARCHAR(20));")
        self.assertFalse({"TEMPORAL_SIN_CREAR", "TEMPORAL_SIN_CREAR_VALIDAR"} & set(_reglas(codigo)))

    def test_select_into_con_dbo_no_es_sin_crear(self):
        codigo = ("CREATE PROCEDURE dbo.PA_Lavado_Sel AS BEGIN\nSELECT c.cCodigo INTO dbo.#Lavado FROM dbo.Cliente c "
                  "WITH (NOLOCK);\nSELECT l.cCodigo FROM #Lavado l;\nEND")
        self.assertFalse({"TEMPORAL_SIN_CREAR", "TEMPORAL_SIN_CREAR_VALIDAR"} & set(_reglas(codigo)))

    def test_sin_crear_se_sigue_marcando(self):
        codigo = _pa_con_lavado("")
        self.assertTrue({"TEMPORAL_SIN_CREAR", "TEMPORAL_SIN_CREAR_VALIDAR"} & set(_reglas(codigo)))

    @unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no está instalado")
    def test_order_by_en_insert_con_identity_y_dbo_no_se_marca(self):
        codigo = _pa_con_lavado("CREATE TABLE [dbo].[#Lavado] ([nFila] INT IDENTITY(1,1), [cCodigo] VARCHAR(20));")
        self.assertNotIn("ORDER_BY_EN_INSERT", _tipos(codigo))

    @unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no está instalado")
    def test_order_by_en_insert_sin_identity_se_sigue_marcando(self):
        codigo = _pa_con_lavado("CREATE TABLE [dbo].[#Lavado] ([nFila] INT, [cCodigo] VARCHAR(20));")
        self.assertIn("ORDER_BY_EN_INSERT", _tipos(codigo))


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no está instalado")
class TestRollbackConTransaccionQueCubreElTry(unittest.TestCase):
    @staticmethod
    def _pa(cuerpo_try):
        return ("CREATE PROCEDURE dbo.PA_Mov_Upd AS BEGIN\nBEGIN TRY\n"
                f"{cuerpo_try}"
                "END TRY\nBEGIN CATCH\nROLLBACK TRANSACTION;\nTHROW;\nEND CATCH\nEND")

    def test_begin_tran_primero_y_commit_ultimo_no_se_marca(self):
        codigo = self._pa("BEGIN TRANSACTION;\nSET NOCOUNT ON;\nUPDATE dbo.T SET a = 1 WHERE b = 2;\n"
                          "COMMIT TRANSACTION;\n")
        self.assertNotIn("ROLLBACK_SIN_VALIDAR", _tipos(codigo))

    def test_codigo_antes_del_begin_tran_se_sigue_marcando(self):
        codigo = self._pa("UPDATE dbo.T SET a = 0 WHERE b = 1;\nBEGIN TRANSACTION;\n"
                          "UPDATE dbo.T SET a = 1 WHERE b = 2;\nCOMMIT TRANSACTION;\n")
        self.assertIn("ROLLBACK_SIN_VALIDAR", _tipos(codigo))

    def test_codigo_despues_del_commit_se_sigue_marcando(self):
        codigo = self._pa("BEGIN TRANSACTION;\nUPDATE dbo.T SET a = 1 WHERE b = 2;\nCOMMIT TRANSACTION;\n"
                          "UPDATE dbo.Log SET a = 1 WHERE b = 2;\n")
        self.assertIn("ROLLBACK_SIN_VALIDAR", _tipos(codigo))


if __name__ == "__main__":
    unittest.main()
