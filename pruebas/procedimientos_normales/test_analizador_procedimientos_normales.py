import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_reportes import verificar_reporte
from app.analizadores.select_estrella import QUE_HACER_SELECT_ESTRELLA, mensaje_select_estrella


class TestAnalizadorProcedimientosNormales(unittest.TestCase):
    def test_detecta_control_flujo_y_hints(self):
        sql = """
        WHILE @nEstado = 1 BEGIN SELECT 1 END;
        GOTO Salir;
        MERGE dbo.Cliente AS C USING #Tmp AS T ON C.nId = T.nId;
        SELECT cNombre FROM dbo.Cliente WITH(FORCESEEK) OPTION(RECOMPILE);
        """
        reglas = {hallazgo.regla for hallazgo in verificar_procedimiento_normal(sql)}

        self.assertTrue({"WHILE_PROHIBIDO", "GOTO_PROHIBIDO", "MERGE_PROHIBIDO"}.issubset(reglas))
        self.assertIn("HINT_PLAN_PROHIBIDO", reglas)

    def test_temporal_no_nolock_y_collate_en_texto(self):
        sql = """
        CREATE TABLE #Tmp (
            cNombre VARCHAR(100),
            nId INT
        );
        SELECT cNombre FROM #Tmp WITH(NOLOCK);
        """
        reglas = {hallazgo.regla for hallazgo in verificar_procedimiento_normal(sql)}

        self.assertIn("NOLOCK_EN_TABLA_TEMPORAL", reglas)
        self.assertIn("TEMPORAL_TEXTO_SIN_COLLATE", reglas)

    def test_detecta_select_into_select_estrellay_funciones_obsoletas(self):
        sql = """
        SELECT * INTO #Tmp FROM dbo.Cliente;
        SELECT STUFF((SELECT ',' + cNombre FROM dbo.Cliente FOR XML PATH('')), 1, 1, '');
        SELECT value FROM dbo.FN_SPLIT(@cValores, ',');
        SELECT LTRIM(RTRIM(cNombre)) FROM dbo.Cliente;
        """
        reglas = {hallazgo.regla for hallazgo in verificar_procedimiento_normal(sql)}

        self.assertIn("SELECT_INTO_PROHIBIDO", reglas)
        self.assertIn("SELECT_ESTRELLA_PROHIBIDO", reglas)
        self.assertIn("STUFF_FOR_XML_PATH_PROHIBIDO", reglas)
        self.assertIn("FN_SPLIT_PROHIBIDO", reglas)
        self.assertIn("LTRIM_RTRIM_PROHIBIDO", reglas)

    def test_collate_en_predicado_y_variable_sin_uso_y_comentario(self):
        sql = """
        -- SELECT * FROM dbo.Cliente;
        DECLARE @nNoUsada INT;
        SELECT cNombre FROM dbo.Cliente
        WHERE cNombre COLLATE SQL_Latin1_General_CP1_CI_AS = 'A';
        """
        reglas = {hallazgo.regla for hallazgo in verificar_procedimiento_normal(sql)}

        self.assertIn("COLLATE_EN_PREDICADO", reglas)
        self.assertIn("VARIABLE_DECLARADA_SIN_USO", reglas)
        self.assertIn("CODIGO_SQL_COMENTADO", reglas)

    def test_reglas_nuevas_para_nolock_order_by_option_y_cast_en_join(self):
        sql = """
        CREATE TABLE #Tmp (
            cNombre VARCHAR(100) COLLATE SQL_Latin1_General_CP1_CI_AS,
            nId INT
        );

        SELECT cNombre
        FROM dbo.Cliente AS c WITH(NOLOCK)
        JOIN #Tmp AS t WITH(NOLOCK) ON CAST(c.nId AS INT) = t.nId
        ORDER BY 1;

        UPDATE c
        SET c.cNombre = 'X'
        FROM dbo.Cliente AS c WITH(NOLOCK)
        JOIN dbo.Detalle AS d ON d.nClienteId = CAST(c.nId AS INT)
        WHERE c.nId = 1
        OPTION (RECOMPILE);
        """
        reglas = {hallazgo.regla for hallazgo in verificar_procedimiento_normal(sql)}

        self.assertIn("NOLOCK_EN_TABLA_TEMPORAL", reglas)
        self.assertIn("NOLOCK_EN_TABLA_FISICA", reglas)
        self.assertIn("HINT_PLAN_PROHIBIDO", reglas)
        self.assertIn("ORDER_BY_NUMERICO_PROHIBIDO", reglas)
        self.assertIn("CAST_EN_JOIN_PROHIBIDO", reglas)

    def test_prohibe_catalogo_sistema_sql_dinamico_y_varchar_max(self):
        sql = """
        DECLARE @sql VARCHAR(MAX) = 'SELECT 1 FROM sys.objects';
        EXEC(@sql);
        """
        reglas = {hallazgo.regla for hallazgo in verificar_procedimiento_normal(sql)}

        self.assertEqual(
            reglas & {"CATALOGO_SISTEMA_PROHIBIDO", "SQL_DINAMICO_PROHIBIDO", "VARCHAR_MAX_PROHIBIDO"},
            {"CATALOGO_SISTEMA_PROHIBIDO", "SQL_DINAMICO_PROHIBIDO", "VARCHAR_MAX_PROHIBIDO"},
        )

    def test_ejemplo_de_nombre_armado_con_el_nombre_escrito(self):
        casos = {
            "PA_ConsultarVentas": "PA_Ventas_Sel",
            "PA_ActualizarCliente": "PA_Cliente_Upd",
            "PA_Reporte": "PA_Reporte_Sel",
            "Cliente_Upd_Estado": "PA_Cliente_Upd_Estado",
            "SP_GetCliente": "PA_Cliente_Sel",
        }
        for nombre, sugerido in casos.items():
            with self.subTest(nombre=nombre):
                hallazgo = verificar_procedimiento_normal(f"CREATE PROCEDURE dbo.{nombre} AS SELECT 1;")[0]
                self.assertIn(f"(ej.: {sugerido}).", hallazgo.mensaje)

    def test_variable_into_no_es_select_into(self):
        # Caso del 17 nov.: @Into es una variable; «SELECT @Into AS cDato» no crea ninguna tabla.
        for sql in ("DECLARE @Into VARCHAR(50) = 'x';\nSELECT @Into AS cDato;",
                    "DECLARE @into VARCHAR(50);\nSET @into = (SELECT TOP 1 cNombre FROM dbo.Persona WITH (NOLOCK));\n"
                    "SELECT @INTO AS cDato, @into cOtro;",
                    "DECLARE @Into VARCHAR(50);\nINSERT INTO #T (cDato) SELECT @Into;"):
            with self.subTest(sql=sql):
                self.assertNotIn("SELECT_INTO_PROHIBIDO", {h.regla for h in verificar_procedimiento_normal(sql)})
        # Un SELECT INTO real se sigue marcando, aunque en la lista haya variables @Into o @From.
        sql = "SELECT @Into AS cA, @From AS cB INTO #Nueva FROM dbo.Persona WITH (NOLOCK);"
        hallazgo = next(h for h in verificar_procedimiento_normal(sql) if h.regla == "SELECT_INTO_PROHIBIDO")
        self.assertIn("la tabla #Nueva se crea con SELECT INTO", hallazgo.mensaje)

    def test_select_into_tras_begin_o_sin_punto_y_coma(self):
        tras_begin = "CREATE PROCEDURE dbo.PA_C_Sel\nAS\nBEGIN\n    SELECT c.n INTO #T FROM dbo.Cliente c;\nEND"
        self.assertIn(("SELECT_INTO_PROHIBIDO", 4), [(h.regla, h.linea) for h in verificar_procedimiento_normal(tras_begin)])
        sin_punto_y_coma = "DECLARE @x INT = 1\nSELECT c.n INTO #T FROM dbo.Cliente c WHERE c.n = @x"
        self.assertIn(("SELECT_INTO_PROHIBIDO", 2), [(h.regla, h.linea) for h in verificar_procedimiento_normal(sin_punto_y_coma)])
        for valido in ("INSERT INTO #T (n) SELECT c.n FROM dbo.Cliente c;", "DECLARE @n INT; SELECT @n = c.n FROM dbo.Cliente c;"):
            with self.subTest(sql=valido):
                self.assertNotIn("SELECT_INTO_PROHIBIDO", {h.regla for h in verificar_procedimiento_normal(valido)})

    def test_procedimiento_del_motor_puede_usar_select_estrella(self):
        sql = ("SELECT * FROM dbo.Cliente c;\nSELECT TOP 10 * FROM dbo.Zona z;\nSELECT c.* FROM dbo.Cliente c;\n"
               "SELECT o.name FROM sys.objects o;")
        de_negocio = {h.regla for h in verificar_procedimiento_normal(sql)}
        del_motor = {h.regla for h in verificar_procedimiento_normal(sql, es_del_motor=True)}
        self.assertIn("SELECT_ESTRELLA_PROHIBIDO", de_negocio)
        self.assertNotIn("SELECT_ESTRELLA_PROHIBIDO", del_motor)
        # El resto de reglas se sigue aplicando.
        self.assertIn("CATALOGO_SISTEMA_PROHIBIDO", del_motor)

    def test_select_top_y_alias_estrella(self):
        casos = {
            "SELECT TOP 10 * FROM dbo.Cliente c;": "uso de SELECT * sobre la tabla dbo.Cliente.",
            "SELECT TOP (10) PERCENT * FROM dbo.Cliente c;": "uso de SELECT * sobre la tabla dbo.Cliente.",
            "SELECT c.*, z.cNombre FROM dbo.Cliente AS c JOIN dbo.Zona z ON z.n = c.n;": "uso de SELECT * sobre la tabla dbo.Cliente.",
        }
        for sql, esperado in casos.items():
            with self.subTest(sql=sql):
                hallazgo = next(h for h in verificar_procedimiento_normal(sql) if h.regla == "SELECT_ESTRELLA_PROHIBIDO")
                self.assertIn(esperado, hallazgo.mensaje)
        for valido in ("SELECT COUNT(*) FROM dbo.Cliente c;", "SELECT c.nMonto * c.nTasa AS n FROM dbo.Cliente c;"):
            with self.subTest(sql=valido):
                self.assertNotIn("SELECT_ESTRELLA_PROHIBIDO", {h.regla for h in verificar_procedimiento_normal(valido)})

    def test_select_estrella_sobre_base_sin_esquema(self):
        hallazgo = next(h for h in verificar_procedimiento_normal("SELECT * FROM DBCMAICA..Cliente c WHERE c.n = 1;")
                        if h.regla == "SELECT_ESTRELLA_PROHIBIDO")
        self.assertIn("uso de SELECT * sobre la tabla DBCMAICA..Cliente.", hallazgo.mensaje)

    def test_texto_entre_comillas_no_se_revisa_como_codigo(self):
        sql = ("SELECT 'Revisar SELECT * FROM sys.objects' AS cNota, 'COLLATE Modern_Spanish_CI_AS' AS cOtra,\n"
               "       c.cNombre FROM dbo.Cliente c WITH (NOLOCK) WHERE c.nClienteId = 1;")
        self.assertEqual([h.regla for h in verificar_procedimiento_normal(sql)], [])

    def test_codigo_comentado_se_sigue_detectando(self):
        sql = "-- SELECT * FROM dbo.Cliente\n/* UPDATE dbo.Cliente SET a = 1 */\nSELECT 'nota' AS cNota;"
        hallazgos = [h for h in verificar_procedimiento_normal(sql) if h.regla == "CODIGO_SQL_COMENTADO"]
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0].lineas, [1, 2])

    def test_sql_dinamico_si_se_revisa(self):
        sql = "DECLARE @s NVARCHAR(400) = N'SELECT * FROM dbo.Cliente WITH (UPDLOCK)';\nEXEC sp_executesql @s;"
        reglas = {h.regla for h in verificar_procedimiento_normal(sql)}
        self.assertTrue({"SELECT_ESTRELLA_PROHIBIDO", "HINT_BLOQUEO_PROHIBIDO", "SQL_DINAMICO_PROHIBIDO"} <= reglas)

    def test_mensajes_que_muestran_textos(self):
        casos = {
            "SELECT 1 FROM dbo.Cliente c WITH (NOLOCK) WHERE c.cEstado IN ('A');": "IN ('A')",
            "WAITFOR DELAY '00:00:05';": "WAITFOR DELAY '00:00:05'",
            "SELECT 1 FROM dbo.Cliente c WITH (NOLOCK) WHERE LEFT(c.cCodigo, 3) = 'ABC';": "LIKE 'ABC%'",
        }
        for sql, esperado in casos.items():
            with self.subTest(sql=sql):
                self.assertIn(esperado, verificar_procedimiento_normal(sql)[0].mensaje)

    def test_indice_forzado(self):
        sql = (
            "SELECT V.nVentaId, C.cNombre\n    FROM dbo.Venta AS V\n"
            "    INNER JOIN dbo.Cliente AS C WITH (INDEX(IX_Cliente_nClienteId))\n        ON V.nClienteId = C.nClienteId;"
        )
        hallazgo = next(h for h in verificar_procedimiento_normal(sql) if h.regla == "INDICE_FORZADO")
        self.assertEqual(hallazgo.linea, 3)
        self.assertIn("usar el índice 'IX_Cliente_nClienteId' en la tabla dbo.Cliente", hallazgo.mensaje)
        igual = "SELECT c.n FROM dbo.Cliente c WITH (NOLOCK, INDEX = IX_Cliente);"
        self.assertIn("INDICE_FORZADO", {h.regla for h in verificar_procedimiento_normal(igual)})
        crear = "CREATE INDEX IX_T ON #T (nId);"
        reglas = {h.regla for h in verificar_procedimiento_normal(crear)}
        self.assertFalse({"INDICE_FORZADO", "HINT_PLAN_PROHIBIDO"} & reglas)

    def test_collate_distinto_al_de_la_empresa(self):
        sql = "CREATE TABLE #T (cNombre VARCHAR(50) COLLATE Modern_Spanish_CI_AS);\nSELECT t.cNombre FROM #T t;"
        hallazgo = next(h for h in verificar_procedimiento_normal(sql) if h.regla == "COLLATE_DISTINTO_AL_ESTANDAR")
        self.assertEqual((hallazgo.linea, hallazgo.severidad.value), (1, "medio"))
        self.assertIn("COLLATE Modern_Spanish_CI_AS, distinto al que usa la empresa", hallazgo.mensaje)
        self.assertIn("Valide si el COLLATE es el correcto", hallazgo.mensaje)

    def test_collate_database_default(self):
        sql = "CREATE TABLE #T (cNombre VARCHAR(50) COLLATE DATABASE_DEFAULT);\nSELECT t.cNombre FROM #T t;"
        reglas = {h.regla: h for h in verificar_procedimiento_normal(sql)}
        self.assertEqual(reglas["COLLATE_DATABASE_DEFAULT"].severidad.value, "alto")
        self.assertIn("(SQL_Latin1_General_CP1_CI_AS)", reglas["COLLATE_DATABASE_DEFAULT"].mensaje)
        self.assertNotIn("COLLATE_DISTINTO_AL_ESTANDAR", reglas)

    def test_collate_de_la_empresa_es_valido(self):
        sql = "CREATE TABLE #T (cNombre VARCHAR(50) COLLATE sql_latin1_general_cp1_ci_as);\nSELECT t.cNombre FROM #T t;"
        reglas = {h.regla for h in verificar_procedimiento_normal(sql)}
        self.assertFalse(reglas & {"COLLATE_DISTINTO_AL_ESTANDAR", "COLLATE_DATABASE_DEFAULT"})

    def test_nolock_por_evaluar_en_una_tabla(self):
        hallazgos = [h for h in verificar_procedimiento_normal("SELECT m.nMonto FROM dbo.MovCap m WHERE m.nId = 1;")
                     if h.regla == "NOLOCK_POR_EVALUAR"]
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0].severidad.value, "bajo")
        self.assertEqual(
            hallazgos[0].mensaje,
            "Se identificó una consulta de lectura sobre la tabla física dbo.MovCap sin utilizar WITH (NOLOCK). "
            "Se recomienda evaluar agregar WITH (NOLOCK) a la tabla física (ej.: FROM dbo.MovCap WITH (NOLOCK)), "
            "para evitar esperas por bloqueos durante la lectura, validando que su uso no afecte la consistencia "
            "de los datos consultados.",
        )

    def test_nolock_por_evaluar_movimientos_y_demas_tablas_en_una_observacion(self):
        sql = ("SELECT m.nMonto FROM dbo.CuentaMov m\nJOIN dbo.Constante k ON k.nId = m.nTipo\n"
               "JOIN dbo.Cliente c ON c.nId = m.nId\nJOIN dbo.CUENTAMOV x ON x.nId = m.nId;")
        reglas = {h.regla: h for h in verificar_procedimiento_normal(sql)}
        hallazgo = reglas["NOLOCK_POR_EVALUAR"]
        self.assertEqual(hallazgo.lineas, [1, 3, 4])
        self.assertTrue(hallazgo.mensaje.startswith(
            "Se identificaron consultas de lectura sobre las tablas físicas dbo.CuentaMov y dbo.Cliente sin utilizar "
            "WITH (NOLOCK). Se recomienda evaluar agregar WITH (NOLOCK) a cada tabla física (ej.: FROM dbo.CuentaMov "
            "WITH (NOLOCK))"))
        self.assertNotIn("Constante", hallazgo.mensaje)  # va en «Consulta de lectura sin WITH (NOLOCK)»
        self.assertIn("CONSULTA_SIN_NOLOCK", reglas)

    def test_variable_from_no_esconde_la_tabla_real(self):
        # Con @From en el mismo PA, la tabla física real sin NOLOCK se sigue marcando, y solo ella.
        sql = ("DECLARE @From VARCHAR(100);\nSET @From = (SELECT cCorreo FROM dbo.Movimiento WHERE nId = 1);\n"
               "SELECT @From AS cFrom;")
        hallazgo = next(h for h in verificar_procedimiento_normal(sql) if h.regla == "NOLOCK_POR_EVALUAR")
        self.assertIn("dbo.Movimiento", hallazgo.mensaje)
        self.assertNotIn("tabla física AS", hallazgo.mensaje)

    def test_nolock_por_evaluar_no_aplica_a_lo_que_no_es_tabla_fisica(self):
        casos = (
            "WITH Datos AS (SELECT 1 AS n) SELECT d.n FROM Datos d;",  # CTE
            ";WITH A AS (SELECT 1 AS n), [B] (x) AS (SELECT n FROM A) SELECT b.x FROM B b;",
            "SELECT o.name FROM sys.objects o JOIN INFORMATION_SCHEMA.COLUMNS c ON 1 = 1;",
            "SELECT i.nId FROM inserted i JOIN deleted d ON d.nId = i.nId;",  # tablas de un trigger
            "FETCH NEXT FROM cur INTO @nId;\nFETCH FROM cur2 INTO @nId;",  # cursores
            "SELECT t.n FROM dbo.fn_Tabla(1) t;",  # función de tabla
            "SELECT v.n FROM @Tabla v JOIN #T t ON 1 = 1;",
            # Variables que se llaman como palabras de SQL (caso real del 17 nov.: @From AS cFrom).
            "DECLARE @From VARCHAR(100) = 'x';\nSELECT @From AS cFrom, @From AS cOtro;",
            "DECLARE @Join VARCHAR(10), @from VARCHAR(10);\nSELECT @Join AS cA, @from cB;\nSET @FROM = @Join;",
        )
        for sql in casos:
            with self.subTest(sql=sql):
                self.assertNotIn("NOLOCK_POR_EVALUAR", {h.regla for h in verificar_procedimiento_normal(sql)})

    def test_consulta_sin_nolock_en_constantes_y_productos(self):
        hallazgos = [h for h in verificar_procedimiento_normal("SELECT k.nValor FROM dbo.Constante k WHERE k.nId = 1;")
                     if h.regla == "CONSULTA_SIN_NOLOCK"]
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0].severidad.value, "medio")
        self.assertEqual(
            hallazgos[0].mensaje,
            "Se identificó una consulta de lectura sobre la tabla física dbo.Constante sin utilizar WITH (NOLOCK). "
            "Se recomienda agregar WITH (NOLOCK) a la tabla física (ej.: FROM dbo.Constante WITH (NOLOCK)), para "
            "evitar que la consulta quede esperando mientras otros procesos mantienen bloqueados sus registros.",
        )

    def test_consulta_sin_nolock_varias_tablas_en_una_observacion(self):
        # 1 dic. (usuaria): dbo.Producto ya no es «de consulta» (es la tabla de cuentas con saldo): se evalúa.
        sql = ("SELECT k.nId FROM dbo.Constante k\nJOIN dbo.ConstSistema c ON c.nId = k.nId\n"
               "JOIN dbo.ConsSistema s ON s.nConsSisCod = k.nTipo\nJOIN dbo.Constantes t ON t.nId = k.nId\n"
               "SELECT 1 FROM dbo.Constante WHERE nId = 2;")
        hallazgos = [h for h in verificar_procedimiento_normal(sql) if h.regla == "CONSULTA_SIN_NOLOCK"]
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0].lineas, [1, 2, 3, 4, 5])
        self.assertTrue(hallazgos[0].mensaje.startswith(
            # Desde 3 tablas: «las siguientes tablas…: A; B; C.» (la pantalla las muestra en cajitas).
            "Se identificaron consultas de lectura sobre las siguientes tablas físicas sin utilizar WITH (NOLOCK): "
            "dbo.Constante; dbo.ConstSistema; dbo.ConsSistema; dbo.Constantes. Se recomienda agregar WITH (NOLOCK) a "
            "cada tabla física (ej.: FROM dbo.Constante WITH (NOLOCK))"))
        # Con 2 tablas sigue la frase de siempre; la misma tabla con corchetes cuenta una sola vez.
        dos = [h for h in verificar_procedimiento_normal(
            "SELECT 1 FROM dbo.Constante p\nJOIN [dbo].[Constante] q ON 1 = 1\nJOIN dbo.ConstSistema k ON 1 = 1")
            if h.regla == "CONSULTA_SIN_NOLOCK"][0]
        self.assertTrue(dos.mensaje.startswith(
            "Se identificaron consultas de lectura sobre las tablas físicas dbo.Constante y dbo.ConstSistema sin "
            "utilizar"))
        self.assertNotIn("NOLOCK_POR_EVALUAR", {h.regla for h in verificar_procedimiento_normal(sql)})

    def test_constsistema_tambien_debe_llevar_nolock(self):
        # Caso de la usuaria (7 nov.): ConstSistema (con t), escrita de cualquier forma, es tabla de constantes.
        for tabla in ("dbo.ConstSistema", "ConstSistema", "dbo.CONSTSISTEMA", "[dbo].[constsistema]", "dbo.ConsSistema"):
            with self.subTest(tabla=tabla):
                reglas = {h.regla for h in verificar_procedimiento_normal(f"SELECT s.nValor FROM {tabla} s WHERE s.nId = 1;")}
                self.assertIn("CONSULTA_SIN_NOLOCK", reglas)
                self.assertNotIn("NOLOCK_POR_EVALUAR", reglas)
        self.assertFalse({"CONSULTA_SIN_NOLOCK", "NOLOCK_POR_EVALUAR"} & {h.regla for h in verificar_procedimiento_normal(
            "SELECT s.nValor FROM dbo.ConstSistema s WITH (NOLOCK) WHERE s.nId = 1;")})

    def test_producto_que_se_actualiza_no_lleva_nolock(self):
        casos = (
            "UPDATE p SET p.nEstado = 1 FROM dbo.Producto p WHERE p.nId = 1;",
            "UPDATE dbo.Producto SET nEstado = 1 FROM dbo.Producto WHERE nId = 1;",
            "DELETE p FROM dbo.Producto p WHERE p.nId = 1;",
            # Subconsulta en el SET antes del FROM: sigue siendo el mismo UPDATE.
            "UPDATE p\nSET p.nTotal = (\n    SELECT COUNT(1) FROM #T t WHERE t.nId = p.nId\n)\nFROM dbo.Producto p\nWHERE p.nId = 1\n",
        )
        for sql in casos:
            with self.subTest(sql=sql):
                self.assertFalse({"NOLOCK_POR_EVALUAR", "CONSULTA_SIN_NOLOCK"} & {h.regla for h in verificar_procedimiento_normal(sql)})

    def test_sin_punto_y_coma_un_update_de_arriba_no_tapa_la_lectura(self):
        # Antes, sin «;», el UPDATE de arriba se tomaba como parte de la consulta y no se recomendaba nada.
        # La lectura de abajo es de otra tabla: si fuera la misma que se actualiza, ya no se sugiere NOLOCK (1 dic.).
        sql = ("UPDATE p\nSET p.nEstado = 1\nFROM dbo.CuentaMov p\nWHERE p.nId = 1\n\n"
               "SELECT p.cCtaCod\nFROM dbo.Constante p\nWHERE p.nEstado = 1\n")
        hallazgos = [h for h in verificar_procedimiento_normal(sql) if h.regla == "CONSULTA_SIN_NOLOCK"]
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0].linea, 7)

    def test_sin_observacion_de_nolock(self):
        casos = (
            "SELECT m.n FROM dbo.CuentaMov m WITH(NOLOCK) JOIN dbo.Constante k (NOLOCK) ON k.n = m.n;",
            "SELECT c.n FROM dbo.Cliente c WITH (READUNCOMMITTED);",
            "UPDATE m SET m.nEstado = 1 FROM dbo.CuentaMov m WHERE m.nId = 1;",  # la tabla que se actualiza
            "DELETE FROM dbo.CuentaMov WHERE nId = 1;",
            "SELECT 1 FROM #Mov m;",
        )
        for sql in casos:
            with self.subTest(sql=sql):
                self.assertFalse({"NOLOCK_POR_EVALUAR", "CONSULTA_SIN_NOLOCK"} & {h.regla for h in verificar_procedimiento_normal(sql)})

    def test_misma_columna_con_distinto_tipo_en_temporales(self):
        collate = "COLLATE SQL_Latin1_General_CP1_CI_AS"
        sql = (
            f"CREATE TABLE #Clientes (nId INT, cNombre VARCHAR(40) {collate});\n"
            f"CREATE TABLE #Resumen (nId INT, cNombre VARCHAR(30) {collate});\n"
            f"DECLARE @T TABLE (cNombre VARCHAR(40) {collate});\nSELECT t.cNombre FROM @T t;\n"
            # Las temporales se cruzan (11 nov.: solo cuentan las que se relacionan en una sentencia).
            f"INSERT INTO #Resumen (nId, cNombre) SELECT nId, cNombre FROM #Clientes;\n"
            f"INSERT INTO @T (cNombre) SELECT cNombre FROM #Resumen;"
        )
        hallazgos = [h for h in verificar_procedimiento_normal(sql) if h.regla == "TIPO_DISTINTO_ENTRE_TEMPORALES"]
        self.assertEqual([(h.linea, h.severidad.value) for h in hallazgos], [(1, "medio")])
        self.assertEqual(
            hallazgos[0].mensaje,
            "Se identificó la siguiente columna con diferentes tipos de datos o longitudes entre las tablas "
            "temporales: 'cNombre': VARCHAR(40) en 2 tablas temporales y VARCHAR(30) en #Resumen. Se recomienda "
            "validar los tipos de datos y longitudes definidos para cada columna, ya que las diferencias pueden "
            "generar conversiones implícitas. De confirmarse que cumplen el mismo propósito, se recomienda "
            "homologarlos.",
        )
        # El recorrido para una vez por tipo; la tablita «Ver tablas» trae las temporales de cada tipo.
        self.assertEqual(hallazgos[0].grupos, [{
            "nombre": "cNombre", "tipo": "Columna", "lineas": [1, 3, 2],
            "etiquetas": ["VARCHAR(40)", "VARCHAR(40)", "VARCHAR(30)"],
            "detalle": [{"tipo": "VARCHAR(40)", "tablas": ["#Clientes", "@T"], "lineas": [1, 3]},
                        {"tipo": "VARCHAR(30)", "tablas": ["#Resumen"], "lineas": [2]}],
        }])

    def test_caso_de_la_usuaria_un_tipo_por_tabla(self):
        collate = "COLLATE SQL_Latin1_General_CP1_CI_AS"
        sql = (f"CREATE TABLE #ColocConfigInfRiesgos (cCalifInt CHAR(5) {collate});\n"
               f"DECLARE @tCalifPrioridad TABLE (cCalifInt VARCHAR(10) {collate});\n"
               f"INSERT INTO @tCalifPrioridad (cCalifInt) SELECT cCalifInt FROM #ColocConfigInfRiesgos;")
        mensajes = [h.mensaje for h in verificar_procedimiento_normal(sql) if h.regla == "TIPO_DISTINTO_ENTRE_TEMPORALES"]
        self.assertEqual(len(mensajes), 1)
        self.assertIn(": 'cCalifInt': CHAR(5) en #ColocConfigInfRiesgos y VARCHAR(10) en @tCalifPrioridad. ", mensajes[0])

    def test_una_observacion_con_una_vineta_corta_por_columna(self):
        # Caso de la usuaria (7 nov.): con muchas temporales, la lista de nombres no se leía.
        sql = ("CREATE TABLE #Data (cCodZona VARCHAR(10), cDesZona VARCHAR(150));\n"
               "CREATE TABLE #Zona (cCodZona CHAR(2), cDesZona VARCHAR(40));\n"
               "CREATE TABLE #ZonaAgencia (cCodZona CHAR(2), cCodAge CHAR(2));\n"
               "CREATE TABLE #TB_AGENCIA (cCodZona VARCHAR(2), cDesZona VARCHAR(40));\n"
               "CREATE TABLE #TB_ZONAX (cCodZona VARCHAR(2), cDesZona VARCHAR(40));\n"
               "SELECT 1 FROM #Data D JOIN #Zona Z ON Z.cCodZona = D.cCodZona JOIN #ZonaAgencia ZA ON 1 = 1 "
               "JOIN #TB_AGENCIA A ON 1 = 1 JOIN #TB_ZONAX X ON 1 = 1;\n")
        hallazgos = [h for h in verificar_procedimiento_normal(sql) if h.regla == "TIPO_DISTINTO_ENTRE_TEMPORALES"]
        self.assertEqual(len(hallazgos), 1)
        self.assertTrue(hallazgos[0].mensaje.startswith(
            "Se identificaron las siguientes columnas con diferentes tipos de datos o longitudes entre las tablas "
            "temporales: 'cCodZona': VARCHAR(10) en #Data, CHAR(2) en 2 tablas temporales y VARCHAR(2) en 2; "
            "'cDesZona': VARCHAR(150) en #Data y VARCHAR(40) en 3 tablas temporales. Se recomienda validar"))
        # «Ver en el código» recorre columna por columna (como en los JOIN): primero todas las temporales de la
        # primera columna, tipo por tipo, y luego las de la siguiente; cada parada dice su tipo.
        grupos = hallazgos[0].grupos
        self.assertEqual([(g["nombre"], g["lineas"], g["etiquetas"]) for g in grupos], [
            ("cCodZona", [1, 2, 3, 4, 5], ["VARCHAR(10)", "CHAR(2)", "CHAR(2)", "VARCHAR(2)", "VARCHAR(2)"]),
            ("cDesZona", [1, 2, 4, 5], ["VARCHAR(150)", "VARCHAR(40)", "VARCHAR(40)", "VARCHAR(40)"]),
        ])
        # Cada temporal con la línea donde define la columna («Ir a la línea»).
        self.assertEqual(grupos[1]["detalle"], [
            {"tipo": "VARCHAR(150)", "tablas": ["#Data"], "lineas": [1]},
            {"tipo": "VARCHAR(40)", "tablas": ["#Zona", "#TB_AGENCIA", "#TB_ZONAX"], "lineas": [2, 4, 5]},
        ])
        self.assertEqual(hallazgos[0].lineas, [1, 2, 3, 4, 5, 1, 2, 4, 5])

    def test_temporales_que_no_se_cruzan_no_se_comparan(self):
        # Caso de la usuaria (11 nov., PA_NET_InsertaDataTrxBaseII): «c1» VARCHAR(2) en #TmpDetalle y VARCHAR(MAX) en
        # #TmpVss/#TmpOtros; cada una se llena de su XML y va a su propia tabla: nunca se cruzan.
        sql = ("CREATE TABLE #TmpDetalle (c1 VARCHAR(2), c2 VARCHAR(2));\n"
               "CREATE TABLE #TmpVss (c0 VARCHAR(10), c1 VARCHAR(MAX));\n"
               "CREATE TABLE #TmpOtros (c0 VARCHAR(10), c1 VARCHAR(MAX));\n"
               "INSERT INTO #TmpDetalle (c1, c2) SELECT T.F.value('(c1)[1]', 'VARCHAR(2)'), 'x' "
               "FROM @pXMLDetalle.nodes('/a') AS T(F)\n"
               "INSERT INTO #TmpVss (c0, c1) SELECT T.F.value('(c0)[1]', 'VARCHAR(10)'), 'y' "
               "FROM @pXMLDetalleVSS.nodes('/a') AS T(F)\n"
               "INSERT INTO dbo.Detalle SELECT c1 FROM #TmpDetalle\n"
               "INSERT INTO dbo.Vss SELECT c0, c1 FROM #TmpVss\n"
               "INSERT INTO dbo.Otros SELECT c0, c1 FROM #TmpOtros")
        self.assertNotIn("TIPO_DISTINTO_ENTRE_TEMPORALES", {h.regla for h in verificar_procedimiento_normal(sql)})
        # Si una pasa sus datos a la otra, sí se compara.
        cruzadas = sql + "\nINSERT INTO #TmpVss (c0, c1) SELECT 'a', c1 FROM #TmpDetalle"
        hallazgo = next(h for h in verificar_procedimiento_normal(cruzadas) if h.regla == "TIPO_DISTINTO_ENTRE_TEMPORALES")
        self.assertIn("'c1': VARCHAR(2) en #TmpDetalle y VARCHAR(MAX) en #TmpVss.", hallazgo.mensaje)

    def test_ceros_a_la_izquierda_no_cambian_el_tipo(self):
        # Caso real (17 nov.): cOpeCod VARCHAR(06) en #MovimientoA y VARCHAR(6) en otras tablas: es el mismo tipo.
        sql = ("CREATE TABLE #MovimientoA (cOpeCod VARCHAR(06), nMonto DECIMAL(018,02));\n"
               "CREATE TABLE #MovimientoB (cOpeCod VARCHAR(6), nMonto DECIMAL(18, 2));\n"
               "INSERT INTO #MovimientoB (cOpeCod, nMonto) SELECT cOpeCod, nMonto FROM #MovimientoA")
        self.assertNotIn("TIPO_DISTINTO_ENTRE_TEMPORALES", {h.regla for h in verificar_procedimiento_normal(sql)})
        # Si la longitud de verdad cambia, se sigue marcando.
        distinto = sql.replace("VARCHAR(6)", "VARCHAR(10)")
        hallazgo = next(h for h in verificar_procedimiento_normal(distinto) if h.regla == "TIPO_DISTINTO_ENTRE_TEMPORALES")
        self.assertIn("'cOpeCod': VARCHAR(6) en #MovimientoA y VARCHAR(10) en #MovimientoB.", hallazgo.mensaje)

    def test_misma_columna_con_el_mismo_tipo_es_valida(self):
        sql = "CREATE TABLE #A (nId INT, nMonto DECIMAL(18, 2));\nCREATE TABLE #B (nId INT, nMonto DECIMAL(18,2));"
        self.assertNotIn("TIPO_DISTINTO_ENTRE_TEMPORALES", {h.regla for h in verificar_procedimiento_normal(sql)})

    def test_varchar_max_menciona_tablas_heredadas(self):
        hallazgo = next(h for h in verificar_procedimiento_normal("DECLARE @cSQL NVARCHAR(MAX);\nSELECT @cSQL;")
                        if h.regla == "VARCHAR_MAX_PROHIBIDO")
        self.assertEqual(
            hallazgo.mensaje,
            "Se detectó que @cSQL se declara como NVARCHAR(MAX) y no guarda JSON, XML ni HTML. Evitar el uso de "
            "NVARCHAR(MAX), salvo para tipos de datos JSON, XML, HTML o tablas heredadas. En los demás casos, definir "
            "una longitud adecuada al contenido que se almacenará (ej.: NVARCHAR(500)).",
        )

    def test_hints_de_bloqueo(self):
        sql = "SELECT c.cNombre FROM dbo.Cliente c WITH (UPDLOCK, HOLDLOCK) WHERE c.nId = 1;"
        hallazgos = [h for h in verificar_procedimiento_normal(sql) if h.regla == "HINT_BLOQUEO_PROHIBIDO"]
        self.assertEqual(len(hallazgos), 1)  # agrupados en un solo mensaje
        # 2 casos: en el párrafo, cada uno con lo que hace (usuaria, 21 nov.).
        self.assertTrue(hallazgos[0].mensaje.startswith(
            "Se detectó el uso de UPDLOCK (bloquea las filas leídas como si se fueran a actualizar y las mantiene "
            "bloqueadas hasta que termina la transacción) y HOLDLOCK (mantiene bloqueadas"))
        self.assertEqual(hallazgos[0].mensaje.count("Se detectó"), 1)
        self.assertEqual(hallazgos[0].severidad.value, "alto")
        self.assertNotIn("HINT_PLAN_PROHIBIDO", {h.regla for h in verificar_procedimiento_normal(sql)})
        self.assertNotIn("HINT_BLOQUEO_PROHIBIDO",
                         {h.regla for h in verificar_procedimiento_normal("SELECT c.n FROM dbo.Cliente c WITH (NOLOCK);")})

    def test_varbinary_solo_se_marca_si_guarda_documentos(self):
        declarado = {h.regla for h in verificar_procedimiento_normal("DECLARE @documento VARBINARY(MAX);")}
        self.assertNotIn("DOCUMENTO_GUARDADO_EN_BD", declarado)
        self.assertNotIn("VARCHAR_MAX_PROHIBIDO", declarado)
        consulta = "SELECT d.vArchivo FROM dbo.Documento d WHERE d.nId = 1;"
        self.assertNotIn("DOCUMENTO_GUARDADO_EN_BD", {h.regla for h in verificar_procedimiento_normal(consulta)})

        sql = (
            "CREATE PROCEDURE dbo.PA_Documento_Ins_Archivo\n    @nId INT,\n    @vArchivo VARBINARY(MAX)\nAS\nBEGIN\n"
            "    INSERT INTO dbo.Documento (nId, vArchivo)\n    VALUES (@nId, @vArchivo);\nEND"
        )
        hallazgo = next(h for h in verificar_procedimiento_normal(sql) if h.regla == "DOCUMENTO_GUARDADO_EN_BD")
        # Línea del INSERT (6), donde se nombra la tabla en la que se guarda; no la del VALUES (7).
        self.assertEqual((hallazgo.linea, hallazgo.severidad.value), (6, "alto"))
        self.assertIn("@vArchivo (VARBINARY) se escribe en la tabla dbo.Documento con INSERT", hallazgo.mensaje)

    def test_documento_guardado_marca_la_linea_del_insert(self):
        def linea(sql):
            return [h.linea for h in verificar_procedimiento_normal(sql) if h.regla == "DOCUMENTO_GUARDADO_EN_BD"]

        # Caso de la usuaria: INSERT con la lista de columnas en dos líneas y el VALUES dos líneas más abajo.
        memorando = (
            "DECLARE @bFirmaJefe VARBINARY(MAX), @nID INT\n"
            "SELECT @nID = 1\n"
            "INSERT INTO DBCMACICA.RRHH.MemorandoFirmas (nMemorandoDocPersonaId,cPerscod,cBin_ImagenPerEncar,\n"
            "cMIMETypePerEncar,cUltimaActualizacion)\n"
            "VALUES (@nID,'1',@bFirmaJefe,'image/jpeg','x')\n"
        )
        self.assertEqual(linea(memorando), [3])
        # INSERT ... SELECT largo: la variable queda lejos, pero se marca el INSERT.
        insert_select = ("DECLARE @vArchivo VARBINARY(MAX)\nINSERT INTO dbo.Documento\n(nId,\nvArchivo)\n"
                         "SELECT\n    1,\n    @vArchivo\n")
        self.assertEqual(linea(insert_select), [2])
        # CAST a VARBINARY y OPENROWSET: también la línea del INSERT.
        self.assertEqual(linea("INSERT INTO dbo.Documento (vArchivo)\nSELECT CAST(@c AS VARBINARY(MAX))\n"), [1])
        self.assertEqual(linea("INSERT INTO dbo.Documento (vArchivo)\n"
                               "SELECT BulkColumn FROM OPENROWSET(BULK 'C:\\a.pdf', SINGLE_BLOB) x\n"), [1])
        # UPDATE: la línea del UPDATE.
        self.assertEqual(linea("UPDATE d\nSET d.vArchivo = CONVERT(VARBINARY(MAX), @cBase64)\nFROM dbo.Documento d\n"), [1])

    def test_varbinary_otras_formas_de_guardar_documentos(self):
        casos = (
            "UPDATE d SET d.vArchivo = CONVERT(VARBINARY(MAX), @cBase64) FROM dbo.Documento d;",
            "INSERT INTO dbo.Documento (vArchivo) SELECT BulkColumn FROM OPENROWSET(BULK 'C:\\a.pdf', SINGLE_BLOB) x;",
            "CREATE TABLE dbo.Documento (nId INT NOT NULL, vArchivo VARBINARY(MAX) NOT NULL);",
            "ALTER TABLE dbo.Documento ADD vFirma VARBINARY(MAX) NULL;",
        )
        for sql in casos:
            with self.subTest(sql=sql):
                self.assertIn("DOCUMENTO_GUARDADO_EN_BD", {h.regla for h in verificar_procedimiento_normal(sql)})
        temporal = "DECLARE @v VARBINARY(MAX); CREATE TABLE #Doc (vArchivo VARBINARY(MAX)); INSERT INTO #Doc VALUES (@v);"
        self.assertNotIn("DOCUMENTO_GUARDADO_EN_BD", {h.regla for h in verificar_procedimiento_normal(temporal)})


    def test_nombre_correcto_al_crear(self):
        for nombre in ("dbo.PA_Cliente_Sel_PorDocumento", "dbo.PA_Cliente_Upd", "dbo.PA_Credito_Calcular_Interes"):
            with self.subTest(nombre=nombre):
                reglas = {h.regla for h in verificar_procedimiento_normal(f"CREATE PROCEDURE {nombre} AS SELECT 1")}
                self.assertFalse(reglas & {"PROCEDIMIENTO_SIN_ESQUEMA", "PROCEDIMIENTO_SIN_PREFIJO_PA",
                                           "PROCEDIMIENTO_NOMBRE_INCOMPLETO", "PROCEDIMIENTO_ACCION_NO_ABREVIADA"})

    def test_nomenclatura_al_crear(self):
        casos = {
            "CREATE PROCEDURE PA_Cliente_Sel AS SELECT 1": "PROCEDIMIENTO_SIN_ESQUEMA",
            "CREATE PROCEDURE dbo.sp_ClienteConsultar AS SELECT 1": "PROCEDIMIENTO_SIN_PREFIJO_PA",
            "CREATE PROCEDURE dbo.PA_Cliente AS SELECT 1": "PROCEDIMIENTO_NOMBRE_INCOMPLETO",
            "CREATE PROCEDURE dbo.PA_Cliente_Consultar AS SELECT 1": "PROCEDIMIENTO_ACCION_NO_ABREVIADA",
        }
        for sql, regla in casos.items():
            with self.subTest(sql=sql):
                self.assertIn(regla, {h.regla for h in verificar_procedimiento_normal(sql)})
        accion = [h for h in verificar_procedimiento_normal("CREATE PROCEDURE dbo.PA_Cliente_Consultar_PorId AS SELECT 1")
                  if h.regla == "PROCEDIMIENTO_ACCION_NO_ABREVIADA"][0]
        self.assertIn("PA_Cliente_Sel_PorId", accion.mensaje)

    def test_en_alter_solo_se_exige_el_esquema(self):
        sin_esquema = {h.regla for h in verificar_procedimiento_normal("ALTER PROCEDURE sp_Viejo AS SELECT 1")}
        self.assertIn("PROCEDIMIENTO_SIN_ESQUEMA", sin_esquema)
        self.assertFalse(sin_esquema & {"PROCEDIMIENTO_SIN_PREFIJO_PA", "PROCEDIMIENTO_NOMBRE_INCOMPLETO"})
        con_esquema = {h.regla for h in verificar_procedimiento_normal("ALTER PROCEDURE dbo.sp_Viejo AS SELECT 1")}
        self.assertNotIn("PROCEDIMIENTO_SIN_ESQUEMA", con_esquema)


    def test_agrupa_hallazgos_del_mismo_tipo(self):
        sql = """ALTER PROCEDURE dbo.PA_Cliente_Upd AS
BEGIN
SELECT * FROM #T;
SELECT * FROM #U;
END"""
        hallazgos = [h for h in verificar_procedimiento_normal(sql) if h.regla == "SELECT_ESTRELLA_PROHIBIDO"]
        self.assertEqual(len(hallazgos), 1)
        self.assertIn("sobre las tablas temporales #T y #U.", hallazgos[0].mensaje)
        self.assertEqual(hallazgos[0].lineas, [3, 4])


    def test_varchar_max_es_medio_y_se_permite_para_json_o_xml(self):
        observado = [h for h in verificar_procedimiento_normal("DECLARE @cNombre VARCHAR(MAX);\nSELECT @cNombre;")
                     if h.regla == "VARCHAR_MAX_PROHIBIDO"]
        self.assertEqual(len(observado), 1)
        self.assertEqual(observado[0].severidad.value, "medio")
        self.assertIn("no guarda JSON, XML ni HTML", observado[0].mensaje)
        for sql in ("DECLARE @cJson NVARCHAR(MAX);",
                    "DECLARE @d NVARCHAR(MAX); SET @d = (SELECT a FROM #T FOR JSON PATH);"):
            with self.subTest(sql=sql):
                self.assertNotIn("VARCHAR_MAX_PROHIBIDO", {h.regla for h in verificar_procedimiento_normal(sql)})

    def test_severidades_salen_del_catalogo(self):
        hallazgos = {h.regla: h.severidad.value for h in verificar_procedimiento_normal(
            "SELECT * FROM #T ORDER BY 1; DECLARE @doc VARBINARY(MAX); INSERT INTO dbo.Doc (v) VALUES (@doc);")}
        self.assertEqual(hallazgos["SELECT_ESTRELLA_PROHIBIDO"], "alto")
        self.assertEqual(hallazgos["ORDER_BY_NUMERICO_PROHIBIDO"], "medio")
        self.assertEqual(hallazgos["DOCUMENTO_GUARDADO_EN_BD"], "alto")


    def test_nombre_en_minusculas_mayusculas_y_sin_accion(self):
        hallazgos = {h.regla: h.mensaje for h in verificar_procedimiento_normal(
            "CREATE PROCEDURE dbo.pa_CLIENTE_completo AS SELECT 1")}
        self.assertNotIn("PROCEDIMIENTO_SIN_PREFIJO_PA", hallazgos)
        self.assertIn("PA_Cliente_Sel_Completo", hallazgos["PROCEDIMIENTO_SIN_ACCION"])
        self.assertIn("CLIENTE → Cliente", hallazgos["PROCEDIMIENTO_NOMBRE_NO_PASCALCASE"])

    def test_sigla_pegada_en_el_nombre_es_por_validar(self):
        hallazgos = {h.regla: h for h in verificar_procedimiento_normal(
            "CREATE PROCEDURE dbo.PA_SaldoRenovacionTPPP_Ins_PorCliente AS SELECT 1")}
        self.assertNotIn("PROCEDIMIENTO_NOMBRE_NO_PASCALCASE", hallazgos)
        sigla = hallazgos["PROCEDIMIENTO_NOMBRE_CON_SIGLA"]
        self.assertEqual(sigla.severidad.value, "medio")
        self.assertEqual(
            sigla.mensaje,
            "Se identificó que el nombre del procedimiento PA_SaldoRenovacionTPPP_Ins_PorCliente contiene la sigla TPPP. "
            "Validar "
            "que la sigla sea comprensible y esté estandarizada. De ser necesario, reemplazarla por términos "
            "descriptivos que faciliten la comprensión del nombre del procedimiento.",
        )

    def test_siglas_del_glosario_se_aceptan(self):
        for nombre in ("dbo.PA_RRHH_Sel_ObtenerEmpleados", "dbo.PA_SaldoRenovacionPF_Ins_PorCliente", "dbo.PA_BI_Sel_Resumen"):
            reglas = {h.regla for h in verificar_procedimiento_normal(f"CREATE PROCEDURE {nombre} AS SELECT 1")}
            self.assertFalse({r for r in reglas if r.startswith("PROCEDIMIENTO_")}, nombre)
        # Una palabra en mayúsculas no es una sigla: es un error de PascalCase.
        reglas = {h.regla for h in verificar_procedimiento_normal("CREATE PROCEDURE dbo.PA_CLIENTE_Sel_Datos AS SELECT 1")}
        self.assertIn("PROCEDIMIENTO_NOMBRE_NO_PASCALCASE", reglas)

    def test_pascal_case_no_sugiere_el_mismo_nombre(self):
        hallazgos = {h.regla: h.mensaje for h in verificar_procedimiento_normal(
            "CREATE PROCEDURE dbo.PA_saldorenovacion_Ins AS SELECT 1")}
        mensaje = hallazgos["PROCEDIMIENTO_NOMBRE_NO_PASCALCASE"]
        self.assertNotIn("saldorenovacion → saldorenovacion", mensaje)
        self.assertNotIn("PROCEDIMIENTO_NOMBRE_CON_SIGLA", hallazgos)

    def test_la_finalidad_es_opcional_pero_se_recomienda(self):
        # El manual acepta el nombre hasta la acción (Dbo.PA_Persona_Sel): recomendación en bajo (usuaria, 24 nov.).
        hallazgos = {h.regla: h for h in verificar_procedimiento_normal(
            "CREATE PROCEDURE dbo.PA_SaldoRenovacion_Ins AS SELECT 1")}
        observacion = hallazgos["PROCEDIMIENTO_SIN_FINALIDAD"]
        self.assertEqual(observacion.severidad.value, "bajo")
        self.assertEqual(
            observacion.mensaje,
            "Se identificó que el nombre del procedimiento PA_SaldoRenovacion_Ins no indica su finalidad. Se "
            "recomienda evaluar añadirla después de la acción (ej.: PA_Cliente_Sel_PorDocumento), ya que permite "
            "identificar con más claridad el propósito del procedimiento.",
        )
        self.assertNotIn("no cumple", observacion.mensaje)
        # En un ALTER el procedimiento ya existe: su nombre no se revisa.
        reglas = {h.regla for h in verificar_procedimiento_normal("ALTER PROCEDURE dbo.PA_SaldoRenovacionPF_Ins AS SELECT 1")}
        self.assertFalse({r for r in reglas if r.startswith("PROCEDIMIENTO_")})
        # Con finalidad, no se marca; y si la acción no se reconoce, no se repite (ya sale «sin acción»).
        for nombre in ("dbo.PA_SaldoRenovacion_Ins_PorCliente", "dbo.pa_CLIENTE_completo"):
            reglas = {h.regla for h in verificar_procedimiento_normal(f"CREATE PROCEDURE {nombre} AS SELECT 1")}
            self.assertNotIn("PROCEDIMIENTO_SIN_FINALIDAD", reglas, nombre)

    def test_verbo_personalizado_y_siglas_son_validos(self):
        for nombre in ("dbo.PA_Credito_Calcular_Interes", "dbo.PA_BI_Sel_Resumen", "dbo.PA_TipoCambio_Upd_PorFecha"):
            with self.subTest(nombre=nombre):
                reglas = {h.regla for h in verificar_procedimiento_normal(f"CREATE PROCEDURE {nombre} AS SELECT 1")}
                self.assertFalse({r for r in reglas if r.startswith("PROCEDIMIENTO_")})


    def test_los_mensajes_indican_el_objeto(self):
        sql = """ALTER PROCEDURE dbo.PA_Cliente_Upd AS
BEGIN
SELECT * FROM dbo.TB_Estado;
SELECT * FROM #TMP_Clientes t;
SELECT a.x FROM #A a INNER JOIN dbo.B b ON a.n = b.n WHERE a.cNombre COLLATE SQL_Latin1_General_CP1_CI_AS = 'x';
END"""
        hallazgos = {h.regla: h.mensaje for h in verificar_procedimiento_normal(sql)}
        self.assertIn("sobre las tablas dbo.TB_Estado y #TMP_Clientes.", hallazgos["SELECT_ESTRELLA_PROHIBIDO"])
        self.assertIn("sobre a.cNombre en la condición del WHERE", hallazgos["COLLATE_EN_PREDICADO"])

    def test_collate_en_temporales_y_variables_de_tabla(self):
        correcto = "CREATE TABLE #T (cA VARCHAR(10) COLLATE SQL_Latin1_General_CP1_CI_AS NOT NULL, nB INT)"
        self.assertNotIn("TEMPORAL_TEXTO_SIN_COLLATE", {h.regla for h in verificar_procedimiento_normal(correcto)})
        sin_collate = "CREATE TABLE #T (cA VARCHAR(10), cB NVARCHAR(20), nC INT); DECLARE @V TABLE (cD CHAR(1))"
        hallazgo = [h for h in verificar_procedimiento_normal(sin_collate) if h.regla == "TEMPORAL_TEXTO_SIN_COLLATE"][0]
        for columna in ("cA", "cB", "cD"):
            self.assertIn(columna, hallazgo.mensaje)
        self.assertIn("tablas temporales y variables de tabla #T (cA, cB) y @V (cD)", hallazgo.mensaje)

    def test_collate_en_temporales_agrupado_por_tabla(self):
        # Caso de la usuaria (7 nov.): el mismo mensaje, una viñeta por temporal con todas sus columnas.
        sql = ("CREATE TABLE #FILT (Num_correlativo VARCHAR(7), nDebe MONEY,\n"
               "  dFechaContable VARCHAR(10), TipoReporte VARCHAR(1))\n"
               "CREATE TABLE #FILT2 (Num_correlativo VARCHAR(7),\n  TipoReporte VARCHAR(1))")
        hallazgos = [h for h in verificar_procedimiento_normal(sql) if h.regla == "TEMPORAL_TEXTO_SIN_COLLATE"]
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(
            hallazgos[0].mensaje,
            # 2 tablas: en el párrafo, sin repetir la frase (usuaria, 21 nov.).
            "Se identificaron columnas de texto sin COLLATE en las tablas temporales #FILT (Num_correlativo, "
            "dFechaContable, TipoReporte) y #FILT2 (Num_correlativo, TipoReporte). Se recomienda añadir el "
            "COLLATE correspondiente en las columnas de tipo texto de las tablas temporales. Por favor, revisar y "
            "aplicarlo donde corresponda.",
        )
        # «Ver en el código» recorre tabla por tabla, columna por columna.
        self.assertEqual(hallazgos[0].grupos, [
            {"nombre": "#FILT", "tipo": "Tabla", "lineas": [1, 2, 2],
             "etiquetas": ["Num_correlativo", "dFechaContable", "TipoReporte"]},
            {"nombre": "#FILT2", "tipo": "Tabla", "lineas": [3, 4], "etiquetas": ["Num_correlativo", "TipoReporte"]},
        ])
        una = "CREATE TABLE #T (cA VARCHAR(10))"
        mensaje = [h.mensaje for h in verificar_procedimiento_normal(una) if h.regla == "TEMPORAL_TEXTO_SIN_COLLATE"]
        self.assertEqual(mensaje, ["La columna de texto cA de la tabla temporal #T no define COLLATE. Se recomienda "
                                   "añadir el COLLATE correspondiente en las columnas de tipo texto de las tablas "
                                   "temporales. Por favor, revisar y aplicarlo donde corresponda."])

    def test_goto_y_merge_son_medios_y_piden_validar(self):
        hallazgos = {h.regla: h for h in verificar_procedimiento_normal(
            "GOTO Fin; MERGE dbo.A AS t USING #B s ON t.n = s.n WHEN MATCHED THEN DELETE;")}
        for regla in ("GOTO_PROHIBIDO", "MERGE_PROHIBIDO"):
            self.assertEqual(hallazgos[regla].severidad.value, "medio")
        self.assertIn("validar si su uso está justificado", hallazgos["MERGE_PROHIBIDO"].mensaje)
        # Texto de la usuaria (1 nov.).
        self.assertEqual(
            hallazgos["GOTO_PROHIBIDO"].mensaje,
            "Se identificó una instrucción GOTO hacia la etiqueta Fin. Se recomienda evitar el uso de GOTO, ya que "
            "altera el flujo de ejecución y dificulta la lectura, el mantenimiento y la depuración del "
            "procedimiento. Se sugiere evaluar alternativas de control de flujo.",
        )

    def test_while_se_observa_en_create_y_en_alter(self):
        for verbo in ("CREATE", "ALTER"):
            sql = f"{verbo} PROCEDURE dbo.PA_Cliente_Upd AS BEGIN WHILE 1 = 1 BREAK; END"
            self.assertIn("WHILE_PROHIBIDO", {h.regla for h in verificar_procedimiento_normal(sql)})

    def test_waitfor_esquema_omitido_y_convert_en_join(self):
        reglas = {h.regla for h in verificar_procedimiento_normal(
            "WAITFOR DELAY '00:00:01'; SELECT a.x FROM DBCMACICA..Agencias a; "
            "SELECT a.x FROM dbo.TA a JOIN dbo.TB b ON CONVERT(INT, a.n) = b.n;")}
        self.assertTrue({"WAITFOR_DELAY_PROHIBIDO", "ESQUEMA_OMITIDO_ENTRE_BASES", "CAST_EN_JOIN_PROHIBIDO"} <= reglas)

    def test_tabla_en_mas_de_tres_join(self):
        sql = """SELECT c1.x FROM dbo.Cliente c1
JOIN dbo.Cliente c2 ON c2.n = c1.n
JOIN [dbo].[Cliente] c3 ON c3.n = c1.n
JOIN Cliente c4 ON c4.n = c1.n
JOIN dbo.Cliente c5 ON c5.n = c1.n;"""
        hallazgos = [h for h in verificar_procedimiento_normal(sql) if h.regla == "TABLA_REPETIDA_EN_CONSULTA"]
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0].severidad.value, "medio")
        self.assertEqual(
            hallazgos[0].mensaje,
            "Se identificó el uso repetido de la siguiente tabla en los JOIN: 'dbo.Cliente' se utiliza en 4 JOIN. "
            "Se recomienda evitar los JOIN repetidos sobre una misma tabla y evaluar la reutilización de sus "
            "resultados, para reducir accesos innecesarios y mejorar el rendimiento de la consulta.",
        )

    def test_el_from_no_se_cuenta_como_join(self):
        # FROM + 3 JOIN: son solo 3 JOIN sobre la tabla.
        sql = """SELECT c1.x FROM dbo.Cliente c1
JOIN dbo.Cliente c2 ON c2.n = c1.n
JOIN dbo.Cliente c3 ON c3.n = c1.n
JOIN dbo.Cliente c4 ON c4.n = c1.n;"""
        self.assertNotIn("TABLA_REPETIDA_EN_CONSULTA", {h.regla for h in verificar_procedimiento_normal(sql)})

    def test_tabla_repetida_varias_tablas_en_una_observacion_y_tabla_por_tabla(self):
        # Dos tablas con 4 JOIN cada una, intercaladas: una viñeta por tabla y «Ver en el código» va primero por
        # todos los JOIN de la primera tabla y luego por los de la segunda.
        bloque = ("UNION SELECT 1 FROM T0 z WITH (NOLOCK)\nJOIN T1 a WITH (NOLOCK) ON a.n = z.n\n"
                  "JOIN T2 b WITH (NOLOCK) ON b.n = a.n\n")
        sql = bloque[len("UNION "):] + bloque * 3 + ";"
        hallazgos = [h for h in verificar_procedimiento_normal(sql) if h.regla == "TABLA_REPETIDA_EN_CONSULTA"]
        self.assertEqual(len(hallazgos), 1)
        self.assertTrue(hallazgos[0].mensaje.startswith(
            "Se identificó el uso repetido de las siguientes tablas en los JOIN: 'T1' se utiliza en 4 JOIN; "
            "'T2' se utiliza en 4 JOIN. Se recomienda evitar"))
        self.assertEqual(hallazgos[0].grupos, [{"nombre": "T1", "lineas": [2, 5, 8, 11]},
                                               {"nombre": "T2", "lineas": [3, 6, 9, 12]}])
        self.assertEqual(hallazgos[0].lineas, [2, 5, 8, 11, 3, 6, 9, 12])

    def test_recomienda_throw_en_lugar_de_raiserror(self):
        hallazgo = [h for h in verificar_procedimiento_normal("RAISERROR('Error', 16, 1);")
                    if h.regla == "RAISERROR_USAR_THROW"][0]
        self.assertEqual(hallazgo.severidad.value, "medio")
        self.assertIn("THROW", hallazgo.mensaje)

    def test_consultas_seguidas_sin_punto_y_coma_no_se_suman(self):
        sql = """ALTER PROCEDURE dbo.PA_X_Sel AS
BEGIN
    SELECT a FROM dbo.TB_Tabla WHERE n = 1
    SELECT b FROM dbo.TB_Tabla WHERE n = 2
    SELECT c FROM dbo.TB_Tabla WHERE n = 3
    SELECT d FROM dbo.TB_Tabla WHERE n = 4
END"""
        self.assertNotIn("TABLA_REPETIDA_EN_CONSULTA", {h.regla for h in verificar_procedimiento_normal(sql)})

    def test_in_con_un_solo_valor(self):
        casos = {
            "SELECT a FROM #T WHERE cCodigo IN ('34')": "cCodigo = '34'",
            "SELECT a FROM #T WHERE nEstado IN (1)": "nEstado = 1",
            "SELECT a FROM #T WHERE nEstado NOT IN (@nEstado)": "nEstado <> @nEstado",
        }
        for sql, sugerencia in casos.items():
            with self.subTest(sql=sql):
                hallazgos = [h for h in verificar_procedimiento_normal(sql) if h.regla == "IN_CON_UN_SOLO_VALOR"]
                self.assertEqual(len(hallazgos), 1)
                self.assertIn(sugerencia, hallazgos[0].mensaje)
                self.assertEqual(hallazgos[0].severidad.value, "medio")
        for sql in ("SELECT a FROM #T WHERE cCodigo IN ('34', '35')",
                    "SELECT a FROM #T WHERE nId IN (SELECT nId FROM #U)"):
            with self.subTest(sql=sql):
                self.assertNotIn("IN_CON_UN_SOLO_VALOR", {h.regla for h in verificar_procedimiento_normal(sql)})

    def test_in_con_un_solo_valor_agrupado_sin_redundar(self):
        # Caso real (18 nov.): 4 veces C.Cod_Emp NOT IN ('00108') y 1 vez D.cOpeCod IN ('100917'). Antes decía
        # «5 observaciones», mostraba 2 y el «Qué hacer» solo hablaba de NOT IN por <>.
        sql = "\n".join(["SELECT 1 FROM #C C WHERE C.Cod_Emp NOT IN ('00108')"] * 4
                        + ["SELECT 1 FROM #D D WHERE D.cOpeCod IN ('100917')"])
        hallazgos = [h for h in verificar_procedimiento_normal(sql) if h.regla == "IN_CON_UN_SOLO_VALOR"]
        self.assertEqual(len(hallazgos), 1)
        # Varios casos en tabla (usuaria, 8 dic.): el texto no repite la lista ni un número que no cuadre con la tabla.
        self.assertEqual(
            hallazgos[0].mensaje,
            "Se identificó el uso de los operadores IN y NOT IN para comparar un único valor en las siguientes "
            "columnas. Se recomienda reemplazar IN por = y NOT IN por <>, ya que se está comparando un solo valor. "
            "Estos operadores son más apropiados para comparar múltiples valores (ej.: C.Cod_Emp <> '00108' y "
            "D.cOpeCod = '100917').",
        )
        self.assertEqual(
            [(g["nombre"], g["operador"], g["cambiarPor"], g["valores"], g["lineas"]) for g in hallazgos[0].grupos],
            [("C.Cod_Emp", "NOT IN", "<>", ["'00108'"], [1, 2, 3, 4]), ("D.cOpeCod", "IN", "=", ["'100917'"], [5])],
        )
        self.assertEqual(hallazgos[0].lineas, [1, 2, 3, 4, 5])
        # La misma columna con IN y con NOT IN: dos filas con nombre distinto (el recorrido necesita nombres únicos).
        mixto = "SELECT 1 FROM #C C WHERE C.x IN (1)" + chr(10) + "SELECT 1 FROM #C C WHERE C.x NOT IN (2)"
        grupos = next(h.grupos for h in verificar_procedimiento_normal(mixto) if h.regla == "IN_CON_UN_SOLO_VALOR")
        self.assertEqual([g["nombre"] for g in grupos], ["C.x IN", "C.x NOT IN"])
        # Un solo operador repetido: una frase, con su reemplazo.
        solo_not_in = "\n".join(["SELECT 1 FROM #C C WHERE C.Cod_Emp NOT IN ('00108')"] * 3)
        mensaje = next(h.mensaje for h in verificar_procedimiento_normal(solo_not_in) if h.regla == "IN_CON_UN_SOLO_VALOR")
        self.assertTrue(mensaje.startswith(
            "Se identificaron 3 casos del uso del operador NOT IN para comparar un único valor en "
            "C.Cod_Emp NOT IN ('00108'). Se recomienda reemplazar NOT IN por <>"), mensaje)
        self.assertNotIn("se identificó", mensaje)

    def test_left_en_condicion_sugiere_like(self):
        casos = {
            "SELECT a FROM #T WHERE LEFT(cCodigo, 3) = 'ABC'": "de LEFT() por LIKE (ejemplo: cCodigo LIKE 'ABC%'),",
            "DECLARE @cPrefijo CHAR(4) SELECT a FROM #A a JOIN #B b ON LEFT(a.cCuenta, 4) = @cPrefijo":
                "(ejemplo: a.cCuenta LIKE @cPrefijo + '%'),",
            "SELECT a FROM #T WHERE SUBSTRING(cCtaCod, 1, 5) = '10901'":
                "de SUBSTRING() por LIKE (ejemplo: cCtaCod LIKE '10901%'),",
            "SELECT a FROM #T WHERE LEFT(cCtaCod, 5) IN ('10901','10902')":
                "(ejemplo: cCtaCod LIKE '10901%' OR cCtaCod LIKE '10902%'),",
            "SELECT a FROM #T WHERE LEFT(cCtaCod, 5) = N'10901'": "(ejemplo: cCtaCod LIKE N'10901%'),",
            "SELECT a FROM #T WHERE LEFT(cCtaCod, 2) = 10": "(ejemplo: cCtaCod LIKE '10%'),",
            "SELECT a FROM #T WHERE LEFT(cCodigo, 3) = 'A_B'": "(ejemplo: cCodigo LIKE 'A[_]B%'),",
            "SELECT a FROM #T WHERE '109' = LEFT(cCtaCod, 3)": "(ejemplo: cCtaCod LIKE '109%'),",
            "IF EXISTS (SELECT 1 FROM #U WHERE LEFT(cCtaCod, 3) = '109') PRINT 1": "(ejemplo: cCtaCod LIKE '109%'),",
            "CREATE PROCEDURE dbo.PA_X @pcPref VARCHAR(5) AS SELECT a FROM #T WHERE LEFT(cCtaCod, 5) = @pcPref":
                "(ejemplo: cCtaCod LIKE @pcPref + '%'),",
            # Un CASE ... END antes, en el mismo WHERE.
            "SELECT a FROM T WHERE CASE WHEN x = 1 THEN 1 ELSE 0 END = 1 AND LEFT(cCod, 3) = '701'":
                "(ejemplo: cCod LIKE '701%'),",
            # El COLLATE se conserva.
            "SELECT a FROM T WHERE LEFT(cCod, 3) = '701' COLLATE SQL_Latin1_General_CP1_CI_AS":
                "(ejemplo: cCod LIKE '701%' COLLATE SQL_Latin1_General_CP1_CI_AS),",
            # Casos reales: LEFT(cRHCod, 1) en el ON de un JOIN.
            "SELECT a FROM #R b INNER JOIN #C c ON b.cPersCod = c.cPersCod AND LEFT(b.cRHCod,1) IN ('E','A')":
                "(ejemplo: b.cRHCod LIKE 'E%' OR b.cRHCod LIKE 'A%'),",
        }
        for sql, sugerencia in casos.items():
            with self.subTest(sql=sql):
                hallazgos = [h for h in verificar_procedimiento_normal(sql) if h.regla == "LEFT_REEMPLAZABLE_POR_LIKE"]
                self.assertEqual(len(hallazgos), 1)
                self.assertIn(sugerencia, hallazgos[0].mensaje)
        en_select = "SELECT LEFT(cNombre, 10) AS cCorto FROM #T LEFT JOIN #U u ON u.n = 1"
        self.assertNotIn("LEFT_REEMPLAZABLE_POR_LIKE", {h.regla for h in verificar_procedimiento_normal(en_select)})

    def test_left_no_se_marca_cuando_like_no_aplica(self):
        casos = (
            # Longitud distinta: LIKE no devuelve lo mismo (o la condición nunca se cumple).
            "SELECT a FROM #T WHERE LEFT(cCtaCod, 3) = '10901'",
            "SELECT a FROM #T WHERE LEFT(cCtaCod, 5) = '109'",
            "SELECT a FROM #T WHERE LEFT(cCtaCod, 3) IN ('109', '10')",
            # Con = se ignoran los espacios del final; con LIKE no.
            "SELECT a FROM #T WHERE LEFT(cCtaCod, 3) = 'AB '",
            # No es un filtro: asignaciones, columnas del SELECT, CASE.
            "SELECT @x = LEFT(cCtaCod, 5) FROM #T",
            "SET @x = LEFT(@cCadena, 3)",
            "SELECT CASE WHEN LEFT(cCtaCod,1)='1' THEN 1 ELSE 0 END FROM #T",
            # LEFT sobre una variable: no hay índice que perder.
            "SELECT a FROM #T WHERE LEFT(@cCadena, 3) = 'ABC'",
            # Variable sin declarar o de otra longitud: su valor puede no tener n caracteres.
            "SELECT a FROM #T WHERE LEFT(cCtaCod, 5) = @cPref",
            "DECLARE @cPref VARCHAR(20) SELECT a FROM #T WHERE LEFT(cCtaCod, 5) = @cPref",
            # Columna que no es texto.
            "CREATE TABLE #T (nCodigo INT) SELECT a FROM #T WHERE LEFT(nCodigo, 2) = '10'",
            # Negado, distinto, valor que sigue (concatenado o decimal), otra posición, otra columna.
            "SELECT a FROM #T WHERE nEstado = 1 AND NOT LEFT(cCtaCod, 2) = '10'",
            "SELECT a FROM #T WHERE LEFT(cCtaCod, 5) <> '10901'",
            "SELECT a FROM #T WHERE LEFT(cCtaCod, 2) = '10' + @x",
            "SELECT a FROM #T WHERE LEFT(cCtaCod, 4) = 10.5",
            "SELECT a FROM #T WHERE SUBSTRING(cCtaCod, 6, 3) = '232'",
            "SELECT a FROM #A a JOIN #B b ON LEFT(a.cCtaCod, 5) = b.cPrefijo",
            # CHECK de una temporal: no toma el WHERE de la sentencia anterior.
            "UPDATE #A SET x = 1 WHERE y = 2\nCREATE TABLE #T (cCod CHAR(3) CHECK (LEFT(cCod, 1) = 'A'))",
            # Dentro de una función (IIF, CAST) o de un NOT de varias condiciones.
            "SELECT a FROM T WHERE IIF(LEFT(cCod, 3) = '701', 1, 0) = 1",
            "SELECT a FROM T WHERE NOT (x = 1 AND LEFT(cCod, 3) = '701')",
            # Columna que por su prefijo no es de texto (nCodigo, dFecha).
            "SELECT a FROM T WHERE LEFT(nCodigo, 2) = '10'",
            "SELECT a FROM T WHERE LEFT(dFecha, 4) = '2026'",
            # Número con cero adelante: como número también vale ' 1' o '1 '.
            "SELECT a FROM T WHERE LEFT(cCod, 2) = 01",
            # Dentro de un texto.
            "PRINT 'Revise WHERE LEFT(cCod, 3) = 701 en el reporte'",
        )
        for sql in casos:
            with self.subTest(sql=sql):
                self.assertNotIn("LEFT_REEMPLAZABLE_POR_LIKE", {h.regla for h in verificar_procedimiento_normal(sql)})

    def test_replace_anidados_sugieren_translate(self):
        exacto = "SELECT REPLACE(REPLACE(REPLACE(cTexto, 'á', 'a'), 'é', 'e'), 'í', 'i') FROM #T"
        hallazgos = [h for h in verificar_procedimiento_normal(exacto) if h.regla == "REPLACE_ANIDADO_TRANSLATE"]
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(
            hallazgos[0].mensaje,
            "Se identificaron 3 REPLACE anidados. Usar TRANSLATE, ya que cambia varios caracteres en una sola "
            "función y le da más legibilidad al código (ej.: TRANSLATE(cTexto, 'áéí', 'aei')).",
        )
        dos = "SELECT REPLACE(REPLACE(cTexto, 'a', 'b'), 'c', 'd') FROM #T"
        self.assertNotIn("REPLACE_ANIDADO_TRANSLATE", {h.regla for h in verificar_procedimiento_normal(dos)})

    def test_replace_que_translate_si_puede_hacer_igual(self):
        # Comprobado en SQL Server con la collation de la Caja: cada TRANSLATE da lo mismo que sus REPLACE.
        casos = {
            "REPLACE(REPLACE(REPLACE(x, '.', ' '), '-', ' '), '/', ' ')": "TRANSLATE(x, '.-/', '   ')",
            "REPLACE(REPLACE(REPLACE(x, N'Ñ', N'N'), N'á', N'a'), N'ú', N'u')": "TRANSLATE(x, N'Ñáú', N'Nau')",
            "REPLACE(REPLACE(REPLACE(x, CHAR(13), ' '), CHAR(10), ' '), CHAR(9), ' ')":
                "TRANSLATE(x, CHAR(13) + CHAR(10) + CHAR(9), '   ')",
            "REPLACE(REPLACE(REPLACE(x, char( 13 ), ' '), '-', '_'), CHAR(9), ' ')":
                "TRANSLATE(x, CHAR(13) + '-' + CHAR(9), ' _ ')",
            "REPLACE(REPLACE(REPLACE(REPLACE(x, '(', '['), ')', ']'), '{', '['), '}', ']')": "TRANSLATE(x, '(){}', '[][]')",
            # Primero b→c y luego a→b: la «a» queda en «b», igual que con TRANSLATE.
            "REPLACE(REPLACE(REPLACE(x, 'b', 'c'), 'a', 'b'), 'x', 'y')": "TRANSLATE(x, 'bax', 'cby')",
            # La comilla simple se escribe '''' y se mantiene así.
            "REPLACE(REPLACE(REPLACE(x, '''', '\"'), ',', ';'), '|', '/')": "TRANSLATE(x, ''',|', '\";/')",
        }
        for cadena, translate in casos.items():
            with self.subTest(cadena=cadena):
                mensajes = [h.mensaje for h in verificar_procedimiento_normal(f"SELECT {cadena} FROM #T")
                            if h.regla == "REPLACE_ANIDADO_TRANSLATE"]
                self.assertEqual(len(mensajes), 1)
                self.assertIn(f"(ej.: {translate}).", mensajes[0])

    def test_replace_que_translate_no_puede_hacer_igual_no_se_observan(self):
        # Comprobado en SQL Server: TRANSLATE daría otro resultado o daría error.
        casos = (
            "REPLACE(REPLACE(REPLACE(x, 'a', 'b'), 'b', 'c'), 'x', 'y')",   # cadena: REPLACE deja «c», TRANSLATE «b»
            "REPLACE(REPLACE(REPLACE(x, 'a', 'b'), 'b', 'a'), 'x', 'y')",   # intercambio
            "REPLACE(REPLACE(REPLACE(x, 'a', 'B'), 'b', 'c'), 'x', 'y')",   # cadena con mayúscula (collation CI)
            "REPLACE(REPLACE(REPLACE(x, '(', ''), ')', ''), '-', '')",      # eliminar caracteres
            "REPLACE(REPLACE(REPLACE(x, '.', ' '), '-', ''), '/', ' ')",    # uno de ellos elimina
            "REPLACE(REPLACE(REPLACE(x, 'IGNORE_ON', ''), 'CENTER_ON', ''), 'CENTER_OFF', '')",  # palabras
            "REPLACE(REPLACE(REPLACE(x, '[cNumero_Value]', cNumero), '[nAnio_Value]', nAnio), '[cSufijo_Value]', cSufijo)",
            "REPLACE(REPLACE(REPLACE(x, 'ab', 'x'), 'c', 'y'), 'd', 'z')",  # dos letras
            "REPLACE(REPLACE(REPLACE(x, 'a', '1'), 'a', '2'), 'v', '3')",   # carácter repetido
            "REPLACE(REPLACE(REPLACE(x, @cBuscar, ' '), '-', ' '), '/', ' ')",  # variable: no se sabe su valor
        )
        for cadena in casos:
            with self.subTest(cadena=cadena):
                reglas = {h.regla for h in verificar_procedimiento_normal(f"SELECT {cadena} FROM #T")}
                self.assertNotIn("REPLACE_ANIDADO_TRANSLATE", reglas)

    def test_replace_escrito_dentro_de_un_texto_no_se_observa(self):
        sql = "SELECT 'REPLACE(REPLACE(REPLACE(x, ''.'', '' ''), ''-'', '' ''), ''/'', '' '')' AS cTexto"
        self.assertNotIn("REPLACE_ANIDADO_TRANSLATE", {h.regla for h in verificar_procedimiento_normal(sql)})

    def test_replace_dentro_de_otra_funcion_y_dos_cadenas(self):
        sql = ("SELECT LTRIM(RTRIM(REPLACE(REPLACE(REPLACE(x, '.', ' '), '-', ' '), '/', ' '))),\n"
               "       REPLACE(REPLACE(REPLACE(y, 'á', 'a'), 'é', 'e'), 'í', 'i') FROM #T")
        lineas = [h.linea for h in verificar_procedimiento_normal(sql) if h.regla == "REPLACE_ANIDADO_TRANSLATE"]
        self.assertEqual(len(lineas), 1)  # se agrupan en una observación
        hallazgo = [h for h in verificar_procedimiento_normal(sql) if h.regla == "REPLACE_ANIDADO_TRANSLATE"][0]
        self.assertEqual(hallazgo.lineas, [1, 2])

    def test_transaccion_sin_commit(self):
        sin_commit = "BEGIN TRAN; UPDATE dbo.Cliente SET a = 1;"
        hallazgo = [h for h in verificar_procedimiento_normal(sin_commit) if h.regla == "TRANSACCION_SIN_COMMIT"]
        self.assertEqual(len(hallazgo), 1)
        self.assertEqual(hallazgo[0].severidad.value, "alto")
        faltante = "BEGIN TRAN; UPDATE dbo.A SET a = 1; COMMIT; BEGIN TRANSACTION; UPDATE dbo.B SET b = 1;"
        self.assertIn("solo 1 COMMIT para 2", [h.mensaje for h in verificar_procedimiento_normal(faltante)
                                                if h.regla == "TRANSACCION_SIN_COMMIT"][0])
        correcta = """BEGIN TRY
    BEGIN TRANSACTION
    UPDATE dbo.Cliente SET a = 1
    COMMIT TRANSACTION
END TRY
BEGIN CATCH
    ROLLBACK TRANSACTION
END CATCH"""
        self.assertNotIn("TRANSACCION_SIN_COMMIT", {h.regla for h in verificar_procedimiento_normal(correcta)})

    def test_nolock_en_fisicas_es_opcional_y_en_temporales_no(self):
        for sql in ("SELECT a FROM dbo.Cliente c", "SELECT a FROM dbo.Cliente c WITH(NOLOCK)",
                    "SELECT t.a FROM #T t JOIN dbo.Cliente c WITH(NOLOCK) ON c.n = t.n"):
            with self.subTest(sql=sql):
                self.assertNotIn("NOLOCK_EN_TABLA_TEMPORAL", {h.regla for h in verificar_procedimiento_normal(sql)})
        for sql in ("SELECT t.a FROM #T t WITH(NOLOCK)", "SELECT a FROM @T v WITH (NOLOCK)"):
            with self.subTest(sql=sql):
                self.assertIn("NOLOCK_EN_TABLA_TEMPORAL", {h.regla for h in verificar_procedimiento_normal(sql)})

    def test_nolock_solo_en_la_tabla_que_se_actualiza(self):
        avisa = {
            "UPDATE c SET c.a = 1 FROM dbo.Cliente c WITH(NOLOCK) JOIN dbo.Zona z ON z.n = c.n": "dbo.Cliente",
            "UPDATE c SET c.a = 1 FROM dbo.Zona z JOIN dbo.Cliente c WITH(NOLOCK) ON z.n = c.n": "dbo.Cliente",
            "UPDATE dbo.Cliente WITH(NOLOCK) SET a = 1": "dbo.Cliente",
        }
        for sql, tabla in avisa.items():
            with self.subTest(sql=sql):
                hallazgos = [h for h in verificar_procedimiento_normal(sql) if h.regla == "NOLOCK_EN_TABLA_FISICA"]
                self.assertEqual(len(hallazgos), 1)
                self.assertIn(f"WITH (NOLOCK) en la tabla {tabla}, sobre la cual se realiza una actualización", hallazgos[0].mensaje)
        for sql in ("UPDATE c SET c.a = 1 FROM dbo.Cliente c JOIN dbo.Zona z WITH(NOLOCK) ON z.n = c.n",
                    "UPDATE t SET t.a = 1 FROM #T t WITH(NOLOCK)",
                    "SELECT a FROM dbo.Cliente c WITH(NOLOCK)"):
            with self.subTest(sql=sql):
                self.assertNotIn("NOLOCK_EN_TABLA_FISICA", {h.regla for h in verificar_procedimiento_normal(sql)})

    def test_nolock_en_la_subconsulta_que_elige_el_registro(self):
        # Caso real (18 nov.): el NOLOCK está en la subconsulta, no en la tabla que se actualiza. SQL Server lo aplica:
        # comprobado que puede tomar un registro no confirmado y el UPDATE termina sin modificar nada.
        sql = ("UPDATE DBAGENDACOMERCIAL.dbo.SolicitudOportunidad\nSET bOtp = 1\nWHERE nSolicitudOportunidadId = (\n"
               "    SELECT TOP 1 nSolicitudOportunidadId\n"
               "    FROM DBAGENDACOMERCIAL.dbo.SolicitudOportunidad WITH(NOLOCK)\n"
               "    WHERE cPersDoi = @cDocumento\n    ORDER BY nSolicitudOportunidadId DESC\n);")
        reglas = [h for h in verificar_procedimiento_normal(sql) if h.regla.startswith("NOLOCK_EN_")]
        self.assertEqual([h.regla for h in reglas], ["NOLOCK_EN_SUBCONSULTA_DE_UPDATE"])
        self.assertEqual(reglas[0].linea, 5)
        self.assertEqual(
            reglas[0].mensaje,
            "Se identificó el uso de WITH (NOLOCK) en la subconsulta que selecciona el registro a actualizar en la "
            "tabla DBAGENDACOMERCIAL.dbo.SolicitudOportunidad. Se recomienda retirar WITH (NOLOCK) de la subconsulta, "
            "ya que permite leer datos no confirmados.",
        )
        # Con el alias de la tabla actualizada dentro de la subconsulta, también es la subconsulta.
        con_alias = ("UPDATE s SET s.bOtp = 1 FROM dbo.Solicitud s\n"
                     "WHERE s.nId IN (SELECT x.nId FROM dbo.Solicitud x WITH(NOLOCK) WHERE x.cDoi = @c)")
        self.assertEqual([h.regla for h in verificar_procedimiento_normal(con_alias) if h.regla.startswith("NOLOCK_EN_")],
                         ["NOLOCK_EN_SUBCONSULTA_DE_UPDATE"])
        # Sin NOLOCK en la subconsulta, o una subconsulta a otra tabla: nada.
        for limpio in (sql.replace(" WITH(NOLOCK)", ""),
                       "UPDATE dbo.Solicitud SET bOtp = 1 WHERE nId IN (SELECT nId FROM dbo.Otra WITH(NOLOCK))"):
            with self.subTest(sql=limpio):
                self.assertEqual([h for h in verificar_procedimiento_normal(limpio) if h.regla.startswith("NOLOCK_EN_")], [])

    def test_envio_de_correo_es_critico(self):
        sql = "EXEC msdb.dbo.sp_send_dbmail @profile_name = 'Avisos', @recipients = 'a@b.com'"
        hallazgo = [h for h in verificar_procedimiento_normal(sql) if h.regla == "ENVIO_CORREO_DESDE_BD"]
        self.assertEqual(len(hallazgo), 1)
        self.assertEqual(hallazgo[0].severidad.value, "critico")
        self.assertIn("msdb.dbo.sp_send_dbmail", hallazgo[0].mensaje)

    def test_accion_pegada_a_la_finalidad(self):
        casos = {
            "PA_Registro_SelEjecucionesDetalle": "PA_Registro_Sel_EjecucionesDetalle",
            "PA_Cliente_ConsultarDatos": "PA_Cliente_Sel_Datos",
        }
        for nombre, sugerido in casos.items():
            with self.subTest(nombre=nombre):
                hallazgos = [h for h in verificar_procedimiento_normal(f"CREATE PROCEDURE dbo.{nombre} AS SELECT a FROM #T")
                             if h.regla == "PROCEDIMIENTO_ACCION_SIN_SEPARAR"]
                self.assertEqual(len(hallazgos), 1)
                self.assertIn(sugerido, hallazgos[0].mensaje)
        correcto = "CREATE PROCEDURE dbo.PA_Registro_Sel_EjecucionesDetalle AS SELECT a FROM #T"
        self.assertNotIn("PROCEDIMIENTO_ACCION_SIN_SEPARAR", {h.regla for h in verificar_procedimiento_normal(correcto)})

    def test_linea_es_la_del_elemento_que_causa_el_hallazgo(self):
        previo = "ALTER PROCEDURE dbo.PA_Cliente_Sel AS\nBEGIN\nDECLARE @n INT = 1;\n"
        casos = [
            ("SELECT_INTO_PROHIBIDO", "SELECT a FROM #T WHERE n = @n;\nSELECT a\nINTO #Y\nFROM #T;", 5),
            ("STUFF_FOR_XML_PATH_PROHIBIDO", "SELECT STUFF((SELECT ',' + c FROM #T\nFOR XML PATH('')), 1, 1, '');", 4),
            ("COLLATE_EN_PREDICADO", "SELECT a FROM #T\nWHERE n = @n\n  AND c COLLATE SQL_Latin1_General_CP1_CI_AS = 'x';", 6),
            ("CAST_EN_JOIN_PROHIBIDO", "SELECT a FROM dbo.TA a\nJOIN #B b\n  ON CAST(a.n AS INT) = b.n;", 6),
        ]
        for regla, cuerpo, esperada in casos:
            with self.subTest(regla=regla):
                hallazgos = [h for h in verificar_procedimiento_normal(previo + cuerpo + "\nEND") if h.regla == regla]
                self.assertTrue(hallazgos)
                self.assertEqual(hallazgos[0].linea, esperada)

    def test_ltrim_rtrim_con_funciones_dentro(self):
        # Caso de la usuaria: LTRIM(RTRIM(REPLACE(REPLACE(...)))) no se detectaba por los paréntesis de adentro.
        sql = ("SET @cDocumento = (SELECT LTRIM(RTRIM(REPLACE(REPLACE(@cDocumento, 'IGNORE_ON', ''),"
               "'</b>IGNORE_OFF',''))))")
        hallazgos = [h for h in verificar_procedimiento_normal(sql) if h.regla == "LTRIM_RTRIM_PROHIBIDO"]
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(
            hallazgos[0].mensaje,
            "Se identificó la combinación de LTRIM y RTRIM sobre REPLACE(...) para quitar espacios. Se recomienda "
            "usar TRIM, ya que hace lo mismo en una sola función y le da más legibilidad al código "
            "(ej.: TRIM(REPLACE(...))).",
        )

    def test_ltrim_rtrim_sobre_columna_se_nombra_tal_cual(self):
        for sql, dato in (("SELECT RTRIM(LTRIM( c.cNombre )) FROM dbo.Cliente c;", "c.cNombre"),
                          ("SELECT LTRIM(RTRIM(@cDoc));", "@cDoc")):
            with self.subTest(sql=sql):
                hallazgo = next(h for h in verificar_procedimiento_normal(sql) if h.regla == "LTRIM_RTRIM_PROHIBIDO")
                self.assertIn(f"sobre {dato} para quitar espacios", hallazgo.mensaje)
                self.assertIn(f"(ej.: TRIM({dato}))", hallazgo.mensaje)



