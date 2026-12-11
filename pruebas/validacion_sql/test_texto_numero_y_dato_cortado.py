"""
Reglas nuevas del Validador (usuaria, 7 dic.; Procedimientos y Reportes). Lo seguro se afirma; lo que depende del
contenido real dice «validar». Probado en SQLEXPRESS:

TEXTO_MAS_NUMERO (crítico): «'dbo.PA_…: ' + ERROR_LINE()» (dbo.PA_constante_Upd_MantenimientoCatalogoBCRP). 'abc' + INT,
+ DECIMAL, + 1, + @@ROWCOUNT, ERROR_MESSAGE() + ERROR_LINE() fallan; 'abc' + BIT ni compila (error 402).
TEXTO_MAS_NUMERO_VALIDAR (alto): una variable de texto + un número falla si trae 'abc' y suma si trae '10'.
No se marcan '' + @n ni '10' + @n (SQL Server suma, no falla), ni CAST/CONCAT.

DATO_CORTADO_EN_VARIABLE (alto, validar): «cCorreoElec VARCHAR(200)» de OPENJSON en @cCorreoResponsable VARCHAR(40)
(dbo.PA_IncidentesBCRP_Ins_Incidente). Variable a variable y XML .value('…', 'VARCHAR(300)') también se cortan sin error.
También la columna de una variable tabla: «nConsEquivalente VARCHAR(4000)» de @CATALOGOS en @cCodigoTipoRol VARCHAR(3)
(dbo.PA_IncidentesBCRP_Sel_TextoPlano; 'ABCDE' queda 'ABC', probado en SQLEXPRESS).
"""
import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

DISPONIBLE = LECTOR_SCRIPTDOM.estado().get("disponible")
_DECLARA = ("DECLARE @n INT = 5, @b BIT = 1, @d DECIMAL(10,2) = 1.5, @cTexto VARCHAR(20) = 'abc', "
            "@cMensajeError VARCHAR(1000), @r VARCHAR(100)\n")


def _reglas(sql):
    return [h.regla for h in validar_estructura(_DECLARA + sql)
            if h.regla in ("TEXTO_MAS_NUMERO", "TEXTO_MAS_NUMERO_VALIDAR", "DATO_CORTADO_EN_VARIABLE")]


TEXTO_MAS_NUMERO = {
    "caso real (ERROR_LINE)": "BEGIN TRY SELECT 1 END TRY BEGIN CATCH SET @cMensajeError = "
                              "('dbo.PA_constante_Upd_MantenimientoCatalogo: ')+ ERROR_LINE() + ERROR_MESSAGE() END CATCH",
    "INT": "SET @r = 'abc' + @n",
    "número a la izquierda": "SET @r = @n + ' cuentas'",
    "BIT": "SET @r = 'abc' + @b",
    "DECIMAL": "SET @r = 'abc' + @d",
    "número fijo": "SET @r = 'abc' + 1",
    "@@ROWCOUNT": "SET @r = 'Filas: ' + @@ROWCOUNT",
    "ERROR_MESSAGE + ERROR_NUMBER": "SET @r = ERROR_MESSAGE() + ERROR_NUMBER()",
    "en medio de una cadena": "SET @r = 'Línea ' + ERROR_LINE() + ': ' + ERROR_MESSAGE()",
    "en un PRINT": "PRINT 'Total: ' + @n",
    "CAST a número": "SET @r = 'abc' + CAST(@cTexto AS INT)",
}

TEXTO_MAS_NUMERO_VALIDAR = {
    "variable de texto": "SET @r = @cTexto + @n",
    "CAST a texto": "SET @r = CAST(@d AS VARCHAR(10)) + @n",
}

NO_SE_MARCA = {
    "con CAST": "SET @r = 'abc' + CAST(@n AS VARCHAR(10))",
    "con CONVERT": "SET @r = 'abc' + CONVERT(VARCHAR(10), @n)",
    "con CONCAT": "SET @r = CONCAT('abc', @n)",
    "texto vacío (suma)": "SET @r = '' + @n",
    "texto con un número (suma)": "SET @r = '10' + @n",
    "dos números": "SET @n = @n + 1",
    "dos textos": "SET @r = 'abc' + @cTexto",
    "columna de tipo desconocido": "SELECT @r = 'abc' + nSaldo FROM dbo.Producto WITH(NOLOCK) WHERE nId = @n",
    "CAST(ERROR_LINE() AS CHAR(5)) del PA de incidentes": "SET @r = ('dbo.PA_X: ') + CAST(ERROR_LINE() AS CHAR(5)) + ERROR_MESSAGE()",
}

