"""Negocio: Table Scan de la misma tabla en varias consultas → se muestra una sola vez.

Al agregar la PK a la tabla se arreglan todos sus Table Scan: se nombra una vez, con la consulta de su
recorrido más costoso (sus filas y su imagen), sin listar las demás consultas.
"""

import unittest

from app.analizadores.planes_ejecucion import analizar_plan_negocio, construir_diagrama


def _consulta(scans: str) -> str:
    return f"""
<StmtSimple StatementType="SELECT" StatementSubTreeCost="1" StatementText="SELECT 1">
  <QueryPlan>
    <RelOp NodeId="0" PhysicalOp="Nested Loops" LogicalOp="Inner Join" EstimatedTotalSubtreeCost="1" EstimateRows="1">
      <NestedLoops>{scans}</NestedLoops>
    </RelOp>
  </QueryPlan>
</StmtSimple>"""


def _scan(nodo: int, tabla: str, devueltas: int, leidas: int = 86, costo: float = 0.3) -> str:
    return (f'<RelOp NodeId="{nodo}" PhysicalOp="Table Scan" LogicalOp="Table Scan" EstimatedTotalSubtreeCost="{costo}" EstimateRows="1">'
            f'<RunTimeInformation><RunTimeCountersPerThread Thread="0" ActualRows="{devueltas}" ActualRowsRead="{leidas}" ActualExecutions="1"/></RunTimeInformation>'
            f'<TableScan><Object Schema="[dbo]" Table="[{tabla}]"/></TableScan></RelOp>')


def _table_scan(*consultas: str):
    xml = f"<ShowPlanXML><BatchSequence><Batch><Statements>{''.join(consultas)}</Statements></Batch></BatchSequence></ShowPlanXML>"
    return [h for h in analizar_plan_negocio(construir_diagrama(xml)) if h.regla == "TABLE_SCAN_DETECTADO"]


class TestTableScanRepetido(unittest.TestCase):
    def test_caso_de_la_usuaria_agencias_en_varias_consultas(self):
        # Consulta 1: 86 → 1 (30.1 %); consulta 2: 86 → 13 (38.6 %, la más costosa); consulta 3: 86 → 5.
        hallazgos = _table_scan(_consulta(_scan(1, "Agencias", 1, costo=0.301)),
                                _consulta(_scan(1, "Agencias", 13, costo=0.386)),
                                _consulta(_scan(1, "Agencias", 5, costo=0.2)))
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(
            hallazgos[0].mensaje,
            "Se ha identificado un Table Scan dentro del procedimiento sobre la tabla [dbo].[Agencias]: se leen "
            "86 filas y se devuelven 13. "
            "Evaluar agregar una PK CLUSTERED en la tabla, ya que, según nuestras buenas prácticas, toda tabla debe "
            "contar con una. Esto permite identificar los registros de forma única y facilita su búsqueda mediante "
            "índices.",
        )
        # Una sola imagen: la del recorrido más costoso.
        self.assertEqual(hallazgos[0].nodos, [{"consulta": 2, "nodo": "1"}])

    def test_otra_tabla_va_aparte_con_su_imagen(self):
        hallazgo = _table_scan(_consulta(_scan(1, "Agencias", 1, costo=0.301)),
                               _consulta(_scan(1, "Agencias", 13, costo=0.386)),
                               _consulta(_scan(1, "Monedas", 2)))[0]
        self.assertEqual(
            hallazgo.mensaje,
            # Sin el número de consulta: ya está en la imagen (usuaria, 25 nov.).
            "Se identificaron 2 Table Scan dentro del procedimiento: La tabla "
            "[dbo].[Agencias]: se leen 86 filas y se devuelven 13; La tabla [dbo].[Monedas]: se leen "
            "86 filas y se devuelven 2. Evaluar agregar una PK CLUSTERED en cada tabla con Table Scan, ya que, según "
            "nuestras buenas prácticas, toda tabla debe contar con una. Esto permite identificar los registros de "
            "forma única y facilita su búsqueda mediante índices.",
        )
        self.assertEqual(hallazgo.nodos, [{"consulta": 2, "nodo": "1"}, {"consulta": 3, "nodo": "1"}])


if __name__ == "__main__":
    unittest.main()


class TestTableScanImagenUnaTarjeta(unittest.TestCase):
    """Imagen (usuaria, 2 dic.): la misma tabla va una sola vez, con todas las consultas donde se recorre encima.
    El mensaje y la consulta elegida (la más costosa) no cambian; `nodosImagen` lleva todas las lecturas para la
    etiqueta, primero las de la consulta elegida (la que se dibuja)."""

    def test_en_varias_consultas_la_imagen_lleva_todas(self):
        hallazgo = _table_scan(_consulta(_scan(1, "Agencias", 1, costo=0.301)),
                               _consulta(_scan(1, "Agencias", 13, costo=0.386)),
                               _consulta(_scan(1, "Agencias", 5, costo=0.2)))[0]
        self.assertEqual(hallazgo.nodos, [{"consulta": 2, "nodo": "1"}])  # el mensaje no cambia
        tabla = hallazgo.tablas[0]
        self.assertEqual(tabla["consulta"], 2)
        self.assertEqual(tabla["nodos"], [{"consulta": 2, "nodo": "1"}])
        self.assertEqual(tabla["nodosImagen"], [{"consulta": 2, "nodo": "1"}, {"consulta": 1, "nodo": "1"},
                                                {"consulta": 3, "nodo": "1"}])

    def test_tres_veces_en_la_misma_consulta(self):
        # Caso generado en SQLEXPRESS: SELECT … UNION ALL SELECT … UNION ALL SELECT … sobre una tabla sin PK (heap).
        hallazgo = _table_scan(_consulta(_scan(1, "GenesisHeapTS", 5000, 5000) + _scan(2, "GenesisHeapTS", 5000, 5000)
                                         + _scan(3, "GenesisHeapTS", 5000, 5000)))[0]
        self.assertEqual(hallazgo.mensaje.split(":")[0],
                         "Se identificaron 3 Table Scan dentro del procedimiento sobre la tabla [dbo].[GenesisHeapTS]")
        self.assertEqual([n["consulta"] for n in hallazgo.tablas[0]["nodosImagen"]], [1, 1, 1])

    def test_cada_tabla_con_las_suyas(self):
        hallazgo = _table_scan(_consulta(_scan(1, "Agencias", 1) + _scan(2, "Monedas", 2)),
                               _consulta(_scan(1, "Agencias", 13, costo=0.5)))[0]
        por_tabla = {t["tabla"]: t["nodosImagen"] for t in hallazgo.tablas}
        self.assertEqual(por_tabla["[dbo].[Agencias]"], [{"consulta": 2, "nodo": "1"}, {"consulta": 1, "nodo": "1"}])
        self.assertEqual(por_tabla["[dbo].[Monedas]"], [{"consulta": 1, "nodo": "2"}])
