"""Negocio: la recomendación del Table Scan depende del tamaño de la tabla (usuaria, 30 nov.).

Desde 1,000,000 filas ya no se recomienda crear la PK CLUSTERED (impactaría en la base): solo optimizar la
consulta. Con menos, todavía se puede evaluar crearla. El tamaño es el TableCardinality del plan.
"""

import unittest

from app.analizadores.planes_ejecucion import analizar_plan_negocio, construir_diagrama


def _scan(nodo: int, tabla: str, cardinalidad=None, leidas: int = 5000, devueltas: int = 10) -> str:
    tamano = f' TableCardinality="{cardinalidad}"' if cardinalidad is not None else ""
    return (f'<RelOp NodeId="{nodo}" PhysicalOp="Table Scan" LogicalOp="Table Scan" EstimatedTotalSubtreeCost="0.5" '
            f'EstimateRows="1"{tamano}>'
            f'<RunTimeInformation><RunTimeCountersPerThread Thread="0" ActualRows="{devueltas}" ActualRowsRead="{leidas}" '
            f'ActualExecutions="1"/></RunTimeInformation>'
            f'<TableScan><Object Schema="[dbo]" Table="[{tabla}]"/></TableScan></RelOp>')


def _table_scan(*scans: str):
    xml = f"""<ShowPlanXML><BatchSequence><Batch><Statements>
<StmtSimple StatementType="SELECT" StatementSubTreeCost="1" StatementText="SELECT 1"><QueryPlan>
  <RelOp NodeId="0" PhysicalOp="Nested Loops" LogicalOp="Inner Join" EstimatedTotalSubtreeCost="1" EstimateRows="1">
    <NestedLoops>{''.join(scans)}</NestedLoops>
  </RelOp>
</QueryPlan></StmtSimple></Statements></Batch></BatchSequence></ShowPlanXML>"""
    hallazgos = [h for h in analizar_plan_negocio(construir_diagrama(xml)) if h.regla == "TABLE_SCAN_DETECTADO"]
    return hallazgos[0] if hallazgos else None


OPTIMIZAR = ("Optimizar la consulta para que aproveche los índices existentes y pueda hacer un Seek, ya que por su "
             "tamaño (desde 1,000,000 filas) crear la PK CLUSTERED impactaría en la base.")


class TestTableScanSegunTamano(unittest.TestCase):
    def test_tabla_grande_solo_optimizar_la_consulta(self):
        hallazgo = _table_scan(_scan(1, "Creditos", 12_400_000, leidas=12_400_000, devueltas=35))
        self.assertEqual(
            hallazgo.mensaje,
            "Se ha identificado un Table Scan dentro del procedimiento sobre la tabla [dbo].[Creditos]: se leen "
            f"12,400,000 filas y se devuelven 35. {OPTIMIZAR}",
        )
        self.assertNotIn("Evaluar agregar", hallazgo.mensaje)
        self.assertEqual(hallazgo.tablas, [{
            "tabla": "[dbo].[Creditos]", "consulta": 1, "filasTabla": 12_400_000, "filasLeidas": 12_400_000,
            "filasDevueltas": 35, "grande": True, "nodos": [{"consulta": 1, "nodo": "1"}],
            "nodosImagen": [{"consulta": 1, "nodo": "1"}],  # la imagen: una tarjeta con sus consultas (2 dic.)
        }])

    def test_tabla_pequena_sigue_evaluando_la_pk(self):
        hallazgo = _table_scan(_scan(1, "Parametros", 450, leidas=450, devueltas=4))
        self.assertIn("Evaluar agregar una PK CLUSTERED en la tabla", hallazgo.mensaje)
        self.assertNotIn("Optimizar la consulta", hallazgo.mensaje)
        self.assertFalse(hallazgo.tablas[0]["grande"])

    def test_el_corte_es_desde_un_millon(self):
        self.assertFalse(_table_scan(_scan(1, "Casi", 999_999)).tablas[0]["grande"])
        self.assertTrue(_table_scan(_scan(1, "Justo", 1_000_000)).tablas[0]["grande"])

    def test_grandes_y_pequenas_juntas(self):
        hallazgo = _table_scan(_scan(1, "TipoCambio", 3200), _scan(2, "Creditos", 12_400_000),
                               _scan(3, "Clientes", 2_800_000))
        self.assertTrue(hallazgo.mensaje.endswith(
            "Optimizar la consulta en [dbo].[Creditos] y [dbo].[Clientes] para que aproveche los índices existentes y "
            "pueda hacer un Seek, ya que por su tamaño (desde 1,000,000 filas) crear la PK CLUSTERED impactaría en la "
            "base. En las demás tablas, evaluar agregar una PK CLUSTERED, ya que, según nuestras buenas prácticas, "
            "toda tabla debe contar con una."))
        # La ficha las ordena de la más grande a la más pequeña.
        self.assertEqual([t["tabla"] for t in hallazgo.tablas],
                         ["[dbo].[Creditos]", "[dbo].[Clientes]", "[dbo].[TipoCambio]"])
        self.assertEqual([t["grande"] for t in hallazgo.tablas], [True, True, False])

    def test_todas_grandes_un_solo_que_hacer(self):
        hallazgo = _table_scan(_scan(1, "Creditos", 12_400_000), _scan(2, "Clientes", 2_800_000))
        self.assertTrue(hallazgo.mensaje.endswith(OPTIMIZAR))

    def test_sin_tamano_en_el_plan_usa_las_filas_leidas(self):
        # Un Table Scan recorre la tabla completa: lo leído es su tamaño.
        hallazgo = _table_scan(_scan(1, "Clientes", None, leidas=2_000_000))
        self.assertEqual(hallazgo.tablas[0]["filasTabla"], 2_000_000)
        self.assertTrue(hallazgo.tablas[0]["grande"])
        self.assertTrue(hallazgo.mensaje.endswith(OPTIMIZAR))

    def test_tamano_en_notacion_cientifica(self):
        # SQL Server escribe los tamaños grandes así: TableCardinality="1.26992e+08".
        hallazgo = _table_scan(_scan(1, "ColocCalendario", "1.26992e+08"))
        self.assertEqual(hallazgo.tablas[0]["filasTabla"], 126_992_000)
        self.assertTrue(hallazgo.tablas[0]["grande"])

    def test_misma_tabla_varias_veces_una_sola_fila(self):
        hallazgo = _table_scan(_scan(1, "Clientes", 3200), _scan(2, "Clientes", 3200))
        self.assertEqual(len(hallazgo.tablas), 1)
        self.assertEqual(hallazgo.tablas[0]["filasLeidas"], 10_000)
        self.assertEqual(len(hallazgo.tablas[0]["nodos"]), 2)


if __name__ == "__main__":
    unittest.main()