_CORTA = ("DECLARE @cLargo VARCHAR(100) = 'x', @cMax VARCHAR(MAX) = 'x', @cCorto VARCHAR(40), @cJson NVARCHAR(4000) = N'[]', "
          "@x XML = N'<r/>'\n"
          "DECLARE @CATALOGOS TABLE (nConsCod INT, nConsValor INT, nConsEquivalente VARCHAR(4000), cCorto VARCHAR(10), "
          "cMax VARCHAR(MAX))\n")

_T = "CREATE TABLE #T (c VARCHAR(200) COLLATE SQL_Latin1_General_CP1_CI_AS, k INT)\n"

DATO_CORTADO = {
    "caso real (OPENJSON WITH)": "SELECT @cCorto = cCorreoElec FROM OPENJSON(@cJson) WITH (cCorreoElec VARCHAR(200) '$.cCorreoElec')",
    "OPENJSON con alias": "SELECT @cCorto = J.cCorreoElec FROM OPENJSON(@cJson) WITH (cCorreoElec VARCHAR(200)) J",
    "variable a variable": "SET @cCorto = @cLargo",
    "VARCHAR(MAX) a VARCHAR(40)": "SET @cCorto = @cMax",
    "SELECT @v = @w": "SELECT @cCorto = @cLargo",
    "DECLARE con valor": "DECLARE @cOtro VARCHAR(10) = @cLargo",
    "XML .value": "SELECT @cCorto = T.c.value('@g', 'VARCHAR(300)') FROM @x.nodes('/r') T(c)",
    "XML .value NVARCHAR(MAX)": "SELECT @cCorto = T.c.value('@g', 'nvarchar(max)') FROM @x.nodes('/r') T(c)",
    "caso real (SET = subconsulta a variable tabla)": "SET @cCorto = (SELECT nConsEquivalente FROM @CATALOGOS "
                                                      "WHERE nConsCod = 2201 AND nConsValor = 1)",
    "variable tabla con alias": "SET @cCorto = (SELECT C.nConsEquivalente FROM @CATALOGOS C WHERE C.nConsCod = 2201)",
    "SELECT @v = columna de variable tabla": "SELECT @cCorto = nConsEquivalente FROM @CATALOGOS WHERE nConsCod = 2201",
    "DECLARE = subconsulta a variable tabla": "DECLARE @cOtro VARCHAR(3) = (SELECT cCorto FROM @CATALOGOS WHERE nConsCod = 1)",
    "variable tabla unida a otra tabla": "SELECT @cCorto = C.nConsEquivalente FROM @CATALOGOS C "
                                         "INNER JOIN dbo.Y Y WITH(NOLOCK) ON Y.n = C.nConsValor WHERE C.nConsCod = 1",
    # Temporal creada en el mismo script (usuaria, 11 dic., PRB10 PA_BienesAsegurados_Ins_Bienes)
    "temporal: SELECT @v = c": _T + "SELECT TOP 1 @cCorto = c, @n = k FROM #T",
    "temporal: SET = subconsulta": _T + "SET @cCorto = (SELECT c FROM #T WHERE k = 1)",
    "temporal: DECLARE = subconsulta": _T + "DECLARE @cOtro VARCHAR(4) = (SELECT TOP 1 c FROM #T)",
    "temporal: ISNULL(subconsulta)": _T + "DECLARE @cOtro VARCHAR(4) = ISNULL((SELECT TOP 1 c FROM #T), '')",
    "temporal: ISNULL, MAX, UPPER, LTRIM": _T + "SELECT @cCorto = ISNULL(MAX(UPPER(LTRIM(RTRIM(c)))), '') FROM #T",
    "temporal: COALESCE": _T + "SELECT @cCorto = COALESCE(c, '') FROM #T WHERE k = 1",
    "temporal: alias": _T + "SELECT @cCorto = X.c FROM tempdb..#T X WHERE X.k = 1",
    "temporal: con JOIN": _T + "SELECT @cCorto = c FROM #T X INNER JOIN dbo.Y Y WITH(NOLOCK) ON Y.n = X.k WHERE X.k = 1",
    "temporal: ALTER TABLE ADD": _T + "ALTER TABLE #T ADD d CHAR(60)\nSELECT @cCorto = d FROM #T WHERE k = 1",
    "temporal: columna MAX": "CREATE TABLE #T (c VARCHAR(MAX), k INT)\nSELECT @cCorto = c FROM #T WHERE k = 1",
    "temporal: cursor": _T + "DECLARE cur CURSOR FOR SELECT c, k FROM #T\nOPEN cur\nFETCH NEXT FROM cur INTO @cCorto, @n\n"
                        "WHILE @@FETCH_STATUS = 0 BEGIN FETCH NEXT FROM cur INTO @cCorto, @n END\nCLOSE cur\nDEALLOCATE cur",
    "columna MAX de variable tabla": "SET @cCorto = (SELECT cMax FROM @CATALOGOS WHERE nConsCod = 1)",
}

