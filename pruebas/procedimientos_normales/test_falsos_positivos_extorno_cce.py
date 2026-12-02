"""
Falsos positivos de CANALES.PA_CCE_Inmediatas_ExtTransfInterbancaria (usuaria, 1 dic., Bitbucket 001):
1. VARCHAR(MAX) de una variable que se guarda en una columna JSON/XML/HTML (@cJSOINIn → cJSONInput).
2. @Temp que solo recibe el resultado de EXEC sp_generamovnro para descartarlo: no es «sin uso» ni pide COLLATE.
3. SELECT @x = … FROM una función que recibe parámetros: la función ya filtra (validador).
Cada caso con su contraparte que SÍ debe seguir marcándose.
"""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)

PA = """/*
NOMBRE  | CANALES.PA_Prueba_Ins
PROPOSITO | prueba
CREADO POR | X
FECHA CREACION | 01/12/2026
EJEMPLO: EXEC CANALES.PA_Prueba_Ins 1, 'a'
*/
ALTER PROCEDURE CANALES.PA_Prueba_Ins
(
	@nIDLogTrx INT,
	@cDato VARCHAR(10)
)
AS
BEGIN
	SET NOCOUNT ON
{cuerpo}
END"""


def _hallazgos(cuerpo):
    return verificar_procedimiento_normal(PA.format(cuerpo=cuerpo))


def _reglas(cuerpo):
    return [h.regla for h in _hallazgos(cuerpo)]


class VarcharMaxEnColumnaJsonTest(unittest.TestCase):
    def test_no_se_marca_si_va_a_una_columna_json_xml_html(self):
        casos = {
            "INSERT a cJSONInput (el caso real)": "\tDECLARE @cJSOINIn VARCHAR(MAX) = @cDato\n"
                "\tINSERT INTO dbo.NETTRXJson (nIDLogTrx, cJSONInput)\n\tVALUES (@nIDLogTrx, @cJSOINIn)",
            "UPDATE a cXMLOut": "\tDECLARE @cTrama VARCHAR(MAX) = @cDato\n"
                "\tUPDATE dbo.NETLogTrx SET cXMLOut = @cTrama WHERE nID = @nIDLogTrx",
            "INSERT a cCuerpoHtml": "\tDECLARE @cCuerpo NVARCHAR(MAX) = @cDato\n"
                "\tINSERT INTO dbo.Correo (nId, cCuerpoHtml) VALUES (@nIDLogTrx, @cCuerpo)",
        }
        for caso, cuerpo in casos.items():
            with self.subTest(caso=caso):
                self.assertNotIn("VARCHAR_MAX_PROHIBIDO", _reglas(cuerpo))

    def test_sigue_marcando_si_va_a_una_columna_comun(self):
        casos = {
            "columna de descripción": "\tDECLARE @cTexto VARCHAR(MAX) = @cDato\n"
                "\tINSERT INTO dbo.Log (nId, cDescripcion) VALUES (@nIDLogTrx, @cTexto)",
            "va a la columna de al lado de la JSON": "\tDECLARE @cTexto VARCHAR(MAX) = @cDato\n"
                "\tINSERT INTO dbo.Log (cJSON, cDescripcion) VALUES (@cDato, @cTexto)",
            "UPDATE a una columna común": "\tDECLARE @cTexto VARCHAR(MAX) = @cDato\n"
                "\tUPDATE dbo.Log SET cDescripcion = @cTexto WHERE nId = @nIDLogTrx",
        }
        for caso, cuerpo in casos.items():
            with self.subTest(caso=caso):
                self.assertIn("VARCHAR_MAX_PROHIBIDO", _reglas(cuerpo))


