"""
ASIGNACION_VARIAS_FILAS y el nodo raíz del XML (usuaria, 2 dic., CAPTACIONES.AperNorE_InsCuentaCts_SP):
«SELECT @MONEDA = Tbl.Col.value('@Moneda','int') FROM @xmlApertura.nodes('AperturaCts')». El nodo raíz es una sola
fila (probado en SQL Server: 'AperturaCts' 1, 'AperturaCts/Captaciones' 2, 'AperturaCts/Captaciones[1]' 1,
'//Captaciones' 2). Los hijos sin [1] se siguen marcando: Genesis no sabe si vienen una vez o varias.
"""

import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

HAY_SCRIPTDOM = LECTOR_SCRIPTDOM.estado().get("disponible", False) and LECTOR_SCRIPTDOM.estado().get("revisor", False)
REGLA = "ASIGNACION_VARIAS_FILAS"


def _sql(ruta, origen="@xmlApertura"):
    return (f"DECLARE @xmlApertura XML, @MONEDA INT, @cUser VARCHAR(4)\n"
            f"SELECT @MONEDA = Tbl.Col.value('@Moneda','int'), @cUser = Tbl.Col.value('@Usuario','VARCHAR(4)')\n"
            f"FROM {origen}.nodes('{ruta}') AS Tbl(Col)")


NO_SE_MARCA = {
    "el caso real (raíz)": _sql("AperturaCts"),
    "raíz con barra": _sql("/AperturaCts"),
    "raíz con [1]": _sql("AperturaCts[1]"),
    "hijo con [1]": _sql("AperturaCts/Captaciones[1]"),
    "nietos con [1]": _sql("AperturaCts/Movimiento[1]/Mov[1]"),
    "raíz con espacios": _sql(" AperturaCts "),
    "raíz con prefijo de espacio de nombres": _sql("ns:AperturaCts"),
}

SE_MARCA = {
    "hijo que se puede repetir": _sql("AperturaCts/Captaciones"),
    "nieto que se puede repetir": _sql("AperturaCts/Movimiento/Mov"),
    "hijo con [1] y nieto sin": _sql("AperturaCts/Movimiento[1]/Mov"),
    "cualquier nivel (//)": _sql("//Captaciones"),
    "raíz y cualquier nivel": _sql("AperturaCts//Mov"),
    "comodín": _sql("*"),
    "hijos con comodín": _sql("AperturaCts/*"),
    "predicado que no es [1]": _sql("AperturaCts/Captaciones[@Id=1]"),
    "último ([last()])": _sql("AperturaCts/Captaciones[last()]"),
    "unión de rutas": _sql("AperturaCts | Otro"),
    "eje descendant": _sql("descendant::Mov"),
    "nodo padre": _sql("AperturaCts/.."),
}


@unittest.skipUnless(HAY_SCRIPTDOM, "Requiere ScriptDom (SSMS)")
class AsignacionNodoRaizTest(unittest.TestCase):
    def _hallazgos(self, sql):
        return [h for h in validar_estructura(sql) if h.regla == REGLA]

    def test_no_se_marca(self):
        for caso, sql in NO_SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertEqual(self._hallazgos(sql), [], sql)

    def test_se_marca(self):
        for caso, sql in SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertEqual(len(self._hallazgos(sql)), 1, sql)

    def test_columna_xml_de_una_tabla_se_sigue_marcando(self):
        # Una fila por cada registro de la tabla: el nodo raíz ya no es una sola fila.
        sql = ("SELECT @n = X.C.value('@Id','INT') FROM dbo.Solicitudes S\n"
               "CROSS APPLY S.xDatos.nodes('Raiz') AS X(C)")
        self.assertEqual(len(self._hallazgos(sql)), 1)

    def test_ruta_en_variable_se_sigue_marcando(self):
        sql = "DECLARE @x XML, @r VARCHAR(50), @n INT\nSELECT @n = T.C.value('@Id','INT') FROM @x.nodes(@r) T(C)"
        self.assertEqual(len(self._hallazgos(sql)), 1)

    def test_las_demas_del_caso_real_se_siguen_marcando(self):
        sql = (_sql("AperturaCts") + "\n"
               "SELECT @cUser = Tbl.Col.value('@cPersCod','VARCHAR(13)')\n"
               "FROM @xmlApertura.nodes('AperturaCts/CuentaPersona/ProductoPersona') AS Tbl(Col)")
        hallazgos = self._hallazgos(sql)
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0].linea, 4)


if __name__ == "__main__":
    unittest.main()