NO_SE_CORTA = {
    "mismo tamaño": "DECLARE @cOtro VARCHAR(100) = @cLargo",
    "variable más grande": "DECLARE @cOtro VARCHAR(200)\nSET @cOtro = @cLargo",
    "destino VARCHAR(MAX)": "SET @cMax = @cLargo",
    "OPENJSON más chico": "SELECT @cCorto = c FROM OPENJSON(@cJson) WITH (c VARCHAR(13))",
    "XML .value más chico": "SELECT @cCorto = T.c.value('@g', 'VARCHAR(20)') FROM @x.nodes('/r') T(c)",
    "columna de una tabla (tamaño desconocido)": "SELECT @cCorto = cNombre FROM dbo.Persona WITH(NOLOCK) WHERE nId = 1",
    "número a texto": "DECLARE @n2 INT = 5\nSET @cCorto = @n2",
    "+= (concatena)": "SET @cCorto += @cLargo",
    "columna de variable tabla más chica": "SET @cCorto = (SELECT cCorto FROM @CATALOGOS WHERE nConsCod = 1)",
    "columna numérica de variable tabla": "SET @cCorto = (SELECT nConsValor FROM @CATALOGOS WHERE nConsCod = 1)",
    "LEFT sobre la columna": "SET @cCorto = (SELECT LEFT(nConsEquivalente, 40) FROM @CATALOGOS WHERE nConsCod = 1)",
    "STRING_AGG (depende de cuántas filas)": "SELECT @cCorto = STRING_AGG(nConsEquivalente, '') FROM @CATALOGOS",
    "temporal: mismo tamaño": "CREATE TABLE #T (c VARCHAR(40), k INT)\nSELECT @cCorto = c FROM #T WHERE k = 1",
    "temporal: más chica": "CREATE TABLE #T (c VARCHAR(4), k INT)\nSELECT @cCorto = c FROM #T WHERE k = 1",
    "temporal: columna numérica": _T + "SELECT @cCorto = k FROM #T WHERE k = 1",
    "temporal: corte a propósito": _T + "SELECT @cCorto = LEFT(c, 40) FROM #T WHERE k = 1",
    "temporal: CAST a propósito": _T + "SELECT @cCorto = CAST(c AS VARCHAR(40)) FROM #T WHERE k = 1",
    "temporal que no se crea aquí": "SELECT @cCorto = c FROM #Otra WHERE k = 1",
    "temporal con SELECT INTO (tamaño desconocido)": "SELECT c, k INTO #Z FROM dbo.Y WITH(NOLOCK)\nSELECT @cCorto = c FROM #Z WHERE k = 1",
    "temporal: la columna es de la otra tabla": _T + "SELECT @cCorto = Y.c FROM #T X INNER JOIN dbo.Y Y WITH(NOLOCK) ON Y.n = X.k",
    "temporal: ALTER COLUMN más chica": _T + "ALTER TABLE #T ALTER COLUMN c VARCHAR(4)\nSELECT @cCorto = c FROM #T WHERE k = 1",
    "temporal: se crea dos veces, una más chica": "IF @n = 1 CREATE TABLE #T (c VARCHAR(40), k INT)\nELSE CREATE TABLE #T (c VARCHAR(200), k INT)\n"
                                                  "SELECT @cCorto = c FROM #T WHERE k = 1",
}


@unittest.skipUnless(DISPONIBLE, "Esta PC no tiene ScriptDom (viene con SSMS).")
class TextoMasNumeroTest(unittest.TestCase):
    def test_texto_fijo_con_numero_es_critico(self):
        for caso, sql in TEXTO_MAS_NUMERO.items():
            with self.subTest(caso=caso):
                self.assertEqual(_reglas(sql), ["TEXTO_MAS_NUMERO"], sql)

    def test_variable_de_texto_con_numero_es_validar(self):
        for caso, sql in TEXTO_MAS_NUMERO_VALIDAR.items():
            with self.subTest(caso=caso):
                self.assertEqual(_reglas(sql), ["TEXTO_MAS_NUMERO_VALIDAR"], sql)

    def test_lo_que_no_falla_no_se_marca(self):
        for caso, sql in NO_SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertEqual(_reglas(sql), [], sql)

    def test_mensaje_del_caso_real(self):
        hallazgo = [h for h in validar_estructura(_DECLARA + TEXTO_MAS_NUMERO["caso real (ERROR_LINE)"])
                    if h.regla == "TEXTO_MAS_NUMERO"][0]
        self.assertEqual(hallazgo.severidad.value, "critico")
        self.assertEqual(
            hallazgo.mensaje,
            "Se identificó que se une un texto con un valor numérico sin convertirlo "
            "('dbo.PA_constante_Upd_MantenimientoCatalogo: ' + ERROR_LINE()). Se recomienda convertir el valor numérico "
            "con CAST(… AS VARCHAR(n)) o usar CONCAT, ya que SQL Server intenta convertir el texto a número y la "
            "sentencia falla al ejecutarse.")