class TestVarcharMaxConStringSplit(unittest.TestCase):
    """Una lista que se separa con STRING_SPLIT puede ser larga: ahí VARCHAR(MAX) se justifica."""

    def _varchar_max(self, sql):
        return [h for h in verificar_procedimiento_normal(sql) if h.regla == "VARCHAR_MAX_PROHIBIDO"]

    def test_varios_casos_sin_redundar(self):
        # 18 nov.: antes «Se encontraron 2 observaciones de este tipo… se detectó…; se detectó…».
        hallazgos = self._varchar_max("DECLARE @cMensajeRegla VARCHAR(MAX)\nDECLARE @cMensajeError VARCHAR(MAX)\n"
                                      "SELECT @cMensajeRegla, @cMensajeError")
        self.assertEqual(len(hallazgos), 1)
        self.assertTrue(hallazgos[0].mensaje.startswith(
            "Se detectó que @cMensajeRegla y @cMensajeError se declaran como VARCHAR(MAX) y no guardan JSON, XML ni "
            "HTML. Evitar el uso de VARCHAR(MAX)"), hallazgos[0].mensaje)
        self.assertEqual(hallazgos[0].lineas, [1, 2])
        # «CAST(a AS VARCHAR(MAX))» es una conversión: no se dice que «a» se declara como VARCHAR(MAX).
        conversion = self._varchar_max("SELECT CAST(a AS VARCHAR(MAX)) FROM #T\nSELECT CAST(b AS VARCHAR(MAX)) FROM #T")
        self.assertTrue(conversion[0].mensaje.startswith(
            "Se detectaron 2 usos de VARCHAR(MAX) que no guardan JSON, XML ni HTML."), conversion[0].mensaje)

    def test_caso_de_la_usuaria(self):
        sql = """DECLARE @cChequesParaUso VARCHAR(MAX) = (SELECT nConsSisValor FROM CONSTSISTEMA WITH(NOLOCK) WHERE NCONSSISCOD=310001)

DECLARE @ChequesUso TABLE
(
    cNumCheque VARCHAR(22) COLLATE SQL_Latin1_General_CP1_CI_AS
)
INSERT INTO @ChequesUso
SELECT value
FROM STRING_SPLIT(@cChequesParaUso,',')
"""
        self.assertEqual(self._varchar_max(sql), [])

    def test_sin_string_split_se_sigue_marcando(self):
        sql = "DECLARE @cTexto VARCHAR(MAX) = 'hola';\nSELECT @cTexto;"
        self.assertEqual(len(self._varchar_max(sql)), 1)

    def test_reportes_tambien(self):
        from app.analizadores.analizador_reportes import verificar_reporte
        lista = ("DECLARE @cChequesParaUso VARCHAR(MAX) = (SELECT nConsSisValor FROM dbo.ConstSistema WITH(NOLOCK) "
                 "WHERE nConsSisCod = 310001)\nSELECT value FROM STRING_SPLIT(@cChequesParaUso, ',')\n")
        texto = "DECLARE @cTexto VARCHAR(MAX) = 'hola';\nSELECT @cTexto;"

        def varchar_max(sql):
            return [h for h in verificar_reporte(sql) if h.regla == "VARCHAR_MAX_PROHIBIDO"]

        self.assertEqual(varchar_max(lista), [])
        self.assertEqual(len(varchar_max(texto)), 1)

    def test_string_split_de_otra_variable_no_la_excusa(self):
        sql = ("DECLARE @cTexto VARCHAR(MAX) = 'hola';\nDECLARE @cLista VARCHAR(500) = '1,2';\n"
               "SELECT value FROM STRING_SPLIT(@cLista, ',');\nSELECT @cTexto;")
        self.assertEqual(len(self._varchar_max(sql)), 1)

    def test_variable_sin_uso_solo_sale_como_sin_uso(self):
        # Caso real (21 nov., PA del motor): @cMensajeError VARCHAR(MAX) no se usa. Sale una sola vez, en «Variable sin
        # uso»; pedirle un tamaño fijo a algo que se va a eliminar confunde.
        reglas = [h.regla for h in verificar_procedimiento_normal("DECLARE @cMensajeError VARCHAR(MAX) = ''\nSELECT 1")]
        self.assertIn("VARIABLE_DECLARADA_SIN_USO", reglas)
        self.assertNotIn("VARCHAR_MAX_PROHIBIDO", reglas)


