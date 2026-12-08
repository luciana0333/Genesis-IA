/**
 * «INSERT sin columnas» de un script de datos con varios INSERT (usuaria, 7 dic.: «no debe haber observaciones
 * duplicadas»; varios casos van en tabla): Tabla | Envía. Una fila por tabla; la que se recorre con «Ver en el código»
 * se resalta.
 */
export const esTablaInsertSinColumnas = (hallazgo) => hallazgo.regla === 'SCRIPT_INSERT_SIN_COLUMNAS'
  && (hallazgo.grupos?.length ?? 0) > 0 && hallazgo.grupos.every((grupo) => Array.isArray(grupo.envia));

export function TablaInsertSinColumnas({ grupos, filaActiva = null }) {
  return (
    <table className="tabla-tipos tabla-collate tabla-insert-sin-columnas">
      <thead>
        <tr>
          <th scope="col">Tabla</th>
          <th scope="col">Envía</th>
        </tr>
      </thead>
      <tbody>
        {grupos.map((grupo, indice) => (
          <tr
            key={grupo.nombre}
            className={`tabla-tipos-fila${indice % 2 ? ' alterna' : ''}${indice === filaActiva ? ' activa' : ''}`}
          >
            <td className="tabla-nombre"><code className="tabla-tipos-columna">{grupo.nombre}</code></td>
            <td className="tabla-detalle-texto">{grupo.envia.join(', ')}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