@unittest.skipUnless(DISPONIBLE, "Esta PC no tiene ScriptDom (viene con SSMS).")
class DatoCortadoTest(unittest.TestCase):
    def test_se_marca(self):
        for caso, sql in DATO_CORTADO.items():
            with self.subTest(caso=caso):
                self.assertEqual(_reglas(_CORTA + sql), ["DATO_CORTADO_EN_VARIABLE"], sql)

    def test_no_se_marca(self):
        for caso, sql in NO_SE_CORTA.items():
            with self.subTest(caso=caso):
                self.assertEqual(_reglas(_CORTA + sql), [], sql)

    def test_mensaje_del_caso_real(self):
        hallazgo = [h for h in validar_estructura(_DECLARA + _CORTA + DATO_CORTADO["caso real (OPENJSON WITH)"])
                    if h.regla == "DATO_CORTADO_EN_VARIABLE"][0]
        self.assertEqual(hallazgo.severidad.value, "alto")
        self.assertEqual(
            hallazgo.mensaje,
            "Se identificó que cCorreoElec (VARCHAR(200)) se guarda en @cCorto, declarada como VARCHAR(40). Se "
            "recomienda validar que el dato no supere los 40 caracteres o declarar la variable con el mismo tamaño que "
            "el dato de origen, ya que si lo supera SQL Server lo corta sin mostrar error y se pierde información.")

    def test_mensaje_de_la_variable_tabla(self):
        hallazgo = [h for h in validar_estructura(
            _DECLARA + _CORTA + DATO_CORTADO["caso real (SET = subconsulta a variable tabla)"])
            if h.regla == "DATO_CORTADO_EN_VARIABLE"][0]
        self.assertTrue(hallazgo.mensaje.startswith(
            "Se identificó que la columna nConsEquivalente de @CATALOGOS, declarada como VARCHAR(4000), se asigna a la variable @cCorto, "
            "declarada como VARCHAR(40)."), hallazgo.mensaje)

    def test_mensaje_de_la_temporal(self):
        hallazgos = [h for h in validar_estructura(
            "CREATE TABLE #Bien (cUsuario VARCHAR(10))\nDECLARE @cUser VARCHAR(4)\nSELECT TOP 1 @cUser = cUsuario FROM #Bien")
            if h.regla == "DATO_CORTADO_EN_VARIABLE"]
        self.assertEqual([(h.severidad.value, h.mensaje) for h in hallazgos], [("alto", (
            "Se identificó que la columna cUsuario de #Bien, declarada como VARCHAR(10), se asigna a la variable @cUser, "
            "declarada como VARCHAR(4). Se recomienda validar el tamaño real del dato y mantener ambos con la misma longitud, "
            "ya que, si supera los 4 caracteres, se truncará y se perderá información."))])

    def test_varios_casos_van_en_tabla(self):
        # «cuando son varios casos que vayan en tabla» (usuaria, 7 dic.): una fila por caso, desde 2.
        from app.analizadores.scriptdom import validar_estructura as validar
        dos = (_DECLARA + _CORTA + "SET @cCorto = (SELECT nConsEquivalente FROM @CATALOGOS WHERE nConsCod = 1)\n"
               "SET @cCorto = @cMax")
        hallazgo = [h for h in validar(dos) if h.regla == "DATO_CORTADO_EN_VARIABLE"][0]
        self.assertEqual(
            [(g["origen"], g["variable"], g["tipoOrigen"], g["tipoVariable"]) for g in hallazgo.grupos],
            [("@CATALOGOS.nConsEquivalente", "@cCorto", "VARCHAR(4000)", "VARCHAR(40)"),
             ("@cMax", "@cCorto", "VARCHAR(MAX)", "VARCHAR(40)")])
        self.assertEqual(hallazgo.lineas, [g["lineas"][0] for g in hallazgo.grupos])
        # La barra de «Ver en el código» cuenta casos, no orígenes: «Dato 1 de 2: @CATALOGOS.… → @cCorto».
        self.assertEqual([(g["tipo"], g["nombre"]) for g in hallazgo.grupos],
                         [("Dato", "@CATALOGOS.nConsEquivalente → @cCorto"), ("Dato", "@cMax → @cCorto")])

    def test_un_caso_queda_en_el_texto(self):
        hallazgo = [h for h in validar_estructura(_DECLARA + _CORTA + "SET @cCorto = @cMax")
                    if h.regla == "DATO_CORTADO_EN_VARIABLE"][0]
        self.assertFalse(getattr(hallazgo, "grupos", None))


if __name__ == "__main__":
    unittest.main()
