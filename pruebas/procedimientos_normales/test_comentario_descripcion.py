"""
CODIGO_SQL_COMENTADO: una descripción que empieza con una palabra de SQL no es código (usuaria, 2 dic.,
CAPTACIONES.ExtNorE_InsExtornoAper_SP L344: «--UPDATE EN LA TABLA TEMPORAL DE CUENTAS APERTURADAS»). Se corrige en
Procedimientos y en Reportes (la usuaria lo pidió en ambos; es la misma función).
"""

import unittest

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_reportes import verificar_reporte

REGLA = "CODIGO_SQL_COMENTADO"


def _procedimiento(comentario):
    return ("ALTER PROCEDURE dbo.PA_X_Ins @n INT AS\nBEGIN\n SET NOCOUNT ON\n"
            f" {comentario}\n UPDATE dbo.T SET b = 1 WHERE nId = @n\nEND")


def _reporte(comentario):
    return ("ALTER PROCEDURE dbo.PA_GDD_X_Sel @n INT AS\nBEGIN\n SET NOCOUNT ON\n"
            f" {comentario}\n SELECT nId FROM dbo.T WITH (NOLOCK) WHERE nId = @n\nEND")


NO_SE_MARCA = {
    "el caso real": "--UPDATE EN LA TABLA TEMPORAL DE CUENTAS APERTURADAS",
    "con espacio tras --": "-- UPDATE DE SALDOS DE LA CUENTA CARGO",
    "SELECT DE": "--SELECT DE LAS CUENTAS DEL LOTE",
    "INSERT EN": "--INSERT EN LA TABLA DE MOVIMIENTOS",
    "DELETE DE": "--Delete de los documentos del cheque",
    "EXEC PARA": "--EXEC PARA GENERAR EL NUMERO DE MOVIMIENTO",
    "con tilde (SEGÚN)": "--UPDATE SEGÚN EL TIPO DE CUENTA",
    "en bloque": "/* UPDATE DE LAS CUENTAS APERTURADAS */",
    # Variantes (usuaria, 7 dic.).
    "con punto final": "--UPDATE EN LA TABLA TEMPORAL DE CUENTAS APERTURADAS.",
    "con paréntesis": "--UPDATE EN LA TABLA TEMPORAL DE CUENTAS APERTURADAS (CTS)",
    "con coma": "--UPDATE EN LA TABLA TEMPORAL DE CUENTAS APERTURADAS, PARA EL EXTORNO",
    "con dos puntos": "--UPDATE DE CUENTAS: SOLO LAS ACTIVAS",
    "UPDATE A LA": "--UPDATE A LA TABLA TEMPORAL",
    "la palabra del español no va primero": "--UPDATE TABLA TEMPORAL DE CUENTAS APERTURADAS",
    "con un número": "--INSERT EN LAS 3 TABLAS DE MOVIMIENTOS",
    "INSERT Y UPDATE": "--INSERT Y UPDATE DE LAS CUENTAS DEL LOTE",
}

SE_MARCA = {
    "UPDATE de código": "--UPDATE dbo.Producto SET nSaldo = 0",
    "alias con nombre del español y =": "--UPDATE LA SET x = 1",
    "DELETE A FROM": "--DELETE A FROM dbo.T A",
    "SELECT de columnas": "--SELECT cCtaCod, nSaldo FROM dbo.Producto",
    "EXEC de un PA": "--EXEC dbo.sp_GeneraMovNro @dFecha",
    "INSERT INTO": "--INSERT INTO dbo.T (c) VALUES (1)",
    "palabra del español pero con código": "--SELECT DE.cCtaCod FROM dbo.T DE",
    "en bloque con código": "/* UPDATE dbo.T SET b = 1 */",
    "SELECT * (signo de código)": "--SELECT * FROM dbo.T",
    # Siguen siendo código (usuaria, 7 dic.).
    "UPDATE de una temporal": "--UPDATE #CuentasAperturadas",
    "sin palabras del español": "--UPDATE CUENTAS APERTURADAS",
    "alias de una letra": "--SELECT A, B",
    "DELETE de una letra": "--DELETE A",
    "función con paréntesis": "--SELECT ISNULL(nSaldo, 0) DE",
    "tabla.columna con palabra del español": "--SELECT T.cCtaCod DE LA TABLA",
    "palabra del español y FROM": "--SELECT nSaldo DE FROM Producto",
    "TRUNCATE de una tabla": "--TRUNCATE TABLE CUENTAS",
    "EXEC de un PA sin esquema": "--EXEC PA_Cuentas_Sel_Datos",
}