class TestVarcharMaxParaHtml(unittest.TestCase):
    """Un HTML (cuerpo de un correo, una tabla) puede ser largo, igual que un JSON o un XML."""

    @staticmethod
    def _varchar_max(sql):
        from app.analizadores.analizador_reportes import verificar_reporte
        return {analizar.__name__: [h for h in analizar(sql) if h.regla == "VARCHAR_MAX_PROHIBIDO"]
                for analizar in (verificar_procedimiento_normal, verificar_reporte)}

    def test_caso_de_la_usuaria_el_nombre_dice_html(self):
        for modulo, casos in self._varchar_max("DECLARE @TablaHTML NVARCHAR(MAX) = ''").items():
            with self.subTest(modulo=modulo):
                self.assertEqual(casos, [])

    def test_variable_que_concatena_etiquetas(self):
        sql = ("DECLARE @cCuerpo NVARCHAR(MAX) = '';\n"
               "SET @cCuerpo = @cCuerpo + '<tr><td>' + cNombre + '</td></tr>' FROM #Clientes;\n")
        for modulo, casos in self._varchar_max(sql).items():
            with self.subTest(modulo=modulo):
                self.assertEqual(casos, [])

    def test_variable_enviada_como_correo_html(self):
        sql = ("DECLARE @cCuerpo NVARCHAR(MAX) = '';\n"
               "EXEC msdb.dbo.sp_send_dbmail @recipients = 'a@b.pe', @body = @cCuerpo, @body_format = 'HTML';\n")
        for modulo, casos in self._varchar_max(sql).items():
            with self.subTest(modulo=modulo):
                self.assertEqual(casos, [])

    def test_texto_sin_html_se_sigue_observando(self):
        sql = "DECLARE @cTexto NVARCHAR(MAX) = 'El monto < 100';\nSELECT @cTexto;"
        for modulo, casos in self._varchar_max(sql).items():
            with self.subTest(modulo=modulo):
                self.assertEqual(len(casos), 1)
                self.assertIn("no guarda JSON, XML ni HTML", casos[0].mensaje)


