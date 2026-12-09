"""Falsos positivos de la carpeta PRB03 de Bitbucket (89PSA2026, OCR; usuaria, 7 dic.).

Cada caso trae su contraparte: lo que sí es un error se sigue marcando.
"""

import unittest

from app.analizadores import ortografia
from app.analizadores.analizador_diccionario_procedimientos import verificar_diccionario
from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)


def _tipos(codigo):
    return [h.regla for h in validar_estructura(codigo) or []]


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no está instalado")
class TestRowcountEnTry(unittest.TestCase):
    def test_rowcount_justo_despues_del_update_dentro_del_try(self):
        codigo = ("CREATE PROCEDURE dbo.PA_A_Upd AS BEGIN\nDECLARE @n INT;\nBEGIN TRY\nBEGIN TRANSACTION;\n"
                  "UPDATE dbo.T SET a = 1;\nSET @n = @@ROWCOUNT;\nCOMMIT TRANSACTION;\nEND TRY\n"
                  "BEGIN CATCH\nIF XACT_STATE() <> 0 ROLLBACK TRANSACTION;\nTHROW;\nEND CATCH\nEND")
        self.assertNotIn("ROWCOUNT_DESPUES_DE_OTRA", _tipos(codigo))

    def test_rowcount_despues_de_un_set_dentro_del_try_si_se_marca(self):
        codigo = ("CREATE PROCEDURE dbo.PA_A_Upd AS BEGIN\nDECLARE @n INT;\nBEGIN TRY\nUPDATE dbo.T SET a = 1;\n"
                  "SET @n = 1;\nIF @@ROWCOUNT = 0 RETURN;\nEND TRY\nBEGIN CATCH\nTHROW;\nEND CATCH\nEND")
        self.assertIn("ROWCOUNT_DESPUES_DE_OTRA", _tipos(codigo))


@unittest.skipUnless(HAY_SCRIPTDOM, "ScriptDom no está instalado")
class TestBloqueRepetidoEnCatch(unittest.TestCase):
    CONSULTA = ("SELECT a.nId, a.cNombre, b.cDireccion, b.cTelefono FROM dbo.Cliente a INNER JOIN dbo.Direccion b "
                "ON b.nId = a.nId WHERE a.nEstado = 1 AND b.nEstado = 1 AND a.cNombre LIKE 'A%';\n")

    def test_relectura_en_el_catch_no_es_bloque_repetido(self):
        codigo = (f"CREATE PROCEDURE dbo.PA_A_Sel AS BEGIN\nBEGIN TRY\n{self.CONSULTA}END TRY\nBEGIN CATCH\n"
                  f"{self.CONSULTA}THROW;\nEND CATCH\nEND")
        self.assertNotIn("BLOQUE_REPETIDO", _tipos(codigo))

    def test_repetida_dos_veces_en_el_try_si_se_marca(self):
        codigo = (f"CREATE PROCEDURE dbo.PA_A_Sel AS BEGIN\nBEGIN TRY\n{self.CONSULTA}{self.CONSULTA}END TRY\n"
                  f"BEGIN CATCH\nTHROW;\nEND CATCH\nEND")
        self.assertIn("BLOQUE_REPETIDO", _tipos(codigo))


class TestNolockEnCteDeUpdate(unittest.TestCase):
    @staticmethod
    def _nolock(codigo):
        return [h.mensaje for h in verificar_procedimiento_normal(codigo) if "NOLOCK" in h.regla]

    def test_cte_que_alimenta_un_update_no_pide_nolock(self):
        codigo = ("CREATE PROCEDURE dbo.PA_Cola_Upd AS BEGIN\n;WITH c AS (SELECT TOP (5) o.nId FROM dbo.Evento o "
                  "INNER JOIN dbo.Documento d ON d.nId = o.nDocId) UPDATE o SET o.nEstado = 2 FROM dbo.Evento o "
                  "INNER JOIN c ON c.nId = o.nId; END")
        self.assertEqual(self._nolock(codigo), [])

    def test_varias_cte_antes_de_un_delete(self):
        codigo = ("CREATE PROCEDURE dbo.PA_X_Del AS BEGIN\n;WITH a AS (SELECT nId FROM dbo.Cliente), b (x) AS "
                  "(SELECT nId FROM dbo.Cuenta) DELETE o FROM dbo.Mov o JOIN b ON b.x = o.nId; END")
        self.assertEqual(self._nolock(codigo), [])

    def test_cte_de_un_select_o_de_un_update_a_temporal_si_pide_nolock(self):
        for codigo in (
            "CREATE PROCEDURE dbo.PA_X_Sel AS BEGIN\n;WITH c AS (SELECT nId FROM dbo.Cliente) SELECT * FROM c; END",
            "CREATE PROCEDURE dbo.PA_X_Upd AS BEGIN\n;WITH c AS (SELECT nId FROM dbo.Cliente) UPDATE #t SET n = 1 "
            "FROM #t JOIN c ON c.nId = #t.nId; END",
        ):
            with self.subTest(codigo=codigo):
                self.assertTrue(any("dbo.Cliente" in m for m in self._nolock(codigo)))


