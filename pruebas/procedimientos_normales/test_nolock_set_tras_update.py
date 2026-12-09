"""NOLOCK en subconsulta de UPDATE: un SET @variable después del UPDATE es otra sentencia (usuaria, 21 nov.).

Caso real (FluGenSol_InsPropuesta_SP, MICROSEGURO.Microseguro): sin ';', el «SET @dFechaVencAnualAP = (SELECT …
WITH (NOLOCK))» se tomaba como subconsulta del UPDATE anterior.
"""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal

REGLAS = {"NOLOCK_EN_SUBCONSULTA_DE_UPDATE", "NOLOCK_EN_TABLA_FISICA"}


def _nolock(sql):
    return [h for h in verificar_procedimiento_normal(sql) if h.regla in REGLAS]


class NolockSetTrasUpdateTest(unittest.TestCase):
    def test_set_de_variable_despues_del_update_no_se_marca(self):
        sql = ("UPDATE MICROSEGURO.Microseguro SET\n"
               "    nEstadoCertificado = 2001,\n"
               "    dFechaAfiliacion = @dFechaSistema\n"
               "WHERE cNroCertificado = @cNroCertificadoMSAP\n"
               "--obteniendo la fecha de vencimiento en caso sea plan anual\n"
               "Set @dFechaVencAnualAP = (select dateadd(month,12,dFechaAfiliacion) from MICROSEGURO.Microseguro "
               "with(nolock) where cNroCertificado = @cNroCertificadoMSAP and nTipoPlan = 2)")
        self.assertEqual(_nolock(sql), [])

    def test_la_subconsulta_del_update_sigue_marcandose(self):
        sql = ("UPDATE MICROSEGURO.Microseguro\n"
               "SET nEstadoCertificado = 2001\n"
               "WHERE cNroCertificado = (SELECT TOP 1 cNroCertificado FROM MICROSEGURO.Microseguro WITH (NOLOCK) "
               "WHERE cCtaCod = @cCtaCod)\n"
               "SET @n = 1")
        self.assertEqual([h.regla for h in _nolock(sql)], ["NOLOCK_EN_SUBCONSULTA_DE_UPDATE"])

    def test_nolock_en_la_tabla_que_se_actualiza_sigue_marcandose(self):
        sql = ("UPDATE A\nSET A.n = 1\nFROM dbo.Credito A WITH (NOLOCK)\nWHERE A.cCtaCod = @c\n"
               "SET @d = (SELECT MAX(n) FROM dbo.Credito WITH (NOLOCK))")
        self.assertEqual([h.regla for h in _nolock(sql)], ["NOLOCK_EN_TABLA_FISICA"])


if __name__ == "__main__":
    unittest.main()


def _fisica(sql):
    return [h for h in verificar_procedimiento_normal(sql) if h.regla == "NOLOCK_EN_TABLA_FISICA"]


class NolockEnDeleteTest(unittest.TestCase):
    """PRB05 PA_PagosSeguros_Ins_PagosSegurosDetalleHistorico (usuaria, 8 dic.): DELETE B FROM … B WITH(NOLOCK)."""

    def test_delete_con_alias_y_nolock_se_marca(self):
        sql = ("DELETE B\nFROM Conciliacion.PagosSeguros A WITH(NOLOCK)\n"
               "INNER JOIN Conciliacion.PagosSegurosDetalle B WITH(NOLOCK) ON A.nId = B.nId\nWHERE A.c = @c")
        hallazgos = _fisica(sql)
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(
            hallazgos[0].mensaje,
            "Se identificó el uso de WITH (NOLOCK) en la tabla Conciliacion.PagosSegurosDetalle, sobre la cual se "
            "realiza una eliminación. Se recomienda retirar WITH (NOLOCK), ya que SQL Server ignora esta instrucción "
            "en la tabla de la que se eliminan registros y su uso no es una buena práctica.")

    def test_delete_sin_nolock_en_la_tabla_que_se_borra_no_se_marca(self):
        sql = ("DELETE B\nFROM Conciliacion.PagosSeguros A WITH(NOLOCK)\n"
               "INNER JOIN Conciliacion.PagosSegurosDetalle B ON A.nId = B.nId\nWHERE A.c = @c")
        self.assertEqual(_fisica(sql), [])

    def test_delete_from_directo_con_nolock_se_marca(self):
        self.assertEqual(len(_fisica("DELETE FROM dbo.Credito WITH (NOLOCK) WHERE cCtaCod = @c")), 1)

    def test_delete_sin_from_con_nolock_se_marca(self):
        self.assertEqual(len(_fisica("DELETE dbo.Credito WITH (NOLOCK) WHERE cCtaCod = @c")), 1)

    def test_delete_simple_no_se_marca(self):
        self.assertEqual(_fisica("DELETE FROM dbo.Credito WHERE cCtaCod = @c"), [])

    def test_delete_de_temporal_no_se_marca(self):
        self.assertEqual(_fisica("DELETE T FROM #Temp T WITH (NOLOCK) INNER JOIN dbo.X x WITH (NOLOCK) ON x.n = T.n"), [])

    def test_set_despues_del_delete_es_otra_sentencia(self):
        sql = ("DELETE FROM dbo.Credito WHERE cCtaCod = @c\n"
               "SET @n = (SELECT MAX(n) FROM dbo.Credito WITH (NOLOCK))")
        self.assertEqual(_nolock(sql), [])

    def test_subconsulta_del_delete_no_entra(self):
        sql = "DELETE FROM dbo.Credito WHERE nId IN (SELECT nId FROM dbo.Credito WITH (NOLOCK) WHERE n = 1)"
        self.assertEqual(_nolock(sql), [])

    def test_update_y_delete_en_el_mismo_pa(self):
        sql = ("UPDATE A SET A.n = 1 FROM dbo.Credito A WITH (NOLOCK) WHERE A.c = @c;\n"
               "DELETE B FROM dbo.Garantia B WITH (NOLOCK) WHERE B.c = @c;")
        from app.analizadores.analizador_procedimientos_normales import _agrupar_repetidos
        resumen = _agrupar_repetidos(_fisica(sql))
        self.assertEqual(len(resumen), 1)  # una regla = una tarjeta
        self.assertIn("sobre las cuales se realiza una modificación", resumen[0].mensaje)

    def test_dos_delete_dicen_eliminacion(self):
        sql = ("DELETE A FROM dbo.Credito A WITH (NOLOCK) WHERE A.c = @c;\n"
               "DELETE B FROM dbo.Garantia B WITH (NOLOCK) WHERE B.c = @c;")
        from app.analizadores.analizador_procedimientos_normales import _agrupar_repetidos
        resumen = _agrupar_repetidos(_fisica(sql))
        self.assertIn("sobre las cuales se realiza una eliminación", resumen[0].mensaje)