class TestCastEnJoin(unittest.TestCase):
    def _lineas(self, sql):
        return [h.linea for h in verificar_procedimiento_normal(sql) if h.regla == "CAST_EN_JOIN_PROHIBIDO"]

    def test_cast_de_la_consulta_siguiente_no_es_del_join(self):
        # Caso de la usuaria: sin «;», la búsqueda seguía del último JOIN al CAST del INSERT siguiente.
        sql = (
            "SELECT a.c FROM #A a\n"
            "LEFT JOIN #EquipoCoordinadorFinal ec ON ec.userAnalista = a.cUsuario AND ec.cAgeCod = a.cAgeCod\n\n"
            "INSERT INTO #REPO_Productividad (cCodAnalista, nSaldoCapitalTC)\n"
            "SELECT cCodAnalista, CAST(SUM(nSaldoCapitalTC) AS DECIMAL(18,2)) [nSaldoCapitalTC]\n"
            "FROM dbo.Productividad with(nolock)\nGROUP BY cCodAnalista\n"
        )
        self.assertEqual(self._lineas(sql), [])

    def test_cast_en_la_condicion_del_join_si_se_marca(self):
        self.assertEqual(self._lineas("SELECT a.c FROM dbo.TA a\nINNER JOIN dbo.TB b ON CAST(b.n AS INT) = a.n\n"), [2])
        self.assertEqual(self._lineas(
            "SELECT a.c FROM dbo.TA a\nLEFT JOIN dbo.B b WITH(NOLOCK) ON b.c = CONVERT(VARCHAR(10), a.n)\nWHERE a.n = 1"), [2])

    def test_solo_se_marca_el_cast_sobre_columnas_de_tablas_fisicas(self):
        # Pedido de la usuaria (7 nov.): CAST en el JOIN solo se observa sobre columnas de tablas físicas.
        temporales = (
            "SELECT 1 FROM #A a\nINNER JOIN #B b ON CAST(b.n AS INT) = a.n",
            "SELECT 1 FROM @V v\nINNER JOIN #B b ON CONVERT(INT, v.n) = b.n",
            ";WITH C AS (SELECT 1 AS n) SELECT 1 FROM C c\nINNER JOIN #B b ON CAST(c.n AS INT) = b.n",
            # La columna convertida es de la temporal, aunque el JOIN sea con una física.
            "SELECT 1 FROM #A a\nINNER JOIN dbo.B b WITH (NOLOCK) ON b.c = CONVERT(VARCHAR(10), a.n)",
        )
        for sql in temporales:
            with self.subTest(sql=sql):
                self.assertEqual(self._lineas(sql), [])
        fisicas = (
            "SELECT 1 FROM dbo.A a\nINNER JOIN #B b ON CAST(a.n AS INT) = b.n",
            "SELECT 1 FROM #A a\nINNER JOIN dbo.Cliente AS c ON CAST(c.cId AS INT) = a.n",
            "SELECT 1 FROM dbo.A\nINNER JOIN dbo.B ON CAST(dbo.A.n AS INT) = dbo.B.n",
        )
        for sql in fisicas:
            with self.subTest(sql=sql):
                self.assertEqual(self._lineas(sql), [2])

    def test_caso_de_la_usuaria_libro_caja(self):
        # El JOIN con #TipoCambio convierte T.dFecCamb (temporal) y a.dFecha (física: AsientoDNHistorico). Desde el
        # 25 nov. una columna de fecha pasada a DATE no se marca (sí usa el índice; usuaria). El JOIN entre CTE tampoco.
        sql = ("INSERT INTO #TEMPDN (dFecha)\nSELECT a.dFecha\n  FROM AsientoDNHistorico A WITH(NOLOCK)\n"
               "  INNER JOIN #TipoCambio T ON CAST(T.dFecCamb AS DATE) = CAST(a.dFecha AS DATE)\n"
               "  WHERE cCodAge=@cCodAge\n"
               ";WITH TipoCambioPreparado AS (SELECT CAST(T.dFecCamb AS DATE) AS dFechaDia FROM #TipoCambio T),\n"
               "TempDNBase AS (SELECT CAST(A.dFecha AS DATE) AS dFechaDia FROM #TEMPDN A)\n"
               "SELECT 1 FROM TempDNBase A\nINNER JOIN TipoCambioPreparado T ON CAST(T.dFechaDia AS DATE) = A.dFechaDia\n")
        self.assertEqual(self._lineas(sql), [])

    def test_cast_de_una_fecha_o_variable_no_se_marca(self):
        # Caso de la usuaria: CAST(GETDATE() AS DATE) en el ON no convierte una columna: no afecta los índices.
        sql = ("SELECT 1 FROM #RRHH U1\n"
               "LEFT JOIN #PeriodosNoLaborados P ON p.cCoduser = U1.cUser AND CAST(GETDATE() AS DATE) "
               "BETWEEN p.dFecIni AND p.dFecFin\n")
        self.assertEqual(self._lineas(sql), [])
        self.assertEqual(self._lineas("SELECT 1 FROM #A a JOIN #B b ON b.d = CAST(@dFecha AS DATE)"), [])
        self.assertEqual(self._lineas("SELECT 1 FROM #A a JOIN #B b ON b.d = CONVERT(DATE, GETDATE(), 103)"), [])

    def test_cast_en_un_and_despues_del_between_no_se_marca(self):
        # Decisión de la usuaria (30 oct.): solo se revisa la condición del ON; los AND que siguen, no.
        sql = ("SELECT 1 FROM #A a JOIN #B b ON CAST(GETDATE() AS DATE) BETWEEN b.i AND b.f "
               "AND CAST(b.x AS INT) = a.x")
        self.assertEqual(self._lineas(sql), [])

    def test_caso_de_la_usuaria_cast_en_el_and_no_se_marca(self):
        sql = ("SELECT 1 FROM dbo.Producto P WITH(NOLOCK)\n"
               "INNER JOIN COLOCACSALDO CS WITH(NOLOCK)\n"
               "    ON P.CCTACOD = CS.CCTACOD\n"
               "    AND CAST(CS.DFECHA AS DATE) = @dFecVigenciaCredConInfRiesgo\n"
               "WHERE P.nId = 1")
        self.assertEqual(self._lineas(sql), [])

    def test_and_y_or_despues_del_on_no_se_marcan(self):
        for resto in ("AND CONVERT(INT, b.cTipo) = a.nTipo", "OR CAST(b.x AS INT) = a.x",
                      "AND b.d = @d AND CAST(b.x AS INT) = a.x"):
            with self.subTest(resto=resto):
                self.assertEqual(self._lineas(f"SELECT 1 FROM #A a JOIN #B b ON b.n = a.n {resto}"), [])

    def test_cast_en_la_condicion_del_on_con_and_despues_si_se_marca(self):
        sql = ("SELECT 1 FROM dbo.TA a\nINNER JOIN dbo.TB b\n    ON CAST(b.cCta AS INT) = a.nCta\n"
               "    AND b.dFecha = @dFecha\n")
        self.assertEqual(self._lineas(sql), [3])

    def test_convert_en_el_lado_derecho_de_la_igualdad_si_se_marca(self):
        self.assertEqual(self._lineas("SELECT 1 FROM dbo.TA a JOIN dbo.TB b\nON b.c = CONVERT(VARCHAR(18), a.n) AND b.x = 1"), [2])

    def test_and_dentro_de_parentesis_o_case_no_corta_la_condicion(self):
        entre_parentesis = ("SELECT 1 FROM dbo.TA a JOIN dbo.TB b\n"
                            "ON (CASE WHEN a.t = 1 AND a.u = 2 THEN a.c END) = CAST(b.c AS VARCHAR(5))")
        self.assertEqual(self._lineas(entre_parentesis), [2])
        con_case = ("SELECT 1 FROM dbo.TA a JOIN dbo.TB b\n"
                    "ON CASE WHEN a.t = 1 AND a.u = 2 THEN a.c END = CAST(b.c AS VARCHAR(5))")
        self.assertEqual(self._lineas(con_case), [2])
        con_else = ("SELECT 1 FROM dbo.TA a JOIN dbo.TB b\n"
                    "ON CASE WHEN a.t = 1 THEN a.c ELSE a.d END = CAST(b.c AS VARCHAR(5))")
        self.assertEqual(self._lineas(con_else), [2])

    def test_if_else_despues_del_join_sigue_cortando(self):
        sql = ("IF @n = 1\n    SELECT 1 FROM #A a JOIN #B b ON b.n = a.n\nELSE\n"
               "    SELECT CAST(x.n AS INT) FROM #X x\n")
        self.assertEqual(self._lineas(sql), [])

    def test_between_con_cast_en_la_condicion_del_on_si_se_marca(self):
        sql = "SELECT 1 FROM dbo.TA a JOIN dbo.TB b\nON CAST(a.cFecha AS DATE) BETWEEN b.dIni AND b.dFin AND b.n = 1"
        self.assertEqual(self._lineas(sql), [2])

    def test_varios_join_cada_uno_con_su_condicion(self):
        sql = ("SELECT 1 FROM dbo.TA a\n"
               "INNER JOIN dbo.TB b ON b.n = a.n AND CAST(b.x AS INT) = a.x\n"
               "LEFT JOIN dbo.TC c ON CAST(c.n AS INT) = a.n\n")
        self.assertEqual(self._lineas(sql), [3])

    def test_cast_fuera_del_on_no_se_marca(self):
        self.assertEqual(self._lineas("SELECT a.c FROM #A a JOIN #B b ON b.n = a.n WHERE CAST(a.d AS DATE) = @d"), [])
        self.assertEqual(self._lineas("SELECT a.c FROM #A a CROSS JOIN #B b\nSELECT CAST(1 AS INT)"), [])