def _con_bloque(bloque, nombre="dbo.PA_NET_CCEInsertaDeposito", modulo="Procedimientos"):
    cuerpo = ("SELECT nId FROM dbo.T WITH (NOLOCK) WHERE nId = @n" if modulo == "Reportes"
              else "UPDATE dbo.T SET b = 1 WHERE nId = @n")
    return f"{bloque}\nALTER PROCEDURE {nombre} @n INT AS\nBEGIN\n SET NOCOUNT ON\n {cuerpo}\nEND"


# Ejemplo de ejecución en /* */ con «Select @variable» al final para ver el OUTPUT (caso real PA_NET_CCEInsertaDeposito).
BLOQUE_PRUEBA_REAL = ("/*\ndeclare @pMovNro INT\nEXEC PA_NET_CCEInsertaDeposito '108182321000053074',700,0,0,'200103',"
                      "1,0,'',0,0,'deposito',0,'01','obhl',0,0,0,0,@pMovNro output\nSelect @pMovNro\n*/")

BLOQUES_DE_PRUEBA = {
    "el caso real": BLOQUE_PRUEBA_REAL,
    "con guiones": "--declare @p INT\n--EXEC dbo.PA_NET_CCEInsertaDeposito 1, @p OUTPUT\n--select @p",
    "varias variables": "/*\nDECLARE @a INT, @b INT\nEXEC PA_NET_CCEInsertaDeposito @a OUTPUT, @b OUTPUT\nSELECT @a, @b;\n*/",
}

BLOQUES_CON_CODIGO = {
    "SELECT con FROM": "/*\ndeclare @p INT\nEXEC PA_NET_CCEInsertaDeposito @p OUTPUT\nSELECT @p FROM dbo.T\n*/",
    "SELECT de una columna": "/*\ndeclare @p INT\nEXEC PA_NET_CCEInsertaDeposito @p OUTPUT\nSELECT nSaldo\n*/",
    "SELECT de una función": "/*\ndeclare @p INT\nEXEC PA_NET_CCEInsertaDeposito @p OUTPUT\nSELECT GETDATE()\n*/",
    "EXEC de otro PA": "/*\ndeclare @p INT\nEXEC dbo.OtroPA @p OUTPUT\nSELECT @p\n*/",
}


class BloqueDePruebaConSelectTest(unittest.TestCase):
    def _reglas(self, sql, revisar):
        return [h for h in revisar(sql) if h.regla == REGLA]

    def test_no_se_marca_en_ambos_modulos(self):
        for caso, bloque in BLOQUES_DE_PRUEBA.items():
            for modulo, revisar in (("Procedimientos", verificar_procedimiento_normal), ("Reportes", verificar_reporte)):
                with self.subTest(caso=caso, modulo=modulo):
                    sql = _con_bloque(bloque, modulo=modulo)
                    self.assertEqual(self._reglas(sql, revisar), [], sql)

    def test_se_marca_si_hay_codigo(self):
        for caso, bloque in BLOQUES_CON_CODIGO.items():
            for modulo, revisar in (("Procedimientos", verificar_procedimiento_normal), ("Reportes", verificar_reporte)):
                with self.subTest(caso=caso, modulo=modulo):
                    sql = _con_bloque(bloque, modulo=modulo)
                    self.assertEqual(len(self._reglas(sql, revisar)), 1, sql)


class ComentarioDescripcionTest(unittest.TestCase):
    def _reglas(self, sql, revisar):
        return [h for h in revisar(sql) if h.regla == REGLA]

    def test_no_se_marca_en_ambos_modulos(self):
        for caso, comentario in NO_SE_MARCA.items():
            for modulo, armar, revisar in (("Procedimientos", _procedimiento, verificar_procedimiento_normal),
                                           ("Reportes", _reporte, verificar_reporte)):
                with self.subTest(caso=caso, modulo=modulo):
                    self.assertEqual(self._reglas(armar(comentario), revisar), [], comentario)

    def test_se_marca_en_ambos_modulos(self):
        for caso, comentario in SE_MARCA.items():
            for modulo, armar, revisar in (("Procedimientos", _procedimiento, verificar_procedimiento_normal),
                                           ("Reportes", _reporte, verificar_reporte)):
                with self.subTest(caso=caso, modulo=modulo):
                    self.assertEqual(len(self._reglas(armar(comentario), revisar)), 1, comentario)


if __name__ == "__main__":
    unittest.main()
