/**
 * «Dato que se corta en una variable más chica» con varios casos (usuaria, 7 dic.: «cuando son varios casos que vayan
 * en tabla»): Dato de origen | Se guarda en | Tamaño. Una fila por caso; la que se recorre con «Ver en el código» se
 * resalta. Misma tabla que las demás observaciones (COLLATE, tipos, número con texto).
 */
export const esTablaDatoCortado = (hallazgo) => hallazgo.regla === 'DATO_CORTADO_EN_VARIABLE'
  && (hallazgo.grupos?.length ?? 0) > 1 && hallazgo.grupos.every((grupo) => grupo.origen && grupo.variable && grupo.tipoVariable);

export function TablaDatoCortado({ grupos, filaActiva = null }) {
  return (
    <table className="tabla-tipos tabla-collate tabla-dato-cortado">
      <thead>
        <tr>
          <th scope="col">Dato de origen</th>
          <th scope="col">Se guarda en</th>
          <th scope="col">Tamaño</th>
        </tr>
      </thead>
      <tbody>
        {grupos.map((grupo, indice) => (
          <tr
            key={`${grupo.lineas?.[0]}-${grupo.nombre}`}
            className={`tabla-tipos-fila${indice % 2 ? ' alterna' : ''}${indice === filaActiva ? ' activa' : ''}`}
          >
            <td className="tabla-nombre"><code className="tabla-tipos-columna">{grupo.origen}</code></td>
            <td className="tabla-nombre"><code className="tabla-tipos-columna">{grupo.variable}</code></td>
            <td className="tabla-detalle-texto">{grupo.tipoOrigen} → {grupo.tipoVariable}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
