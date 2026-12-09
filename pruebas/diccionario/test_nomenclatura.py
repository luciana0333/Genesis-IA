"""Nombre del objeto en Diccionarios (usuaria, 9 dic.): las reglas del nombre (prefijo PA_, acción, esquema, nombre de
tabla) ya no se muestran en Diccionarios, porque las revisan Procedimientos y Tablas; en Diccionarios solo va lo del
diccionario. Cada caso comprueba las dos cosas: no sale en Diccionarios y sí sale en su módulo.
"""

import unittest

from app.analizadores.analizador_diccionario_procedimientos import verificar_diccionario
from app.analizadores.analizador_diccionario_tablas import verificar_diccionario_tablas
from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.analizador_tablas import verificar_tabla

CUERPO = "\n    @nClienteId INT\nAS\nBEGIN\n    SET NOCOUNT ON\n    SELECT 1\nEND;"
REGLAS_NOMBRE_PROC = {
    "OBJETO_SIN_ESQUEMA",
    "PROCEDIMIENTO_SIN_PREFIJO_PA",
    "PROCEDIMIENTO_NOMBRE_INCOMPLETO",
    "PROCEDIMIENTO_ACCION_SIN_SEPARAR",
    "PROCEDIMIENTO_ACCION_NO_ABREVIADA",
    "PROCEDIMIENTO_SIN_ACCION",
    "PROCEDIMIENTO_TABLA_SEPARADA",
}


def reglas_nombre_proc(verbo, nombre):
    return [h.regla for h in verificar_diccionario(f"{verbo} PROCEDURE {nombre}{CUERPO}", "")
            if h.regla in REGLAS_NOMBRE_PROC]


def reglas_nombre_tabla(verbo, nombre):
    sql = f"{verbo} TABLE {nombre} (nId INT NOT NULL);" if verbo == "CREATE" else f"ALTER TABLE {nombre} ADD cX VARCHAR(5) NULL;"
    return [h.regla for h in verificar_diccionario_tablas(sql, "")
            if h.regla in ("TABLA_NOMBRE_NO_ESTANDAR", "OBJETO_SIN_ESQUEMA")]


class TestNomenclaturaProcedimiento(unittest.TestCase):
    CASOS = {
        "dbo.PA_Cliente": "PROCEDIMIENTO_NOMBRE_INCOMPLETO",
        "dbo.Cliente_Consultar": "PROCEDIMIENTO_SIN_PREFIJO_PA",
        "dbo.PA_Cliente_Consultar": "PROCEDIMIENTO_ACCION_NO_ABREVIADA",
        "dbo.PA_Cliente_SelDatos": "PROCEDIMIENTO_ACCION_SIN_SEPARAR",
        "dbo.PA_Cliente_Datos": "PROCEDIMIENTO_SIN_ACCION",
        "PA_Cliente_Sel_PorId": "PROCEDIMIENTO_SIN_ESQUEMA",
    }

    def test_diccionarios_no_muestra_reglas_del_nombre(self):
        for nombre in self.CASOS:
            for verbo in ("CREATE", "ALTER"):
                with self.subTest(nombre=nombre, verbo=verbo):
                    self.assertEqual(reglas_nombre_proc(verbo, nombre), [])

    def test_procedimientos_si_las_muestra(self):
        for nombre, regla in self.CASOS.items():
            with self.subTest(nombre=nombre):
                reglas = {h.regla for h in verificar_procedimiento_normal(f"CREATE PROCEDURE {nombre}{CUERPO}")}
                self.assertIn(regla, reglas)


class TestNomenclaturaTabla(unittest.TestCase):
    def test_diccionarios_no_muestra_el_nombre_de_la_tabla(self):
        for nombre in ("dbo.TB_Cliente", "dbo.Cliente_Datos", "dbo.cliente", "Cliente"):
            for verbo in ("CREATE", "ALTER"):
                with self.subTest(nombre=nombre, verbo=verbo):
                    self.assertEqual(reglas_nombre_tabla(verbo, nombre), [])

    def test_tablas_si_lo_muestra(self):
        casos = {"dbo.TB_Cliente": "TABLA_NOMBRE_NO_PASCALCASE", "dbo.Cliente_Datos": "TABLA_NOMBRE_NO_PASCALCASE",
                 "dbo.cliente": "TABLA_NOMBRE_NO_PASCALCASE", "Cliente": "TABLA_SIN_ESQUEMA"}
        for nombre, regla in casos.items():
            with self.subTest(nombre=nombre):
                reglas = {h.regla for h in verificar_tabla(f"CREATE TABLE {nombre} (nId INT NOT NULL);")}
                self.assertIn(regla, reglas)

    def test_nombres_raros_no_caen_el_modulo(self):
        """Usuaria, 7 dic.: con nombres que no se pueden separar, antes se caía el módulo con error 500."""
        for nombre in ("dbo.tb_xqzw", "dbo.T", "dbo.CLIENTEQX", "dbo.clientexq"):
            with self.subTest(nombre=nombre):
                verificar_diccionario_tablas(f"CREATE TABLE {nombre} (nId INT NOT NULL);", "")


if __name__ == "__main__":
    unittest.main()
