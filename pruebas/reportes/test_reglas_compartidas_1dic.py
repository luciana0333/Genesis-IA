"""
Reglas llevadas de Procedimientos a Reportes (usuaria, 1 dic.: «eso debería estar también en reporte»):
1. @T que solo recibe el resultado de un EXEC: ni «sin uso» ni COLLATE.
2. VARCHAR(MAX) que se guarda en una columna JSON, XML o HTML: no se marca.
3. RAISERROR con severidad 0-10 (mensaje de avance): no se marca; con 11 o más, sí.
4. ALTER en un reporte creado hace 14 días o menos y sin historial: «Posible CREATE en lugar de ALTER» (bajo).
Cada caso con su contraparte que debe seguir marcándose.
"""

import datetime
import unittest

from app.analizadores.analizador_reportes import verificar_reporte

REPORTE = """/*
----------------------------------------------------------------------------------------------------------------------
NOMBRE				 | dbo.PA_GDD_Prueba_Sel_Reporte
PROPOSITO			 | REPORTE DE PRUEBA
CREADO POR			 | GECE
FECHA CREACION		 | {fecha}
----------------------------------------------------------------------------------------------------------------------
HISTORIAL DE CAMBIOS | FECHA		RESPONSABLE		MOTIVO
					 | ----------	------------	------------------------------------------------------------------
					 |{cambio}
----------------------------------------------------------------------------------------------------------------------
EJEMPLO:
EXEC dbo.PA_GDD_Prueba_Sel_Reporte 1, 'a'
----------------------------------------------------------------------------------------------------------------------
*/
{objeto} PROCEDURE dbo.PA_GDD_Prueba_Sel_Reporte
(
	@nId INT,
	@cDato VARCHAR(10)
)
AS
BEGIN
	SET NOCOUNT ON
{cuerpo}
	SELECT @nId AS nId, @cDato AS cDato
END"""

HACE_UN_ANIO = (datetime.date.today() - datetime.timedelta(days=365)).strftime("%d/%m/%Y")


def _reglas(cuerpo="", fecha=HACE_UN_ANIO, cambio="", objeto="ALTER"):
    sql = REPORTE.format(fecha=fecha, cambio=cambio, objeto=objeto, cuerpo=cuerpo)
    return [h.regla for h in verificar_reporte(sql)]


class TablaParaDescartarExecEnReportesTest(unittest.TestCase):
    def test_no_se_marca(self):
        cuerpo = ("\tDECLARE @cMovNro VARCHAR(25)\n\tDECLARE @Temp TABLE (cMovNro VARCHAR(25))\n"
                  "\tINSERT INTO @Temp(cMovNro)\n\tEXEC sp_generamovnro @nId, @cDato, @cDato, @cMovNro OUTPUT")
        reglas = _reglas(cuerpo)
        self.assertNotIn("VARIABLE_TABLA_LLENADA_SIN_USO", reglas)
        self.assertNotIn("TEMPORAL_TEXTO_SIN_COLLATE", reglas)

    def test_sigue_marcando_la_que_se_llena_con_select(self):
        cuerpo = ("\tDECLARE @T TABLE (cCtaCod VARCHAR(18))\n"
                  "\tINSERT INTO @T (cCtaCod) SELECT cCtaCod FROM dbo.Producto WITH(NOLOCK) WHERE nPrdEstado = @nId")
        self.assertIn("VARIABLE_TABLA_LLENADA_SIN_USO", _reglas(cuerpo))


class VarcharMaxEnColumnaJsonEnReportesTest(unittest.TestCase):
    def test_no_se_marca_si_va_a_una_columna_html(self):
        cuerpo = ("\tDECLARE @cCuerpo NVARCHAR(MAX) = @cDato\n"
                  "\tINSERT INTO dbo.Correo (nId, cCuerpoHtml) VALUES (@nId, @cCuerpo)")
        self.assertNotIn("VARCHAR_MAX_PROHIBIDO", _reglas(cuerpo))

    def test_sigue_marcando_si_va_a_una_columna_comun(self):
        cuerpo = ("\tDECLARE @cTexto VARCHAR(MAX) = @cDato\n"
                  "\tINSERT INTO dbo.Log (nId, cDescripcion) VALUES (@nId, @cTexto)")
        self.assertIn("VARCHAR_MAX_PROHIBIDO", _reglas(cuerpo))


class RaiserrorDeAvanceEnReportesTest(unittest.TestCase):
    def test_severidad_0_a_10_no_se_marca(self):
        for severidad in ("0", "10"):
            with self.subTest(severidad=severidad):
                cuerpo = f"\tRAISERROR('Procesando %s', {severidad}, 1, @cDato) WITH NOWAIT"
                self.assertNotIn("RAISERROR_USAR_THROW", _reglas(cuerpo))

    def test_severidad_de_error_se_marca(self):
        for severidad in ("11", "16"):
            with self.subTest(severidad=severidad):
                cuerpo = f"\tIF @nId IS NULL RAISERROR('Falta el id', {severidad}, 1)"
                self.assertIn("RAISERROR_USAR_THROW", _reglas(cuerpo))


class AlterEnReporteNuevoTest(unittest.TestCase):
    def test_reporte_recien_creado_con_alter_se_marca(self):
        hace_una_semana = (datetime.date.today() - datetime.timedelta(days=7)).strftime("%d/%m/%Y")
        self.assertIn("ALTER_EN_PROCEDIMIENTO_NUEVO", _reglas(fecha=hace_una_semana))

    def test_no_se_marca(self):
        hace_una_semana = (datetime.date.today() - datetime.timedelta(days=7)).strftime("%d/%m/%Y")
        casos = {
            "creado hace un año": dict(fecha=HACE_UN_ANIO),
            "recién creado pero con historial": dict(fecha=hace_una_semana, cambio=f"{hace_una_semana}\tGECE\t\tAjuste"),
            "recién creado con CREATE": dict(fecha=hace_una_semana, objeto="CREATE"),
        }
        for caso, datos in casos.items():
            with self.subTest(caso=caso):
                self.assertNotIn("ALTER_EN_PROCEDIMIENTO_NUEVO", _reglas(**datos))
