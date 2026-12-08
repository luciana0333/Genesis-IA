import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_scripts import verificar_script

TRY = ("BEGIN TRY\n  BEGIN TRANSACTION\n{cuerpo}\n  COMMIT TRANSACTION\nEND TRY\nBEGIN CATCH\n"
       "  IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;\n  THROW;\nEND CATCH")


def _reglas(sql):
    return sorted(h.regla for h in verificar_script(sql))


class TestScripts(unittest.TestCase):
    """Scripts de datos (usuaria, 29 nov.): buenas prácticas sin nombre ni encabezado; transacción con COMMIT y ROLLBACK
    (y recomendarla si no la hay); tabla sin esquema; INSERT a tabla física sin columnas. Lo masivo no se observa."""

    def test_scripts_reales_de_la_usuaria(self):
        update = ("UPDATE E SET\nE.DESTINO=CD.cDescripcionDestino\n FROM BI_CARTERA E with (nolock) \n"
                  " INNER JOIN DBCMACICA.DBO.creddestinos CD WITH(NOLOCK)\nON CD.nCodDestino = E.nColocDestino")
        self.assertEqual(_reglas(update), ["NOLOCK_EN_TABLA_FISICA", "SCRIPT_SIN_TRANSACCION", "SCRIPT_TABLA_SIN_ESQUEMA"])
        insert = TRY.format(cuerpo="  INSERT INTO dbo.IdentificacionClienteOpeConfig (cOpeCod, nMoneda) VALUES ('300446', 1), "
                                   "('300446', 2);")
        self.assertEqual(_reglas(insert), [])

    def test_lo_masivo_no_se_observa(self):
        inserts = "\n".join(f"  INSERT INTO dbo.Parametro (nId, cNombre) VALUES ({i}, 'Cliente {i}');" for i in range(1, 1501))
        self.assertEqual(_reglas(TRY.format(cuerpo=inserts)), [])
        filas = ",\n".join(f"    ({i}, 'Cliente {i}')" for i in range(1, 1001))
        self.assertEqual(_reglas(TRY.format(cuerpo="  INSERT INTO dbo.Parametro (nId, cNombre) VALUES\n" + filas + ";")), [])

    def test_transaccion(self):
        self.assertEqual(_reglas("UPDATE dbo.P SET c = 1 WHERE n = 1"), ["SCRIPT_SIN_TRANSACCION"])
        self.assertEqual(_reglas("BEGIN TRAN\nUPDATE dbo.P SET c = 1 WHERE n = 1\nCOMMIT"), ["SCRIPT_TRANSACCION_SIN_ROLLBACK"])
        self.assertIn("TRANSACCION_SIN_COMMIT", _reglas("BEGIN TRAN\nUPDATE dbo.P SET c = 1 WHERE n = 1\nROLLBACK"))
        # Solo temporales, variables de tabla o consultas: no hace falta transacción.
        self.assertEqual(_reglas("CREATE TABLE #T (nId INT)\nINSERT INTO #T (nId) VALUES (1)\nSELECT nId FROM #T"), [])
        self.assertEqual(_reglas("SELECT nId FROM dbo.Cliente WITH (NOLOCK) WHERE nId = 1"), [])

    def test_tabla_sin_esquema(self):
        hallazgo = next(h for h in verificar_script(TRY.format(cuerpo="  UPDATE Cliente SET n = 1 WHERE i = 1;\n"
                                                                      "  DELETE FROM Parametro WHERE i = 2;"))
                        if h.regla == "SCRIPT_TABLA_SIN_ESQUEMA")
        self.assertIn("las tablas Cliente y Parametro", hallazgo.mensaje)
        self.assertEqual(hallazgo.lineas, [3, 4])
        sin_falsos = {
            "alias": "DELETE C FROM dbo.Cliente C INNER JOIN dbo.Baja B ON B.nId = C.nId",
            "cte": ";WITH P AS (SELECT nId FROM dbo.C WITH (NOLOCK))\nUPDATE C SET n = 2 FROM dbo.C C INNER JOIN P ON P.nId = C.nId",
            "temporal y variable": "CREATE TABLE #T (n INT)\nDECLARE @V TABLE (n INT)\nINSERT INTO @V (n) SELECT n FROM #T",
            "función de tabla": "INSERT INTO dbo.L (c) SELECT value FROM STRING_SPLIT('a,b', ',')",
            "output": "UPDATE dbo.C SET n = 1 OUTPUT inserted.nId INTO @Cambios (nId) WHERE nId = 5",
            "base..tabla (otra regla)": "UPDATE DBCMACICA..Cliente SET n = 1 WHERE i = 1",
        }
        for caso, sql in sin_falsos.items():
            with self.subTest(caso=caso):
                self.assertNotIn("SCRIPT_TABLA_SIN_ESQUEMA", _reglas(TRY.format(cuerpo=sql)))

    def test_insert_sin_columnas(self):
        self.assertIn("SCRIPT_INSERT_SIN_COLUMNAS", _reglas(TRY.format(cuerpo="  INSERT INTO dbo.Parametro VALUES (26, 'N');")))
        self.assertIn("SCRIPT_INSERT_SIN_COLUMNAS", _reglas(TRY.format(cuerpo="  INSERT dbo.Parametro SELECT 2, 'y';")))
        for sql in ("  INSERT INTO #T VALUES (1);", "  INSERT INTO @V SELECT 1;", "  INSERT INTO dbo.P (n) VALUES (1);"):
            with self.subTest(sql=sql):
                self.assertNotIn("SCRIPT_INSERT_SIN_COLUMNAS", _reglas(TRY.format(cuerpo=sql)))

    def test_insert_sin_columnas_es_bajo_y_cuenta_los_valores(self):
        """61PSO2026_SCRIPT01 (usuaria, 1 dic.): mensaje suave, severidad baja y cuántos valores envía."""
        sql = "  INSERT INTO ConstSistema VALUES ('2100021', 'VERSION, ACTIVA', 1, DBO.FN_UltimaActualizacion('JGYA', 2));"
        hallazgo = next(h for h in verificar_script(TRY.format(cuerpo=sql)) if h.regla == "SCRIPT_INSERT_SIN_COLUMNAS")
        self.assertEqual(hallazgo.severidad.value, "bajo")
        self.assertEqual(hallazgo.mensaje,
                         "Se identificó un INSERT a ConstSistema que envía 4 valores sin indicar sus columnas. Se "
                         "recomienda indicarlas (ej.: INSERT INTO ConstSistema (columna1, columna2, …) VALUES …), ya "
                         "que así cada valor va a su columna aunque la tabla cambie.")
        con_select = next(h for h in verificar_script(TRY.format(cuerpo="  INSERT dbo.P SELECT 2, 'y';"))
                          if h.regla == "SCRIPT_INSERT_SIN_COLUMNAS")
        self.assertEqual(con_select.mensaje,
                         "Se identificó un INSERT a dbo.P sin indicar sus columnas. Se recomienda indicarlas "
                         "(ej.: INSERT INTO dbo.P (columna1, columna2, …) SELECT …), ya que así cada valor va a su "
                         "columna aunque la tabla cambie.")

    def test_varios_insert_sin_columnas_en_una_sola_observacion(self):
        """62PSO2026_Constante (usuaria, 7 dic.): «no debe haber observaciones duplicadas». Una tarjeta, en tabla."""
        sql = ("  INSERT INTO Seguridad.M_Contenedor VALUES ('016102','BCRP','P.png',1,16,0);\n"
               "  INSERT INTO Seguridad.M_Elemento VALUES ('1','A',NULL),\n    ('2','B',NULL);\n"
               "  INSERT INTO Seguridad.M_Contenedor VALUES ('016103','X','P.png',1,16,0);\n"
               "  INSERT dbo.P SELECT 2, 'y';")
        hallazgos = [h for h in verificar_script(TRY.format(cuerpo=sql)) if h.regla == "SCRIPT_INSERT_SIN_COLUMNAS"]
        self.assertEqual(len(hallazgos), 1)
        hallazgo = hallazgos[0]
        self.assertTrue(hallazgo.mensaje.startswith(
            "Se identificaron 4 INSERT sin indicar sus columnas: Seguridad.M_Contenedor (6 valores); "
            "Seguridad.M_Elemento (3 valores); dbo.P (SELECT). Se recomienda indicarlas en cada INSERT"),
            hallazgo.mensaje)
        self.assertEqual([(g["nombre"], g["envia"], len(g["lineas"])) for g in hallazgo.grupos],
                         [("Seguridad.M_Contenedor", ["6 valores"], 2), ("Seguridad.M_Elemento", ["3 valores"], 1),
                          ("dbo.P", ["SELECT"], 1)])
        self.assertEqual(len(hallazgo.lineas), 4)

    def test_no_sugiere_nolock_al_leer_la_tabla_despues_de_insertar(self):
        """62PSO2026_Constante (usuaria, 7 dic.): «INSERT INTO Seguridad.M_Contenedor …» y luego el MAX del Id en esa
        misma tabla. Con NOLOCK el MAX podría traer el Id sin confirmar de otra sesión."""
        insert_y_max = ("  INSERT INTO Seguridad.M_Contenedor (cCod, cNombre) VALUES ('016102', 'BCRP');\n"
                        "  DECLARE @nIdConten INT = (SELECT MAX(nIdConten) FROM Seguridad.M_Contenedor);\n"
                        "  INSERT INTO Seguridad.M_Elemento (nIdConten, cNombre) VALUES (@nIdConten, 'A');")
        self.assertNotIn("NOLOCK_POR_EVALUAR", _reglas(TRY.format(cuerpo=insert_y_max)))
        sin_falsos_negativos = {
            # Se lee ANTES de insertar: se sigue sugiriendo.
            "lectura antes del insert": "  DECLARE @n INT = (SELECT MAX(nId) FROM dbo.Lote);\n"
                                        "  INSERT INTO dbo.Lote (nId) VALUES (@n + 1);",
            # Se inserta en otra tabla: se sigue sugiriendo.
            "otra tabla": "  INSERT INTO dbo.Lote (nId) VALUES (1);\n  DECLARE @n INT = (SELECT MAX(nId) FROM dbo.Cliente);",
            # Insertar en una temporal con el mismo nombre no cuenta.
            "temporal": "  CREATE TABLE #Lote (nId INT);\n  INSERT INTO #Lote (nId) VALUES (1);\n"
                        "  DECLARE @n INT = (SELECT MAX(nId) FROM dbo.Lote);",
        }
        for caso, cuerpo in sin_falsos_negativos.items():
            with self.subTest(caso=caso):
                self.assertIn("NOLOCK_POR_EVALUAR", _reglas(TRY.format(cuerpo=cuerpo)))

    def test_en_procedimientos_el_insert_no_cuenta(self):
        """Solo scripts: en un procedimiento leer después de un INSERT se sigue observando (regla de siempre)."""
        sql = ("CREATE PROCEDURE dbo.PA_Prueba_Ins AS\nBEGIN\n  INSERT INTO dbo.Lote (nId) VALUES (1);\n"
               "  SELECT MAX(nId) FROM dbo.Lote;\nEND")
        self.assertIn("NOLOCK_POR_EVALUAR", [h.regla for h in verificar_procedimiento_normal(sql)])

    def test_nada_del_nombre_ni_encabezado_y_textos_de_script(self):
        hallazgos = verificar_script(TRY.format(cuerpo="  DECLARE @nSinUso INT;\n  UPDATE dbo.C SET n = 1 WHERE i = 1;"))
        self.assertFalse(any(h.regla.startswith(("PROCEDIMIENTO_", "ENCABEZADO_")) for h in hallazgos))
        sin_uso = next(h for h in hallazgos if h.regla == "VARIABLE_DECLARADA_SIN_USO")
        self.assertIn("dentro del script", sin_uso.mensaje)

    def test_buenas_practicas_de_siempre(self):
        self.assertIn("LTRIM_RTRIM_PROHIBIDO", _reglas(TRY.format(cuerpo="  UPDATE dbo.C SET c = LTRIM(RTRIM(c)) WHERE i = 1;")))
        self.assertIn("MODIFICACION_SIN_WHERE", _reglas(TRY.format(cuerpo="  UPDATE dbo.C SET n = 1;")))


class TestTextoDeColumnaNoEsSqlDinamico(unittest.TestCase):
    """29 nov.: en «UPDATE … SET cObs = 'FROM Tabla'» el texto va a una columna: no es SQL dinámico ni una tabla."""

    def test_texto_en_columna(self):
        reglas = [h.regla for h in verificar_procedimiento_normal("UPDATE dbo.Cliente SET cObs = 'FROM Tabla' WHERE nId = 1")]
        self.assertNotIn("NOLOCK_POR_EVALUAR", reglas)

    def test_sql_dinamico_de_verdad_se_sigue_viendo(self):
        for sql in ("DECLARE @cSql NVARCHAR(MAX)\nSET @cSql = 'SELECT nId FROM dbo.Cliente'\nEXEC sp_executesql @cSql",
                    "DECLARE @cSql NVARCHAR(MAX) = N'SELECT nId FROM dbo.Cliente'\nEXEC (@cSql)"):
            with self.subTest(sql=sql[:40]):
                reglas = [h.regla for h in verificar_procedimiento_normal(sql)]
                self.assertIn("NOLOCK_POR_EVALUAR", reglas)
                self.assertIn("SQL_DINAMICO_PROHIBIDO", reglas)


if __name__ == "__main__":
    unittest.main()