class TextoSelectEstrellaNegocioTest(unittest.TestCase):
    """Texto de la usuaria (7 nov.) para SELECT * en Negocio y Reportes: todos en una sola observación."""

    def test_texto_de_la_usuaria(self):
        hallazgo = next(h for h in verificar_procedimiento_normal("SELECT * FROM #Resultado")
                        if h.regla == "SELECT_ESTRELLA_PROHIBIDO")
        self.assertEqual(
            hallazgo.mensaje,
            "Se identificó el uso de SELECT * sobre la tabla temporal #Resultado. " + QUE_HACER_SELECT_ESTRELLA,
        )

    def test_varios_en_una_observacion_en_reportes_y_negocio(self):
        sql = ("CREATE PROCEDURE dbo.PA_X AS\nSELECT * FROM #TEMPCALEND\n"
               "SELECT X.* FROM #Constante X\nSELECT x.* FROM #Constante x")
        for verificar in (verificar_procedimiento_normal, verificar_reporte):
            with self.subTest(modulo=verificar.__name__):
                casos = [h for h in verificar(sql) if h.regla == "SELECT_ESTRELLA_PROHIBIDO"]
                self.assertEqual(len(casos), 1)
                self.assertEqual(
                    casos[0].mensaje,
                    "Se identificó el uso de SELECT * sobre las tablas temporales #TEMPCALEND y #Constante. "
                    + QUE_HACER_SELECT_ESTRELLA,
                )
                self.assertEqual(casos[0].lineas, [2, 3, 4])

    def test_tabla_fisica_y_funcion(self):
        self.assertEqual(
            mensaje_select_estrella([("tabla", "dbo.Cliente"), ("funcion", "dbo.fn_Saldos")]).split(". ")[0],
            "Se identificó el uso de SELECT * sobre la tabla dbo.Cliente y la función dbo.fn_Saldos",
        )



