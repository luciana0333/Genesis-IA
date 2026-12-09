"""Pruebas de calidad del diccionario (9 dic.): casos posibles de una caja financiera que daban falsos positivos.

Comprobados en SQL Server (SQLEXPRESS de la usuaria):
- @level2type=NULL, @level2name=NULL (como lo escribe SSMS con «Script as»): SQL Server lo acepta.
- «@cCtaCod AS VARCHAR(18)» sin paréntesis: SQL Server crea los dos parámetros.
- N'[dbo]' / N'[PA_X]' dentro del texto y un parámetro sin @: SQL Server da el error 15135 (se siguen marcando).
"""

import unittest

from app.analizadores.analizador_diccionario_procedimientos import extraer_parametros, verificar_diccionario
from app.analizadores.analizador_diccionario_tablas import verificar_diccionario_tablas
from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.ortografia import es_palabra_valida


def _ep(valor, tipo, nombre, extra=""):
    return (f"EXEC sys.sp_addextendedproperty @name=N'MS_Description', @value=N'{valor}', @level0type=N'SCHEMA', "
            f"@level0name=N'dbo', @level1type=N'{tipo}', @level1name=N'{nombre}'{extra}")


class TestNivelesEnNull(unittest.TestCase):
    def test_descripcion_del_procedimiento_como_ssms(self):
        dd = _ep("Procedimiento que consulta.", "PROCEDURE", "PA_C_Sel_X", ", @level2type=NULL, @level2name=NULL")
        self.assertEqual(verificar_diccionario("CREATE PROCEDURE dbo.PA_C_Sel_X", dd), [])

    def test_descripcion_de_la_tabla_como_ssms(self):
        ddl = "CREATE TABLE dbo.Cliente (nClienteId INT NOT NULL)"
        dd = "\nGO\n".join([
            _ep("Tabla que registra los clientes.", "TABLE", "Cliente", ", @level2type=NULL, @level2name=NULL"),
            _ep("Identificador del cliente.", "TABLE", "Cliente", ", @level2type=N'COLUMN', @level2name=N'nClienteId'"),
        ])
        self.assertEqual(verificar_diccionario_tablas(ddl, dd), [])

    def test_null_entre_comillas_si_es_error(self):
        dd = _ep("Procedimiento que consulta.", "PROCEDURE", "PA_C_Sel_X", ", @level2type=N'NULL', @level2name=NULL")
        self.assertIn("PROCEDIMIENTO_SIN_DESCRIPCION", {h.regla for h in verificar_diccionario("CREATE PROCEDURE dbo.PA_C_Sel_X", dd)})


class TestParametroConAs(unittest.TestCase):
    SQL = ("CREATE PROCEDURE dbo.PA_Credito_Ins_Pago @cCtaCod AS VARCHAR(18), @nMonto AS DECIMAL(18,2), "
           "@nCodError INT OUTPUT WITH EXECUTE AS OWNER AS SELECT 1 AS nValor")

    def test_lee_todos_los_parametros(self):
        self.assertEqual(extraer_parametros(self.SQL), {"@cCtaCod", "@nMonto", "@nCodError"})

    def test_diccionario_completo_sin_observaciones(self):
        dd = "\nGO\n".join([_ep("Procedimiento que registra el pago.", "PROCEDURE", "PA_Credito_Ins_Pago")] + [
            _ep(f"Dato {p}.", "PROCEDURE", "PA_Credito_Ins_Pago", f", @level2type=N'PARAMETER', @level2name=N'{p}'")
            for p in ("@cCtaCod", "@nMonto", "@nCodError")])
        self.assertEqual(verificar_diccionario(self.SQL, dd), [])

    def test_procedimientos_ve_el_prefijo_despues_del_as(self):
        sql = ("CREATE PROCEDURE dbo.PA_Credito_Ins_Pago @cCtaCod AS VARCHAR(18), @Monto AS DECIMAL(18,2)\n"
               "AS\nBEGIN\nSET NOCOUNT ON\nSELECT 1\nEND")
        mensajes = [h.mensaje for h in verificar_procedimiento_normal(sql) if h.regla == "PARAMETRO_SIN_PREFIJO_TIPO"]
        self.assertTrue(any("@Monto" in m for m in mensajes))


class TestVocabularioFinanciero(unittest.TestCase):
    def test_terminos_de_la_caja_son_validos(self):
        for palabra in ("cambiario", "cambiaria", "Equifax", "Experian", "Sentinel", "Infocorp", "mype", "mypes",
                        "pyme", "pymes", "pignoraticio"):
            with self.subTest(palabra=palabra):
                self.assertTrue(es_palabra_valida(palabra))

    def test_descripcion_financiera_sin_observaciones(self):
        """Como lo usa ella: dentro de la descripción del diccionario (plurales incluidos)."""
        pa = "CREATE PROCEDURE dbo.PA_Credito_Ins_Extorno"
        for descripcion in ("Procedimiento que registra los extornos de desembolsos de créditos MYPE y PYME.",
                            "Procedimiento que calcula la TCEA, TREA, ITF y CTS según la SBS.",
                            "Procedimiento que consulta la deuda en RCC, RENIEC, SUNAT, Infocorp, Sentinel, Equifax y "
                            "Experian.",
                            "Procedimiento que registra las mypes y pymes con riesgo cambiario."):
            with self.subTest(descripcion=descripcion[:40]):
                dd = _ep(descripcion, "PROCEDURE", "PA_Credito_Ins_Extorno")
                self.assertEqual(verificar_diccionario(pa, dd), [])

    def test_mal_escritas_se_siguen_detectando(self):
        for palabra in ("Equifaz", "Experain", "pymess", "cambairio"):
            with self.subTest(palabra=palabra):
                self.assertFalse(es_palabra_valida(palabra))


if __name__ == "__main__":
    unittest.main()