class TablaParaDescartarExecTest(unittest.TestCase):
    def test_no_se_marca_la_tabla_que_descarta_el_resultado(self):
        casos = {
            "con lista de columnas (el caso real)": "\tDECLARE @cMovNro VARCHAR(25)\n\tDECLARE @Temp TABLE (cMovNro VARCHAR(25))\n"
                "\tINSERT INTO @Temp(cMovNro)\n\tEXEC sp_generamovnro @nIDLogTrx, @cDato, @cDato, @cMovNro OUTPUT\n"
                "\tUPDATE dbo.Captaciones SET cUltimaActualizacion = @cMovNro WHERE cCtaCod = @cDato",
            "sin lista de columnas": "\tDECLARE @cMovNro VARCHAR(25)\n\tDECLARE @TbMov TABLE (cmovnro VARCHAR(250))\n"
                "\tINSERT INTO @TbMov EXEC sp_generamovnro @nIDLogTrx, @cDato, @cDato, @cMovNro OUTPUT\n"
                "\tUPDATE dbo.Captaciones SET cUltimaActualizacion = @cMovNro WHERE cCtaCod = @cDato",
            "con EXECUTE": "\tDECLARE @cMovNro VARCHAR(25)\n\tDECLARE @x TABLE (cMovNro VARCHAR(25))\n"
                "\tINSERT @x EXECUTE dbo.sp_GeneraMovNro @nIDLogTrx, @cDato, @cDato, @cMovNro OUTPUT\n"
                "\tUPDATE dbo.Captaciones SET cUltimaActualizacion = @cMovNro WHERE cCtaCod = @cDato",
        }
        for caso, cuerpo in casos.items():
            with self.subTest(caso=caso):
                reglas = _reglas(cuerpo)
                self.assertNotIn("VARIABLE_TABLA_LLENADA_SIN_USO", reglas)
                self.assertNotIn("TEMPORAL_TEXTO_SIN_COLLATE", reglas)

    def test_sigue_marcando_lo_que_no_es_descarte(self):
        llenada_con_select = ("\tDECLARE @T TABLE (cCtaCod VARCHAR(18))\n"
                              "\tINSERT INTO @T (cCtaCod) SELECT cCtaCod FROM dbo.Producto WITH(NOLOCK) WHERE cCtaCod = @cDato")
        self.assertIn("VARIABLE_TABLA_LLENADA_SIN_USO", _reglas(llenada_con_select))
        mezcla = ("\tDECLARE @cMovNro VARCHAR(25)\n\tDECLARE @T TABLE (cMovNro VARCHAR(25))\n"
                  "\tINSERT INTO @T EXEC sp_generamovnro @nIDLogTrx, @cDato, @cDato, @cMovNro OUTPUT\n"
                  "\tINSERT INTO @T (cMovNro) VALUES (@cMovNro)")
        self.assertIn("VARIABLE_TABLA_LLENADA_SIN_USO", _reglas(mezcla))
        # Si se lee (se compara o se une), el COLLATE sí hace falta.
        leida = ("\tDECLARE @cMovNro VARCHAR(25)\n\tDECLARE @T TABLE (cMovNro VARCHAR(25))\n"
                 "\tINSERT INTO @T EXEC sp_generamovnro @nIDLogTrx, @cDato, @cDato, @cMovNro OUTPUT\n"
                 "\tSELECT m.nMovNro FROM dbo.Mov m WITH(NOLOCK) INNER JOIN @T t ON t.cMovNro = m.cMovNro")
        self.assertIn("TEMPORAL_TEXTO_SIN_COLLATE", _reglas(leida))


@unittest.skipUnless(HAY_SCRIPTDOM, "Requiere ScriptDom (SSMS)")
class AsignacionDesdeFuncionConParametrosTest(unittest.TestCase):
    def _asignaciones(self, consulta):
        sql = ("CREATE PROCEDURE dbo.PA_X (@pnId INT) AS\nBEGIN\n DECLARE @cCodigo VARCHAR(10)\n"
               f" {consulta}\n SELECT @cCodigo, @pnId\nEND")
        return [h for h in validar_estructura(sql) if h.regla == "ASIGNACION_VARIAS_FILAS"]

    def test_funcion_con_parametros_no_se_marca(self):
        self.assertEqual(self._asignaciones(
            "SELECT @cCodigo = a.RetornoIso FROM dbo.FN_NET_GENERAL_GetTableCodigoRetorno(@pnId, 1, 157) a"), [])

    def test_sigue_marcando_tabla_o_funcion_sin_parametros(self):
        self.assertEqual(len(self._asignaciones("SELECT @cCodigo = cCodigo FROM dbo.Parametro")), 1)
        self.assertEqual(len(self._asignaciones("SELECT @cCodigo = a.cCodigo FROM dbo.FN_Todos() a")), 1)