class TextoCastEnJoinTest(unittest.TestCase):
    """«Qué hacer» de CAST o CONVERT en JOIN: texto de la usuaria (8 nov.)."""

    def test_texto_de_la_usuaria(self):
        sql = "SELECT 1 FROM #A a JOIN dbo.Creditos c ON CONVERT(VARCHAR(18), c.cCtaCod) = a.cCta"
        hallazgo = next(h for h in verificar_procedimiento_normal(sql) if h.regla == "CAST_EN_JOIN_PROHIBIDO")
        self.assertEqual(
            hallazgo.mensaje,
            "Se identificó un CONVERT en la condición del JOIN con la tabla dbo.Creditos. Evitar el uso de CAST o "
            "CONVERT en las condiciones del JOIN, ya que puede dificultar el aprovechamiento de los índices. Se "
            "recomienda evaluar la conversión previa mediante una variable o tabla temporal, antes de realizar la "
            "unión.",
        )

    def test_try_cast_y_try_convert_tambien(self):
        # Caso de la usuaria (8 nov.): ON TRY_CAST(CO1.nConsValor AS VARCHAR) = RHPNL.nRHPeriodoEstado.
        casos = {
            "SELECT 1 FROM #P RHPNL\nINNER JOIN Constante CO1 ON TRY_CAST(CO1.nConsValor AS VARCHAR) = "
            "RHPNL.nRHPeriodoEstado": "Se identificó un TRY_CAST en la condición del JOIN con la tabla Constante.",
            "SELECT 1 FROM #A a JOIN dbo.T t ON TRY_CONVERT(INT, t.cCod) = a.n":
                "Se identificó un TRY_CONVERT en la condición del JOIN con la tabla dbo.T.",
        }
        for sql, inicio in casos.items():
            with self.subTest(sql=sql):
                hallazgo = next(h for h in verificar_procedimiento_normal(sql) if h.regla == "CAST_EN_JOIN_PROHIBIDO")
                self.assertTrue(hallazgo.mensaje.startswith(inicio))
        # Sobre una temporal o una variable no se marca, igual que CAST.
        for sql in ("SELECT 1 FROM #A a JOIN #B b ON TRY_CAST(b.n AS INT) = a.n",
                    "SELECT 1 FROM #A a JOIN dbo.T t ON t.n = TRY_CAST(@x AS INT)"):
            with self.subTest(sql=sql):
                self.assertNotIn("CAST_EN_JOIN_PROHIBIDO", {h.regla for h in verificar_procedimiento_normal(sql)})