class TestOrtografiaPrb03(unittest.TestCase):
    def test_palabras_validas(self):
        texto = ("Eventos elegibles de la Tabla NETOrigenes y NETOrigenesDetalles, patrón outbox, "
                 "SERVICIO BEDROCK, los canales")
        self.assertEqual(ortografia.palabras_mal_escritas(texto), [])

    def test_columnas_en_ingles(self):
        for nombre in ("cRequestHash", "cClientRequestToken"):
            with self.subTest(nombre=nombre):
                self.assertEqual(ortografia.errores_en_nombre(nombre), [])

    def test_plural_mal_formado_si_se_marca(self):
        self.assertEqual([p for p, _ in ortografia.palabras_mal_escritas("cuentaes clientez")],
                         ["cuentaes", "clientez"])


def _dd(nombre, parametro="@nId"):
    comun = "@name=N'MS_Description', @level0type=N'SCHEMA', @level0name=N'dbo', @level1type=N'PROCEDURE'"
    return (f"EXEC sys.sp_addextendedproperty {comun}, @value=N'Procedimiento que registra datos.', "
            f"@level1name=N'{nombre}';\n"
            f"EXEC sys.sp_addextendedproperty {comun}, @value=N'Identificador del registro.', @level1name=N'{nombre}', "
            f"@level2type=N'PARAMETER', @level2name=N'{parametro}';\n")


class TestDiccionarioNombreSinSufijo(unittest.TestCase):
    SCRIPT = ("CREATE PROCEDURE dbo.PA_X_Ins_Proceso @nId INT AS BEGIN SELECT @nId END\nGO\n"
              "CREATE PROCEDURE dbo.PA_Y_Sel @nId INT AS BEGIN SELECT @nId END")

    def test_documentado_sin_la_ultima_parte_es_una_sola_observacion(self):
        reglas = [h.regla for h in verificar_diccionario(self.SCRIPT, _dd("PA_X_Ins") + _dd("PA_Y_Sel"))]
        self.assertEqual(reglas, ["NOMBRE_NO_COINCIDE"])

    def test_si_tambien_esta_documentado_con_su_nombre_el_otro_es_otro_procedimiento(self):
        reglas = [h.regla for h in verificar_diccionario(
            self.SCRIPT, _dd("PA_X_Ins_Proceso") + _dd("PA_Y_Sel") + _dd("PA_X_Ins"))]
        self.assertEqual(reglas, ["PROCEDIMIENTO_FUERA_DEL_SCRIPT"])

    def test_varios_nombres_en_una_observacion_con_cada_cambio(self):
        hallazgos = verificar_diccionario(self.SCRIPT.replace("PA_Y_Sel", "PA_Y_Sel_Id"),
                                          _dd("PA_X_Ins") + _dd("PA_Y_Sel"))
        self.assertEqual(len(hallazgos), 1)
        self.assertIn("'PA_X_Ins': corregir por 'PA_X_Ins_Proceso'", hallazgos[0].mensaje)
        self.assertIn("'PA_Y_Sel': corregir por 'PA_Y_Sel_Id'", hallazgos[0].mensaje)

    SCRIPT_ALMACEN = ("CREATE PROCEDURE dbo.PA_Doc_Upd_Almacen_Inicio @nId INT AS BEGIN SELECT @nId END\nGO\n"
                      "CREATE PROCEDURE dbo.PA_Y_Sel @nId INT AS BEGIN SELECT @nId END")

    def test_parecido_a_uno_ya_documentado_es_otro_procedimiento(self):
        """PRB03 sin el archivo de AlmacenamientoS3_Fin: no es «corregir Fin por Inicio» (Inicio ya está documentado)."""
        hallazgos = verificar_diccionario(self.SCRIPT_ALMACEN, _dd("PA_Doc_Upd_Almacen_Inicio") + _dd("PA_Y_Sel")
                                          + _dd("PA_Doc_Upd_Almacen_Fin"))
        self.assertEqual([h.regla for h in hallazgos], ["PROCEDIMIENTO_FUERA_DEL_SCRIPT"])

    def test_nombre_mal_escrito_de_uno_sin_documentar_sigue_siendo_nombre_no_coincide(self):
        hallazgos = verificar_diccionario(self.SCRIPT_ALMACEN, _dd("PA_Doc_Upd_Almacen_Inico") + _dd("PA_Y_Sel"))
        self.assertEqual([h.regla for h in hallazgos], ["NOMBRE_NO_COINCIDE"])


if __name__ == "__main__":
    unittest.main()
