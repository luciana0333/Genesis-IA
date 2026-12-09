"""CREATE de un procedimiento cuyo encabezado ya registra cambios: podría ser un ALTER (usuaria, 9 dic., PRB09).

Caso real: COLOCACIONES.FluCredAprb_InsDatos_SP, creado el 22/02/2016, con cambios hasta 23/11/2026 y enviado con
CREATE PROCEDURE. Si ya existe, el CREATE falla al desplegarse (error 2714, probado en SQL Server el 9 dic.).
Es el espejo de ALTER_EN_PROCEDIMIENTO_NUEVO.
"""

import datetime
import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_reportes import verificar_reporte
from app.analizadores.analizador_procedimientos_normales import _quitar_comentarios as quitar_comentarios
from app.analizadores.encabezado import create_de_un_procedimiento_existente

HOY = datetime.date(2026, 12, 9)


def _pa(encabezado, definicion="CREATE PROCEDURE dbo.PA_Credito_Ins_Datos"):
    return f"/**\n{encabezado}\n**/\n{definicion}\nAS\nBEGIN\nSET NOCOUNT ON\nSELECT 1\nEND"


def _observa(codigo, hoy=HOY):
    return create_de_un_procedimiento_existente(codigo, quitar_comentarios(codigo), hoy)


HISTORIAL = ("FECHA CREACION | 22/02/2016\n"
             "HISTORIAL DE CAMBIOS | FECHA RESPONSABLE MOTIVO\n"
             "JHCC 23/03/2016 AGREGANDO BONO PUNTUALITO\n"
             "JXDC 23/11/2026 Adecuación del Microseguro Oncológico")


class TestCreateDeProcedimientoExistente(unittest.TestCase):
    def test_create_con_historial_se_observa(self):
        observado = _observa(_pa(HISTORIAL))
        self.assertIsNotNone(observado)
        self.assertIn("creado el 22/02/2016, último cambio el 23/11/2026", observado[1])
        self.assertTrue(observado[1].endswith("Se recomienda validar si corresponde utilizar ALTER PROCEDURE, ya que, si el procedimiento ya existe en la base de datos, CREATE PROCEDURE generará un error durante el despliegue."))

    def test_se_muestra_en_procedimientos_con_severidad_baja(self):
        hallazgos = [h for h in verificar_procedimiento_normal(_pa(HISTORIAL))
                     if h.regla == "CREATE_EN_PROCEDIMIENTO_EXISTENTE"]
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0].severidad.value, "bajo")

    def test_tambien_en_reportes(self):
        hallazgos = [h for h in verificar_reporte(_pa(HISTORIAL)) if h.regla == "CREATE_EN_PROCEDIMIENTO_EXISTENTE"]
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0].severidad.value, "bajo")

    def test_alter_con_historial_no_se_observa(self):
        self.assertIsNone(_observa(_pa(HISTORIAL, "ALTER PROCEDURE dbo.PA_Credito_Ins_Datos")))

    def test_create_or_alter_no_se_observa(self):
        self.assertIsNone(_observa(_pa(HISTORIAL, "CREATE OR ALTER PROCEDURE dbo.PA_Credito_Ins_Datos")))

    def test_procedimiento_nuevo_sin_cambios_no_se_observa(self):
        self.assertIsNone(_observa(_pa("FECHA CREACION | 01/12/2026\nHISTORIAL DE CAMBIOS | FECHA RESPONSABLE MOTIVO")))

    def test_cambio_con_la_misma_fecha_de_creacion_no_se_observa(self):
        self.assertIsNone(_observa(_pa("FECHA CREACION | 22/02/2016\nJHCC 22/02/2016 Creación del procedimiento")))

    def test_creado_hace_poco_con_cambios_no_se_observa(self):
        # Aún en desarrollo: creado hace 5 días y con un ajuste posterior.
        self.assertIsNone(_observa(_pa("FECHA CREACION | 04/12/2026\nJHCC 08/12/2026 Ajuste del filtro")))

    def test_fechas_del_ejemplo_de_ejecucion_no_cuentan(self):
        encabezado = ("FECHA CREACION | 01/12/2026\n"
                      "EXEC dbo.PA_Credito_Ins_Datos '2016-01-01'\n"
                      "DECLARE @dFecha DATE = '2016-01-01'")
        self.assertIsNone(_observa(_pa(encabezado)))

    def test_sin_fecha_de_creacion_legible_usa_la_mas_antigua(self):
        encabezado = ("Autor / Fecha : JNRP / 2018.05.10\n"
                      "Control de Cambios :\n"
                      "10/11/2024 JNRP Se agrega variable para Riesgo Cambiario.")
        observado = _observa(_pa(encabezado))
        self.assertIsNotNone(observado)
        self.assertIn("creado el 2018.05.10, último cambio el 10/11/2024", observado[1])

    def test_una_sola_fecha_sin_creacion_legible_no_se_observa(self):
        # PRB09 PA_RiesgoCambiarioRCC_Ins: «Autor / Fecha : JNRP / 2026.13.11» (mes 13) y sin cambios.
        self.assertIsNone(_observa(_pa("Autor / Fecha : JNRP / 2026.13.11\nControl de Cambios :")))

    def test_sin_encabezado_no_se_observa(self):
        self.assertIsNone(_observa("CREATE PROCEDURE dbo.PA_X AS\nBEGIN\nSELECT 1\nEND"))


if __name__ == "__main__":
    unittest.main()