if __name__ == "__main__":
    unittest.main()


class TestCastDeFechaADateEnJoin(unittest.TestCase):
    """Caso de la usuaria (25 nov., PA_PagosSeguros_Ins_PagosSeguros): una columna de fecha y hora pasada a DATE sí
    usa el índice, así que no es «CAST en JOIN prohibido»; otras conversiones se siguen marcando."""

    def _marcado(self, condicion):
        sql = f"SELECT A.x FROM dbo.Pagos A WITH(NOLOCK)\nINNER JOIN dbo.TipoCambio B WITH(NOLOCK) ON {condicion};"
        return any(h.regla == "CAST_EN_JOIN_PROHIBIDO" for h in verificar_procedimiento_normal(sql))

    def test_fecha_a_date_no_se_marca(self):
        for condicion in ("A.dFechaPago = CAST(B.dFecCamb AS DATE)", "A.dFechaPago = CONVERT(DATE, B.dtAlta)",
                          "CONVERT(DATE, B.dFecCamb, 112) = A.dFechaPago"):
            with self.subTest(condicion=condicion):
                self.assertFalse(self._marcado(condicion))

    def test_otras_conversiones_se_marcan(self):
        for condicion in ("A.dFechaPago = CAST(B.cFechaProceso AS DATE)", "A.nId = CAST(B.cId AS INT)",
                          "A.dFechaPago = CAST(B.dFecCamb AS DATETIME)"):
            with self.subTest(condicion=condicion):
                self.assertTrue(self._marcado(condicion))
