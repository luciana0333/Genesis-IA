"""ALTER en un procedimiento recién creado y sin historial de cambios: podría ser un CREATE (usuaria, 30 nov.).

Caso real DUN.PA_Proyeccion_Ins_ConsolidadoProyecciones: «FECHA CREACION | 20/11/2026», historial vacío y ALTER
PROCEDURE. Si el procedimiento aún no existe en producción, el ALTER falla (error 208).
"""

import datetime
import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_procedimientos_normales import _quitar_comentarios as quitar_comentarios
from app.analizadores.encabezado import alter_de_un_procedimiento_nuevo

HOY = datetime.date(2026, 11, 30)

ENCABEZADO = """/*
-------------------------------------------------------------------------------------------------------------------------------
NOMBRE				| DUN.PA_Proyeccion_Ins_ConsolidadoProyecciones
PROPOSITO			| INSERTA EL CONSOLIDADO DE PROYECCIONES
CREADO POR			| GECE
FECHA CREACION		| {fecha}
-------------------------------------------------------------------------------------------------------------------------------
HISTORIAL DE CAMBIOS
| FECHA			RESPONSABLE     MOTIVO
| ----------	-----------		-----------------------------------------------------------------------------------------------
|{cambio}
-------------------------------------------------------------------------------------------------------------------------------
EJEMPLO:
EXEC DUN.PA_Proyeccion_Ins_ConsolidadoProyecciones '2026-05-20'
*/
{objeto} PROCEDURE DUN.PA_Proyeccion_Ins_ConsolidadoProyecciones (@dFechaFin DATE = NULL)
AS
BEGIN
    SET NOCOUNT ON
    SELECT @dFechaFin AS dFecha
END
"""


def _observado(fecha="20/11/2026", cambio="", objeto="ALTER", siempre=False):
    texto = ENCABEZADO.format(fecha=fecha, cambio=cambio, objeto=objeto)
    return alter_de_un_procedimiento_nuevo(texto, quitar_comentarios(texto), hoy=HOY, siempre=siempre)


class AlterDeProcedimientoNuevoTest(unittest.TestCase):
    def test_caso_real_alter_recien_creado_sin_historial(self):
        _, mensaje = _observado()
        self.assertEqual(
            mensaje,
            "Se observa que el procedimiento fue creado recientemente (20/11/2026) y no cuenta con historial de "
            "cambios, pero se define con ALTER PROCEDURE. Se recomienda validar si corresponde usar CREATE "
            "PROCEDURE, ya que, si el procedimiento aún no existe en producción, el ALTER fallará al desplegarse "
            "(error 208).")

    def test_con_un_cambio_registrado_no_se_marca(self):
        self.assertIsNone(_observado(cambio=" 25/11/2026	GECE	SE AGREGA LA CALIDAD DE CARTERA"))
        self.assertIsNone(_observado(cambio=" 2026-11-25 | GECE | Se agrega la calidad de cartera"))

    def test_creado_hace_mas_de_14_dias_no_se_marca(self):
        # Máximo 14 días (usuaria, 30 nov.: 30 días era mucho).
        self.assertIsNotNone(_observado(fecha="16/11/2026"))  # 14 días: todavía es reciente
        self.assertIsNone(_observado(fecha="15/11/2026"))  # 15 días
        self.assertIsNone(_observado(fecha="31/10/2026"))

    def test_procedimientos_contrasta_siempre_el_encabezado(self):
        # Usuaria, 11 dic., PRB10 Logistica.PA_RegistroEdifTerrIns_Sel_Detalle: creado el 31/07/2026, ALTER y sin cambios.
        self.assertEqual(_observado(fecha="31/07/2026", siempre=True)[1], (
            "Se observa que el encabezado indica que el procedimiento fue creado el 31/07/2026 y no registra cambios en su "
            "historial, pero se define con ALTER PROCEDURE. Se recomienda validar si el procedimiento ya existe en "
            "producción. Si es nuevo, usar CREATE PROCEDURE, ya que el ALTER fallará al desplegarse (error 208). Si ya "
            "existe, registrar el cambio en el historial del encabezado."))
        self.assertIn("creado recientemente", _observado(siempre=True)[1])
        for datos in ({"cambio": " 25/09/2026	GECE	SE AGREGA LA CALIDAD"}, {"objeto": "CREATE"}, {"objeto": "CREATE OR ALTER"},
                      {"fecha": "20/12/2026"}, {"fecha": "99/99/2026"}, {"fecha": ""}):
            with self.subTest(datos=datos):
                self.assertIsNone(_observado(**{"fecha": "31/07/2026", **datos}, siempre=True))

    def test_create_no_se_marca(self):
        self.assertIsNone(_observado(objeto="CREATE"))
        self.assertIsNone(_observado(objeto="CREATE OR ALTER"))

    def test_otros_formatos_de_fecha(self):
        for fecha in ("2026-11-20", "20-11-2026", "20261120", "2026/11/20"):
            with self.subTest(fecha=fecha):
                self.assertIsNotNone(_observado(fecha=fecha))

    def test_fecha_futura_o_ilegible_no_se_marca(self):
        self.assertIsNone(_observado(fecha="20/12/2026"))
        self.assertIsNone(_observado(fecha="99/99/2026"))

    def test_se_revisa_en_procedimientos(self):
        texto = ENCABEZADO.format(fecha=datetime.date.today().strftime("%d/%m/%Y"), cambio="", objeto="ALTER")
        reglas = [h.regla for h in verificar_procedimiento_normal(texto)]
        self.assertIn("ALTER_EN_PROCEDIMIENTO_NUEVO", reglas)
        self.assertEqual([h.severidad.value for h in verificar_procedimiento_normal(texto)
                          if h.regla == "ALTER_EN_PROCEDIMIENTO_NUEVO"], ["bajo"])


if __name__ == "__main__":
    unittest.main()
